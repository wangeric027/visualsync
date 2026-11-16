from fractions import Fraction as F
from pathlib import Path
import sys
import unittest
import numpy as np
import cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.slate_fixtures import render_slate
from visualsync.slate_vision import observe_slate, ClosureTracker

class VisionTests(unittest.TestCase):
    def test_striped_hinged_board_poses(self):
        for angle in (32,24,16,8,0):
            for shift in ((0,0),(-25,10)):
                with self.subTest(angle=angle,shift=shift):
                    pose=observe_slate(render_slate(angle,shift=shift))
                    self.assertIsNotNone(pose)
                    self.assertAlmostEqual(pose.angle,angle,delta=3)

    def test_blank_rectangle_and_unstriped_board_rejected(self):
        rectangle=np.full((320,480),50,dtype=np.uint8)
        cv2.rectangle(rectangle,(100,140),(300,240),230,-1)
        for image in (np.zeros((320,480),np.uint8),rectangle,render_slate(24,stripes=False)):
            self.assertIsNone(observe_slate(image))

    def test_temporal_closure_bracket_uses_observed_times(self):
        tracker=ClosureTracker(); result=[]
        times=[F(0),F(1,10),F(3,20),F(1,5),F(1,4),F(3,10)]
        for i,(angle,time) in enumerate(zip((32,24,16,8,0,0),times)):
            result.extend(tracker.update(observe_slate(render_slate(angle)),time,i))
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].last_open,F(1,5))
        self.assertEqual(result[0].first_closed,F(1,4))
        self.assertEqual(result[0].frame_index,4)

    def test_static_closed_open_only_disappearance_and_abrupt_cut_abstain(self):
        sequences=((0,0,0,0),(32,24,16,8),(32,24,None,0,0),(32,32,0,0),(16,16,16,0,0))
        for sequence in sequences:
            tracker=ClosureTracker(); results=[]
            for i,angle in enumerate(sequence):
                pose=observe_slate(render_slate(angle)) if angle is not None else None
                results.extend(tracker.update(pose,F(i,24),i))
            self.assertEqual(results,[])

    def test_mirrored_scaled_and_softened_clappers_remain_detectable(self):
        transforms=(lambda f:np.fliplr(f).copy(),lambda f:cv2.resize(f,None,fx=.75,fy=.75),
                    lambda f:cv2.GaussianBlur(f,(3,3),.6))
        for transform in transforms:
            tracker=ClosureTracker(); events=[]
            for i,angle in enumerate((32,24,16,8,0,0)):
                pose=observe_slate(transform(render_slate(angle)))
                events.extend(tracker.update(pose,F(i,24),i))
            self.assertEqual(len(events),1)
            self.assertEqual(events[0].first_closed,F(1,6))
