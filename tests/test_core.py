import json
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/sync-core/src'))
from visualsync.timing import pts_seconds, sample_seconds, sync_offset
from visualsync.media import parse_probe, probe, fingerprint, MediaError
from visualsync.storage import AssetStore

VIDEO = {'format': {'duration': '2.002', 'format_name': 'mov,mp4'}, 'streams': [
    {'index': 0, 'codec_type': 'video', 'codec_name': 'h264', 'time_base': '1/30000',
     'avg_frame_rate': '30000/1001', 'start_pts': 3000, 'duration_ts': 60060}]}
AUDIO = {'format': {'duration': '2', 'format_name': 'wav'}, 'streams': [
    {'index': 0, 'codec_type': 'audio', 'codec_name': 'pcm_s24le', 'time_base': '1/48000',
     'sample_rate': '48000', 'channels': 4, 'channel_layout': 'quad', 'sample_fmt': 's32'}]}

class TimingTests(unittest.TestCase):
    def test_exact_timestamp_and_signed_offsets(self):
        self.assertEqual(pts_seconds(1001, '1/30000'), Fraction(1001, 30000))
        self.assertEqual(sample_seconds(48001, 48000), Fraction(48001, 48000))
        self.assertEqual(sync_offset(Fraction(2), Fraction(5, 2)), Fraction(1, 2))
        self.assertEqual(sync_offset(Fraction(2), Fraction(1)), -1)

    def test_invalid_timebases(self):
        for rate in (0, -1):
            with self.assertRaises(ValueError): sample_seconds(1, rate)
        for base in ('0/0', '-1/24', '0/1'):
            with self.assertRaises(ValueError): pts_seconds(1, base)

class MediaTests(unittest.TestCase):
    def test_silent_video_retains_source_timing(self):
        info = parse_probe(VIDEO)
        self.assertEqual(info.duration, Fraction(1001, 500))
        self.assertEqual(info.kind, 'video')
        self.assertEqual(info.streams[0]['start_pts'], 3000)
        self.assertEqual(info.streams[0]['avg_frame_rate'], '30000/1001')

    def test_multichannel_wav_metadata(self):
        info = parse_probe(AUDIO)
        self.assertEqual(info.kind, 'audio')
        self.assertEqual(info.streams[0]['channels'], 4)
        self.assertEqual(info.streams[0]['codec_name'], 'pcm_s24le')

    def test_bad_probe_data_and_missing_tool(self):
        for data in ({}, {'streams': []}, {'format': {'duration': 'NaN'}, 'streams': AUDIO['streams']}):
            with self.assertRaises(MediaError): parse_probe(data)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a.wav'; p.write_bytes(b'invalid')
            with self.assertRaisesRegex(MediaError, 'FFprobe'): probe(p, '/nonexistent/ffprobe')
        with self.assertRaises(MediaError): probe(Path('/nonexistent/video.mov'))

class StorageTests(unittest.TestCase):
    def test_reimport_reopen_and_fingerprint_revision(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "take ' one.mov"; p.write_bytes(b'first')
            db = Path(d) / 'project.sqlite3'
            with patch('visualsync.storage.probe', return_value=parse_probe(VIDEO)):
                with AssetStore(db) as store:
                    first = store.import_asset(p, 'video')
                    self.assertEqual(store.import_asset(p, 'video')['id'], first['id'])
                with AssetStore(db) as store:
                    self.assertEqual(len(store.list_assets()), 1)
                    p.write_bytes(b'second')
                    second = store.import_asset(p, 'video')
                    self.assertEqual(second['id'], first['id'])
                    self.assertNotEqual(second['sha256'], first['sha256'])
                    self.assertEqual(second['revision'], 2)
                    self.assertEqual(second['sha256'], fingerprint(p))

    def test_failed_import_leaves_no_record(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'bad'; p.write_bytes(b'invalid')
            with AssetStore(Path(d) / 'project.sqlite3') as store:
                with patch('visualsync.storage.probe', side_effect=MediaError('corrupt')):
                    with self.assertRaises(MediaError): store.import_asset(p, 'video')
                self.assertEqual(store.list_assets(), [])
                with patch('visualsync.storage.probe', return_value=parse_probe(AUDIO)):
                    with self.assertRaises(MediaError): store.import_asset(p, 'video')
                self.assertEqual(store.list_assets(), [])

    def test_source_change_during_probe_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a.mov'; p.write_bytes(b'original')
            def changing_probe(path):
                path.write_bytes(b'changed')
                return parse_probe(VIDEO)
            with AssetStore(Path(d) / 'project.sqlite3') as store:
                with patch('visualsync.storage.probe', side_effect=changing_probe):
                    with self.assertRaisesRegex(MediaError, 'changed'): store.import_asset(p, 'video')
                self.assertEqual(store.list_assets(), [])
