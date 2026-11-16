"""Conservative visible-face tracks and SyncNet-compatible face/mouth context."""
from collections import deque
from fractions import Fraction
import math
import cv2
import numpy as np
from .slate_video import iter_video_frames
from .speech_alignment import FeatureSequence


def resample_frames(frames):
    """Nearest source PTS on a 25 Hz grid; gaps >80 ms remain missing."""
    previous=None; tick=0
    for frame in frames:
        if frame.time>1800:
            raise ValueError('SpeechSync video duration limit is 1800 seconds')
        if previous is None:
            previous=frame
        while Fraction(tick,25)<=frame.time:
            target=Fraction(tick,25)
            chosen=min((previous,frame),key=lambda f:abs(f.time-target))
            if abs(chosen.time-target)<=Fraction(1,25):
                # Do not fabricate repeated frames in a missing-source interval.
                if frame.time-previous.time<=Fraction(2,25) or chosen.time==target:
                    yield tick,chosen
            tick+=1
        previous=frame


def _iou(a,b):
    x=max(a[0],b[0]); y=max(a[1],b[1])
    w=max(0,min(a[0]+a[2],b[0]+b[2])-x); h=max(0,min(a[1]+a[3],b[1]+b[3])-y)
    area=w*h
    return area/max(1,a[2]*a[3]+b[2]*b[3]-area)


class FaceTracker:
    def __init__(self):
        self.previous=None; self.tick=None; self.group=0; self.appearance=None

    def update(self,faces,tick,image=None):
        valid=[f for f in faces if np.isfinite(f).all() and f[2]>=24 and f[3]>=24]
        if len(valid)!=1:
            self.previous=None; self.tick=None; self.appearance=None
            return None
        face=valid[0]
        appearance=(cv2.resize(face_crop(image,face),(32,32)).astype(np.float32)
                    if image is not None else None)
        discontinuity=False
        if self.previous is not None:
            # Compare landmarks relative to their boxes, rather than image position.
            current=(face[4:14].reshape(5,2)-face[:2])/face[2:4]
            previous=(self.previous[4:14].reshape(5,2)-self.previous[:2])/self.previous[2:4]
            discontinuity=bool(np.max(np.linalg.norm(current-previous,axis=1))>.25)
            if appearance is not None and self.appearance is not None:
                discontinuity |= bool(np.mean(np.abs(appearance-self.appearance))>25)
        if self.previous is None or tick!=self.tick+1 or _iou(face,self.previous)<.4 or discontinuity:
            self.group+=1
        self.appearance=appearance
        self.previous=face; self.tick=tick
        return self.group,face


def face_crop(image,box):
    x,y,w,h=map(float,box[:4]); size=max(w,h)/2
    pad=math.ceil(size*2)
    padded=np.pad(image,((pad,pad),(pad,pad),(0,0)),constant_values=110)
    cx=x+w/2+pad; cy=y+h/2+pad
    crop=padded[int(cy-size):int(cy+size*1.8),int(cx-size*1.4):int(cx+size*1.4)]
    if not crop.size: raise ValueError('Invalid face crop')
    return cv2.resize(crop,(224,224),interpolation=cv2.INTER_LINEAR)


def visual_features(path,bundle,encoder):
    detector=cv2.FaceDetectorYN.create(str(bundle.yunet),'',(320,320),.9,.3,5000)
    history=deque(maxlen=5); tracker=FaceTracker(); previous_small=None
    times=[]; groups=[]; qualities=[]; values=[]; source_pts=[]; pending=[]
    pending_info=[]; last_group=None; detected=0; sampled=0

    def flush():
        if not pending: return
        values.extend(encoder.visual(np.stack(pending)))
        for tick,group,quality,pts in pending_info:
            times.append(tick); groups.append(group); qualities.append(quality); source_pts.append(pts)
        pending.clear(); pending_info.clear()

    frames=iter_video_frames(path,pixel_format='bgr24',timeout=7200)
    try:
        for tick,frame in resample_frames(frames):
            sampled+=1
            image=frame.image
            small=cv2.resize(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),(32,32)).astype(np.float32)
            if previous_small is not None and np.mean(np.abs(previous_small-small))>40:
                tracker.previous=None
            previous_small=small
            detector.setInputSize((image.shape[1],image.shape[0]))
            _,faces=detector.detect(image)
            track=tracker.update([] if faces is None else faces,tick,image)
            if track is None:
                history.clear(); last_group=None; continue
            group,face=track; detected+=1
            if group!=last_group: history.clear()
            last_group=group
            history.append((tick,face_crop(image,face),frame.time))
            if len(history)!=5: continue
            crops=np.stack([h[1] for h in history])
            # Mouth context motion gate; camera motion can pass, model still must agree.
            motion=float(np.abs(np.diff(crops[:,112:].astype(np.float32),axis=0)).mean())
            quality=1. if motion>=.5 else 0.
            pending.append(crops.transpose(3,0,1,2))
            pending_info.append((history[0][0],group,quality,str(history[0][2])))
            if len(pending)==8: flush()
        flush()
    finally:
        frames.close()
    features=FeatureSequence(np.asarray(times,np.int64),np.asarray(values,np.float32).reshape(-1,1024),
                             np.asarray(groups,np.int64),np.asarray(qualities,np.float32),bundle.signature)
    return features,{'source_pts':source_pts,'sampled_frames':sampled,'single_face_frames':detected,
                     'crop':'224x224 BGR whole-face/mouth context, YuNet box, scale .4',
                     'grid_hz':25,'time_origin':'first decoded video PTS'}
