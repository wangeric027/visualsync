import math
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.slate_audio import detect_transients


def write_pcm(path, peaks=(), width=2, channels=2, tone=False, tone_start=0):
    rate=16000
    with wave.open(str(path),'wb') as out:
        out.setparams((channels,width,rate,0,'NONE','not compressed'))
        raw=bytearray()
        for i in range(rate):
            for channel in range(channels):
                amplitude=.45*math.sin(2*math.pi*440*i/rate) if tone and i>=rate*tone_start else 0
                for start, selected in peaks:
                    if start <= i < start+8 and channel==selected:
                        amplitude=.8*(1-(i-start)/8)
                raw.extend(round(amplitude*((1<<(8*width-1))-1)).to_bytes(width,'little',signed=True))
        out.writeframes(raw)


class TransientTests(unittest.TestCase):
    def test_pcm_formats_keep_selected_sample_onsets_and_competitors(self):
        with tempfile.TemporaryDirectory() as d:
            for width in (2,3,4):
                with self.subTest(width=width):
                    p=Path(d)/f'{width}.wav'; write_pcm(p,[(4000,0),(8000,1),(12000,1)],width)
                    events=detect_transients(p,channel=1)
                    self.assertEqual([e.sample for e in events],[8000,12000])
                    self.assertEqual([e.channel for e in events],[1,1])
                    self.assertEqual(events[0].sample_rate,16000)
                    self.assertEqual(detect_transients(p,0)[0].sample,4000)

    def test_silence_and_sustained_tone_abstain(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.wav'
            for tone in (False,True):
                write_pcm(p,tone=tone)
                self.assertEqual(detect_transients(p),[])

    def test_truncation_and_invalid_channel_fail(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.wav'; write_pcm(p,[(8000,0)])
            for channel in (-1,2):
                with self.assertRaises(ValueError): detect_transients(p,channel)
            raw=p.read_bytes(); p.write_bytes(raw[:-100])
            with self.assertRaisesRegex(ValueError,'truncated'): detect_transients(p)

    def test_unfinished_sound_is_retained_as_incomplete_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'cutoff.wav'
            for peaks in ([],[(4000,0)]):
                write_pcm(path,peaks,tone=True,tone_start=.94)
                events=detect_transients(path,0)
                self.assertEqual(len(events),1+len(peaks))
                self.assertFalse(getattr(events[-1],'complete',True))
                if peaks:
                    self.assertTrue(events[0].complete)
