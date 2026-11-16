from fractions import Fraction
from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.speech_alignment import FeatureSequence, align_speech


def sequence(values, start=0, groups=None):
    n=len(values)
    return FeatureSequence(np.arange(n,dtype=np.int64)+start, np.asarray(values,np.float32),
                           np.zeros(n,np.int64) if groups is None else np.asarray(groups),
                           np.ones(n,np.float32), 'test-v1')


class SpeechAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.rng=np.random.default_rng(24)
        # Distances ~11, true-match distance 0; timing labels supplied independently.
        self.signal=self.rng.normal(size=(250,64)).astype(np.float32)

    def test_signed_offsets_and_unequal_durations(self):
        for shift in (8,-13,153):
            audio=self.rng.normal(size=(600,64)).astype(np.float32)
            video=sequence(self.signal,start=100)
            audio[100+shift:350+shift]=self.signal
            result=align_speech(video,sequence(audio),max_offset=8)
            self.assertEqual(result['status'],'proposed',result)
            self.assertEqual(Fraction(result['candidates'][0]['offset']),Fraction(shift,25))
            self.assertGreaterEqual(result['candidates'][0]['supporting_intervals'],3)

    def test_absent_audio_intervals_reduce_coverage_not_agreement(self):
        video=sequence(self.signal)
        audio=sequence(self.signal[:150],start=8)
        result=align_speech(video,audio,max_offset=2)
        self.assertEqual(result['status'],'proposed',result)
        self.assertEqual(result['candidates'][0]['interval_agreement'],1.)
        self.assertLess(result['candidates'][0]['overlap_fraction'],1.)

    def test_repeated_dialogue_retains_alternatives(self):
        audio=np.concatenate([self.signal,self.signal])
        result=align_speech(sequence(self.signal),sequence(audio),max_offset=15)
        self.assertEqual(result['status'],'ambiguous')
        offsets={Fraction(c['offset']) for c in result['candidates']}
        self.assertTrue({Fraction(0),Fraction(10)} <= offsets)

    def test_conflicting_intervals_abstain(self):
        audio=self.rng.normal(size=(300,64)).astype(np.float32)
        audio[:125]=self.signal[:125]
        audio[150:275]=self.signal[125:]
        result=align_speech(sequence(self.signal),sequence(audio),max_offset=3)
        self.assertNotEqual(result['status'],'proposed')

    def test_no_overlap_or_weak_features_do_not_propose(self):
        for visual,audio in [(sequence(self.signal[:20]),sequence(self.signal)),
                             (sequence(np.zeros((250,64))),sequence(np.zeros((250,64)))),
                             (sequence(self.signal),sequence(self.rng.normal(size=(250,64))))]:
            self.assertNotEqual(align_speech(visual,audio,max_offset=2)['status'],'proposed')

    def test_gaps_and_track_boundaries_are_not_independent_continuous_speech(self):
        visual=sequence(self.signal,groups=np.arange(250)//10)
        self.assertEqual(align_speech(visual,sequence(self.signal),max_offset=2)['status'],'unmatched')

    def test_invalid_configuration_features_and_model_mismatch(self):
        for bound in (0,-1,float('nan'),301):
            with self.assertRaises(ValueError): align_speech(sequence(self.signal),sequence(self.signal),bound)
        bad=sequence(self.signal); bad.values[0,0]=np.nan
        with self.assertRaises(ValueError): align_speech(bad,sequence(self.signal))
        bad=sequence(self.signal); bad.times[1]=bad.times[0]
        with self.assertRaises(ValueError): align_speech(bad,sequence(self.signal))
        bad=sequence(self.signal); bad.signature='different-model'
        with self.assertRaises(ValueError): align_speech(bad,sequence(self.signal))

    def test_search_boundary_is_not_accepted_as_resolved_peak(self):
        result=align_speech(sequence(self.signal),sequence(self.signal,start=50),max_offset=2)
        self.assertNotEqual(result['status'],'proposed')
        self.assertTrue(any('boundary' in w for w in result['warnings']))
