"""Bounded collection analysis. Known-pair hints and labels are deliberately unused."""
from pathlib import Path
import tempfile
from time import perf_counter

from .media import fingerprint
from .speech import validate_search
from .speech_models import ModelBundle, SyncNetEncoder, require_speech
from .speech_features import cache_key, load_features, save_features
from .batch_matching import coarse_score, prepare_retrieval, shortlist, combine_evidence, resolve_matches


def validate_collection(inputs,channel,top_k,max_offset):
    validate_search(max_offset)
    if type(channel) is not int or channel<0: raise ValueError('Channel must be a nonnegative integer')
    if type(top_k) is not int or not 1<=top_k<=20: raise ValueError('top-k must be between 1 and 20')
    assets=inputs.assets
    if not assets or len({a.id for a in assets})!=len(assets) or len({a.path.resolve() for a in assets})!=len(assets):
        raise ValueError('Collection requires nonempty, unique asset IDs and paths')
    if any(a.kind not in ('video','audio') for a in assets): raise ValueError('Invalid collection media kind')
    counts=[sum(a.kind==kind for a in assets) for kind in ('video','audio')]
    if max(counts)>50 or counts[0]*counts[1]>2500:
        raise ValueError('Collection limit exceeded: at most 50 videos and 50 WAVs')


def extract_asset_features(asset,channel,bundle,encoder):
    if asset.kind=='video':
        from .speech_video import visual_features
        return visual_features(asset.path,bundle,encoder)
    from .speech_features import audio_features
    return audio_features(asset.path,channel,bundle,encoder)


def _decisions(inputs,available,decisions):
    by_path={str(a.path.resolve()):a for a in inputs.assets}
    locked=[]; rejected=set(); warnings=[]
    for d in decisions:
        v=by_path.get(d['video_path']); a=by_path.get(d['audio_path'])
        if v is None and a is None: continue
        valid=(v is not None and a is not None and v.id in available and a.id in available and
               v.sha256==d['video_sha256'] and a.sha256==d['audio_sha256'])
        if d['status']=='approved':
            if valid: locked.append({'video_id':v.id,'audio_id':a.id,'offset':d['offset']})
            else: warnings.append({'video_path':d['video_path'],'audio_path':d['audio_path'],
                                   'reason':'Approved source changed, unavailable or outside this collection; explicit review required'})
        elif valid and d['status']=='rejected':
            rejected.add((v.id,a.id))
    return locked,rejected,warnings


