import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from fastapi.testclient import TestClient
from visualsync.fixtures import create_fixture

TOKEN='test-session-secret-with-at-least-32-bytes'

class DesktopTests(unittest.TestCase):
    def setUp(self):
        from visualsync.desktop import create_app
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name).resolve()
        create_fixture(self.root/'media')
        self.app=create_app(TOKEN,self.root/'workspace')
        self.client=TestClient(self.app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+TOKEN})
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None,None,None); self.temp.cleanup()

    def open(self):
        response=self.client.post('/project',json={'directory':str(self.root/'project'),'videos':str(self.root/'media'),'audio':str(self.root/'media'),'models':str(self.root/'models')})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def job(self,kind,**fields):
        response=self.client.post('/jobs/'+kind,json=fields)
        self.assertEqual(response.status_code,202,response.text)
        for _ in range(200):
            state=self.client.get('/state').json()
            if state['job']['status']!='running': return state['job']
            time.sleep(.025)
        self.fail('Job did not complete')

    def import_media(self):
        self.open(); job=self.job('import'); self.assertEqual(job['status'],'complete',job)
        return self.client.get('/state').json()

    def pair(self,state):
        assets=state['run']['assets']
        v=next(a for a in assets if a['path'].endswith('positive.mkv'))
        a=next(a for a in assets if a['path'].endswith('positive.wav'))
        return {'run_id':state['run']['run_id'],'video_id':v['id'],'audio_id':a['id'],'offset':'1/4'}

    def test_auth_origin_and_host_are_required(self):
        self.assertEqual(self.client.get('/state',headers={'Authorization':''}).status_code,401)
        self.assertEqual(self.client.get('/state',headers={'Origin':'https://evil.example'}).status_code,403)
        self.assertEqual(self.client.get('/state',headers={'Host':'evil.example'}).status_code,403)
        self.assertEqual(self.client.get('/state').status_code,200)
        self.assertEqual(self.client.get('/media/not-a-handle').status_code,404)

    def test_import_review_resume_and_export(self):
        state=self.import_media(); self.assertEqual(len(state['run']['assets']),6)
        pair=self.pair(state)
        video=next(a for a in state['run']['assets'] if a['id']==pair['video_id'])
        thumb=self.client.get(video['thumbnail'])
        self.assertEqual(thumb.status_code,200)
        self.assertEqual(thumb.headers['content-type'],'image/jpeg')
        self.assertTrue(thumb.content.startswith(bytes.fromhex('ffd8')))
        self.assertEqual(self.client.post('/review',json={**pair,'status':'approved'}).status_code,200)
        self.client.post('/project',json={'directory':str(self.root/'project')})
        self.assertEqual(self.client.get('/state').json()['decisions'][0]['status'],'approved')
        job=self.job('export',**pair,output=str(self.root/'export.mkv'))
        self.assertEqual(job['status'],'complete',job)
        self.assertTrue((self.root/'export.mkv.visualsync.json').exists())
        self.assertEqual(len(self.client.get('/state').json()['exports']),1)
        self.client.post('/review',json={**pair,'offset':'0','status':'draft'})
        job=self.job('export',**pair,output=str(self.root/'unapproved.mkv'))
        self.assertEqual(job['status'],'failed'); self.assertFalse((self.root/'unapproved.mkv').exists())

    def test_preview_is_aligned_seekable_and_handles_expire_on_reopen(self):
        state=self.import_media(); pair=self.pair(state)
        job=self.job('preview',**pair)
        self.assertEqual(job['status'],'complete',job)
        result=job['result']; self.assertEqual(result['offset'],'1/4')
        self.assertTrue(result['waveform']); self.assertEqual(result['duration'],2)
        media=self.client.get(result['media'],headers={'Range':'bytes=0-31','Authorization':''})
        self.assertEqual(media.status_code,206); self.assertEqual(len(media.content),32)
        self.client.post('/project',json={'directory':str(self.root/'project')})
        self.assertEqual(self.client.get(result['media']).status_code,404)

    def test_invalid_project_preserves_current_project_and_source_files(self):
        self.open()
        r=self.client.post('/project',json={'directory':str(self.root/'media'),'videos':str(self.root/'media'),'audio':str(self.root/'media')})
        self.assertEqual(r.status_code,400)
        self.assertEqual(self.client.get('/state').json()['project']['directory'],str(self.root/'project'))
        self.assertFalse((self.root/'media/project.json').exists())

    def test_failed_analysis_is_visible_and_manual_review_still_works(self):
        state=self.import_media(); pair=self.pair(state)
        job=self.job('analyze')
        self.assertEqual(job['status'],'failed')
        self.assertTrue(job['error'])
        self.assertEqual(self.client.post('/review',json={**pair,'status':'draft'}).status_code,200)

    def test_interrupted_job_and_run_are_marked_on_reopen(self):
        self.import_media()
        (self.root/'project/job.json').write_text(json.dumps({'id':'old','kind':'preview','status':'running'}))
        from visualsync.storage import AssetStore
        with AssetStore(self.root/'project/project.sqlite3') as s: s.start_run('interrupted')
        self.client.post('/project',json={'directory':str(self.root/'project')})
        state=self.client.get('/state').json()
        self.assertEqual(state['job']['status'],'failed')
        self.assertIn('interrupted',state['job']['error'].lower())
        self.assertEqual(state['runs'][-1]['status'],'failed')

    def test_running_job_blocks_review_project_switch_and_second_job(self):
        import threading
        from unittest.mock import patch
        state=self.import_media(); pair=self.pair(state)
        entered=threading.Event(); release=threading.Event()
        service=self.app.state.service; original=service.perform
        def delayed(kind,data):
            entered.set(); release.wait(5); return original(kind,data)
        with patch.object(service,'perform',side_effect=delayed):
            self.assertEqual(self.client.post('/jobs/preview',json=pair).status_code,202)
            self.assertTrue(entered.wait(2))
            try:
                self.assertEqual(self.client.post('/review',json={**pair,'status':'approved'}).status_code,400)
                self.assertEqual(self.client.post('/project',json={'directory':str(self.root/'project')}).status_code,400)
                self.assertEqual(self.client.post('/jobs/import',json={}).status_code,400)
                self.assertEqual(self.client.get('/state').json()['job']['status'],'running')
            finally: release.set()
            for _ in range(200):
                if self.client.get('/state').json()['job']['status']!='running': break
                time.sleep(.025)

    def test_missing_models_error_gives_gui_recovery(self):
        self.import_media(); job=self.job('analyze')
        self.assertEqual(job['status'],'failed')
        self.assertNotIn('run visualsync',job['error'])
        self.assertIn('models folder',job['error'])

    def test_removed_recording_can_release_old_approval(self):
        state=self.import_media(); pair=self.pair(state)
        self.client.post('/review',json={**pair,'status':'approved'})
        decision=self.client.get('/state').json()['decisions'][0]
        Path(decision['audio_path']).unlink(); self.job('import')
        response=self.client.post('/release',json={'video_path':decision['video_path'],'audio_path':decision['audio_path']})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.get('/state').json()['decisions'][0]['status'],'rejected')
        state=self.client.get('/state').json(); assets=state['run']['assets']
        video=next(a for a in assets if a['path']==decision['video_path'])
        audio=next(a for a in assets if a['kind']=='audio')
        response=self.client.post('/review',json={'run_id':state['run']['run_id'],'video_id':video['id'],'audio_id':audio['id'],'offset':'0','status':'approved'})
        self.assertEqual(response.status_code,200,response.text)

    def test_second_service_cannot_recover_or_write_an_open_project(self):
        from visualsync.desktop import create_app
        state=self.import_media()
        service=self.app.state.service
        from visualsync.storage import AssetStore
        with AssetStore(service.database) as store: running=store.start_run('live-analysis')
        original_job={'id':'live','kind':'analyze','status':'running'}
        (self.root/'project/job.json').write_text(json.dumps(original_job))
        other=create_app(TOKEN,self.root/'other-workspace')
        with TestClient(other,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+TOKEN}) as client:
            response=client.post('/project',json={'directory':str(self.root/'project')})
            self.assertEqual(response.status_code,400,response.text)
            self.assertIn('already open',response.json()['error'])
            self.assertEqual(json.loads((self.root/'project/job.json').read_text()),original_job)
            with AssetStore(service.database) as store:
                self.assertEqual(store.connection.execute('SELECT status FROM runs WHERE id=?',(running,)).fetchone()[0],'running')
