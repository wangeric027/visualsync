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


def create_slate_fixture(directory):
    import json
    from pathlib import Path
    import subprocess
    import wave
    from .media import fingerprint
    directory=Path(directory).resolve()
    directory.mkdir(parents=True,exist_ok=False)
    assets=[]
    for name,pulses,offset in (('positive',(.75,),'1/4'),('negative',(.25,),'-1/4'),
                                ('ambiguous',(.75,1.3),'1/4')):
        video=directory/f'{name}.mkv'
        angles=[32]*9+[24,16,8]+[0]*36
        frames=[render_slate(angle,shift=(15,5) if name=='negative' else (0,0)) for angle in angles]
        subprocess.run(['ffmpeg','-v','error','-nostdin','-n','-f','rawvideo','-pix_fmt','gray',
                        '-s','480x320','-framerate','24','-i','pipe:0','-an','-c:v','ffv1',str(video)],
                       input=b''.join(frame.tobytes() for frame in frames),capture_output=True,check=True,timeout=60)
        audio=directory/f'{name}.wav'
        samples=np.zeros((32000,2),dtype='<i2')
        for time in pulses:
            start=round(time*16000)
            samples[start:start+8,1]=np.array([24000,21000,18000,15000,12000,9000,6000,3000],dtype='<i2')
        with wave.open(str(audio),'wb') as output:
            output.setparams((2,2,16000,0,'NONE','not compressed')); output.writeframes(samples.tobytes())
        for kind,path in (('video',video),('audio',audio)):
            assets.append({'id':f'{name}-{kind}','kind':kind,'path':path.name,'sha256':fingerprint(path)})
    names=('positive','negative','ambiguous')
    data={'schema_version':1,'name':'synthetic-hinged-slates-v1','assets':assets,
          'slate_pairs':[{'video_id':f'{name}-video','audio_id':f'{name}-audio','channel':1} for name in names],
          'ground_truth':[{'video_id':f'{name}-video','audio_id':f'{name}-audio','offset':offset}
                          for name,offset in zip(names,('1/4','-1/4','1/4'))]}
    manifest=directory/'manifest.json'; manifest.write_text(json.dumps(data,indent=2)+'\n')
    return manifest
