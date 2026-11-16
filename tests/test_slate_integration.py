import contextlib
from fractions import Fraction
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.slate_fixtures import create_slate_fixture
from visualsync.manifest import load_manifest
from visualsync.runner import run_benchmark
from visualsync.cli import main
from visualsync.media import fingerprint

class SlateIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(); cls.root=Path(cls.temp.name)
        cls.manifest=create_slate_fixture(cls.root/'media')

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def test_slate_benchmark_estimates_offsets_and_persists_ambiguity(self):
        manifest=load_manifest(self.manifest)
        self.assertEqual(manifest.inputs.anchors,())
        self.assertEqual(len(manifest.inputs.slate_pairs),3)
        before={a.path:fingerprint(a.path) for a in manifest.inputs.assets}
        report=run_benchmark(self.manifest,self.root/'slate.sqlite3',self.root/'slate.json',method='slate')
        self.assertEqual(report['method'],'slate')
        self.assertEqual(report['metrics']['correct_pairs'],2)
        self.assertEqual(report['metrics']['pair_precision'],1)
        self.assertEqual(report['metrics']['pair_recall'],2/3)
        self.assertEqual(report['metrics']['within_100ms'],1)
        offsets={p['video_id']:Fraction(p['offset']) for p in report['predictions']}
        self.assertLess(abs(offsets['positive-video']-Fraction(1,4)),Fraction(1,40))
        self.assertLess(abs(offsets['negative-video']+Fraction(1,4)),Fraction(1,40))
        ambiguous=next(e for e in report['pair_evidence'] if e['video_id']=='ambiguous-video')
        self.assertEqual(ambiguous['status'],'ambiguous')
        self.assertEqual(len(ambiguous['candidates']),2)
        self.assertEqual(ambiguous['confidence'],'uncalibrated')
        self.assertTrue(report['environment']['slate_dependencies']['av'])
        with contextlib.closing(sqlite3.connect(self.root/'slate.sqlite3')) as db:
            review=json.loads(db.execute('SELECT results FROM runs').fetchone()[0])
            self.assertEqual(review['pair_evidence'],report['pair_evidence'])
            self.assertEqual(review['unmatched_videos'],['ambiguous-video'])
        self.assertEqual(before,{a.path:fingerprint(a.path) for a in manifest.inputs.assets})

    def test_cli_known_pair_has_reviewable_evidence_without_ground_truth(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            status=main(['slate',str(self.manifest.parent/'positive.mkv'),
                         str(self.manifest.parent/'positive.wav'),'--channel','1'])
        self.assertEqual(status,0)
        report=json.loads(out.getvalue())
        self.assertEqual(report['evidence']['status'],'proposed')
        self.assertEqual(report['approval'],'required')
        self.assertNotIn('metrics',report)

    def test_cli_refuses_overwriting_inputs_and_existing_reports(self):
        video=self.manifest.parent/'positive.mkv'; audio=self.manifest.parent/'positive.wav'
        before=fingerprint(audio)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['slate',str(video),str(audio),'--report',str(audio)]),2)
        self.assertEqual(fingerprint(audio),before)
        report=self.root/'existing.json'; report.write_text('untouched')
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['slate',str(video),str(audio),'--report',str(report)]),2)
        self.assertEqual(report.read_text(),'untouched')

    def test_manifest_rejects_bad_slate_pairs(self):
        data=json.loads(self.manifest.read_text())
        for field,value in (('audio_id','missing'),('channel',-1),('roi',[0,0,2,1])):
            bad=json.loads(json.dumps(data)); bad['slate_pairs'][0][field]=value
            path=self.root/'invalid.json'; path.write_text(json.dumps(bad))
            with self.assertRaises(ValueError): load_manifest(path)
        data['slate_pairs'].append(data['slate_pairs'][0])
        path=self.root/'duplicate.json'; path.write_text(json.dumps(data))
        with self.assertRaises(ValueError): load_manifest(path)

    def test_slate_mode_requires_explicit_known_pair(self):
        data=json.loads(self.manifest.read_text()); data.pop('slate_pairs')
        for asset in data['assets']: asset['path']=str(self.manifest.parent/asset['path'])
        path=self.root/'no-pair.json'; path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'slate_pairs'):
            run_benchmark(path,self.root/'missing.sqlite3',self.root/'missing.json',method='slate')
        self.assertFalse((self.root/'missing.sqlite3').exists())

    def test_truth_changes_do_not_change_analysis(self):
        first=load_manifest(self.manifest)
        from visualsync.slate import analyze_slate
        prediction_a,evidence_a=analyze_slate(first.inputs)
        raw=json.loads(self.manifest.read_text())
        for asset in raw['assets']: asset['path']=str(self.manifest.parent/asset['path'])
        for pair in raw['ground_truth']: pair['offset']='999'
        path=self.root/'changed-truth.json'; path.write_text(json.dumps(raw))
        prediction_b,evidence_b=analyze_slate(load_manifest(path).inputs)
        self.assertEqual(prediction_a,prediction_b)
        self.assertEqual(evidence_a,evidence_b)

    def test_missing_optional_dependencies_explain_installation(self):
        error=io.StringIO()
        with patch('visualsync.slate.util.find_spec',return_value=None),contextlib.redirect_stderr(error):
            status=main(['slate','video.mov','audio.wav'])
        self.assertEqual(status,2)
        self.assertIn('pip install',error.getvalue())
        self.assertIn('[slate]',error.getvalue())
