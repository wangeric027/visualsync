"""Offline, known-pair SpeechSync orchestration, isolated from truth labels."""
from fractions import Fraction
from pathlib import Path
import math
from .baseline import Prediction
from .manifest import AnalysisInput, Asset, SpeechPair, validate_pairs
from .media import fingerprint, probe
from .speech_models import ModelBundle, require_speech

# Keep heavy optional imports below require_speech in callers.
def extract_features(*args,**kwargs):
    from .speech_features import extract_features as extract
    return extract(*args,**kwargs)


LIMITATIONS=[
    'Experimental SyncNet v2 with YuNet face crops; representative production accuracy unvalidated.',
    'Known pair, one clear visible face at a time; no unknown-file retrieval, drift correction or export.',
    'Provisional thresholds and 40 ms search grid are not calibrated confidence or timing-error bounds.',
    'CPU inference; inputs limited to 1800 seconds; full scan has not met release performance targets.',
]


def validate_search(max_offset):
    if isinstance(max_offset,bool) or not math.isfinite(max_offset) or not 0<max_offset<=300:
        raise ValueError('Search bound must be finite, greater than zero and at most 300 seconds')


def analyze_speech(inputs: AnalysisInput, models: Path, max_offset=30, cache=None, on_pair=None):
    require_speech(); validate_search(max_offset)
    if not inputs.speech_pairs: raise ValueError('SpeechSync requires explicit known speech_pairs')
    from .speech_alignment import align_speech
    assets={a.id:a for a in inputs.assets}
    validate_pairs(inputs.speech_pairs,{a.id for a in inputs.assets if a.kind=='video'},
                   {a.id for a in inputs.assets if a.kind=='audio'})
    bundle=ModelBundle(models); predictions=[]; evidence=[]
    for pair in inputs.speech_pairs:
        if type(pair.channel) is not int or pair.channel<0:
            raise ValueError('Speech channel must be a nonnegative integer')
        identity={'video_id':pair.video_id,'audio_id':pair.audio_id,'method':'syncnet-v2-yunet-v1',
                  'analysis_channel':pair.channel,'model_signature':bundle.signature,
                  'model_sha256':bundle.hashes,'device':'cpu'}
        try:
            v,a,extraction=extract_features(assets[pair.video_id].path,assets[pair.audio_id].path,
                                           pair.channel,bundle,cache=cache)
            result=align_speech(v,a,max_offset)
        except Exception as exc:
            if on_pair is not None:
                on_pair({**identity,'status':'failed','confidence':'uncalibrated',
                         'candidates':[],'error':str(exc)})
            raise
        record={**identity,**result,'extraction':extraction}
        evidence.append(record)
        if on_pair is not None: on_pair(record)
        if result['status']=='proposed':
            predictions.append(Prediction(pair.video_id,pair.audio_id,Fraction(result['candidates'][0]['offset']),
                                          method='syncnet-v2-yunet-v1'))
    return predictions,evidence


def analyze_paths(video: Path,audio: Path,models: Path,channel=0,max_offset=30,cache=None):
    dependencies=require_speech(); validate_search(max_offset)
    video,audio=Path(video).resolve(),Path(audio).resolve()
    if video==audio: raise ValueError('Video and external WAV must be distinct sources')
    before={p:fingerprint(p) for p in (video,audio)}
    infos=[probe(video),probe(audio)]
    if [i.kind for i in infos]!=['video','audio']:
        raise ValueError('Expected a video followed by a separate audio-only WAV')
    if any(i.duration>1800 for i in infos):
        raise ValueError('SpeechSync input duration limit is 1800 seconds per file')
    inputs=AnalysisInput((Asset('video','video',video,before[video]),Asset('audio','audio',audio,before[audio])),(),(),
                         (SpeechPair('video','audio',channel),))
    predictions,evidence=analyze_speech(inputs,models,max_offset,cache)
    if before!={p:fingerprint(p) for p in (video,audio)}:
        raise ValueError('Source changed during SpeechSync analysis')
    from .slate import _serialize
    return {'schema_version':1,'method':'speech','approval':'required','evidence':evidence[0],
            'predictions':[_serialize(p) for p in predictions],'dependencies':dependencies,
            'sources':{'video_sha256':before[video],'audio_sha256':before[audio]},'limitations':LIMITATIONS}
