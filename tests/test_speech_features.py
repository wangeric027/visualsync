from fractions import Fraction
from pathlib import Path
import sys
import tempfile
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.speech_models import verify_file, ModelBundle
from visualsync.speech_video import resample_frames, FaceTracker, face_crop
from visualsync.slate_video import DecodedFrame
from visualsync.speech_features import read_audio, speech_mask, cache_key, save_features, load_features
from visualsync.speech_alignment import FeatureSequence


class SpeechFeatureTests(unittest.TestCase):
    def test_missing_or_changed_model_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'model|Model'): ModelBundle(Path(d))
            p=Path(d)/'weights'; p.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'checksum'): verify_file(p,'0'*64)

    def test_resampling_uses_pts_and_does_not_bridge_gaps(self):
        frames=[DecodedFrame(i,t,np.full((4,4,3),i,np.uint8)) for i,t in enumerate(
            [Fraction(0),Fraction(1,24),Fraction(2,24),Fraction(1),Fraction(25,24)])]
        sampled=list(resample_frames(iter(frames)))
        self.assertEqual([s[0] for s in sampled],[0,1,2,25,26])
        self.assertEqual([s[1].index for s in sampled],[0,1,2,3,4])
        self.assertEqual(sampled[2][1].time,Fraction(1,12))

    def test_face_track_breaks_on_ambiguity_gap_and_displacement(self):
        face=np.array([20,20,50,60]+[0]*10+[.99],np.float32)
        tracker=FaceTracker()
        a=tracker.update([face],0)
        self.assertEqual(tracker.update([face],1)[0],a[0])
        self.assertIsNone(tracker.update([face,face],2))
        self.assertNotEqual(tracker.update([face],3)[0],a[0])
        group=tracker.update([face],4)[0]
        self.assertNotEqual(tracker.update([face],10)[0],group)
        moved=face.copy(); moved[0]=200
        self.assertNotEqual(tracker.update([moved],11)[0],tracker.group-1)

    def test_localized_face_cut_cannot_enter_one_encoder_window(self):
        from visualsync.speech_video import visual_features
        face=np.array([100,100,100,120]+[130,140,170,140,150,160,135,190,165,190]+[.99],np.float32)
        class Detector:
            def setInputSize(self,size): pass
            def detect(self,image): return None,np.array([face])
        class Encoder:
            def visual(self,batch): return np.zeros((len(batch),1024),np.float32)
        frames=[]
        for i in range(12):
            image=np.full((480,640,3),80,np.uint8)
            image[100:220,100:200]=110 if i<6 else 230
            frames.append(DecodedFrame(i,Fraction(i,25),image))
        bundle=SimpleNamespace(yunet=Path('unused'),signature='test')
        with patch('visualsync.speech_video.cv2.FaceDetectorYN.create',return_value=Detector()), \
             patch('visualsync.speech_video.iter_video_frames',return_value=(f for f in frames)):
            features,_=visual_features(Path('unused'),bundle,Encoder())
        self.assertEqual(features.times.tolist(),[0,1,6,7])
        self.assertEqual(len(set(features.groups)),2)

    def test_landmark_discontinuity_starts_new_track(self):
        face=np.array([100,100,100,120]+[130,140,170,140,150,160,135,190,165,190]+[.99],np.float32)
        tracker=FaceTracker(); before=tracker.update([face],0)[0]
        changed=face.copy(); changed[4:14:2]+=40
        self.assertNotEqual(tracker.update([changed],1)[0],before)

    def test_crop_contains_mouth_context_and_pads_frame_edges(self):
        image=np.full((80,80,3),200,np.uint8)
        crop=face_crop(image,np.array([0,0,50,60]))
        self.assertEqual(crop.shape,(224,224,3))
        self.assertTrue((crop==110).any())
        self.assertTrue((crop==200).any())

    def test_pcm_channel_selection_resampling_and_silence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'audio.wav'
            data=np.zeros((48000,2),dtype='<i2'); data[:,1]=12000
            with wave.open(str(p),'wb') as w:
                w.setparams((2,2,48000,len(data),'NONE','not compressed')); w.writeframes(data.tobytes())
            a,meta=read_audio(p,0)
            b,_=read_audio(p,1)
            self.assertEqual(len(a),16000); self.assertTrue(np.all(a==0))
            self.assertGreater(float(np.mean(b)),11000)
            self.assertEqual(meta['source_sample_rate'],48000)
            self.assertFalse(speech_mask(a).any())
            with self.assertRaises(ValueError): read_audio(p,2)
            with self.assertRaises(ValueError): read_audio(p,-1)

    def test_cache_config_identity_and_integrity(self):
        self.assertNotEqual(cache_key('a','b',0),cache_key('a','b',1))
        self.assertNotEqual(cache_key('a','b',0),cache_key('a','c',0))
        features=FeatureSequence(np.arange(3),np.ones((3,4),np.float32),np.zeros(3,dtype=int),np.ones(3),'sig')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'features.npz'
            save_features(p,features,{'key':'a','pts':['0','1/25','2/25']})
            got,meta=load_features(p,'a','sig')
            np.testing.assert_array_equal(got.values,features.values)
            self.assertEqual(meta['pts'][1],'1/25')
            with self.assertRaises(ValueError): load_features(p,'changed','sig')
            p.write_bytes(b'broken')
            with self.assertRaises(ValueError): load_features(p,'a','sig')
