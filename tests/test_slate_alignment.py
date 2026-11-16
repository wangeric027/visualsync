from fractions import Fraction as F
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.slate_types import AudioTransient, VisualClosure
from visualsync.slate_alignment import align_events

class AlignmentTests(unittest.TestCase):
    def visual(self):
        return VisualClosure(F(19,40),F(1,2),12,(10,10,200,100),.8)

    def audio(self,sample):
        return AudioTransient(sample,sample+8,16000,0,.8,20.)

    def test_signed_offset_and_exact_uncertainty(self):
        for sample,lower,upper in ((12000,F(1,4)-F(1,16000),F(11,40)+F(1,16000)),
                                   (4000,-F(1,4)-F(1,16000),-F(9,40)+F(1,16000))):
            result=align_events([self.visual()],[self.audio(sample)])
            self.assertEqual(result.status,'proposed')
            c=result.candidates[0]
            self.assertEqual(c.lower,lower); self.assertEqual(c.upper,upper)
            self.assertEqual(c.offset,(lower+upper)/2)

    def test_competing_claps_remain_ambiguous(self):
        result=align_events([self.visual()],[self.audio(4000),self.audio(12000)])
        self.assertEqual(result.status,'ambiguous')
        self.assertEqual(len(result.candidates),2)

    def test_missing_evidence_and_long_timing_bracket_abstain(self):
        self.assertEqual(align_events([], [self.audio(4000)]).status,'unmatched')
        wide=VisualClosure(F(0),F(1),24,(10,10,200,100),.8)
        self.assertEqual(align_events([wide],[self.audio(4000)]).status,'ambiguous')

    def test_resource_limit_fails_without_silent_truncation(self):
        with self.assertRaisesRegex(ValueError,'candidate limit'):
            align_events([self.visual()]*40,[self.audio(4000)]*40)

    def test_incomplete_audio_never_makes_a_unique_proposal(self):
        from dataclasses import replace
        unfinished=replace(self.audio(15041),complete=False)
        for audio in ([unfinished],[self.audio(4000),unfinished]):
            result=align_events([self.visual()],audio)
            self.assertEqual(result.status,'ambiguous')
            self.assertEqual(len(result.candidates),len(audio))
            self.assertTrue(any('incomplete' in warning for warning in result.warnings))
