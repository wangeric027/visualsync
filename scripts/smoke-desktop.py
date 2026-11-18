"""Exercise a packaged sidecar over authenticated HTTP with a system-only PATH."""
import argparse
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.fixtures import create_fixture

parser=argparse.ArgumentParser()
parser.add_argument('--binary',type=Path,required=True)
parser.add_argument('--directory',type=Path,required=True)
parser.add_argument('--models',type=Path)
parser.add_argument('--videos',type=Path)
parser.add_argument('--audio',type=Path)
args=parser.parse_args(); root=args.directory.resolve();root.mkdir(parents=True,exist_ok=False)
if not args.videos:
    create_fixture(root/'media');args.videos=root/'media';args.audio=root/'media'
secret='packaged-smoke-session-secret-1234567890123'
log=(root/'sidecar.log').open('wb')
process=subprocess.Popen([str(args.binary.resolve())],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,
                         env={**os.environ,'PATH':'/usr/bin:/bin:/usr/sbin:/sbin'})
try:
    process.stdin.write((json.dumps({'token':secret,'workspace':str(root/'workspace')})+'\n').encode());process.stdin.flush()
    if not select.select([process.stdout],[],[],45)[0]: raise RuntimeError('No packaged startup handshake')
    line=process.stdout.readline()
    if not line: raise RuntimeError('Sidecar exited: '+(root/'sidecar.log').read_text()[-3000:])
    port=json.loads(line)['port'];url=f'http://127.0.0.1:{port}'
    def api(path,data=None):
        req=Request(url+path,data=None if data is None else json.dumps(data).encode(),headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
        with urlopen(req,timeout=30) as response:return json.load(response)
    for attempt in range(60):
        try: api('/state');break
        except OSError: time.sleep(.1)
    def job(kind,data=None):
        started=api('/jobs/'+kind,data or {})
        for _ in range(1800):
            state=api('/state');current=state['job']
            if current['status']!='running':
                if current['status']!='complete': raise RuntimeError(json.dumps(current))
                print(kind+': complete',flush=True);return current['result']
            time.sleep(.1)
        raise RuntimeError('Job deadline exceeded')
    api('/project',{'directory':str(root/'project'),'videos':str(args.videos.resolve()),'audio':str(args.audio.resolve()),'models':str(args.models.resolve()) if args.models else ''})
    job('import')
    if args.models:
        job('verify-models');job('analyze',{'max_offset':2})
        state=api('/state');prediction=state['run']['predictions'][0]
        pair={**prediction,'run_id':state['run']['run_id']}
        pair['offset']=prediction.get('offset') or prediction['candidates'][0]['offset']
    else:
        state=api('/state');assets=state['run']['assets']
        pair={'run_id':state['run']['run_id'],'video_id':next(a['id'] for a in assets if a['path'].endswith('positive.mkv')),
              'audio_id':next(a['id'] for a in assets if a['path'].endswith('positive.wav')),'offset':'1/4'}
    preview=job('preview',pair)
    api('/review',{**pair,'status':'approved'})
    exported=job('export',{**pair,'output':str(root/'synchronized.mkv')})
    api('/project',{'directory':str(root/'project')})
    final=api('/state');assert final['decisions'][0]['status']=='approved';assert len(final['exports'])==1
    (root/'smoke.json').write_text(json.dumps({'pair':pair,'preview':preview,'export':exported,'state':final},indent=2))
    print('Packaged offline workflow verified: '+str(root/'smoke.json'),flush=True)
finally:
    process.stdin.close()
    try: process.wait(timeout=5)
    except subprocess.TimeoutExpired: process.kill();process.wait()
    process.stdout.close();log.close()