def analyze_batch(inputs,models,channel=0,max_offset=30,top_k=5,cache=None,with_slate=False,
                  decisions=(),asset_errors=(),on_progress=None):
    validate_collection(inputs,channel,top_k,max_offset); require_speech()
    bundle=ModelBundle(models); encoder=None
    state={'extraction':[],'asset_errors':list(asset_errors),'pair_evidence':[],
           'retrieval':{'scores':[],'coarse_pairs':0,'refined_pairs':0,'top_k':top_k,'tie_margin':.5,
                        'descriptor_builds':0,'descriptor_feature_loads':0,'temporary_feature_copies':0},
           'model_signature':bundle.signature,'model_sha256':bundle.hashes,'device':'cpu',
           'stages_seconds':{},'predictions':[],'approved':[],'decision_warnings':[]}
    def checkpoint():
        if on_progress is not None: on_progress(state)
    bad={e['asset_id'] for e in asset_errors}; bank={}; slate={}
    with tempfile.TemporaryDirectory(prefix='visualsync-batch-') as temporary:
        started=perf_counter()
        for index,asset in enumerate(inputs.assets):
            if asset.id in bad: continue
            asset_started=perf_counter()
            try:
                if fingerprint(asset.path)!=asset.sha256: raise ValueError('Source checksum changed')
                ch=channel if asset.kind=='audio' else None
                key=cache_key(asset.sha256,bundle.signature,ch)
                cached=Path(cache)/f'{key}.npz' if cache is not None else None
                hit=cached is not None and cached.exists()
                if hit:
                    features,meta=load_features(cached,key,bundle.signature)
                else:
                    if encoder is None: encoder=SyncNetEncoder(bundle)
                    features,meta=extract_asset_features(asset,channel,bundle,encoder)
                    meta.update({'key':key,'source_sha256':asset.sha256})
                features.validate()
                if fingerprint(asset.path)!=asset.sha256: raise ValueError('Source changed during extraction')
                if cached is not None and not hit: save_features(cached,features,meta)
                if cached is not None:
                    working=cached
                else:
                    working=Path(temporary)/f'{index}.npz'
                    save_features(working,features,meta)
                    state['retrieval']['temporary_feature_copies']+=1
                bank[asset.id]=(working,key)
                # Dense arrays and full PTS metadata stay on disk, not in collection RAM.
                state['extraction'].append({'asset_id':asset.id,'feature_count':len(features.times),
                    'cache_hit':hit,'channel':ch,'source_sha256':asset.sha256,
                    'feature_seconds':perf_counter()-asset_started,
                    'time_origin':meta.get('time_origin'),'source_sample_rate':meta.get('source_sample_rate')})
                del features
                if with_slate:
                    try:
                        if asset.kind=='video':
                            from .slate_video import detect_closures
                            slate[asset.id]=detect_closures(asset.path)
                        else:
                            from .slate_audio import detect_transients
                            slate[asset.id]=detect_transients(asset.path,channel)
                    except (ValueError,OSError) as exc:
                        slate[asset.id]=None
                        state['extraction'][-1]['slate_warning']=str(exc)
            except (ValueError,OSError) as exc:
                bank.pop(asset.id,None)
                state['asset_errors'].append({'asset_id':asset.id,'error':str(exc)})
            checkpoint()
        state['stages_seconds']['feature_extraction']=perf_counter()-started
        def load(asset_id):
            path,key=bank[asset_id]
            return load_features(path,key,bundle.signature)
        videos=[a.id for a in inputs.assets if a.kind=='video']; audios=[a.id for a in inputs.assets if a.kind=='audio']
        started=perf_counter()
        # At most 12 pooled windows per video; one audio descriptor at a time.
        # Dense feature arrays are released before the next source is loaded.
        visual_descriptors={}
        for v in sorted(set(videos)&bank.keys()):
            visual,_=load(v)
            visual_descriptors[v]=prepare_retrieval(visual,'video')
            state['retrieval']['descriptor_builds']+=1
            state['retrieval']['descriptor_feature_loads']+=1
            del visual
        for a in sorted(set(audios)&bank.keys()):
            audio,_=load(a)
            descriptor=prepare_retrieval(audio,'audio')
            state['retrieval']['descriptor_builds']+=1
            state['retrieval']['descriptor_feature_loads']+=1
            del audio
            for v,visual in visual_descriptors.items():
                score=coarse_score(visual,descriptor,max_offset)
                state['retrieval']['scores'].append({'video_id':v,'audio_id':a,**score})
                state['retrieval']['coarse_pairs']+=1
            del descriptor
            checkpoint()
        del visual_descriptors
        state['retrieval']['scores'].sort(key=lambda row:(row['video_id'],row['audio_id']))
        candidates=shortlist(state['retrieval']['scores'],top_k)
        selected={(r['video_id'],r['audio_id']) for r in candidates}
        for row in state['retrieval']['scores']: row['selected']=(row['video_id'],row['audio_id']) in selected
        state['retrieval']['pruned_pairs']=sum(r['distance'] is not None and not r['selected'] for r in state['retrieval']['scores'])
        state['stages_seconds']['candidate_retrieval']=perf_counter()-started
        started=perf_counter()
        from .speech_alignment import align_speech
        from .slate import _serialize
        from .slate_alignment import align_events
        for candidate in candidates:
            v,a=candidate['video_id'],candidate['audio_id']
            visual,vmeta=load(v); audio,ameta=load(a)
            try:
                speech=align_speech(visual,audio,max_offset)
                corroboration=None
                if with_slate and slate.get(v) is not None and slate.get(a) is not None:
                    corroboration=_serialize(align_events(slate[v],slate[a]))
                    corroboration['visual_events']=[_serialize(event) for event in slate[v]]
                    corroboration['audio_events']=[_serialize(event) for event in slate[a]]
                record={'video_id':v,'audio_id':a,**combine_evidence(speech,corroboration)}
                # Keep native PTS for the selected supporting windows when available.
                pts=vmeta.get('source_pts',[])
                if pts:
                    mapping=dict(zip(visual.times,pts))
                    for interval in record.get('intervals',[]):
                        from fractions import Fraction
                        interval['video_source_pts']=mapping.get(int(Fraction(interval['video_start'])*25))
                state['pair_evidence'].append(record)
                state['retrieval']['refined_pairs']+=1
            except Exception as exc:
                state['pair_evidence'].append({'video_id':v,'audio_id':a,'status':'failed','error':str(exc),'candidates':[]})
                checkpoint(); raise
            finally:
                del visual,audio
            checkpoint()
        state['stages_seconds']['candidate_refinement']=perf_counter()-started
        started=perf_counter()
        locked,rejected,warnings=_decisions(inputs,bank,decisions)
        result=resolve_matches(videos,audios,state['pair_evidence'],locked,rejected)
        state.update(result); state['decision_warnings']=warnings
        state['stages_seconds']['global_assignment']=perf_counter()-started
        state['status']='partial' if state['asset_errors'] or warnings else 'complete'
        if state['status']=='partial':
            state['predictions']=[]
            state['unmatched_videos']=sorted(set(videos)-{p['video_id'] for p in locked})
            state['unmatched_audio']=sorted(set(audios)-{p['audio_id'] for p in locked})
        checkpoint()
    return state
