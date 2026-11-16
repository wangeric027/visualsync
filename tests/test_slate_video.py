from fractions import Fraction as F
from pathlib import Path
import sys
import tempfile
import unittest
import subprocess
import json
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.slate_video import iter_video_frames, detect_closures
from visualsync.slate_fixtures import render_slate


def encode(path,frames,timestamps):
    code = """
import av, sys, json
import numpy as np
from fractions import Fraction as F
path,height,width,times=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),json.loads(sys.argv[4])
frames=np.frombuffer(sys.stdin.buffer.read(),np.uint8).reshape(len(times),height,width)
with av.open(path,'w') as output:
    stream=output.add_stream('ffv1',rate=24)
    stream.width=width; stream.height=height; stream.pix_fmt='gray'
    stream.time_base=F(1,1000); stream.codec_context.time_base=F(1,1000)
    for pixels,pts in zip(frames,times):
        frame=av.VideoFrame.from_ndarray(pixels,format='gray'); frame.pts=pts; frame.time_base=F(1,1000)
        for packet in stream.encode(frame): output.mux(packet)
    for packet in stream.encode(): output.mux(packet)
"""
    subprocess.run([sys.executable,'-c',code,str(path),str(frames[0].shape[0]),
                    str(frames[0].shape[1]),json.dumps(timestamps)],
                   input=b''.join(f.tobytes() for f in frames),check=True,capture_output=True,timeout=30)

class VideoTests(unittest.TestCase):
    def test_nonzero_vfr_pts_are_preserved_and_normalized(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'vfr.mkv'
            encode(path,[np.full((90,160),i*20,np.uint8) for i in range(4)],[10000,10040,10100,10200])
            frames=list(iter_video_frames(path))
            self.assertEqual([f.time for f in frames],[F(0),F(1,25),F(1,10),F(1,5)])
            self.assertEqual([int(f.image[0,0]) for f in frames],[0,20,40,60])

    def test_actual_video_closure_without_supplied_timestamp(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'slate.mkv'
            encode(path,[render_slate(a) for a in (32,24,16,8,0,0,0)],
                   [10000,10040,10100,10160,10200,10240,10280])
            events=detect_closures(path)
            self.assertEqual(len(events),1)
            self.assertEqual(events[0].last_open,F(4,25))
            self.assertEqual(events[0].first_closed,F(1,5))

    def test_limits_invalid_roi_and_corrupt_input_fail(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'a.mkv'
            encode(path,[render_slate(0)]*3,[0,40,80])
            with self.assertRaisesRegex(ValueError,'frame limit'): list(iter_video_frames(path,max_frames=2))
            with self.assertRaises(ValueError): list(iter_video_frames(path,roi=(0,0,2,1)))
            path.write_bytes(b'corrupt')
            with self.assertRaises(ValueError): list(iter_video_frames(path))
