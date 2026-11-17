from pathlib import Path
from fractions import Fraction
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.speech_alignment import FeatureSequence
from visualsync.batch_matching import coarse_score, shortlist, combine_evidence, resolve_matches


def features(values,start=0):
    n=len(values)
    return FeatureSequence(np.arange(n,dtype=np.int64)+start,np.array(values,np.float32),
                           np.zeros(n,np.int64),np.ones(n,np.float32),'test')


def edge(v,a,d=4,status='proposed',offset='1/5'):
    return {'video_id':v,'audio_id':a,'status':status,'candidates':[{'offset':offset,'mean_distance':d}],
            'warnings':[],'confidence':'uncalibrated'}


class BatchMatchingTests(unittest.TestCase):
    def test_coarse_retrieval_ranks_true_speech_without_names(self):
        rng=np.random.default_rng(18); x=rng.normal(size=(200,64))
        v=features(x,50)
        for shift in (-13,18):
            true=coarse_score(v,features(x,50+shift),3)
            wrong=coarse_score(v,features(rng.normal(size=(200,64)),50),3)
            self.assertLess(true['distance'],wrong['distance'])
            self.assertLessEqual(abs(Fraction(true['offset'])-Fraction(shift,25)),Fraction(1,5))
        self.assertIsNone(coarse_score(features(x[:10]),features(x),3)['distance'])

    def test_shortlist_retains_cutoff_ties_and_reports_limits(self):
        rows=[{'video_id':'v','audio_id':a,'distance':d} for a,d in [('c',2.4),('a',2.),('b',2.2),('d',7.)]]
        self.assertEqual({r['audio_id'] for r in shortlist(rows,1)}, {'a','b','c'})
        with self.assertRaises(ValueError): shortlist(rows,0)
        with self.assertRaisesRegex(ValueError,'limit'):
            shortlist([{'video_id':'v','audio_id':str(i),'distance':1.} for i in range(21)],5)

    def test_optimal_assignment_is_not_greedy_and_missing_files_stay_unmatched(self):
        evidence=[edge('v1','a1',4),edge('v1','a2',5),edge('v2','a1',5)]
        result=resolve_matches(['v1','v2','extra'],['a1','a2','unrelated'],evidence)
        self.assertEqual({(p['video_id'],p['audio_id']) for p in result['predictions']},{('v1','a2'),('v2','a1')})
        self.assertEqual(result['unmatched_videos'],['extra'])
        self.assertEqual(result['unmatched_audio'],['unrelated'])

    def test_repeated_ties_and_uniformly_weak_evidence_never_force_matches(self):
        for evidence in ([edge('v','a'),edge('v','b')], [edge('v','a',13)], [edge('v','a',2,'ambiguous')]):
            self.assertEqual(resolve_matches(['v'],['a','b'],evidence)['predictions'],[])
        swap=[edge(v,a) for v in ('v1','v2') for a in ('a1','a2')]
        self.assertEqual(resolve_matches(['v1','v2'],['a1','a2'],swap)['predictions'],[])

    def test_ambiguous_timing_rival_blocks_identity_certainty(self):
        result=resolve_matches(['v'],['a','b'],[edge('v','a',4),edge('v','b',4.2,'ambiguous')])
        self.assertFalse(result['predictions'])

    def test_approved_lock_and_rejection_are_respected(self):
        locked=[{'video_id':'v1','audio_id':'a1','offset':'-1/2'}]
        result=resolve_matches(['v1','v2'],['a1','a2'],[edge('v1','a2',1),edge('v2','a1',1),edge('v2','a2',2)],locked=locked)
        self.assertEqual(result['approved'],locked)
        self.assertEqual([(p['video_id'],p['audio_id']) for p in result['predictions']],[('v2','a2')])
        result=resolve_matches(['v'],['a'],[edge('v','a')],rejected={('v','a')})
        self.assertFalse(result['predictions'])
        with self.assertRaises(ValueError): resolve_matches(['v'],['a','b'],[],locked=[{'video_id':'v','audio_id':'a','offset':'0'},{'video_id':'v','audio_id':'b','offset':'0'}])

    def test_slate_can_veto_or_corroborate_but_not_establish_identity(self):
        speech=edge('v','a',offset='1/4')
        slate={'status':'proposed','candidates':[{'offset':'1/4','lower':'1/5','upper':'3/10'}]}
        self.assertEqual(combine_evidence(speech,slate)['status'],'proposed')
        bad={'status':'proposed','candidates':[{'offset':'2','lower':'19/10','upper':'21/10'}]}
        self.assertEqual(combine_evidence(speech,bad)['status'],'ambiguous')
        missing={'status':'unmatched','candidates':[],'warnings':[]}
        self.assertNotEqual(combine_evidence(missing,slate)['status'],'proposed')

    def test_invalid_edges_do_not_silently_overwrite(self):
        with self.assertRaises(ValueError): resolve_matches(['v'],['a'],[edge('wrong','a')])
        with self.assertRaises(ValueError): resolve_matches(['v'],['a'],[edge('v','a'),edge('v','a')])
        with self.assertRaises(ValueError): resolve_matches(['v'],['a'],[edge('v','a',float('nan'))])
