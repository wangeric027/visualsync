"""Isolated source-PTS decoding with bounded image memory and explicit limits."""
from dataclasses import dataclass
from fractions import Fraction
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
from time import monotonic
import numpy as np

from .slate_vision import observe_slate, ClosureTracker

HEADER=struct.Struct('>qiiii')


@dataclass(frozen=True)
class DecodedFrame:
    index: int
    time: Fraction
    image: np.ndarray


from .slate_types import validate_roi


def _read(pipe,size,deadline,allow_eof=False):
    chunks=[]; remaining=size
    while remaining:
        wait=deadline-monotonic()
        if wait<=0 or not select.select([pipe],[],[],wait)[0]:
            raise ValueError('Video scan time limit exceeded')
        chunk=os.read(pipe.fileno(),remaining)
        if not chunk:
            if allow_eof and remaining==size:
                return None
            raise ValueError('Video decoder returned an incomplete frame')
        chunks.append(chunk); remaining-=len(chunk)
    return b''.join(chunks)


def decoder_command(path, pixel_format):
    worker = ['--decode'] if getattr(sys, 'frozen', False) else [str(Path(__file__).with_name('_slate_decode.py'))]
    return [sys.executable, *worker, str(Path(path).resolve()), pixel_format]


def iter_video_frames(path: Path, roi=None, max_frames=300000, pixel_format="gray", timeout=300):
    validate_roi(roi)
    if type(max_frames) is not int or max_frames<=0:
        raise ValueError('Video frame limit must be a positive integer')
    if pixel_format not in ("gray", "bgr24") or not 0 < timeout <= 7200:
        raise ValueError("Invalid video decode configuration")
    channels = 3 if pixel_format == "bgr24" else 1
    deadline=monotonic()+timeout
    with tempfile.TemporaryFile() as errors:
        process=subprocess.Popen(decoder_command(path, pixel_format),
                                 stdout=subprocess.PIPE,stderr=errors,bufsize=0)
        try:
            origin=None; previous=None; index=0
            while header:=_read(process.stdout,HEADER.size,deadline,allow_eof=True):
                if index>=max_frames:
                    raise ValueError('Video frame limit exceeded; analysis was not truncated into a result')
                pts,num,den,width,height=HEADER.unpack(header)
                if not 0<width<=640 or not 0<height<=640 or num<=0 or den<=0:
                    raise ValueError('Invalid video decoder frame metadata')
                payload=_read(process.stdout,width*height*channels,deadline)
                timestamp=pts*Fraction(num,den)
                if origin is None:
                    origin=timestamp
                timestamp-=origin
                if previous is not None and timestamp<=previous:
                    raise ValueError('Decoded video timestamps must strictly increase')
                previous=timestamp
                gray=np.frombuffer(payload,np.uint8).reshape((height,width,3) if channels==3 else (height,width))
                if roi is not None:
                    x,y,w,h=roi
                    gray=gray[round(y*height):round((y+h)*height),round(x*width):round((x+w)*width)]
                    if gray.size==0:
                        raise ValueError('ROI contains no decoded pixels')
                yield DecodedFrame(index,timestamp,gray)
                index+=1
            result=process.wait(timeout=max(.1,deadline-monotonic()))
            if result!=0 or errors.tell():
                errors.seek(0)
                raise ValueError('Unable to decode video: '+errors.read(2048).decode(errors='replace'))
            if origin is None:
                raise ValueError('Video contains no decodable frames')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()


def detect_closures(path: Path, roi=None):
    tracker=ClosureTracker(); events=[]
    for frame in iter_video_frames(path,roi):
        events.extend(tracker.update(observe_slate(frame.image),frame.time,frame.index))
        if len(events)>64:
            raise ValueError('Visual closure limit exceeded; narrow the input')
    return events
