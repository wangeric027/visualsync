"""External WAV speech features and versioned local feature persistence."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import os
import subprocess
import tempfile
import wave
import zipfile
import numpy as np
from .media import validate_wave_container, fingerprint
from .speech_alignment import FeatureSequence


def read_audio(path,channel):
    validate_wave_container(path)
    try:
        with wave.open(str(path),'rb') as source:
            rate=source.getframerate(); frames=source.getnframes()
            if source.getsampwidth() not in (2,3,4) or source.getcomptype()!='NONE':
                raise ValueError('SpeechSync requires integer PCM16/24/32 WAV')
            if type(channel) is not int or not 0<=channel<source.getnchannels():
                raise ValueError('Analysis channel outside WAV channel range')
            if frames/rate>1800 or rate>192000:
                raise ValueError('SpeechSync audio limit: 1800 seconds, 192 kHz')
    except (wave.Error,EOFError) as exc:
        raise ValueError('SpeechSync requires a valid integer PCM WAV') from exc
    decoded=subprocess.run(['ffmpeg','-v','error','-protocol_whitelist','file','-i',str(Path(path).resolve()),
        '-map','0:a:0','-vn','-af',f'pan=mono|c0=c{channel}','-ar','16000','-acodec','pcm_s16le','-f','s16le','pipe:1'],
        capture_output=True,timeout=300,check=True)
    if decoded.stderr or len(decoded.stdout)>1800*16000*2 or len(decoded.stdout)%2:
        raise ValueError('Invalid or oversized decoded speech audio')
    samples=np.frombuffer(decoded.stdout,dtype='<i2')
    if abs(len(samples)-frames*16000/rate)>2:
        raise ValueError('Decoded WAV duration differs from source sample count')
    return samples,{'source_sample_rate':rate,'source_frames':frames,'analysis_sample_rate':16000,
                    'channel':channel,'time_origin':'first WAV sample',
                    'sample_mapping':'analysis_sample * source_sample_rate / 16000'}


def speech_mask(samples):
    import webrtcvad
    vad=webrtcvad.Vad(2); mask=np.zeros(len(samples),dtype=bool)
    for i in range(0,len(samples)-479,480):
        if vad.is_speech(samples[i:i+480].astype('<i2').tobytes(),16000):
            mask[max(0,i-1600):min(len(samples),i+480+1600)]=True
    return mask


def mfcc_windows(samples,block_ticks=256):
    """Upstream 25/10 ms MFCC windows with bounded FFT scratch and global pre-emphasis.

    Each tick starts four MFCC frames later. Blocks overlap the final 16 frames;
    the first pre-emphasized sample uses its actual predecessor, never a reset.
    Only the final block may use the upstream zero-padding rule.
    """
    import python_speech_features
    if type(block_ticks) is not int or not 1<=block_ticks<=1024:
        raise ValueError('MFCC block size must be between 1 and 1024 ticks')
    n=len(samples)
    frames=1 if n<=400 else 1+(n-400+159)//160
    count=max(0,min((frames-20)//4+1,(n-3200)//640+1))
    for first in range(0,count,block_ticks):
        ticks=min(block_ticks,count-first); start=first*640
        stop=min(n,start+((ticks-1)*4+19)*160+400)
        raw=samples[start:stop].astype(np.float64)
        emphasized=np.empty_like(raw)
        emphasized[0]=raw[0]-(.97*float(samples[start-1]) if start else 0.)
        emphasized[1:]=raw[1:]-.97*raw[:-1]
        coefficients=python_speech_features.mfcc(emphasized,16000,preemph=0).T
        for local in range(ticks):
            yield first+local,coefficients[:,local*4:local*4+20]


def audio_features(path,channel,bundle,encoder):
    samples,meta=read_audio(path,channel); mask=speech_mask(samples)
    times=[]; qualities=[]; values=[]; pending=[]; pending_info=[]
    def flush():
        if pending:
            values.extend(encoder.audio(np.stack(pending)))
            for t,q in pending_info: times.append(t); qualities.append(q)
            pending.clear(); pending_info.clear()
    for tick,window in mfcc_windows(samples):
        start=tick*640; quality=float(mask[start:start+3200].mean())
        if quality<.5: continue
        pending.append(window[None].astype(np.float32)); pending_info.append((tick,quality))
        if len(pending)==32: flush()
    flush()
    changes=np.diff(np.r_[False,mask,False].astype(np.int8))
    meta['speech_intervals']=[{'start_sample':int(a),'end_sample':int(b),'sample_rate':16000}
                             for a,b in zip(np.flatnonzero(changes==1),np.flatnonzero(changes==-1))]
    meta['feature_source_samples']=[str(Fraction(t*640*meta['source_sample_rate'],16000)) for t in times]
    return FeatureSequence(np.asarray(times,np.int64),np.asarray(values,np.float32).reshape(-1,1024),
                           np.zeros(len(times),np.int64),np.asarray(qualities,np.float32),bundle.signature),meta


def cache_key(source_hash,signature,channel=None):
    return hashlib.sha256(json.dumps([source_hash,signature,channel],separators=(',',':')).encode()).hexdigest()


def _digest(features,meta):
    h=hashlib.sha256(json.dumps(meta,sort_keys=True,separators=(',',':')).encode())
    h.update(features.signature.encode())
    for array in (features.times,features.values,features.groups,features.quality):
        h.update(str(array.dtype).encode()); h.update(str(array.shape).encode()); h.update(array.tobytes())
    return h.hexdigest()


def save_features(path,features,meta):
    features.validate(); path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
            temporary=Path(out.name)
            np.savez_compressed(out,times=features.times,values=features.values,groups=features.groups,
                quality=features.quality,signature=features.signature,metadata=json.dumps(meta),
                digest=_digest(features,meta))
        os.link(temporary,path)
    finally:
        if temporary is not None: temporary.unlink(missing_ok=True)


def load_features(path,key,signature):
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist())>512*1024*1024:
                raise ValueError('Feature cache exceeds size limit')
        with np.load(path,allow_pickle=False) as data:
            features=FeatureSequence(data['times'],data['values'],data['groups'],data['quality'],str(data['signature']))
            meta=json.loads(str(data['metadata'])); digest=str(data['digest'])
        features.validate()
        if meta.get('key')!=key or features.signature!=signature or _digest(features,meta)!=digest:
            raise ValueError('Feature cache identity or integrity mismatch')
        return features,meta
    except (OSError,KeyError,TypeError,ValueError,zipfile.BadZipFile) as exc:
        raise ValueError(f'Invalid feature cache: {path}: {exc}') from exc


def extract_features(video,audio,channel,bundle,cache=None):
    from .speech_models import SyncNetEncoder
    from .speech_video import visual_features
    encoder=None; results=[]; evidence={}
    for kind,path,ch in [('video',Path(video),None),('audio',Path(audio),channel)]:
        source_hash=fingerprint(path); key=cache_key(source_hash,bundle.signature,ch)
        target=Path(cache)/f'{key}.npz' if cache is not None else None
        if target is not None and target.exists():
            features,meta=load_features(target,key,bundle.signature); hit=True
        else:
            if encoder is None: encoder=SyncNetEncoder(bundle)
            features,meta=(visual_features(path,bundle,encoder) if kind=='video' else audio_features(path,ch,bundle,encoder))
            meta.update({'key':key,'source_sha256':source_hash})
            if fingerprint(path)!=source_hash: raise ValueError('Source changed during feature extraction')
            if target is not None: save_features(target,features,meta)
            hit=False
        results.append(features); evidence[kind]={**meta,'cache_hit':hit,'feature_count':len(features.times)}
    return *results,evidence
