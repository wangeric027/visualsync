import contextlib
from dataclasses import replace
from fractions import Fraction
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.manifest import AnalysisInput, Asset, load_manifest
from visualsync.fixtures import create_fixture
from visualsync.speech_alignment import FeatureSequence
from visualsync.storage import AssetStore
from visualsync.batch_runner import run_batch, discover_assets
from visualsync.cli import main


class BatchIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.manifest=create_fixture(self.root/'media'); original=load_manifest(self.manifest)
        videos=[a for a in original.inputs.assets if a.kind=='video'][:2]
        audios=[a for a in original.inputs.assets if a.kind=='audio'][:2]
        self.assets=(videos[0],videos[1],audios[1],audios[0])
        self.inputs=AnalysisInput(self.assets,original.inputs.anchors,(),())
        self.v=[a.id for a in videos]; self.a=[a.id for a in audios]
        rng=np.random.default_rng(83)
        self.signals=[rng.normal(size=(150,64)).astype(np.float32) for _ in range(2)]
        self.bundle=SimpleNamespace(signature='test',hashes={'syncnet':'fixture'},directory=self.root)
        self.calls=[]

    def tearDown(self): self.temp.cleanup()

    def extract(self,asset,channel,bundle,encoder):
        self.calls.append(asset.id)
        index=(self.v if asset.kind=='video' else self.a).index(asset.id)
        ticks=np.arange(150,dtype=np.int64)+(8 if asset.kind=='audio' else 0)
        return FeatureSequence(ticks,self.signals[index],np.zeros(150,np.int64),np.ones(150),'test'),{'feature_count':150}

    def analyze(self,inputs=None,**kwargs):
        with patch('visualsync.batch.ModelBundle',return_value=self.bundle), \
             patch('visualsync.batch.SyncNetEncoder',return_value=object()), \
             patch('visualsync.batch.extract_asset_features',side_effect=self.extract):
            return run_batch(inputs or self.inputs,self.root/'db.sqlite3',self.root/kwargs.pop('filename','report.json'),self.root,max_offset=2,**kwargs)

    def test_unordered_collection_extracts_once_and_persists_matches(self):
        report=self.analyze()
        self.assertCountEqual(self.calls,[a.id for a in self.assets])
        self.assertEqual({(p['video_id'],p['audio_id']) for p in report['predictions']},set(zip(self.v,self.a)))
        self.assertEqual({Fraction(p['offset']) for p in report['predictions']},{Fraction(8,25)})
        self.assertEqual(report['retrieval']['coarse_pairs'],4)
        with AssetStore(self.root/'db.sqlite3') as store:
            saved=store.connection.execute('SELECT status,results FROM runs').fetchone()
            self.assertEqual(saved['status'],'complete')
            self.assertEqual(json.loads(saved['results'])['predictions'],report['predictions'])
            self.assertEqual(json.loads(saved['results']).get('analysis_seconds'),report['analysis_seconds'])

    def test_retrieval_loads_each_asset_once_and_reuses_validated_cache(self):
        cold=self.analyze(cache=self.root/'cache')
        warm=self.analyze(cache=self.root/'cache',filename='warm.json')
        self.assertEqual(warm['predictions'],cold['predictions'])
        self.assertTrue(all(row['cache_hit'] for row in warm['extraction']))
        self.assertEqual(warm['retrieval'].get('descriptor_builds'),4)
        self.assertEqual(warm['retrieval'].get('descriptor_feature_loads'),4)
        self.assertEqual(warm['retrieval'].get('temporary_feature_copies'),0)
        # Corrupted cached data must never be reused or silently converted to a match.
        next((self.root/'cache').glob('*.npz')).write_bytes(b'corrupted')
        bad=self.analyze(cache=self.root/'cache',filename='corrupt.json')
        self.assertEqual(bad['status'],'partial')
        self.assertFalse(bad['predictions'])

    def test_missing_asset_keeps_evidence_but_suppresses_automatic_proposals(self):
        missing=Asset('missing','audio',self.root/'missing.wav','0'*64)
        report=self.analyze(replace(self.inputs,assets=self.assets+(missing,)))
        self.assertEqual(report['status'],'partial')
        self.assertEqual(report['predictions'],[])
        self.assertEqual(report['asset_errors'][0]['asset_id'],'missing')
        self.assertTrue(report['pair_evidence'])

    def test_repeated_takes_abstain(self):
        self.signals[1]=self.signals[0]
        report=self.analyze()
        self.assertFalse(report['predictions'])
        self.assertEqual(set(report['unmatched_videos']),set(self.v))

    def test_approved_decision_survives_reanalysis_and_rejects_conflicts(self):
        report=self.analyze()
        with AssetStore(self.root/'db.sqlite3') as store:
            store.decide(report['run_id'],self.v[0],self.a[0],'approved','-1/2')
        second=self.analyze(filename='second.json')
        self.assertEqual(second['approved'][0]['offset'],'-1/2')
        self.assertNotIn(self.v[0],[p['video_id'] for p in second['predictions']])
        with AssetStore(self.root/'db.sqlite3') as store:
            self.assertEqual(store.list_decisions()[0]['status'],'approved')
            with self.assertRaises(ValueError): store.decide(report['run_id'],self.v[0],self.a[1],'approved')
        # Bytes changed at the same path must not inherit the old approval.
        changed=self.assets[0].path; changed.write_bytes(changed.read_bytes()+b'changed')
        third=self.analyze(filename='third.json')
        self.assertEqual(third['status'],'partial'); self.assertFalse(third['predictions'])
        self.assertTrue(third['decision_warnings'])

    def test_output_collision_and_duplicate_input_are_refused(self):
        with self.assertRaises(ValueError):
            run_batch(self.inputs,self.assets[0].path,self.root/'x.json',self.root)
        with self.assertRaises(ValueError): self.analyze(replace(self.inputs,assets=self.assets+(self.assets[0],)))

    def test_failure_retains_progress_without_marking_complete(self):
        with patch('visualsync.batch.ModelBundle',return_value=self.bundle), \
             patch('visualsync.batch.SyncNetEncoder',return_value=object()), \
             patch('visualsync.batch.extract_asset_features',side_effect=self.extract), \
             patch('visualsync.batch.coarse_score',side_effect=ValueError('retrieval failure')):
            with self.assertRaisesRegex(ValueError,'retrieval failure'):
                run_batch(self.inputs,self.root/'db.sqlite3',self.root/'failed.json',self.root,max_offset=2)
        result=json.loads((self.root/'failed.json').read_text())
        self.assertEqual(result['status'],'failed'); self.assertTrue(result['extraction'])
        with AssetStore(self.root/'db.sqlite3') as store:
            self.assertEqual(store.connection.execute('SELECT status FROM runs').fetchone()[0],'failed')

    def test_batch_benchmark_ignores_pair_hints_and_truth_during_analysis(self):
        from visualsync.runner import run_benchmark
        raw=json.loads(self.manifest.read_text())
        raw['assets']=[{**a.__dict__,'path':str(a.path)} for a in self.assets]
        raw['anchors']=[]; raw['slate_pairs']=[]; raw['speech_pairs']=[]
        raw['ground_truth']=[{'video_id':v,'audio_id':a,'offset':'8/25'} for v,a in zip(self.v,self.a)]
        self.manifest.write_text(json.dumps(raw))
        with patch('visualsync.batch.ModelBundle',return_value=self.bundle), \
             patch('visualsync.batch.SyncNetEncoder',return_value=object()), \
             patch('visualsync.batch.extract_asset_features',side_effect=self.extract):
            first=run_benchmark(self.manifest,self.root/'bench.sqlite3',self.root/'bench1.json',method='batch',models=self.root,max_offset=2)
            for p in raw['ground_truth']: p['offset']='999'
            raw['speech_pairs']=[{'video_id':self.v[0],'audio_id':self.a[1]}]
            self.manifest.write_text(json.dumps(raw))
            second=run_benchmark(self.manifest,self.root/'bench.sqlite3',self.root/'bench2.json',method='batch',models=self.root,max_offset=2)
        self.assertEqual(first['predictions'],second['predictions'])
        self.assertEqual(first['pair_evidence'],second['pair_evidence'])
        self.assertEqual(first['metrics']['correct_pairs'],2)
        self.assertEqual(first['metrics']['within_100ms'],1)
        self.assertEqual(second['metrics']['within_100ms'],0)
        self.assertEqual(first['feature_cache'],'none')
        with AssetStore(self.root/'bench.sqlite3') as store:
            store.decide(first['run_id'],self.v[0],self.a[0],'approved')
        with self.assertRaisesRegex(ValueError,'decisions'):
            run_benchmark(self.manifest,self.root/'bench.sqlite3',self.root/'bench3.json',method='batch',models=self.root,max_offset=2)

    def test_cli_match_and_decision_commands_are_available(self):
        # Empty-counterpart collection is still a valid inventory, never an invented match.
        videos=self.root/'videos'; audio=self.root/'audio'; videos.mkdir(); audio.mkdir()
        import shutil
        shutil.copyfile(self.assets[0].path,videos/'unrelated-name.mkv')
        def no_speech(asset,channel,bundle,encoder):
            return FeatureSequence(np.array([],np.int64),np.empty((0,64),np.float32),np.array([],np.int64),np.array([],np.float32),'test'),{}
        with patch('visualsync.batch.ModelBundle',return_value=self.bundle), \
             patch('visualsync.batch.SyncNetEncoder',return_value=object()), \
             patch('visualsync.batch.extract_asset_features',side_effect=no_speech),contextlib.redirect_stdout(io.StringIO()) as out:
            status=main(['match','--videos',str(videos),'--audio',str(audio),'--models',str(self.root),
                         '--database',str(self.root/'cli.sqlite3'),'--report',str(self.root/'cli.json')])
        self.assertEqual(status,0); report=json.loads(out.getvalue())
        self.assertFalse(report['predictions']); self.assertEqual(len(report['unmatched_videos']),1)
        ready=self.analyze(filename='decision-report.json')
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status=main(['decide','--database',str(self.root/'db.sqlite3'),'--run-id',ready['run_id'],
                         '--video',self.v[0],'--audio',self.a[0],'--status','approved'])
        self.assertEqual(status,0); self.assertEqual(json.loads(out.getvalue())['status'],'approved')

    def test_assets_cli_returns_success_for_empty_and_populated_inventory(self):
        database=self.root/'inventory.sqlite3'
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status=main(['assets','--database',str(database)])
        self.assertEqual(status,0); self.assertEqual(json.loads(out.getvalue()),[])
        with AssetStore(database) as store:
            imported=store.import_asset(self.assets[0].path,'video')
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status=main(['assets','--database',str(database)])
        self.assertEqual(status,0)
        self.assertEqual([a['id'] for a in json.loads(out.getvalue())],[imported['id']])

    def test_core_only_python_reports_missing_batch_extra_without_traceback(self):
        import os,subprocess
        videos=self.root/'v'; audio=self.root/'a'; videos.mkdir(); audio.mkdir()
        (videos/'clip.mov').write_bytes(b'placeholder')
        env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
        result=subprocess.run([sys.executable,'-S','-m','visualsync','match','--videos',str(videos),
            '--audio',str(audio),'--models',str(self.root/'models'),'--database',str(self.root/'db.sqlite3'),
            '--report',str(self.root/'no-extra.json')],env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,2,result.stderr)
        self.assertIn('[speech]',result.stderr)
        self.assertNotIn('Traceback',result.stderr)

    def test_discovery_does_not_require_matching_names_and_allows_empty_counterpart(self):
        videos=self.root/'videos'; audio=self.root/'audio'; videos.mkdir(); audio.mkdir()
        (videos/'CAM_A.mov').write_bytes(b'video'); (audio/'REC_99.WAV').write_bytes(b'audio')
        (audio/'notes.txt').write_text('ignored')
        inputs,ignored=discover_assets(videos,audio)
        self.assertEqual({a.kind for a in inputs.assets},{'video','audio'})
        self.assertEqual(len(ignored),1)
        (audio/'REC_99.WAV').unlink()
        inputs,_=discover_assets(videos,audio)
        self.assertEqual(len(inputs.assets),1)

    def test_batch_retains_slate_event_times_for_review_markers(self):
        from visualsync.slate_types import VisualClosure, AudioTransient
        visual=[VisualClosure(Fraction(12,25),Fraction(1,2),12,(0,0,100,50),1.)]
        audio=[AudioTransient(12800,12900,16000,0,1.,10.)]
        with patch('visualsync.slate_video.detect_closures',return_value=visual), patch('visualsync.slate_audio.detect_transients',return_value=audio):
            report=self.analyze(with_slate=True)
        self.assertEqual(report['pair_evidence'][0]['slate']['visual_events'][0]['first_closed'],'1/2')
        self.assertEqual(report['pair_evidence'][0]['slate']['audio_events'][0]['sample'],12800)
