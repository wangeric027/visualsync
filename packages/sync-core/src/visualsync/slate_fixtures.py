"""Procedural striped slate images; no third-party media or model weights."""
import math
import cv2
import numpy as np


def render_slate(angle, shift=(0,0), stripes=True):
    image=np.full((320,480),50,np.uint8)
    x,y=100+shift[0],140+shift[1]
    width,height,bar=200,100,12
    cv2.rectangle(image,(x-2,y-2),(x+width+2,y+height+2),15,-1)
    cv2.rectangle(image,(x,y),(x+width,y+height),235,-1)
    cv2.putText(image,'SCENE 12  TAKE 3',(x+12,y+48),cv2.FONT_HERSHEY_SIMPLEX,.45,25,1)
    cv2.line(image,(x+10,y+65),(x+width-10,y+65),30,1)
    for i in range(10):
        color=235 if stripes and i%2 else 15
        cv2.rectangle(image,(x+i*20,y-bar),(x+(i+1)*20,y-1),color,-1)
    theta=math.radians(angle)
    direction=np.array([math.cos(theta),-math.sin(theta)])
    normal=np.array([-math.sin(theta),-math.cos(theta)])
    hinge=np.array([x,y-bar],float)
    polygon=np.array([hinge,hinge+width*direction,hinge+width*direction+bar*normal,hinge+bar*normal],np.int32)
    cv2.fillConvexPoly(image,polygon,15)
    for i in range(10):
        if stripes and i%2:
            a=hinge+(i*20+1)*direction+normal
            b=hinge+((i+1)*20-1)*direction+normal
            cv2.fillConvexPoly(image,np.array([a,b,b+(bar-2)*normal,a+(bar-2)*normal],np.int32),235)
    return image
