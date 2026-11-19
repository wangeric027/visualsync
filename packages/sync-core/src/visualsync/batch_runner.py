"""Collection input, durable progress and source-safe batch reports."""
from dataclasses import asdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from time import perf_counter

from .manifest import AnalysisInput,Asset
from .media import fingerprint
from .storage import AssetStore,database_paths,protect_sources
from .runner import _write_report,_environment

LIMITATIONS=[
    'Experimental speech-led retrieval; no calibrated pairing precision or representative production validation.',
    'Candidate pruning is heuristic; all coarse scores, ties and pruning counts are disclosed.',
    'Claps alone do not identify files; optional slate evidence only corroborates or vetoes speech timing.',
    'CPU/single-face SpeechSync limits apply; no drift correction, export or release performance qualification.',
]


def discover_assets(videos,audio):
    assets=[]; ignored=[]
    extensions={'video':{'.mov','.mp4','.mkv','.avi','.mxf','.m4v'},'audio':{'.wav','.wave','.bwf'}}
    for kind,directory in [('video',Path(videos)),('audio',Path(audio))]:
        if not directory.is_dir(): raise ValueError(f'Input directory missing: {directory}')
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.suffix.lower() not in extensions[kind]:
                ignored.append(str(path)); continue
            try: digest=fingerprint(path)
            except OSError: digest='0'*64
            assets.append(Asset(f'{kind}-{len(assets)+1:04d}',kind,path.resolve(),digest))
    return AnalysisInput(tuple(assets),()),ignored


def run_batch(inputs,database,report,models,channel=0,max_offset=30,top_k=5,cache=None,
              with_slate=False,benchmark=False,manifest_path=None,manifest_sha256=None,truth=None,ignored_files=()):
    from .speech_models import require_speech,MODEL_FILES
    dependencies=require_speech()
    from .batch import analyze_batch,validate_collection
    validate_collection(inputs,channel,top_k,max_offset)
    if models is None: raise ValueError('Batch matching requires --models DIRECTORY')
    database,report,models=map(lambda p:Path(p).resolve(),(database,report,models))
    protected={a.path.resolve() for a in inputs.assets}|{(models/n).resolve() for n in MODEL_FILES}
    if manifest_path is not None: protected.add(Path(manifest_path).resolve())
    protect_sources(database,protected)
    if report in protected or report in database_paths(database): raise ValueError('Report must be distinct from inputs, model files and database')
    if report.exists(): raise FileExistsError(f'Report already exists: {report}')
    if cache is not None:
        cache=Path(cache).resolve()
        if cache in protected|database_paths(database)|{report}: raise ValueError('Cache directory collides with an input or output')
    environment=_environment(); environment['speech_dependencies']=dependencies
    assets=[{**asdict(a),'path':str(a.path.resolve())} for a in inputs.assets]
    digest=manifest_sha256 or hashlib.sha256(json.dumps(assets,sort_keys=True).encode()).hexdigest()
    database.parent.mkdir(parents=True,exist_ok=True); report.parent.mkdir(parents=True,exist_ok=True)
    started=perf_counter(); state={'predictions':[],'approved':[],'extraction':[],'asset_errors':[],
                                  'pair_evidence':[],'assets':assets,'status':'running','ignored_files':list(ignored_files)}
    with AssetStore(database) as store:
        decisions=store.list_decisions()
        if benchmark and decisions: raise ValueError('Batch benchmark requires a database without saved human decisions')
        run_id=store.start_run(digest)
        def checkpoint(progress):
            state.update(progress); state['assets']=assets
            # Persist evidence during processing, never expose provisional acceptance as final.
            store.save_review(run_id,{**state,'status':'running','predictions':[],'complete':False})
        try:
            errors=[]; probing=perf_counter()
            for asset in inputs.assets:
                try:
                    imported=store.import_asset(asset.path,asset.kind)
                    if imported['sha256']!=asset.sha256: raise ValueError('Source checksum differs from input inventory')
                    if Fraction(imported['metadata']['duration'])>1800: raise ValueError('Batch source duration limit is 1800 seconds')
                except (OSError,ValueError) as exc:
                    errors.append({'asset_id':asset.id,'error':str(exc)})
                    state['asset_errors']=list(errors); checkpoint(state)
            probe_seconds=perf_counter()-probing
            result=analyze_batch(inputs,models,channel,max_offset,top_k,None if benchmark else cache,
                                 with_slate,() if benchmark else decisions,errors,checkpoint)
            state.update(result); state['assets']=assets
            verification=perf_counter(); bad={e['asset_id'] for e in state['asset_errors']}
            for asset in inputs.assets:
                if asset.id in bad: continue
                try:
                    if fingerprint(asset.path)!=asset.sha256: raise ValueError('Source changed during batch analysis')
                except (OSError,ValueError) as exc:
                    state['asset_errors'].append({'asset_id':asset.id,'error':str(exc)})
                    state['status']='partial'; state['predictions']=[]; state['approved']=[]
                    state['unmatched_videos']=sorted(a.id for a in inputs.assets if a.kind=='video')
                    state['unmatched_audio']=sorted(a.id for a in inputs.assets if a.kind=='audio')
            state['stages_seconds'].update(probe_and_index=probe_seconds,source_verification=perf_counter()-verification)
            state.update(schema_version=1,method='batch',run_id=run_id,approval='required',complete=state['status']=='complete',
                environment=environment,manifest_sha256=digest,
                feature_cache='none' if benchmark or cache is None else str(cache),release_gate_eligible=False,
                limitations=LIMITATIONS,assets=assets,config={'channel':channel,'max_offset':max_offset,'top_k':top_k,'with_slate':with_slate})
            store.finish_run(run_id,state)
            if state['status']=='partial':
                with store.connection:
                    store.connection.execute('UPDATE runs SET status=? WHERE id=?',('partial',run_id))
        except Exception as exc:
            state.update(schema_version=1,method='batch',run_id=run_id,status='failed',complete=False,
                         predictions=[],approved=[],error=str(exc),release_gate_eligible=False,analysis_seconds=perf_counter()-started)
            store.save_review(run_id,state); store.fail_run(run_id,str(exc)); _write_report(report,state)
            raise
    state['analysis_seconds']=perf_counter()-started
    state['timing_contract']={'included':['model initialization','media probing and hashing','feature extraction',
        'candidate retrieval/refinement','assignment','source verification','database persistence'],
        'excluded':['folder inventory or manifest loading','environment inventory','accuracy evaluation','JSON serialization']}
    if truth is not None:
        from .evaluation import evaluate
        from .baseline import Prediction
        evaluation_started=perf_counter()
        predictions=[Prediction(p['video_id'],p['audio_id'],Fraction(p['offset']),method=p['method']) for p in state['predictions']]
        state['metrics']=evaluate(truth,predictions,{a.id for a in inputs.assets if a.kind=='video'},
                                  {a.id for a in inputs.assets if a.kind=='audio'})
        state['evaluation_seconds']=perf_counter()-evaluation_started
    # Final timing and metrics must survive reopening the project. This final metadata
    # write is outside analysis_seconds, as are accuracy evaluation and report serialization.
    state['timing_contract']['excluded'].append('final timing/metrics metadata write')
    with AssetStore(database) as store:
        store.save_review(run_id,state)
    _write_report(report,state)
    return state
