"""Conservative upright, high-contrast hinged-slate geometry prototype."""
from dataclasses import dataclass
from fractions import Fraction
import math
import cv2
import numpy as np

from .slate_types import VisualClosure


@dataclass(frozen=True)
class SlatePose:
    box: tuple[int,int,int,int]
    angle: float
    score: float


def _stripe_score(values):
    low,high=np.percentile(values,[10,90])
    if high-low < 90:
        return 0.
    binary=values>(low+high)/2
    transitions=int(np.count_nonzero(binary[1:] != binary[:-1]))
    if not 6 <= transitions <= 24 or not .2 <= binary.mean() <= .8:
        return 0.
    return float(min(transitions/10,1)*(high-low)/255)


def _line_stripes(gray, line, width):
    x1,y1,x2,y2=line
    dx,dy=x2-x1,y2-y1
    length=math.hypot(dx,dy)
    t=np.linspace(.08,.92,160)
    best=0.
    for distance in (-.025*width,-.015*width,.015*width,.025*width):
        xs=np.rint(x1+t*dx-distance*dy/length).astype(int)
        ys=np.rint(y1+t*dy+distance*dx/length).astype(int)
        if xs.min()<0 or ys.min()<0 or xs.max()>=gray.shape[1] or ys.max()>=gray.shape[0]:
            continue
        best=max(best,_stripe_score(gray[ys,xs]))
    return best


def observe_slate(gray) -> SlatePose | None:
    if gray.ndim != 2 or gray.dtype != np.uint8:
        raise ValueError('Slate geometry requires uint8 grayscale frames')
    _,mask=cv2.threshold(gray,180,255,cv2.THRESH_BINARY)
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    boxes=[]
    for contour in contours:
        x,y,w,h=cv2.boundingRect(contour)
        fill=cv2.contourArea(contour)/(w*h)
        if w>=70 and .3<=h/w<=.85 and fill>.65 and w*h<gray.size*.65:
            boxes.append((x,y,w,h))
    if len(boxes)>8:
        return None
    poses=[]
    edges=cv2.Canny(gray,20,60)
    for x,y,w,h in boxes:
        rows=[]
        left,right=x+int(.05*w),x+int(.95*w)
        for row in range(max(0,y-int(.08*w)),min(gray.shape[0],y+int(.18*w))):
            if _stripe_score(gray[row,left:right])>.5:
                rows.append(row)
        if len(rows)<3:
            continue
        fixed_y=rows[-1]-2
        top=max(0,fixed_y-int(.7*w))
        bottom=max(top+1,int(fixed_y-.05*w))
        region=edges[top:bottom,max(0,x-int(.05*w)):min(gray.shape[1],x+int(1.05*w))]
        lines=cv2.HoughLinesP(region,1,np.pi/360,threshold=max(20,w//8),
                              minLineLength=int(.6*w),maxLineGap=int(.15*w))
        if lines is None:
            continue
        options=[]
        for entry in lines[:,0]:
            x1,y1,x2,y2=map(int,entry)
            x1+=max(0,x-int(.05*w)); x2+=max(0,x-int(.05*w)); y1+=top; y2+=top
            if x1>x2:
                x1,y1,x2,y2=x2,y2,x1,y1
            angle=abs(math.degrees(math.atan2(y2-y1,x2-x1)))
            if angle>50 or max(y1,y2)>fixed_y-.05*w:
                continue
            hinged=((abs(x1-x)<w*.18 and .04*w<fixed_y-y1<.23*w) or
                    (abs(x2-(x+w))<w*.18 and .04*w<fixed_y-y2<.23*w))
            if not hinged:
                continue
            stripes=_line_stripes(gray,(x1,y1,x2,y2),w)
            if stripes>.5:
                options.append((angle,stripes,math.hypot(x2-x1,y2-y1)))
        if options:
            angle,score,_=max(options,key=lambda o:(o[0]>5,o[2],o[1]))
            poses.append(SlatePose((x,y,w,h),angle,score))
    # Multiple plausible slates in one frame require an ROI, not a silent choice.
    return poses[0] if len(poses)==1 else None


def _iou(a,b):
    ax,ay,aw,ah=a; bx,by,bw,bh=b
    area=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
    return area/(aw*ah+bw*bh-area)


class ClosureTracker:
    def __init__(self):
        self.previous=None
        self.previous_time=None
        self.open_count=0
        self.motion_steps=0
        self.motion_reference=None
        self.last_open=None
        self.pending=None

    def reset(self):
        self.previous=None; self.open_count=0; self.last_open=None; self.pending=None
        self.motion_steps=0; self.motion_reference=None

    def update(self,pose: SlatePose | None,time: Fraction,index: int) -> list[VisualClosure]:
        if self.previous_time is not None and time<=self.previous_time:
            raise ValueError('Video timestamps must strictly increase')
        gap=self.previous_time is not None and time-self.previous_time>Fraction(1,4)
        self.previous_time=time
        if pose is None:
            self.reset(); return []
        if gap or (self.previous and (_iou(pose.box,self.previous.box)<.6 or
                   abs(pose.angle-self.previous.angle)>22 or pose.angle>self.previous.angle+4)):
            self.reset()
        result=[]
        if pose.angle>3:
            if self.motion_reference is None:
                self.motion_reference=pose.angle
            elif self.motion_reference-pose.angle>=3:
                self.motion_steps+=1
                self.motion_reference=pose.angle
            self.open_count+=1
            self.last_open=time
            self.pending=None
        elif self.open_count>=3 and self.motion_steps>=2 and self.last_open is not None:
            if self.pending is None:
                self.pending=(time,index,pose)
            else:
                first,frame,closed=self.pending
                result=[VisualClosure(self.last_open,first,frame,closed.box,min(closed.score,pose.score))]
                self.open_count=0; self.last_open=None; self.pending=None
                self.motion_steps=0; self.motion_reference=None
        self.previous=pose
        return result
