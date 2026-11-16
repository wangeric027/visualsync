"""Known-pair SyncNet distance search. Scores are evidence, never probabilities."""
from dataclasses import dataclass
from fractions import Fraction
import math
import numpy as np


@dataclass
class FeatureSequence:
    # Integer ticks on the model's 25 Hz grid, relative to each source origin.
    times: np.ndarray
    values: np.ndarray
    groups: np.ndarray
    quality: np.ndarray
    signature: str

    def validate(self):
        n=len(self.times)
        if (self.times.ndim!=1 or self.times.dtype.kind not in 'iu' or
            self.values.ndim!=2 or len(self.values)!=n or
            self.groups.shape!=(n,) or self.quality.shape!=(n,) or
            not np.isfinite(self.values).all() or not np.isfinite(self.quality).all() or
            np.any(self.quality<0) or np.any(self.quality>1) or
            np.any(self.times<0) or np.any(np.diff(self.times)<=0) or not self.signature):
            raise ValueError('Invalid timestamped speech features')


def _intervals(sequence):
    """Nonoverlapping 1 s intervals, never bridging a missing frame/face track."""
    n=len(sequence.times); intervals=[]; i=0
    while i+25<=n:
        end=i+25
        if (sequence.times[end-1]-sequence.times[i]==24 and
            np.all(sequence.groups[i:end]==sequence.groups[i]) and
            np.mean(sequence.quality[i:end])>=.5):
            intervals.append(np.arange(i,end)); i=end
        else:
            i+=1
    # Spread support through the take; no single burst can dominate acceptance.
    if len(intervals)>12:
        intervals=[intervals[i] for i in np.linspace(0,len(intervals)-1,12).astype(int)]
    return intervals


def align_speech(visual: FeatureSequence, audio: FeatureSequence, max_offset=30):
    if isinstance(max_offset,bool) or not math.isfinite(max_offset) or not 0<max_offset<=300:
        raise ValueError('Search bound must be finite, greater than zero and at most 300 seconds')
    visual.validate(); audio.validate()
    if visual.signature!=audio.signature or visual.values.shape[1]!=audio.values.shape[1]:
        raise ValueError('Speech encoder configurations are incompatible')
    result={'status':'unmatched','confidence':'uncalibrated','candidates':[], 'warnings':[],
            'search_seconds':float(max_offset),'resolution_seconds':'1/25',
            'thresholds':{'min_intervals':3,'min_prominence':1.5,'min_margin':.5,
                          'max_distance':12.,'min_agreement':.75}}
    intervals=_intervals(visual)
    result['eligible_visual_intervals']=len(intervals)
    if len(intervals)<3 or not len(audio.times):
        result['warnings'].append('Insufficient continuous visible/audio speech evidence')
        return result
    limit=int(math.floor(max_offset*25)); minimum=max(3,math.ceil(len(intervals)*.6))

    def scores(shift, coarse=False):
        out=[]
        for rows in intervals:
            times=visual.times[rows]+shift
            idx=np.searchsorted(audio.times,times)
            valid=idx<len(audio.times)
            idx=np.minimum(idx,len(audio.times)-1)
            valid &= (audio.times[idx]==times)&(audio.quality[idx]>=.5)
            if not valid.all() or not np.all(audio.groups[idx]==audio.groups[idx[0]]):
                out.append(np.nan); continue
            v=visual.values[rows]; a=audio.values[idx]
            if coarse:
                v=v.reshape(5,5,-1).mean(axis=1); a=a.reshape(5,5,-1).mean(axis=1)
            out.append(float(np.linalg.norm(v-a,axis=1).mean()))
        return np.array(out)

    coarse_offsets=list(range(-limit,limit+1,5))
    if limit not in coarse_offsets: coarse_offsets.append(limit)
    coarse={s:scores(s,True) for s in coarse_offsets}
    def aggregate(values):
        return float(np.nanmean(values)) if np.isfinite(values).sum()>=minimum else math.inf
    # Include global and per-interval coarse minima so contradictory intervals survive.
    seeds=set()
    ranked=sorted(coarse,key=lambda s:aggregate(coarse[s]))
    for s in ranked:
        if math.isfinite(aggregate(coarse[s])) and all(abs(s-t)>=10 for t in seeds):
            seeds.add(s)
        if len(seeds)>=8: break
    for i in range(len(intervals)):
        available=[s for s in coarse if np.isfinite(coarse[s][i])]
        if available: seeds.add(min(available,key=lambda s:coarse[s][i]))
    fine={s:scores(s) for seed in seeds for s in range(max(-limit,seed-5),min(limit,seed+5)+1)}
    ranked=sorted(fine,key=lambda s:aggregate(fine[s]))
    peaks=[]
    for s in ranked:
        if math.isfinite(aggregate(fine[s])) and all(abs(s-t)>=5 for t in peaks):
            peaks.append(s)
        if len(peaks)>=8: break
    if not peaks:
        result['warnings'].append('Insufficient overlapping speech inside the search range')
        return result
    # Evaluate coarse grid at native feature resolution for a comparable baseline.
    baseline=[]
    for s in coarse_offsets:
        distances=scores(s)
        if np.isfinite(distances).sum()>=3:
            baseline.append(float(np.nanmean(distances)))
    median=float(np.median(baseline)) if baseline else aggregate(fine[peaks[0]])
    votes=[]
    for i in range(len(intervals)):
        available=[s for s in fine if np.isfinite(fine[s][i])]
        votes.append(min(available,key=lambda s:fine[s][i]) if available else None)
    for s in peaks:
        values=fine[s]; support=int(np.isfinite(values).sum())
        agreement=sum(np.isfinite(values[i]) and v is not None and abs(v-s)<=2
                      for i,v in enumerate(votes))/support
        result['candidates'].append({'offset':str(Fraction(s,25)), 'mean_distance':aggregate(values),
            'prominence':median-aggregate(values),'supporting_intervals':support,
            'interval_agreement':agreement,'overlap_fraction':support/len(intervals),
            'interval_distances':[float(v) if np.isfinite(v) else None for v in values]})
    best=result['candidates'][0]
    margin=(result['candidates'][1]['mean_distance']-best['mean_distance']) if len(peaks)>1 else None
    result['candidate_margin']=margin
    result['intervals']=[{'video_start':str(Fraction(int(visual.times[r[0]]),25)),
                         'best_offset':str(Fraction(v,25)) if v is not None else None}
                        for r,v in zip(intervals,votes)]
    if abs(peaks[0])>=limit-1:
        result['warnings'].append('Best candidate reaches search boundary; widen search')
    if best['prominence']<1.5 or best['mean_distance']>12:
        result['warnings'].append('Weak cross-modal similarity')
    if margin is None or margin<.5:
        result['warnings'].append('Competing offset alternatives are not separated')
    if best['interval_agreement']<.75:
        result['warnings'].append('Independent intervals disagree; possible repeated dialogue, identity change or drift')
    result['status']='ambiguous' if result['warnings'] else 'proposed'
    return result
