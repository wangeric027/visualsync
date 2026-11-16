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
from visualsync.media import fingerprint, probe, MediaError
from visualsync.cli import main
from visualsync.baseline import analyze
from visualsync.manifest import AnalysisInput, Asset, Anchor
from fractions import Fraction
import contextlib
import io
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
        with contextlib.closing(sqlite3.connect(db)) as conn:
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
        with contextlib.closing(sqlite3.connect(db)) as conn:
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

    def test_truncated_wav_rejected_by_import_and_baseline(self):
        path=self.root/'truncated.wav'
        raw=(self.manifest.parent/'positive.wav').read_bytes()
        path.write_bytes(raw[:44+16000*2*2])
        with self.assertRaisesRegex(MediaError,'truncated'):
            probe(path)
        inputs=AnalysisInput((Asset('a','audio',path,'0'*64),), (Anchor('v','a',Fraction(1,2),1),))
        with self.assertRaisesRegex(ValueError,'truncated'):
            analyze(inputs)
        with AssetStore(self.root/'truncated.sqlite3') as store:
            with self.assertRaises(MediaError): store.import_asset(path,'audio')
            self.assertEqual(store.list_assets(),[])

    def test_nonzero_start_video_duration_and_anchor_bounds(self):
        path=self.root/'shifted.mkv'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=s=16x16:r=24:d=2',
                        '-vf','setpts=PTS+10/TB','-c:v','ffv1',str(path)],check=True,capture_output=True)
        info=probe(path)
        self.assertEqual(info.duration,2)
        self.assertEqual(Fraction(info.streams[0]['start_time']),10)
        data=json.loads(self.manifest.read_text())
        for asset in data['assets']:
            asset['path']=str(self.manifest.parent/asset['path'])
            if asset['id']=='positive-video':
                asset.update(path=str(path),sha256=fingerprint(path))
        valid=self.root/'shifted-valid.json'; valid.write_text(json.dumps(data))
        result=run_benchmark(valid,self.root/'shifted-valid.sqlite3',self.root/'shifted-valid-report.json')
        self.assertEqual(result['aggregate_video_seconds'],7)
        self.assertEqual(result['metrics']['correct_pairs'],2)
        data['anchors'][0]['video_time']='3'
        manifest=self.root/'shifted.json'; manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'outside video'):
            run_benchmark(manifest,self.root/'shifted.sqlite3',self.root/'shifted-report.json')

    def test_cli_protects_source_at_database_sidecar_path(self):
        for suffix in ('-journal','-wal','-shm'):
            db=self.root/f'sidecar{suffix}.sqlite3'
            source=Path(str(db)+suffix)
            source.write_bytes((self.manifest.parent/'positive.wav').read_bytes())
            before=fingerprint(source)
            with contextlib.redirect_stderr(io.StringIO()):
                status=main(['import',str(source),'--kind','audio','--database',str(db)])
            self.assertEqual(status,2)
            self.assertTrue(source.exists())
            self.assertEqual(fingerprint(source),before)
            self.assertFalse(db.exists())

    def test_truncated_video_container_rejected(self):
        source=self.manifest.parent/'positive.mkv'
        path=self.root/'truncated.mkv'; raw=source.read_bytes(); path.write_bytes(raw[:len(raw)//2])
        with self.assertRaises(MediaError): probe(path)
        with AssetStore(self.root/'truncated-video.sqlite3') as store:
            with self.assertRaises(MediaError): store.import_asset(path,'video')
            self.assertEqual(store.list_assets(),[])
