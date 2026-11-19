"""Unknown-file retrieval and conservative one-to-one assignment, without labels."""
from copy import deepcopy
from fractions import Fraction
import math
import numpy as np
from .speech import validate_search
from .speech_alignment import _intervals


class RetrievalFeatures:
    """Compact means only; no full feature sequence retained."""
    def __init__(self,times,values,signature,kind):
        self.times=times; self.values=values; self.signature=signature; self.kind=kind


def prepare_retrieval(sequence,kind):
    sequence.validate()
    if kind=='video':
        rows=_intervals(sequence)
    elif kind=='audio':
        rows=[]
        for i,t in enumerate(sequence.times[:-24]):
            if t%5: continue
            end=i+25
            if (sequence.times[end-1]-t==24 and np.all(sequence.groups[i:end]==sequence.groups[i])
                and np.all(sequence.quality[i:end]>=.5)):
                rows.append(np.arange(i,end))
    else:
        raise ValueError('Retrieval kind must be video or audio')
    times=np.asarray([sequence.times[r[0]] for r in rows],dtype=np.int64)
    values=np.asarray([sequence.values[r].mean(axis=0) for r in rows],dtype=sequence.values.dtype)
    return RetrievalFeatures(times,values.reshape(-1,sequence.values.shape[1]),sequence.signature,kind)


def coarse_score(visual,audio,max_offset=30):
    validate_search(max_offset)
    if not isinstance(visual,RetrievalFeatures): visual=prepare_retrieval(visual,'video')
    if not isinstance(audio,RetrievalFeatures): audio=prepare_retrieval(audio,'audio')
    if (visual.signature!=audio.signature or visual.values.shape[1]!=audio.values.shape[1]
        or visual.kind!='video' or audio.kind!='audio'):
        raise ValueError('Incompatible retrieval features')
    empty={'distance':None,'offset':None,'coverage':0.}
    if len(visual.times)<3 or not len(audio.times): return empty
    starts=audio.times; pooled=audio.values; vtimes=visual.times; values=visual.values
    minimum=max(3,math.ceil(.6*len(vtimes))); best=None
    limit=int(max_offset*25)
    # Only remove shifts with zero possible temporal overlap. Preserve the original
    # step-grid phase even when max_offset does not land on a 200 ms boundary.
    lower=max(-limit,int(starts[0]-vtimes[-1]-2))
    upper=min(limit,int(starts[-1]-vtimes[0]+2))
    lower += (-limit-lower)%5
    for shift in range(lower,upper+1,5):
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


def shortlist(rows,top_k=5):
    if type(top_k) is not int or not 1<=top_k<=20:
        raise ValueError('top-k must be an integer from 1 to 20')
    selected=[]
    for video in sorted({r['video_id'] for r in rows}):
        candidates=[r for r in rows if r['video_id']==video and r['distance'] is not None]
        if any(not math.isfinite(r['distance']) or r['distance']<0 for r in candidates):
            raise ValueError('Invalid retrieval score')
        candidates.sort(key=lambda r:(r['distance'],r['audio_id']))
        if not candidates: continue
        cutoff=candidates[min(top_k,len(candidates))-1]['distance']+.5
        keep=[r for r in candidates if r['distance']<=cutoff]
        if len(keep)>20:
            raise ValueError('Retrieval tie limit exceeded (20 candidates per video); split the collection')
        selected.extend(keep)
    return selected


def combine_evidence(speech,slate=None):
    result=deepcopy(speech)
    result['speech']=deepcopy(speech)
    result['slate']=deepcopy(slate)
    result.setdefault('warnings',[])
    if slate and slate.get('candidates') and speech.get('candidates'):
        offset=Fraction(speech['candidates'][0]['offset'])
        consistent=[c for c in slate['candidates'] if Fraction(c['lower'])-Fraction(1,10)<=offset<=Fraction(c['upper'])+Fraction(1,10)]
        result['slate_consistent_alternatives']=len(consistent)
        if slate['status']=='proposed' and not consistent and speech['status']=='proposed':
            result['status']='ambiguous'
            result['warnings'].append('Speech and slate timing disagree')
    return result


def resolve_matches(video_ids,audio_ids,evidence,locked=(),rejected=()):
    from scipy.optimize import linear_sum_assignment
    videos=sorted(video_ids); audios=sorted(audio_ids); rejected=set(rejected)
    if len(set(videos))!=len(videos) or len(set(audios))!=len(audios):
        raise ValueError('Duplicate assignment asset IDs')
    used_v=set(); used_a=set()
    for p in locked:
        v,a=p['video_id'],p['audio_id']
        if v not in videos or a not in audios or v in used_v or a in used_a:
            raise ValueError('Approved pairs must reference unique video/audio assets')
        Fraction(p['offset']); used_v.add(v); used_a.add(a)
    free_v=[v for v in videos if v not in used_v]; free_a=[a for a in audios if a not in used_a]
    matrix=np.full((len(free_v),len(free_a)+len(free_v)),-1e9)
    matrix[:,len(free_a):]=0.
    lookup={}; scores={}
    for e in evidence:
        v,a=e['video_id'],e['audio_id']; pair=(v,a)
        if v not in videos or a not in audios or pair in lookup:
            raise ValueError('Unknown or duplicate assignment edge')
        lookup[pair]=e
        if not e.get('candidates'): continue
        distance=e['candidates'][0]['mean_distance']
        if not math.isfinite(distance) or distance<0: raise ValueError('Invalid assignment evidence')
        score=12.-distance
        scores[pair]=score
        if e['status']=='proposed' and score>0 and v in free_v and a in free_a and pair not in rejected:
            matrix[free_v.index(v),free_a.index(a)]=score
    def solve(weights):
        if not len(weights): return [],0.
        rows,cols=linear_sum_assignment(weights,maximize=True)
        return list(zip(rows,cols)),float(weights[rows,cols].sum())
    assignment,total=solve(matrix); predictions=[]; decisions=[]
    for row,col in assignment:
        if col>=len(free_a) or matrix[row,col]<=0: continue
        v,a=free_v[row],free_a[col]; score=matrix[row,col]
        alternative=matrix.copy(); alternative[row,col]=-1e9
        _,other=solve(alternative); margin=total-other
        warnings=[]
        if margin<.5: warnings.append('Alternative one-to-one assignment has similar evidence')
        rivals=[p for p,e in lookup.items() if p!=(v,a) and p not in rejected and
                p[0] in free_v and p[1] in free_a and (p[0]==v or p[1]==a) and
                e['status']=='ambiguous' and scores.get(p,-math.inf)>=score-.5]
        if rivals: warnings.append('Unresolved timing alternatives also compete for file identity')
        decisions.append({'video_id':v,'audio_id':a,'global_margin':margin,'warnings':warnings,
                          'status':'ambiguous' if warnings else 'proposed'})
        if not warnings:
            predictions.append({'video_id':v,'audio_id':a,'offset':lookup[(v,a)]['candidates'][0]['offset'],
                                'method':'speech-batch-v1','status':'proposed','confidence':'uncalibrated'})
    matched_v=used_v|{p['video_id'] for p in predictions}; matched_a=used_a|{p['audio_id'] for p in predictions}
    return {'predictions':predictions,'approved':list(locked),'assignment_evidence':decisions,
            'unmatched_videos':[v for v in videos if v not in matched_v],
            'unmatched_audio':[a for a in audios if a not in matched_a],
            'confidence':'uncalibrated'}
