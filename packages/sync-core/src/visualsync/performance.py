"""Isolated cold/warm engineering profiles; never a substitute for reference qualification."""
import cProfile
import json
from pathlib import Path
import platform
import pstats
import resource
import subprocess
import sys
from time import perf_counter
from .runner import _write_report


def rss_bytes(value,system=None):
    return int(value if (system or platform.system())=='Darwin' else value*1024)


def summarize(runs):
    complete=([r['kind'] for r in runs]==['cold','cold','cold','seed','warm'] and
              all(r.get('complete',False) and r.get('exit_code',0)==0 for r in runs))
    return {'runs':runs,'all_runs_complete':complete,'status':'complete' if complete else 'failed',
            'cold_analysis_seconds':[r.get('analysis_seconds') for r in runs if r['kind']=='cold'],
            'warm_analysis_seconds':[r.get('analysis_seconds') for r in runs if r['kind']=='warm'],
            'release_gate_eligible':False,'reference_gate':'unvalidated',
            'qualification_note':'Engineering measurements only. B1 needs a verified 60-minute reference corpus, '
                'target M1/8 GB hardware, three qualifying cold runs and the full accuracy/protocol gates.',
            'telemetry_limits':['RSS is process lifetime high-water memory, not aggregate concurrent process-tree memory.',
                'Child RSS is the largest reaped child; CPU times include reaped children separately.',
                'GPU utilization, system swap, thermal state and disk throughput are not sampled.',
                'cProfile adds overhead. Cold runs clear feature reuse, not OS filesystem caches.']}


def run_profile(manifest,models,directory,channel=0,max_offset=30,top_k=5,with_slate=False):
    directory=Path(directory).resolve()
    # Own a NEW directory; all generated paths are beneath it and never collide with inputs.
    directory.mkdir(parents=True,exist_ok=False)
    config={'manifest':str(Path(manifest).resolve()),'models':str(Path(models).resolve()),
            'channel':channel,'max_offset':max_offset,'top_k':top_k,'with_slate':with_slate}
    rows=[]
    for index,kind in enumerate(('cold','cold','cold','seed','warm')):
        run=directory/f'{index+1}-{kind}'; run.mkdir()
        request={**config,'kind':kind,'directory':str(run),'cache':str(directory/'features')}
        request_path=run/'request.json'; _write_report(request_path,request)
        started=perf_counter()
        error=None
        try:
            with (run/'worker.log').open('w') as log:
                process=subprocess.run([sys.executable,'-m','visualsync.performance',str(request_path)],
                                       stdout=log,stderr=subprocess.STDOUT,timeout=6*3600)
            code=process.returncode
        except (OSError,subprocess.TimeoutExpired) as exc:
            code=-1; error=f'{type(exc).__name__}: {exc}'
        row={'kind':kind,'complete':False,'elapsed_seconds':perf_counter()-started,
             'exit_code':code,'directory':str(run),'error':error}
        if (run/'measurement.json').exists(): row.update(json.loads((run/'measurement.json').read_text()))
        rows.append(row)
        # An invalid seed cannot be presented as a meaningful warm-cache measurement.
        if code: break
    summary=summarize(rows); summary['config']=config
    _write_report(directory/'summary.json',summary)
    return summary


def _worker(request):
    from .manifest import load_manifest
    from .batch_runner import run_batch
    directory=Path(request['directory']); profiler=cProfile.Profile(); started=perf_counter()
    result={}; error=None
    profiler.enable()
    try:
        manifest=load_manifest(Path(request['manifest']))
        result=run_batch(manifest.inputs,directory/'project.sqlite3',directory/'report.json',request['models'],
            request['channel'],request['max_offset'],request['top_k'],
            cache=None if request['kind']=='cold' else request['cache'],with_slate=request['with_slate'],
            benchmark=request['kind']=='cold',manifest_path=request['manifest'],
            manifest_sha256=manifest.sha256,truth=manifest.truth)
    except Exception as exc:
        error=f'{type(exc).__name__}: {exc}'
    finally:
        profiler.disable(); elapsed=perf_counter()-started
        profiler.dump_stats(str(directory/'calls.prof'))
        stats=pstats.Stats(profiler)
        calls=[{'file':key[0],'line':key[1],'function':key[2],'calls':value[1],
                'self_seconds':value[2],'cumulative_seconds':value[3]}
               for key,value in stats.stats.items()]
        calls.sort(key=lambda r:r['cumulative_seconds'],reverse=True)
        own=resource.getrusage(resource.RUSAGE_SELF); child=resource.getrusage(resource.RUSAGE_CHILDREN)
        row={'complete':result.get('complete',False),'worker_seconds':elapsed,
             'analysis_seconds':result.get('analysis_seconds'),'cache_hits':sum(e['cache_hit'] for e in result.get('extraction',[])),
             'peak_rss_bytes':rss_bytes(own.ru_maxrss),'largest_child_peak_rss_bytes':rss_bytes(child.ru_maxrss),
             'cpu_user_seconds':own.ru_utime,'cpu_system_seconds':own.ru_stime,
             'child_cpu_user_seconds':child.ru_utime,'child_cpu_system_seconds':child.ru_stime,
             'block_inputs':own.ru_inblock,'block_outputs':own.ru_oublock,
             'error':error,'top_calls':calls[:80]}
        _write_report(directory/'measurement.json',row)
    return 1 if error or not result.get('complete') else 0


if __name__=='__main__':
    raise SystemExit(_worker(json.loads(Path(sys.argv[1]).read_text())))
