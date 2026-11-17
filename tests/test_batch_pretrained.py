"""Opt-in real-model collection validation; no bundled weights or media."""
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))


@unittest.skipUnless(os.environ.get('VISUALSYNC_SPEECH_MODELS') and os.environ.get('VISUALSYNC_SPEECH_DEMO'),
                     'Local pretrained models and upstream demo not configured')
class PretrainedBatchTests(unittest.TestCase):
    def test_unknown_pairs_unrelated_inputs_and_duplicate_recordings(self):
        from visualsync.batch_runner import discover_assets,run_batch
        models=Path(os.environ['VISUALSYNC_SPEECH_MODELS']); demo=Path(os.environ['VISUALSYNC_SPEECH_DEMO'])
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); videos=root/'video'; audio=root/'audio'; videos.mkdir(); audio.mkdir()
            silent=videos/'CAM_91.avi'; wav=audio/'REC_12.wav'
            subprocess.run(['ffmpeg','-v','error','-i',str(demo),'-map','0:v:0','-c:v','copy','-an',str(silent)],check=True)
            subprocess.run(['ffmpeg','-v','error','-i',str(demo),'-map','0:a:0','-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)],check=True)
            # A black video with correct scratch audio still has no visual speech evidence.
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:size=160x90:rate=25:duration=4',
                            '-i',str(wav),'-map','0:v:0','-map','1:a:0','-shortest','-c:v','ffv1','-c:a','copy',str(videos/'BROLL.mkv')],check=True)
            with wave.open(str(wav),'rb') as w: samples=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2')
            for name,data in [('NO_MATCH.wav',samples[::-1]),('EMPTY.wav',np.zeros_like(samples))]:
                with wave.open(str(audio/name),'wb') as w:
                    w.setparams((1,2,16000,len(data),'NONE','not compressed')); w.writeframes(data.astype('<i2').tobytes())
            inputs,_=discover_assets(videos,audio)
            report=run_batch(inputs,root/'project.sqlite3',root/'first.json',models,max_offset=2,cache=root/'features',with_slate=True)
            by_id={a.id:a.path.name for a in inputs.assets}
            self.assertEqual([(by_id[p['video_id']],by_id[p['audio_id']]) for p in report['predictions']],[('CAM_91.avi','REC_12.wav')])
            self.assertLessEqual(abs(Fraction(report['predictions'][0]['offset'])+Fraction(3,25)),Fraction(1,10))
            self.assertEqual(len(report['unmatched_videos']),1); self.assertEqual(len(report['unmatched_audio']),2)
            self.assertEqual(len(report['extraction']),5)
            print(json.dumps({'case':'unordered','predictions':report['predictions'],'unmatched_audio':report['unmatched_audio']}))
            shutil.copyfile(wav,audio/'DUPLICATE.wav')
            inputs,_=discover_assets(videos,audio)
            repeated=run_batch(inputs,root/'project.sqlite3',root/'duplicate.json',models,max_offset=2,cache=root/'features')
            self.assertEqual(repeated['predictions'],[])
            self.assertTrue(all(e['cache_hit'] for e in repeated['extraction']))
            print(json.dumps({'case':'duplicate','predictions':repeated['predictions'],'assignment':repeated['assignment_evidence']}))
