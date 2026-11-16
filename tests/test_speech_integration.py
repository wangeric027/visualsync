import contextlib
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
from visualsync.cli import main
from visualsync.fixtures import create_fixture
from visualsync.manifest import load_manifest
from visualsync.media import fingerprint
from visualsync.runner import run_benchmark
from visualsync.speech_alignment import FeatureSequence


class SpeechIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.manifest=create_fixture(self.root/'media')
        raw=json.loads(self.manifest.read_text())
        self.video=next(a for a in raw['assets'] if a['kind']=='video')
        self.audio=next(a for a in raw['assets'] if a['kind']=='audio')
        raw['speech_pairs']=[{'video_id':self.video['id'],'audio_id':self.audio['id'],'channel':0}]
        self.manifest.write_text(json.dumps(raw))

    def tearDown(self): self.temp.cleanup()

    def _features(self,*args,**kwargs):
        values=np.random.default_rng(42).normal(size=(125,64)).astype(np.float32)
        video=FeatureSequence(np.arange(125),values,np.zeros(125,dtype=int),np.ones(125),'test')
        audio=FeatureSequence(np.arange(125)+8,values,np.zeros(125,dtype=int),np.ones(125),'test')
        return video,audio,{'video':{'feature_count':125,'cache_hit':False},'audio':{'feature_count':125,'cache_hit':False}}

    def test_manifest_validates_pairs_and_channels(self):
        loaded=load_manifest(self.manifest)
        self.assertEqual(len(loaded.inputs.speech_pairs),1)
        raw=json.loads(self.manifest.read_text())
        for mutation in ('duplicate','unknown','channel'):
            bad=json.loads(json.dumps(raw))
            if mutation=='duplicate': bad['speech_pairs']*=2
            elif mutation=='unknown': bad['speech_pairs'][0]['video_id']='missing'
            else: bad['speech_pairs'][0]['channel']=-1
            p=self.root/'invalid.json'; p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError): load_manifest(p)

    def test_missing_models_and_source_report_collision_are_actionable(self):
        video=self.manifest.parent/self.video['path']; audio=self.manifest.parent/self.audio['path']
        before=fingerprint(video)
        for extra in (['--models',str(self.root/'absent')],['--models',str(self.root),'--report',str(video)]):
            with contextlib.redirect_stderr(io.StringIO()) as error:
                status=main(['speech',str(video),str(audio),*extra])
            self.assertEqual(status,2)
            self.assertTrue(error.getvalue())
        self.assertEqual(fingerprint(video),before)

    def test_benchmark_persists_evidence_and_truth_does_not_reach_analysis(self):
        from visualsync.speech import analyze_speech
        bundle=SimpleNamespace(signature='test',hashes={'syncnet':'test'})
        before={a.path:fingerprint(a.path) for a in load_manifest(self.manifest).inputs.assets}
        with patch('visualsync.speech.ModelBundle',return_value=bundle),patch('visualsync.speech.extract_features',side_effect=self._features):
            report=run_benchmark(self.manifest,self.root/'db.sqlite3',self.root/'report.json',method='speech',models=self.root,max_offset=2)
            first=analyze_speech(load_manifest(self.manifest).inputs,self.root,2)
            raw=json.loads(self.manifest.read_text())
            for truth in raw['ground_truth']: truth['offset']='999'
            self.manifest.write_text(json.dumps(raw))
            second=analyze_speech(load_manifest(self.manifest).inputs,self.root,2)
        self.assertEqual(first,second)
        self.assertEqual(Fraction(report['predictions'][0]['offset']),Fraction(8,25))
        self.assertEqual(report['pair_evidence'][0]['confidence'],'uncalibrated')
        self.assertIn('speech_sync',report['stages_seconds'])
        with contextlib.closing(sqlite3.connect(self.root/'db.sqlite3')) as db:
            saved=json.loads(db.execute('SELECT results FROM runs').fetchone()[0])
            self.assertEqual(saved['pair_evidence'],report['pair_evidence'])
        self.assertEqual(before,{p:fingerprint(p) for p in before})

    def test_later_pair_failure_preserves_completed_evidence_and_failed_status(self):
        raw=json.loads(self.manifest.read_text())
        video=next(a for a in raw['assets'] if a['kind']=='video' and a['id']!=self.video['id'])
        audio=next(a for a in raw['assets'] if a['kind']=='audio' and a['id']!=self.audio['id'])
        raw['speech_pairs'].append({'video_id':video['id'],'audio_id':audio['id']})
        self.manifest.write_text(json.dumps(raw))
        bundle=SimpleNamespace(signature='test',hashes={'syncnet':'test'})
        db=self.root/'partial.sqlite3'; output=self.root/'partial.json'
        with patch('visualsync.speech.ModelBundle',return_value=bundle), \
             patch('visualsync.speech.extract_features',side_effect=[self._features(),ValueError('second pair decode failed')]):
            with self.assertRaisesRegex(ValueError,'second pair decode failed'):
                run_benchmark(self.manifest,db,output,method='speech',models=self.root,max_offset=2)
        with contextlib.closing(sqlite3.connect(db)) as connection:
            status,results,error=connection.execute('SELECT status,results,error FROM runs').fetchone()
        self.assertEqual(status,'failed'); self.assertIn('second pair',error)
        saved=json.loads(results)
        self.assertFalse(saved['complete'])
        self.assertEqual(saved['pair_evidence'][0]['status'],'proposed')
        self.assertEqual(saved['pair_evidence'][1]['status'],'failed')
        self.assertEqual(saved['pair_evidence'][1]['video_id'],video['id'])
        self.assertEqual(saved['predictions'],[])  # Incomplete runs cannot expose accepted predictions.
        report=json.loads(output.read_text())
        self.assertEqual(report['status'],'failed'); self.assertFalse(report['release_gate_eligible'])
        self.assertEqual(report['review'],saved)

    def test_speech_benchmark_requires_models_and_explicit_pairs(self):
        with self.assertRaises(ValueError):
            run_benchmark(self.manifest,self.root/'missing.sqlite3',self.root/'missing.json',method='speech')
        self.assertFalse((self.root/'missing.sqlite3').exists())
        raw=json.loads(self.manifest.read_text()); raw.pop('speech_pairs'); self.manifest.write_text(json.dumps(raw))
        with self.assertRaisesRegex(ValueError,'speech_pairs'):
            run_benchmark(self.manifest,self.root/'missing.sqlite3',self.root/'missing.json',method='speech',models=self.root)

    def test_missing_optional_dependencies_explain_installation(self):
        with patch('visualsync.speech_models.util.find_spec',return_value=None),contextlib.redirect_stderr(io.StringIO()) as error:
            status=main(['speech','video.mov','audio.wav','--models',str(self.root)])
        self.assertEqual(status,2); self.assertIn('[speech]',error.getvalue())
