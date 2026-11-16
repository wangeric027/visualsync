from dataclasses import fields
from fractions import Fraction
import copy
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/sync-core/src'))
from visualsync.manifest import load_manifest, verify_assets, AnalysisInput, Asset, Anchor, TruthPair
from visualsync.baseline import analyze, Prediction
from visualsync.evaluation import evaluate


def wav(path, peaks, channels=2, width=2):
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, width, 8000, 0, 'NONE', 'not compressed'))
        frames = bytearray(16000 * channels * width)
        for sample, channel, value in peaks:
            start = (sample * channels + channel) * width
            frames[start:start+width] = int(value).to_bytes(width, 'little', signed=True)
        out.writeframes(frames)


def manifest_data():
    return {'schema_version': 1, 'name': 'test', 'assets': [
        {'id': 'v', 'kind': 'video', 'path': 'v.mov', 'sha256': 'a'*64},
        {'id': 'a', 'kind': 'audio', 'path': 'a.wav', 'sha256': 'b'*64}],
        'anchors': [{'video_id': 'v', 'audio_id': 'a', 'video_time': '1/2', 'channel': 1}],
        'ground_truth': [{'video_id': 'v', 'audio_id': 'a', 'offset': '1/4'}]}

class ManifestTests(unittest.TestCase):
    def load(self, data, directory):
        p = Path(directory)/'manifest.json'; p.write_text(json.dumps(data))
        return load_manifest(p)

    def test_manifest_resolves_paths_and_separates_labels(self):
        with tempfile.TemporaryDirectory() as d:
            m = self.load(manifest_data(), d)
            self.assertEqual(m.inputs.assets[0].path, (Path(d)/'v.mov').resolve())
            self.assertEqual(m.truth[0].offset, Fraction(1,4))
            self.assertNotIn('truth', {f.name for f in fields(AnalysisInput)})
            self.assertEqual(m.inputs.anchors[0].video_time, Fraction(1,2))
            with self.assertRaisesRegex(ValueError, 'missing'): verify_assets(m)
            (Path(d)/'v.mov').write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'checksum'): verify_assets(m)

    def test_rejects_invalid_manifests(self):
        base = manifest_data()
        mutations = [
            lambda d: d.update(schema_version=2),
            lambda d: d['assets'].append(copy.deepcopy(d['assets'][0])),
            lambda d: d['ground_truth'].append(copy.deepcopy(d['ground_truth'][0])),
            lambda d: d['anchors'].append(copy.deepcopy(d['anchors'][0])),
            lambda d: d['ground_truth'][0].update(offset='NaN'),
            lambda d: d['ground_truth'][0].update(audio_id='missing'),
            lambda d: d['anchors'][0].update(video_time='-1'),
            lambda d: d['anchors'][0].update(channel=-1),
            lambda d: d['assets'][0].update(sha256='bad'),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for mutation in mutations:
                data = copy.deepcopy(base); mutation(data)
                with self.subTest(data=data), self.assertRaises(ValueError): self.load(data,directory)

class BaselineTests(unittest.TestCase):
    def inputs(self, path, visual='1/2', channel=1):
        return AnalysisInput((Asset('v','video',path.with_suffix('.mov'),'a'*64),
                              Asset('a','audio',path,'b'*64)),
                             (Anchor('v','a',Fraction(visual),channel),))

    def test_signed_offsets_and_channel_selection(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'a.wav'
            wav(path, [(6000,1,24000), (2000,0,30000)])
            result=analyze(self.inputs(path))
            self.assertEqual(result[0].offset, Fraction(1,4))
            self.assertEqual(result[0].confidence, 'uncalibrated')
            self.assertEqual(analyze(self.inputs(path, '1'))[0].offset, Fraction(-1,4))
            self.assertEqual(analyze(self.inputs(path, channel=0))[0].offset, Fraction(-1,4))

    def test_abstains_on_silence_and_competing_peaks(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'a.wav'
            for peaks in ([], [(1000,1,24000),(6000,1,23900)]):
                wav(path,peaks)
                self.assertEqual(analyze(self.inputs(path)), [])

    def test_unsupported_wav_and_channel_fail_explicitly(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'a.wav'; wav(path,[],width=3)
            with self.assertRaisesRegex(ValueError,'PCM16'): analyze(self.inputs(path))
            wav(path,[])
            with self.assertRaisesRegex(ValueError,'channel'): analyze(self.inputs(path,channel=2))

class EvaluationTests(unittest.TestCase):
    def test_empty_predictions_do_not_claim_perfect_accuracy(self):
        result=evaluate((TruthPair('v','a',Fraction(0)),),[],{'v','extra'},{'a','extra-a'})
        self.assertIsNone(result['pair_precision'])
        self.assertEqual(result['pair_recall'],0)
        self.assertEqual(result['video_coverage'],0)
        self.assertIsNone(result['within_100ms'])
        self.assertEqual(result['unmatched_video_false_rejection_rate'],1)

    def test_pairing_timing_and_coverage_are_independent(self):
        truth=(TruthPair('v','a',Fraction(1,4)), TruthPair('v2','a2',Fraction(0)))
        predictions=[Prediction('v','a',Fraction(7,20)),Prediction('v2','noise',Fraction(0))]
        result=evaluate(truth,predictions,{'v','v2','v3'},{'a','a2','noise'})
        self.assertEqual(result['pair_precision'],.5)
        self.assertEqual(result['pair_recall'],.5)
        self.assertEqual(result['video_coverage'],2/3)
        self.assertEqual(result['within_100ms'],1)
        self.assertEqual(result['timing_error_median_ms'],100)
        self.assertEqual(result['timing_error_p95_ms'],100)
        self.assertEqual(result['correct_pairs'],1)
        self.assertEqual(result['unmatched_audio_false_match_rate'],1)

    def test_rejects_duplicate_and_unknown_predictions(self):
        for predictions in ([Prediction('v','a',Fraction(0)),Prediction('v2','a',Fraction(0))],
                            [Prediction('unknown','a',Fraction(0))]):
            with self.assertRaises(ValueError): evaluate((),predictions,{'v','v2'},{'a'})
