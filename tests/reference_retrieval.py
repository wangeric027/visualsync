# Frozen Milestone E retrieval oracle for numerical/decision parity.
"""Unknown-file retrieval and conservative one-to-one assignment, without labels."""
from copy import deepcopy
from fractions import Fraction
import math
import numpy as np
from visualsync.speech import validate_search
from visualsync.speech_alignment import _intervals


def legacy_coarse_score(visual,audio,max_offset=30):
    validate_search(max_offset); visual.validate(); audio.validate()
    if visual.signature!=audio.signature or visual.values.shape[1]!=audio.values.shape[1]:
        raise ValueError('Incompatible retrieval features')
    intervals=_intervals(visual)
    empty={'distance':None,'offset':None,'coverage':0.}
    if len(intervals)<3 or len(audio.times)<25: return empty
    starts=[]; pooled=[]
    for i,t in enumerate(audio.times[:-24]):
        if t%5: continue
        end=i+25
        if (audio.times[end-1]-t==24 and np.all(audio.groups[i:end]==audio.groups[i])
            and np.all(audio.quality[i:end]>=.5)):
            starts.append(t); pooled.append(audio.values[i:end].mean(axis=0))
    if not starts: return empty
    starts=np.asarray(starts); pooled=np.asarray(pooled)
    vtimes=np.array([visual.times[r[0]] for r in intervals])
    values=np.array([visual.values[r].mean(axis=0) for r in intervals])
    minimum=max(3,math.ceil(.6*len(intervals))); best=None
    limit=int(max_offset*25)
    for shift in range(-limit,limit+1,5):
        target=vtimes+shift
        right=np.minimum(np.searchsorted(starts,target),len(starts)-1)
        left=np.maximum(right-1,0)
        idx=np.where(abs(starts[left]-target)<abs(starts[right]-target),left,right)
        valid=abs(starts[idx]-target)<=2
        if valid.sum()<minimum: continue
        score=float(np.linalg.norm(values[valid]-pooled[idx[valid]],axis=1).mean())
        if best is None or score<best['distance']:
            best={'distance':score,'offset':str(Fraction(shift,25)),'coverage':float(valid.mean())}
    return best or empty
