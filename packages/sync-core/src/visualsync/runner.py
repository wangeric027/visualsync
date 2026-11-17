"""Headless analysis timing envelope and durable, immutable benchmark reports."""
from contextlib import contextmanager
from dataclasses import asdict
from fractions import Fraction
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import tempfile
from time import perf_counter
from datetime import datetime, timezone

from . import __version__
from .baseline import analyze
from .evaluation import evaluate
from .manifest import load_manifest, verify_assets
from .storage import AssetStore, database_paths, protect_sources


@contextmanager
def _stage(stages, name):
    started = perf_counter()
    try:
        yield
    finally:
        stages[name] = perf_counter() - started


def _environment():
    result = {'python': platform.python_version(), 'os': platform.platform(),
              'architecture': platform.machine(), 'visualsync': __version__,
              'power_state': 'not recorded', 'storage_device': 'not recorded',
              'system_memory_pressure': 'not recorded', 'model_versions': {}}
    for tool in ('ffmpeg', 'ffprobe'):
        result[tool] = subprocess.run([tool, '-version'], check=True, capture_output=True,
                                     text=True, timeout=10).stdout.splitlines()[0]
    if platform.system() == 'Darwin':
        for key in ('hw.model', 'hw.memsize', 'machdep.cpu.brand_string'):
            value = subprocess.run(['sysctl', '-n', key], capture_output=True, text=True, timeout=10)
            result[key] = value.stdout.strip() if value.returncode == 0 else 'unknown'
    return result


