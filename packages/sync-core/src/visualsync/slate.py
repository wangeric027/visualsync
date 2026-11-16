"""Known-pair SlateSync orchestration; never sees benchmark truth labels."""
from dataclasses import asdict
from importlib import metadata, util
import json
from pathlib import Path

from .baseline import Prediction
from .manifest import AnalysisInput, Asset, SlatePair, validate_pairs
from .media import fingerprint, probe
from .slate_alignment import align_events
from .slate_types import validate_roi


def require_slate():
    modules={'numpy':'numpy','cv2':'opencv-python-headless','av':'av'}
    if any(util.find_spec(name) is None for name in modules):
        raise ValueError('SlateSync dependencies missing; install with: python -m pip install ".[slate]"')
    return {name:metadata.version(distribution) for name,distribution in modules.items()}


def _serialize(value):
    return json.loads(json.dumps(asdict(value), default=str, allow_nan=False))


def analyze_slate(inputs: AnalysisInput):
    require_slate()
    from .slate_audio import detect_transients
    from .slate_video import detect_closures
    if not inputs.slate_pairs:
        raise ValueError('SlateSync requires explicit known slate_pairs')
    assets={a.id:a for a in inputs.assets}
    validate_pairs(inputs.slate_pairs,{a.id for a in inputs.assets if a.kind=='video'},
                   {a.id for a in inputs.assets if a.kind=='audio'})
    predictions=[]; evidence=[]
    for pair in inputs.slate_pairs:
        visual=detect_closures(assets[pair.video_id].path,pair.roi)
        audio=detect_transients(assets[pair.audio_id].path,pair.channel)
        result=align_events(visual,audio)
        evidence.append({'video_id':pair.video_id,'audio_id':pair.audio_id,
                         'method':'slate-geometry-pcm-onset-v1',**_serialize(result),
                         'visual_closures':[_serialize(v) for v in visual],
                         'audio_transients':[_serialize(a) for a in audio],
                         'analysis_channel':pair.channel,'roi':list(pair.roi) if pair.roi is not None else None})
        if result.status=='proposed':
            predictions.append(Prediction(pair.video_id,pair.audio_id,result.candidates[0].offset,
                                          method='slate-geometry-pcm-onset-v1'))
    return predictions,evidence


def analyze_paths(video: Path, audio: Path, channel=0, roi=None):
    dependencies=require_slate()
    validate_roi(roi)
    video,audio=Path(video).resolve(),Path(audio).resolve()
    if video==audio:
        raise ValueError('Video and WAV must be distinct source files')
    before={p:fingerprint(p) for p in (video,audio)}
    if probe(video).kind!='video' or probe(audio).kind!='audio':
        raise ValueError('Expected a video followed by a separate audio-only WAV')
    inputs=AnalysisInput((Asset('video','video',video,before[video]),Asset('audio','audio',audio,before[audio])),(),
                         (SlatePair('video','audio',channel,tuple(roi) if roi is not None else None),))
    predictions,evidence=analyze_slate(inputs)
    if before!={p:fingerprint(p) for p in (video,audio)}:
        raise ValueError('Source changed during SlateSync analysis')
    return {'schema_version':1,'method':'slate','approval':'required','evidence':evidence[0],
            'predictions':[_serialize(p) for p in predictions],'dependencies':dependencies,
            'sources':{'video_sha256':before[video],'audio_sha256':before[audio]},
            'limitations':['Experimental upright, high-contrast striped-slate detector; real-footage accuracy unvalidated.',
                           'Caller supplies the file relationship; no unknown-file matching or calibrated confidence.',
                           'Timing brackets describe sampled geometry and thresholded audio onsets, not calibrated error bounds.']}
