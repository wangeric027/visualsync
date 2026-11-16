import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/sync-core/src'))
from visualsync.fixtures import create_fixture
from visualsync.runner import run_benchmark
from visualsync.media import fingerprint, probe
from visualsync.storage import AssetStore

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg/FFprobe required')
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.manifest = create_fixture(cls.root/'fixture')

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def test_real_media_probe_and_reopen(self):
        info=probe(self.manifest.parent/'positive.mkv')
        self.assertEqual(info.kind,'video')
        self.assertFalse(any(s['codec_type']=='audio' for s in info.streams))
        audio=probe(self.manifest.parent/'positive.wav')
        self.assertEqual(audio.streams[0]['channels'],2)
        db=self.root/'import.sqlite3'
        with AssetStore(db) as store:
            asset=store.import_asset(self.manifest.parent/'positive.wav','audio')
        with AssetStore(db) as store:
            self.assertEqual(store.list_assets()[0]['id'],asset['id'])

    def test_full_benchmark_and_sources_unchanged(self):
        before={p:fingerprint(p) for p in self.manifest.parent.iterdir()}
        report_path=self.root/'report.json'; db=self.root/'run.sqlite3'
        report=run_benchmark(self.manifest,db,report_path)
        self.assertEqual(report['metrics']['correct_pairs'],2)
        self.assertEqual(report['metrics']['pair_recall'],1)
        self.assertEqual(report['metrics']['within_100ms'],1)
        self.assertEqual(report['metrics']['video_coverage'],2/3)
        self.assertEqual({p['offset'] for p in report['predictions']},{'1/4','-1/4'})
        self.assertEqual(report['metrics']['unmatched_videos'],['unmatched-video'])
        self.assertGreater(report['analysis_seconds'],0)
        self.assertLessEqual(sum(report['stages_seconds'].values()),report['analysis_seconds'])
        self.assertFalse(report['release_gate_eligible'])
        self.assertEqual(report['feature_cache'],'none')
        self.assertEqual(json.loads(report_path.read_text()),report)
        with sqlite3.connect(db) as conn:
            self.assertEqual(conn.execute('SELECT status FROM runs').fetchone()[0],'complete')
            self.assertEqual(conn.execute('SELECT count(*) FROM assets').fetchone()[0],6)
        self.assertEqual(before,{p:fingerprint(p) for p in self.manifest.parent.iterdir()})
        with self.assertRaises(FileExistsError): run_benchmark(self.manifest,db,report_path)

    def test_checksum_failure_has_no_project_side_effect(self):
        data=json.loads(self.manifest.read_text()); data['assets'][0]['sha256']='0'*64
        bad=self.manifest.parent/'bad.json'; bad.write_text(json.dumps(data))
        db=self.root/'bad.sqlite3'; report=self.root/'bad-report.json'
        with self.assertRaisesRegex(ValueError,'checksum'): run_benchmark(bad,db,report)
        self.assertFalse(db.exists()); self.assertFalse(report.exists())

    def test_output_cannot_overwrite_input(self):
        source=self.manifest.parent/'positive.wav'; before=fingerprint(source)
        with self.assertRaises(ValueError): run_benchmark(self.manifest,source,self.root/'unsafe.json')
        self.assertEqual(fingerprint(source),before)

    def test_failed_analysis_persists_error(self):
        db=self.root/'failed.sqlite3'
        with patch('visualsync.runner.analyze',side_effect=ValueError('unsupported sample')):
            with self.assertRaisesRegex(ValueError,'unsupported sample'):
                run_benchmark(self.manifest,db,self.root/'failed-report.json')
        with sqlite3.connect(db) as conn:
            self.assertEqual(conn.execute('SELECT status,error FROM runs').fetchone(),('failed','unsupported sample'))

    def test_fixture_refuses_existing_directory(self):
        with self.assertRaises(FileExistsError): create_fixture(self.manifest.parent)

    def test_cli_runs_without_gui(self):
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
        args=[sys.executable,'-m','visualsync','benchmark',str(self.manifest),
              '--database',str(self.root/'cli.sqlite3'),'--report',str(self.root/'cli.json')]
        result=subprocess.run(args,capture_output=True,text=True,env=env,cwd=self.root)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['metrics']['correct_pairs'],2)
        bad=subprocess.run([sys.executable,'-m','visualsync','import','/nonexistent.wav',
                            '--kind','audio','--database',str(self.root/'cli.sqlite3')],
                           capture_output=True,text=True,env=env,cwd=self.root)
        self.assertEqual(bad.returncode,2)
        self.assertNotIn('Traceback',bad.stderr)