def _write_report(path, report):
    # Link a completely written file into place atomically, refusing overwrite.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.visualsync-report-', delete=False) as out:
            temporary = Path(out.name)
            json.dump(report, out, indent=2, allow_nan=False)
            out.write('\n')
            out.flush()
            os.fsync(out.fileno())
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run_benchmark(manifest_path: Path, database: Path, report: Path, method: str = 'baseline', models: Path | None = None, max_offset=30, top_k=5, channel=0, with_slate=False) -> dict:
    if method == 'batch':
        from .batch_runner import run_batch
        manifest=load_manifest(manifest_path)
        return run_batch(manifest.inputs,database,report,models,channel,max_offset,top_k,
                         with_slate=with_slate,benchmark=True,manifest_path=manifest_path,
                         manifest_sha256=manifest.sha256,truth=manifest.truth)
    if method not in ('baseline','slate','speech'):
        raise ValueError('Unknown analysis method')
    preflight_started = perf_counter()
    manifest_path, database, report = (Path(p).resolve() for p in (manifest_path, database, report))
    manifest = load_manifest(manifest_path)
    if method == 'slate' and not manifest.inputs.slate_pairs:
        raise ValueError('SlateSync requires explicit known slate_pairs')
    if method == 'speech':
        if not manifest.inputs.speech_pairs:
            raise ValueError('SpeechSync requires explicit known speech_pairs')
        if models is None: raise ValueError('SpeechSync requires --models DIRECTORY')
        from .speech import validate_search
        validate_search(max_offset)
    protected = {manifest_path, *(a.path for a in manifest.inputs.assets)}
    protect_sources(database, protected)
    if report in protected or report in database_paths(database):
        raise ValueError('Database and report must be distinct from source media and manifest')
    if report.exists():
        raise FileExistsError(f'Report already exists: {report}')
    verify_assets(manifest)
    environment = _environment()
    if method == 'slate':
        from .slate import require_slate
        environment['slate_dependencies'] = require_slate()
    if method == 'speech':
        from .speech_models import require_speech, MODEL_FILES
        environment['speech_dependencies'] = require_speech()
        protected.update((Path(models)/name).resolve() for name in MODEL_FILES)
        protect_sources(database, protected)
        if report in protected: raise ValueError('Report must not overwrite model files')
    database.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    preflight_seconds = perf_counter() - preflight_started
    stages = {}
    started = perf_counter()
    with AssetStore(database) as store:
        run_id = store.start_run(manifest.sha256)
        completed_evidence = []
        def partial_review():
            processed={(e['video_id'],e['audio_id']) for e in completed_evidence}
            return {'complete':False,'approval':'unavailable','source_verification':'not_complete',
                    'predictions':[],'pair_evidence':list(completed_evidence),
                    'pending_pairs':[asdict(p) for p in manifest.inputs.speech_pairs
                                     if (p.video_id,p.audio_id) not in processed]}
        def checkpoint(record):
            completed_evidence.append(record)
            store.save_review(run_id, partial_review())
        try:
            with _stage(stages, 'probe_and_index'):
                imported = {a.id: store.import_asset(a.path, a.kind) for a in manifest.inputs.assets}
                for asset in manifest.inputs.assets:
                    if imported[asset.id]['sha256'] != asset.sha256:
                        raise ValueError(f'Source changed after preflight: {asset.id}')
                if method == 'speech' and any(Fraction(a['metadata']['duration'])>1800 for a in imported.values()):
                    raise ValueError('SpeechSync input duration limit is 1800 seconds per file')
                for anchor in (manifest.inputs.anchors if method == 'baseline' else ()):
                    duration = Fraction(imported[anchor.video_id]['metadata']['duration'])
                    if anchor.video_time >= duration:
                        raise ValueError(f'Visual anchor outside video duration: {anchor.video_id}')
            pair_evidence = []
            with _stage(stages, 'baseline' if method == 'baseline' else method+'_sync'):
                if method == 'baseline':
                    predictions = analyze(manifest.inputs)
                elif method == 'speech':
                    from .speech import analyze_speech
                    predictions, pair_evidence = analyze_speech(manifest.inputs, models, max_offset, on_pair=checkpoint)
                    environment['model_versions'] = {e['model_signature']:e['model_sha256'] for e in pair_evidence}
                else:
                    from .slate import analyze_slate
                    predictions, pair_evidence = analyze_slate(manifest.inputs)
            with _stage(stages, 'source_verification'):
                verify_assets(manifest)
            with _stage(stages, 'persist_review_results'):
                serialized = [{**asdict(p), 'offset': str(p.offset)} for p in predictions]
                proposed_v, proposed_a = {p.video_id for p in predictions}, {p.audio_id for p in predictions}
                review = {'predictions': serialized, 'pair_evidence': pair_evidence,
                          'unmatched_videos': sorted(a.id for a in manifest.inputs.assets if a.kind == 'video' and a.id not in proposed_v),
                          'unmatched_audio': sorted(a.id for a in manifest.inputs.assets if a.kind == 'audio' and a.id not in proposed_a)}
                store.finish_run(run_id, review)
        except Exception as exc:
            if method == 'speech':
                partial = partial_review()
                store.save_review(run_id, partial)
            store.fail_run(run_id, str(exc))
            if method == 'speech':
                _write_report(report, {'schema_version':1,'status':'failed','method':method,
                    'run_id':run_id,'name':manifest.name,'manifest_sha256':manifest.sha256,
                    'error':str(exc),'release_gate_eligible':False,'review':partial,
                    'analysis_seconds':perf_counter()-started,'stages_seconds':stages,
                    'environment':environment})
            raise
    analysis_seconds = perf_counter() - started
    evaluation_started = perf_counter()
    videos = {a.id for a in manifest.inputs.assets if a.kind == 'video'}
    audios = {a.id for a in manifest.inputs.assets if a.kind == 'audio'}
    metrics = evaluate(manifest.truth, predictions, videos, audios)
    duration = sum((Fraction(imported[v]['metadata']['duration']) for v in videos), Fraction(0))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result = {
        'schema_version': 1, 'run_id': run_id, 'name': manifest.name, 'method': method,
        'created_at': datetime.now(timezone.utc).isoformat(), 'manifest_sha256': manifest.sha256,
        'environment': environment, 'feature_cache': 'none',
        'os_page_cache': 'uncontrolled; checksum preflight reads all sources',
        'release_gate_eligible': False,
        'limitations': [('Known-pair baseline uses supplied visual anchors, not slate or speech detection.' if method == 'baseline' else ('Experimental known-pair SpeechSync; real-footage accuracy and thresholds unvalidated.' if method == 'speech' else 'Experimental known-pair geometric SlateSync; real-footage accuracy and timing uncertainty unvalidated.')),
                        'Confidence is uncalibrated; every result requires human review.',
                        'Synthetic results cannot qualify B1, matching recall, or the 600-second release target.'],
        'analysis_seconds': analysis_seconds, 'stages_seconds': stages,
        'stage_percentages': {k: 100*v/analysis_seconds for k,v in stages.items()},
        'preflight_seconds': preflight_seconds,
        'evaluation_seconds': perf_counter() - evaluation_started,
        'timing_contract': {'included': ['database setup', 'media probing and hashing', 'evidence analysis',
                                         'source verification', 'review result persistence'],
                            'excluded': ['fixture generation', 'manifest/checksum preflight',
                                         'environment inventory', 'accuracy evaluation', 'JSON report serialization']},
        'aggregate_video_seconds': float(duration), 'throughput_realtime': float(duration)/analysis_seconds,
        'process_lifetime_peak_rss_bytes': rss if platform.system() == 'Darwin' else rss*1024,
        'memory_scope': 'Python process lifetime high-water RSS; excludes child processes and unified-memory pressure',
        'metrics': metrics, 'predictions': serialized, 'pair_evidence': pair_evidence,
        'assets': [{'id': a.id, 'sha256': a.sha256, 'project_asset_id': imported[a.id]['id']}
                   for a in manifest.inputs.assets],
    }
    _write_report(report, result)
    return result
