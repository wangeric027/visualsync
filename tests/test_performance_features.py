"""Preserve source alignment and retrieval decisions while bounding working memory."""
from pathlib import Path
import sys
import unittest
import numpy as np
import python_speech_features
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync import speech_features, batch_matching
from visualsync.speech_alignment import FeatureSequence
from reference_retrieval import legacy_coarse_score


class PerformanceFeatureTests(unittest.TestCase):
    def test_mfcc_blocks_preserve_global_preemphasis_and_final_padding(self):
        self.assertTrue(hasattr(speech_features,'mfcc_windows'),'bounded MFCC windows are missing')
        rng=np.random.default_rng(61)
        for n in (0,3199,3200,3279,3280,3281,50000,96013):
            samples=rng.integers(-32000,32000,n,dtype=np.int16)
            expected=python_speech_features.mfcc(samples,16000).T if n else np.empty((13,0))
            count=max(0,min((expected.shape[1]-20)//4+1,(n-3200)//640+1))
            windows=list(speech_features.mfcc_windows(samples,block_ticks=7))
            self.assertEqual(len(windows),count)
            for tick,window in windows:
                np.testing.assert_allclose(window,expected[:,tick*4:tick*4+20],rtol=1e-6,atol=1e-5)

    def test_pooled_retrieval_preserves_gaps_tracks_quality_and_fractional_bounds(self):
        self.assertTrue(hasattr(batch_matching,'prepare_retrieval'),'reusable descriptors are missing')
        rng=np.random.default_rng(89)
        for case in range(15):
            n=300 if case else 10
            times=np.arange(n,dtype=np.int64)
            if case%2: times[n//2:]+=7
            groups=np.zeros(n,np.int64); groups[n//3:]=1
            quality=np.ones(n,np.float32)
            if case%3==0: quality[40:60]=0
            values=(rng.integers(-10,10,(n,16)) if case%4==0 else rng.normal(size=(n,16)).astype(np.float32))
            v=FeatureSequence(times,values,groups,quality,'test')
            a=FeatureSequence(times+13,values+.1,groups,quality,'test')
            for limit in (.13,3,30):
                expected=legacy_coarse_score(v,a,limit)
                actual=batch_matching.coarse_score(batch_matching.prepare_retrieval(v,'video'),
                    batch_matching.prepare_retrieval(a,'audio'),limit)
                self.assertEqual(actual,expected)
