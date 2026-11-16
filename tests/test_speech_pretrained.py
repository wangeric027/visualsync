"""Opt-in genuine model tests; no downloads or bundled media in CI."""
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))


@unittest.skipUnless(os.environ.get('VISUALSYNC_SPEECH_MODELS') and os.environ.get('VISUALSYNC_SPEECH_DEMO'),
                     'Local pretrained models and upstream demo not configured')
class PretrainedSpeechTests(unittest.TestCase):
    def test_official_demo_separate_sources_signed_shifts_and_silence(self):
        from visualsync.speech import analyze_paths
        from visualsync.media import fingerprint
        models=Path(os.environ['VISUALSYNC_SPEECH_MODELS'])
        demo=Path(os.environ['VISUALSYNC_SPEECH_DEMO'])
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); video=root/'silent.avi'; audio=root/'audio.wav'
            subprocess.run(['ffmpeg','-v','error','-i',str(demo),'-map','0:v:0','-c:v','copy','-an',str(video)],check=True)
            subprocess.run(['ffmpeg','-v','error','-i',str(demo),'-map','0:a:0','-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(audio)],check=True)
            with wave.open(str(audio),'rb') as w: samples=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2')
            original=fingerprint(video)
            # Upstream demo documents 3-frame AV lag: our source-time convention is -120 ms.
            for label,payload,want in [('original',samples,Fraction(-3,25)),
                                       ('delayed',np.r_[np.zeros(12800,dtype='<i2'),samples],Fraction(17,25)),
                                       ('advanced',samples[12800:],Fraction(-23,25)),
                                       ('silence',np.zeros_like(samples),None),
                                       ('reversed',samples[::-1],None)]:
                wav=root/f'{label}.wav'
                with wave.open(str(wav),'wb') as w:
                    w.setparams((1,2,16000,len(payload),'NONE','not compressed')); w.writeframes(payload.astype('<i2').tobytes())
                report=analyze_paths(video,wav,models,max_offset=2,cache=root/'cache')
                print(json.dumps({'case':label,'status':report['evidence']['status'],
                                  'candidate':report['evidence']['candidates'][:1],
                                  'warnings':report['evidence']['warnings']}))
                if want is None:
                    self.assertNotEqual(report['evidence']['status'],'proposed',label)
                else:
                    self.assertEqual(report['evidence']['status'],'proposed',label)
                    self.assertLessEqual(abs(Fraction(report['predictions'][0]['offset'])-want),Fraction(1,10))
                self.assertEqual(fingerprint(video),original)
