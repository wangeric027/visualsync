"""Local project service. No cloud access, implicit downloads, or unauthenticated API."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict
from fractions import Fraction
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.cors import CORSMiddleware

from .media import fingerprint
from .storage import AssetStore
from .project_lock import acquire_project, release_project


def write_json(path, data):
    staged = path.with_name(path.name+'.tmp')
    with staged.open('w') as f:
        json.dump(data, f, allow_nan=False); f.flush(); os.fsync(f.fileno())
    os.replace(staged, path)


class ProjectService:
    def __init__(self, workspace):
        self.workspace=Path(workspace).resolve(); self.workspace.mkdir(parents=True,exist_ok=True)
        self.project=None; self.project_lock=None; self.startup_error=None; self.job=None; self.media={}; self.lock=threading.RLock()
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='visualsync')
        recent=self.workspace/'recent.json'
        if recent.exists():
            try: self.open(json.loads(recent.read_text()))
            except (OSError,ValueError,sqlite3.Error) as exc: self.startup_error=str(exc)

    def idle(self):
        if self.job and self.job['status']=='running':
            raise ValueError('Wait for the current operation to finish')

    @property
    def root(self):
        if self.project is None: raise ValueError('Open a project first')
        return Path(self.project['directory'])

    @property
    def database(self): return self.root/'project.sqlite3'

    def close(self):
        self.pool.shutdown(wait=True)
        release_project(self.project_lock); self.project_lock=None

    def open(self, data):
        with self.lock:
            self.idle()
            root=Path(data['directory']).expanduser().resolve()
            config=root/'project.json'
            if not config.exists() and root.exists() and any(p.name!='.visualsync.lock' for p in root.iterdir()):
                raise ValueError('Choose an empty folder for a new project')
            root.mkdir(parents=True,exist_ok=True)
            same=self.project is not None and str(root)==self.project['directory']
            descriptor=self.project_lock if same else acquire_project(root)
            try:
                if config.exists():
                    settings=json.loads(config.read_text())
                    if settings.get('schema_version')!=1: raise ValueError('Unsupported project version')
                else:
                    settings={'schema_version':1}
                    for field in ('videos','audio'):
                        value=Path(data[field]).expanduser().resolve()
                        if not value.is_dir(): raise ValueError(f'{field.title()} folder does not exist')
                        settings[field]=str(value)
                    settings['models']=str(Path(data.get('models') or root/'models').expanduser().resolve())
                    write_json(config,settings)
                settings['directory']=str(root)
                with AssetStore(root/'project.sqlite3') as store:
                    with store.connection:
                        store.connection.execute("UPDATE runs SET status='failed',error='Interrupted when app closed' WHERE status='running'")
                saved_job=None
                if (root/'job.json').exists():
                    saved_job=json.loads((root/'job.json').read_text())
                    if saved_job['status']=='running':
                        saved_job.update(status='failed',error='Operation interrupted when app closed')
                        write_json(root/'job.json',saved_job)
                write_json(self.workspace/'recent.json',{'directory':str(root)})
            except Exception:
                if not same: release_project(descriptor)
                raise
            if not same: release_project(self.project_lock)
            self.project_lock=descriptor; self.project=settings; self.media={}; self.job=saved_job; self.startup_error=None
            return self.state()

    def state(self):
        with self.lock:
            result={'startup_error':self.startup_error,'project':self.project,'job':self.job,'run':None,'runs':[],'decisions':[],'exports':[]}
            if not self.project: return result
            with AssetStore(self.database) as store:
                rows=store.connection.execute('SELECT id,status,results,error FROM runs ORDER BY rowid').fetchall()
                result['runs']=[{'id':r['id'],'status':r['status'],'error':r['error']} for r in rows]
                usable=[r for r in rows if r['results'] and r['status'] in ('complete','partial')]
                active=next((r for r in reversed(rows) if r['status']=='running' and r['results']),None)
                if usable:
                    result['run']=json.loads(usable[-1]['results'])
                    for asset in result['run'].get('assets',[]):
                        if asset['kind']!='video': continue
                        thumb=(self.root/'thumbnails'/(asset['sha256']+'.jpg')).resolve()
                        if thumb.is_relative_to(self.root/'thumbnails') and thumb.is_file():
                            handle=next((h for h,p in self.media.items() if p==thumb),None)
                            if handle is None:
                                handle=secrets.token_urlsafe(32); self.media[handle]=thumb
                            asset['thumbnail']='/media/'+handle
                result['progress']=json.loads(active['results']) if active else None
                result['decisions']=store.list_decisions()
                result['inventory']=store.list_assets()
            exports=self.root/'exports.json'
            if exports.exists(): result['exports']=json.loads(exports.read_text())
            return result

    def assets(self,data):
        with AssetStore(self.database) as store:
            row=store.connection.execute('SELECT status,results FROM runs WHERE id=?',(data['run_id'],)).fetchone()
        if not row or row['status'] not in ('complete','partial'): raise ValueError('Unknown completed run')
        assets={a['id']:a for a in json.loads(row['results'])['assets']}
        video,audio=assets.get(data['video_id']),assets.get(data['audio_id'])
        if not video or not audio or video['kind']!='video' or audio['kind']!='audio': raise ValueError('Unknown pair')
        for asset in (video,audio):
            if fingerprint(Path(asset['path']))!=asset['sha256']: raise ValueError('Source changed; import folders again')
        return video,audio

    def review(self,data):
        with self.lock:
            self.idle()
            with AssetStore(self.database) as store:
                return store.save_manual_review(data['run_id'],data['video_id'],data['audio_id'],data['offset'],data['status'])

    def start(self, kind, data):
        if kind not in ('import','analyze','preview','export','verify-models'):
            raise ValueError('Unknown operation')
        with self.lock:
            self.idle(); root=self.root
            self.job={'id':uuid.uuid4().hex,'kind':kind,'status':'running'}
            write_json(root/'job.json',self.job)
            self.pool.submit(self._work,kind,data,root)
            return dict(self.job)

    def _work(self,kind,data,root):
        try:
            result=self.perform(kind,data)
            with self.lock: self.job.update(status='complete',result=result)
        except Exception as exc:
            message=str(exc)
            if message.startswith('Missing model file:'):
                message='Speech models are missing. Choose a models folder containing syncnet_v2.model and yunet.onnx in Folders & analysis settings.'
            with self.lock: self.job.update(status='failed',error=message)
        finally:
            with self.lock: write_json(root/'job.json',self.job)

    def perform(self,kind,data):
        if kind=='verify-models':
            from .speech_models import ModelBundle
            return {'hashes':ModelBundle(Path(self.project['models'])).hashes}
        if kind in ('import','analyze'):
            from .batch_runner import discover_assets, run_batch
            inputs,ignored=discover_assets(Path(self.project['videos']),Path(self.project['audio']))
            if kind=='analyze':
                reports=self.root/'reports'; reports.mkdir(exist_ok=True)
                result=run_batch(inputs,self.database,reports/(uuid.uuid4().hex+'.json'),Path(self.project['models']),
                    channel=int(data.get('channel',0)),max_offset=float(data.get('max_offset',30)),
                    top_k=5,cache=self.root/'features',with_slate=bool(data.get('with_slate',False)),ignored_files=ignored)
                # Persist the full final report, including D's previously JSON-only totals.
                with AssetStore(self.database) as store: store.save_review(result['run_id'],result)
                return {'run_id':result['run_id'],'status':result['status']}
            with AssetStore(self.database) as store:
                run_id=store.start_run('desktop-inventory')
                assets=[]; errors=[]
                for asset in inputs.assets:
                    try:
                        imported=store.import_asset(asset.path,asset.kind)
                        if Fraction(imported['metadata']['duration'])>1800: raise ValueError('Source exceeds 30-minute limit')
                        assets.append({**asdict(asset),'path':str(asset.path),'sha256':imported['sha256']})
                        if asset.kind=='video':
                            from .export import command
                            thumbnails=self.root/'thumbnails'; thumbnails.mkdir(exist_ok=True)
                            thumbnail=thumbnails/(imported['sha256']+'.jpg')
                            if not thumbnail.exists():
                                try:
                                    command(['ffmpeg','-v','error','-nostdin','-n','-i',str(asset.path),
                                        '-map','0:v:0','-frames:v','1','-vf','scale=160:90:force_original_aspect_ratio=decrease',str(thumbnail)])
                                except ValueError:
                                    thumbnail.unlink(missing_ok=True)
                    except (OSError,ValueError) as exc: errors.append({'asset_id':asset.id,'error':str(exc)})
                result={'run_id':run_id,'method':'inventory','status':'partial' if errors else 'complete',
                        'assets':assets,'asset_errors':errors,'ignored_files':ignored,'predictions':[],'pair_evidence':[],
                        'unmatched_videos':[a['id'] for a in assets if a['kind']=='video'],
                        'unmatched_audio':[a['id'] for a in assets if a['kind']=='audio']}
                store.finish_run(run_id,result)
            return {'run_id':run_id,'asset_count':len(assets),'errors':errors}
        video,audio=self.assets(data)
        if kind=='preview':
            from .preview import make_preview
            result=make_preview(Path(video['path']),Path(audio['path']),data['offset'],self.root/'previews')
            handle=secrets.token_urlsafe(32)
            with self.lock: self.media[handle]=Path(result.pop('path'))
            result['media']='/media/'+handle
            return result
        from .export import export_approved
        output=Path(data['output']).expanduser().resolve()
        # Project contents are managed internally; export only to external folders.
        if output.is_relative_to(self.root): raise ValueError('Choose an export location outside the project folder')
        result=export_approved(self.database,video['path'],audio['path'],output)
        history=self.root/'exports.json'; items=json.loads(history.read_text()) if history.exists() else []
        items.append(result); write_json(history,items)
        return result


def create_app(token, workspace, development=False):
    if not isinstance(token,str) or len(token)<32: raise ValueError('A strong session secret is required')
    service=ProjectService(workspace)
    @asynccontextmanager
    async def lifespan(app):
        yield
        service.close()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.state.service=service
    origins=['tauri://localhost','http://tauri.localhost']
    if development: origins+=['http://localhost:1420','http://127.0.0.1:1420']
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=['GET','POST'],allow_headers=['Authorization','Content-Type','Range'])

    @app.middleware('http')
    async def security(request, call_next):
        if request.url.hostname!='127.0.0.1': return JSONResponse({'error':'Invalid host'},403)
        origin=request.headers.get('origin')
        if origin and origin not in origins: return JSONResponse({'error':'Origin not allowed'},403)
        if request.method!='OPTIONS' and not request.url.path.startswith('/media/'):
            if not hmac.compare_digest(request.headers.get('authorization',''),'Bearer '+token):
                return JSONResponse({'error':'Session authorization required'},401)
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'; response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Content-Type-Options']='nosniff'
        return response

    @app.exception_handler(ValueError)
    @app.exception_handler(OSError)
    @app.exception_handler(KeyError)
    @app.exception_handler(sqlite3.Error)
    async def invalid(request,exc): return JSONResponse({'error':str(exc)},400)

    @app.get('/state')
    def state(): return service.state()

    @app.post('/project')
    def project(data:dict): return service.open(data)

    @app.post('/review')
    def review(data:dict): return service.review(data)

    @app.post('/release')
    def release(data:dict):
        with service.lock:
            service.idle()
            with AssetStore(service.database) as store:
                with store.connection:
                    changed=store.connection.execute("UPDATE match_decisions SET status='rejected' WHERE video_path=? AND audio_path=?",
                        (str(Path(data['video_path']).resolve()),str(Path(data['audio_path']).resolve()))).rowcount
                if not changed: raise ValueError('Unknown saved decision')
            return service.state()

    @app.post('/settings')
    def settings(data:dict):
        with service.lock:
            service.idle()
            service.root
            models=Path(data['models']).expanduser().resolve()
            service.project['models']=str(models)
            write_json(service.root/'project.json',service.project)
            return service.state()

    @app.post('/jobs/{kind}',status_code=202)
    def job(kind:str,data:dict): return service.start(kind,data)

    @app.get('/media/{handle}')
    def media(handle:str):
        with service.lock: path=service.media.get(handle)
        if path is None or not path.is_file(): return JSONResponse({'error':'Preview expired'},404)
        return FileResponse(path,media_type='image/jpeg' if path.suffix=='.jpg' else 'video/mp4')
    return app
