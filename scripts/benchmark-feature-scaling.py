"""Developer-only synthetic scaling comparison against the frozen Milestone E oracle."""
import argparse,json,resource,time,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"packages/sync-core/src"))
import numpy as np
from visualsync.performance import rss_bytes
p=argparse.ArgumentParser();p.add_argument('mode',choices=['audio-old','audio-new','retrieval']);p.add_argument('seconds',type=int); a=p.parse_args()
if not 1<=a.seconds<=1800: p.error('seconds must be between 1 and 1800')
if a.mode in ('audio-old','audio-new'):
    samples=np.empty(a.seconds*16000,dtype=np.int16)
    for start in range(0,len(samples),160000):
        stop=min(len(samples),start+160000)
        samples[start:stop]=(np.sin(np.arange(start,stop)*.123)*20000).astype(np.int16)
    start=time.perf_counter()
    if a.mode=='audio-old':
        import python_speech_features
        mfcc=python_speech_features.mfcc(samples,16000).T
        count=max(0,min((mfcc.shape[1]-20)//4+1,(len(samples)-3200)//640+1))
        checksum=sum(float(mfcc[:,i*4:i*4+20].sum()) for i in range(count))
    else:
        from visualsync.speech_features import mfcc_windows
        count=0; checksum=0.
        for _,window in mfcc_windows(samples): count+=1; checksum+=float(window.sum())
    print(json.dumps(dict(mode=a.mode,seconds=a.seconds,elapsed=time.perf_counter()-start,peak_rss_bytes=rss_bytes(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),windows=count,checksum=checksum)))
else:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
    from reference_retrieval import legacy_coarse_score
    from visualsync.batch_matching import coarse_score,prepare_retrieval
    from visualsync.speech_alignment import FeatureSequence
    rng=np.random.default_rng(81); n=a.seconds*25
    def make(shift):
        return FeatureSequence(np.arange(n,dtype=np.int64)+shift,rng.normal(size=(n,64)).astype(np.float32),np.zeros(n,np.int64),np.ones(n,np.float32),'test')
    videos=[make(i) for i in range(20)]; audios=[make(i) for i in range(20)]
    start=time.perf_counter(); old=[legacy_coarse_score(v,b,30) for v in videos for b in audios]; oldtime=time.perf_counter()-start
    start=time.perf_counter(); vd=[prepare_retrieval(v,'video') for v in videos]; new=[]
    for b in audios:
        ad=prepare_retrieval(b,'audio'); new.extend(coarse_score(v,ad,30) for v in vd)
    newtime=time.perf_counter()-start
    # New traversal is audio-major; transpose to compare complete outputs.
    reordered=[new[j*20+i] for i in range(20) for j in range(20)]
    print(json.dumps(dict(mode='retrieval',duration_seconds=a.seconds,video_count=20,audio_count=20,old_seconds=oldtime,new_seconds=newtime,exact_parity=old==reordered)))
