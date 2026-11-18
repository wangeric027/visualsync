import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {connect,request,chooseFolder,chooseExport} from './api';
import {type Asset,type Connection,type Preview,type State,type Job,seconds,filename,clock} from './types';
import './style.css';

const empty:State={project:null,job:null,run:null,runs:[],decisions:[],exports:[]};
function App(){
  const [connection,setConnection]=useState<Connection|null>(null),[state,setState]=useState<State>(empty);
  const [dismissedJob,setDismissedJob]=useState('');
  const [error,setError]=useState(''),[notice,setNotice]=useState(''),[working,setWorking]=useState(false);
  const [dialog,setDialog]=useState<'new'|'open'|null>(null),[folders,setFolders]=useState({directory:'',videos:'',audio:'',models:''});
  const [videoId,setVideoId]=useState(''),[audioId,setAudioId]=useState(''),[offset,setOffset]=useState('0');
  const [preview,setPreview]=useState<Preview|null>(null),[time,setTime]=useState(0),[destination,setDestination]=useState('');
  const [search,setSearch]=useState(''),[channel,setChannel]=useState('0'),[maxOffset,setMaxOffset]=useState('30'),[slate,setSlate]=useState(false);
  const selectedSources=useRef<{video?:Asset;audio?:Asset}>({});
  const drafts=useRef(new Map<string,string>()),saves=useRef<Promise<void>>(Promise.resolve());
  const draftKey=(v:Asset|undefined,a:Asset|undefined)=>`${v?.path}:${v?.sha256}:${a?.path}:${a?.sha256}`;
  const player=useRef<HTMLVideoElement>(null),timer=useRef<ReturnType<typeof setTimeout>|null>(null),revision=useRef(0);
  const busy=working||state.job?.status==='running';
  const videos=state.run?.assets.filter(a=>a.kind==='video')??[],audios=state.run?.assets.filter(a=>a.kind==='audio')??[];
  const video=videos.find(a=>a.id===videoId),audio=audios.find(a=>a.id===audioId);
  const decision=state.decisions.find(d=>d.video_path===video?.path&&d.audio_path===audio?.path);
  const evidence=state.run?.pair_evidence.find(p=>p.video_id===videoId&&p.audio_id===audioId);
  const validOffset=offset.trim()!==''&&Number.isFinite(Number(offset))&&Math.abs(Number(offset))<=1800000;
  const matchingOffset=decision&&Math.abs(seconds(decision.offset)*1000-Number(offset))<.00001;
  const approved=decision?.status==='approved'&&matchingOffset&&decision.video_sha256===video?.sha256&&decision.audio_sha256===audio?.sha256;
  const metadata=state.inventory?.find(a=>a.path===audio?.path)?.metadata;
  const status=decision&&matchingOffset?decision.status:'draft';
  const pair=()=>({run_id:state.run?.run_id,video_id:videoId,audio_id:audioId,offset:String(Number(offset)/1000)});
  const call=<T,>(path:string,data?:unknown)=>request<T>(connection!,path,data);
  async function refresh(){const next=await call<State>('/state');setState(next);return next}
  function fail(e:unknown){setError(e instanceof Error?e.message:String(e))}
  function clearTimer(){if(timer.current)clearTimeout(timer.current);timer.current=null}
  useEffect(()=>{let active=true;connect().then(async c=>{const s=await request<State>(c,'/state');if(active){setConnection(c);setState(s)}}).catch(fail);return()=>{active=false;clearTimer()}},[]);
  useEffect(()=>{if(!connection)return;const id=setInterval(()=>{request<State>(connection,'/state').then(setState).catch(fail)},1000);return()=>clearInterval(id)},[connection]);
  useEffect(()=>{const selected=videos.find(v=>v.path===selectedSources.current.video?.path)??videos[0];if(selected)selectVideo(selected);else selectPair(undefined,undefined);},[state.run?.run_id]);
  function selectPair(v:Asset|undefined,a:Asset|undefined){
    selectedSources.current={video:v,audio:a};
    clearTimer();revision.current++;setVideoId(v?.id??'');setAudioId(a?.id??'');setPreview(null);setTime(0);setNotice(n=>n.endsWith('files imported')?n:'');
    const saved=state.decisions.find(d=>d.video_path===v?.path&&d.video_sha256===v?.sha256&&d.audio_path===a?.path&&d.audio_sha256===a?.sha256);
    const proposed=state.run?.predictions.find(p=>p.video_id===v?.id&&p.audio_id===a?.id);
    const candidate=state.run?.pair_evidence.find(p=>p.video_id===v?.id&&p.audio_id===a?.id);
    const value=saved?.offset??proposed?.offset??candidate?.offset??candidate?.candidates?.[0]?.offset??'0';
    setOffset(drafts.current.get(draftKey(v,a))??String(seconds(value)*1000));
  }
  function selectVideo(v:Asset){
    const valid=state.decisions.filter(d=>d.video_path===v.path&&d.video_sha256===v.sha256&&audios.some(a=>a.path===d.audio_path&&a.sha256===d.audio_sha256));
    const saved=valid.find(d=>d.status==='approved')??valid.find(d=>d.status==='draft');
    const proposed=state.run?.predictions.find(p=>p.video_id===v.id);
    const previous=selectedSources.current;
    const previousAudio=previous.video?.path===v.path&&previous.video.sha256===v.sha256?audios.find(a=>a.path===previous.audio?.path&&a.sha256===previous.audio?.sha256):undefined;
    selectPair(v,audios.find(a=>a.path===saved?.audio_path)??audios.find(a=>a.id===proposed?.audio_id)??previousAudio??audios[0]);
  }
  function save(status:'draft'|'approved'|'rejected',value=offset):Promise<void>{
    clearTimer();setError('');const current=revision.current;
    const payload={...pair(),offset:String(Number(value)/1000),status};
    const pending=saves.current.then(async()=>{
      try{await call('/review',payload);await refresh();
        if(current===revision.current)setNotice(status==='approved'?'Approval saved':status==='draft'?'Draft saved':'Pair rejected');
      }catch(e){fail(e)}
    });
    saves.current=pending;return pending;
  }
  function edit(value:string){
    setOffset(value);setPreview(null);setNotice('Saving adjustment…');
    drafts.current.set(draftKey(video,audio),value);
    if(value.trim()&&Number.isFinite(Number(value))&&Math.abs(Number(value))<=1800000)void save('draft',value);
  }
  async function job(kind:string,data:unknown={}):Promise<Job|undefined>{
    setWorking(true);setError('');setNotice('');clearTimer();
    try{
      await saves.current;
      const started=await call<Job>('/jobs/'+kind,data);setState(s=>({...s,job:started}));
      for(;;){await new Promise(r=>setTimeout(r,250));const next=await refresh();if(next.job?.id!==started.id)throw new Error('Operation changed; refresh the project');
        if(next.job.status!=='running'){if(next.job.status==='failed')throw new Error(next.job.error||'Operation failed');return next.job}}
    }catch(e){fail(e)}finally{setWorking(false)}
  }
  async function prepare(){const current=revision.current;const done=await job('preview',pair());if(done&&current===revision.current){setPreview(done.result);setNotice('Preview ready')}}
  async function exportPair(){const done=await job('export',{...pair(),output:destination});if(done)setNotice('Export verified')}
  async function openProject(){
    setError('');setWorking(true);
    try{await saves.current;drafts.current.clear();const next=await call<State>('/project',dialog==='open'?{directory:folders.directory}:folders);setState(next);selectPair(undefined,undefined);setDialog(null);setWorking(false);
      if(dialog==='new'){const done=await job('import');if(done)setNotice(`${done.result.asset_count} files imported`)}}
    catch(e){fail(e);setWorking(false)}
  }
  async function pick(key:keyof typeof folders){try{const value=await chooseFolder();if(value)setFolders(f=>({...f,[key]:value}))}catch(e){fail(e)}}
  async function changeModels(){try{const models=await chooseFolder();if(models){await call('/settings',{models});await refresh()}}catch(e){fail(e)}}
  const decisionIsCurrent=(d:State['decisions'][number])=>videos.some(v=>v.path===d.video_path&&v.sha256===d.video_sha256)&&audios.some(a=>a.path===d.audio_path&&a.sha256===d.audio_sha256);
  const visibleError=error||(state.job?.status==='failed'&&state.job.id!==dismissedJob?`${state.job.kind[0].toUpperCase()+state.job.kind.slice(1)} failed: ${state.job.error}`:state.startup_error??'');
  const pairDecision=(v:Asset|undefined,a:Asset|undefined)=>state.decisions.find(d=>d.video_path===v?.path&&d.audio_path===a?.path&&decisionIsCurrent(d));
  const activePredictions=(state.run?.predictions??[]).filter(p=>{const d=pairDecision(videos.find(v=>v.id===p.video_id),audios.find(a=>a.id===p.audio_id));return d?.status!=='rejected'&&d?.status!=='approved'});
  const unmatchedAudio=audios.filter(a=>!activePredictions.some(p=>p.audio_id===a.id)&&!state.decisions.some(d=>d.audio_path===a.path&&d.status==='approved'&&decisionIsCurrent(d)));
  function takeInfo(v:Asset){
    const proposed=state.run?.predictions.find(p=>p.video_id===v.id);
    const saved=state.decisions.find(d=>d.video_path===v.path&&d.status==='approved'&&decisionIsCurrent(d));
    const reviewed=state.decisions.find(d=>d.video_path===v.path&&decisionIsCurrent(d));
    const candidate=audios.find(a=>a.path===saved?.audio_path)??audios.find(a=>a.id===proposed?.audio_id)??audios.find(a=>a.path===reviewed?.audio_path);
    const d=pairDecision(v,candidate);
    const status=d?d.status[0].toUpperCase()+d.status.slice(1):proposed?'Proposed match':'Unmatched';
    const duration=(path:string|undefined)=>{const duration=state.inventory?.find(a=>a.path===path)?.metadata.duration;return duration?`${seconds(duration).toFixed(2)} s`:'—'};
    return {candidate,status,offset:d?.offset??proposed?.offset,videoDuration:duration(v.path),audioDuration:duration(candidate?.path),
      method:proposed?'Speech · Uncalibrated':d?'Manual review':'',alternatives:state.run?.pair_evidence.filter(p=>p.video_id===v.id&&p.audio_id!==candidate?.id).length??0};
  }
  const approvedCount=state.decisions.filter(d=>d.status==='approved'&&videos.some(v=>v.path===d.video_path&&v.sha256===d.video_sha256)&&audios.some(a=>a.path===d.audio_path&&a.sha256===d.audio_sha256)).length;
  return <div className="app-shell">
    <aside className="sidebar"><div className="brand"><span className="brand-mark"><i/><i/><i/></span>VisualSync<span className="alpha">α</span></div>
      <div className="side-label">WORKSPACE</div><div className="nav-active"><span>▤</span> Review & export</div>
      <div className="sidebar-project"><span className="side-label">CURRENT PROJECT</span><strong>{state.project?filename(state.project.directory):'No project open'}</strong><p>{state.project?'Saved locally on this Mac':'Bring picture and production sound together.'}</p></div>
      <div className="sidebar-actions"><button disabled={busy||!connection} onClick={()=>{setFolders({directory:'',videos:'',audio:'',models:''});setDialog('new')}}>＋ New project</button><button disabled={busy||!connection} onClick={()=>setDialog('open')}>Open project</button></div>
      <div className="side-bottom"><span className="offline-dot"/> Offline workspace<p>Your media stays on your computer.</p><small>Milestone E · Experimental matching</small></div>
    </aside>
    <main><header><div><div className="eyebrow">PICTURE + PRODUCTION SOUND</div><h1>{state.project?filename(state.project.directory):'Every take. In sync.'}</h1><p>Find the match. Check the moment. Keep the original picture.</p></div><span className="local-badge">◉ Local processing</span></header>
      {visibleError&&<div role="alert" className="alert"><span>{visibleError}</span><button aria-label="Dismiss error" onClick={()=>{setError('');setDismissedJob(state.job?.id??'')}}>×</button></div>}
      <div aria-live="polite" className="notification">{busy?<><span className="spinner"/>{state.job?.kind==='analyze'?'Analyzing picture and sound':state.job?.kind==='export'?'Exporting and validating':state.job?.kind==='preview'?'Preparing synchronized preview':'Working'}… {state.progress?.extraction?.length?`${state.progress.extraction.length} files processed`:''}</>:notice}</div>
      {!state.project?<section className="welcome"><div className="film-symbol">▥<span>∿</span></div><h2>A clear path from takes to finished clips.</h2><p>Add a folder of videos and a folder of WAV recordings.<br/>Review every match before exporting synchronized originals.</p><button className="primary" disabled={!connection} onClick={()=>setDialog('new')}>New project</button><div className="welcome-steps"><span><b>01</b> Import folders</span><span><b>02</b> Review alignment</span><span><b>03</b> Approve & export</span></div></section>:<>
      <section className="summary"><div><b>{videos.length}</b><span>Video takes</span></div><div><b>{audios.length}</b><span>Audio recordings</span></div><div><b>{activePredictions.length}</b><span>Proposed matches</span></div><div><b className="mint">{approvedCount}</b><span>Approved pairs</span></div><div className="batch-actions"><button disabled={busy} onClick={async()=>{const done=await job('import');if(done)setNotice(`${done.result.asset_count} files imported`)}}>Refresh folders</button><button className="primary" disabled={busy||!videos.length||!audios.length} onClick={()=>void job('analyze',{channel:Number(channel),max_offset:Number(maxOffset),with_slate:slate})}>Analyze batch <span>↗</span></button></div></section>
      <details className="settings"><summary>Folders & analysis settings <span>All processing stays local</span></summary><div className="settings-grid"><div><label>Video folder</label><p>{state.project.videos}</p><label>Audio folder</label><p>{state.project.audio}</p></div><div><label>Speech models</label><p>{state.project.models}</p><button disabled={busy} onClick={()=>void changeModels()}>Choose models folder</button> <button disabled={busy} onClick={async()=>{if(await job('verify-models'))setNotice('Speech models verified')}}>Verify models</button></div><div className="settings-controls"><label>Analysis audio channel <input type="number" min="0" max="31" value={channel} onChange={e=>setChannel(e.target.value)}/></label><label>Search range (seconds)<input type="number" min="1" max="300" value={maxOffset} onChange={e=>setMaxOffset(e.target.value)}/></label><label className="checkbox"><input type="checkbox" checked={slate} onChange={e=>setSlate(e.target.checked)}/> Include visible slate evidence</label></div></div><p className="hint">Matching accuracy is not yet validated on production footage. Ambiguous takes stay unmatched for your review.</p></details>
      {state.run?.asset_errors?.map((e,i)=><div className="alert" key={i}>{e.asset_id}: {e.error}</div>)}
      {state.run?.decision_warnings?.map((e,i)=><div className="alert" key={i}>{e.reason}</div>)}
      <section className="review-workspace"><div className="take-list"><div className="panel-heading"><h2>Video takes</h2><span>{videos.length}</span></div><input aria-label="Find a take" placeholder="Find a take…" value={search} onChange={e=>setSearch(e.target.value)}/><div className="takes">{videos.filter(v=>filename(v.path).toLowerCase().includes(search.toLowerCase())).map((v,index)=>{const info=takeInfo(v);return <button key={v.id} className={'take '+(v.id===videoId?'selected':'')} disabled={busy} onClick={()=>selectVideo(v)}><span className="take-thumb">{v.thumbnail&&<img alt="" src={connection!.url+v.thumbnail}/>}<span>{String(index+1).padStart(2,'0')}</span><small>▸</small></span><span className="take-info"><strong>{filename(v.path)}</strong><small className={info.status==='Approved'?'mint':''}>{info.status}</small>{info.candidate&&<><small className="candidate-name" title={info.candidate.path}>{filename(info.candidate.path)}</small><small>{info.offset?`${Number((seconds(info.offset)*1000).toFixed(3))} ms`:'—'} · {info.alternatives} alternatives</small><small>{info.method}</small></>}<small>V {info.videoDuration}{info.candidate?` · A ${info.audioDuration}`:''}</small></span></button>})}{!videos.length&&<p className="empty-list">Import folders to see your takes here.</p>}</div><div className="list-footer">Original files stay untouched.</div></div>
      <div className="review-main"><div className="panel-heading"><div><span className="eyebrow">SELECTED TAKE</span><h2>{video?filename(video.path):'Choose a video take'}</h2></div>{video&&<span className={'status '+status}>{status[0].toUpperCase()+status.slice(1)}</span>}</div>
        <div className="preview-stage">{preview?<video ref={player} controls preload="auto" src={connection!.url+preview.media} onTimeUpdate={e=>setTime(e.currentTarget.currentTime)} onError={()=>setError('Preview could not play. Prepare it again to regenerate the temporary file.')}/>:<div className="preview-empty"><span>▷</span><strong>Review picture and sound together</strong><p>Select an audio recording, set the offset,<br/>then prepare a synchronized preview.</p></div>}</div>
        <div className="timeline"><div className="timeline-title"><span>ALIGNED AUDIO</span><span>{clock(time)} <em>/ {clock(preview?.duration??0)}</em></span></div><svg aria-label="Aligned audio waveform" role="img" viewBox="0 0 800 64" preserveAspectRatio="none">{preview?.waveform.map((p,i)=><line key={i} x1={i*800/preview.waveform.length} x2={i*800/preview.waveform.length} y1={32-p*28} y2={32+p*28} stroke="currentColor" strokeWidth="1.4"/>)}{preview&&evidence?.slate?.visual_events?.map((event,i)=>{const x=seconds(event.first_closed)/preview.duration*800;return <g data-evidence="slate" key={'slate'+i}><title>Slate closure at {clock(seconds(event.first_closed))}</title><path d={`M${x-4} 1 L${x+4} 1 L${x} 9 Z`} fill="#f0ac87"/></g>})}{preview&&(evidence?.intervals??evidence?.speech?.intervals??[]).map((interval,i)=>{const x=seconds(interval.video_start??interval.video_time??0)/preview.duration*800;return <g key={'e'+i}><title>Speech evidence at {clock(seconds(interval.video_start??interval.video_time??0))}</title><line x1={x} x2={x} y1="0" y2="9" stroke="#e9c78f"/></g>})}<line x1="0" x2="800" y1="32" y2="32" stroke="currentColor" opacity=".2"/>{preview&&<line x1={time/preview.duration*800} x2={time/preview.duration*800} y1="0" y2="64" stroke="white"/>}</svg><input aria-label="Shared time ruler" type="range" min="0" max={preview?.duration??1} step="0.001" value={time} disabled={!preview} onChange={e=>{const t=Number(e.target.value);setTime(t);if(player.current)player.current.currentTime=t}}/><div className="ruler-labels">{[0,1,2,3,4].map(i=><span key={i}>{clock((preview?.duration??0)*i/4)}</span>)}</div></div>
        <div className="preview-note">{preview?.notice??'Preview is generated locally. Exports preserve original encoded picture and PCM channels.'}</div>
        <div className="evidence"><h3>Match evidence <span>Uncalibrated</span></h3>{evidence?<><p>{evidence.method||'Speech alignment'} · {evidence.status||'Candidate'}{evidence.reason?' · '+evidence.reason:''}</p><div className="candidate-times">{(evidence.candidates??evidence.speech?.candidates??[]).slice(0,6).map((c,i)=><button disabled={busy} key={i} onClick={()=>edit(String(seconds(c.offset)*1000))}>{(seconds(c.offset)*1000).toFixed(0)} ms</button>)}</div><details><summary>View source evidence</summary><pre>{JSON.stringify(evidence,null,2)}</pre></details></>:<p>No automatic evidence for this pair. Use the preview to make a manual review.</p>}</div>
      </div>
      <aside className="inspector"><div className="panel-heading"><h2>Alignment</h2><span>02</span></div><label htmlFor="external-audio">External audio</label><select id="external-audio" value={audioId} disabled={busy||!video} onChange={e=>selectPair(video,audios.find(a=>a.id===e.target.value))}><option value="">Choose a recording</option>{audios.map(a=><option key={a.id} value={a.id}>{filename(a.path)}</option>)}</select><p className="audio-meta">{metadata?`${seconds(metadata.duration).toFixed(2)} s · ${metadata.streams.find(s=>s.codec_type==='audio')?.channels??'?'} channels`:'WAV production recording'}</p>
        <label htmlFor="offset">Offset in milliseconds</label><div className="offset-field"><input id="offset" type="number" step="1" value={offset} disabled={busy||!audio} onChange={e=>edit(e.target.value)}/><span>ms</span></div><div className="nudge"><button disabled={busy||!audio} onClick={()=>edit(String(Number(offset)-40))}>−40</button><button disabled={busy||!audio} onClick={()=>edit(String(Number(offset)-1))}>−1</button><button disabled={busy||!audio} onClick={()=>edit(String(Number(offset)+1))}>+1</button><button disabled={busy||!audio} onClick={()=>edit(String(Number(offset)+40))}>+40</button></div><p className="hint">Positive trims the start of the recording. Negative adds silence before it. Adjustments save automatically.</p>
        <button className="preview-button" disabled={busy||!video||!audio||!validOffset} onClick={()=>void prepare()}>▷ Prepare preview</button><div className="decision-actions"><button className="primary" disabled={busy||!video||!audio||!validOffset} onClick={()=>void save('approved')}>Approve pair</button><button disabled={busy||!audio} onClick={()=>void save('rejected')}>Reject pair</button>{decision?.status==='rejected'&&<button onClick={()=>void save('draft')} disabled={busy}>Return to review</button>}</div>
        <div className="export-panel"><span className="eyebrow">03 / DELIVER</span><h3>Export synchronized clip</h3><p>Original picture. Full PCM audio.<br/>Validated before the file is delivered.</p><label htmlFor="destination">Export destination</label><div className="path-picker"><input id="destination" placeholder="Choose a new .mov or .mkv file" value={destination} onChange={e=>setDestination(e.target.value)}/><button aria-label="Choose export destination" disabled={busy} onClick={async()=>{try{const value=await chooseExport(filename(video?.path??'clip').replace(/\.[^.]+$/,'')+'-synced.mov');if(value)setDestination(value)}catch(e){fail(e)}}}>…</button></div><button className="export-button" disabled={busy||!approved||!destination} onClick={()=>void exportPair()}>Export approved pair</button><small>{approved?'Approval saved for this offset.':'Approve this pair and offset to export.'}</small></div>
      </aside></section>
      {state.decisions.some(d=>d.status==='approved')&&<details className="saved-approvals"><summary>Saved approvals · manage or release</summary>{state.decisions.filter(d=>d.status==='approved').map((d,i)=><div key={i}><span>{filename(d.video_path)} → {filename(d.audio_path)} <small>{decisionIsCurrent(d)?'Approved':'Source changed or outside current collection'}</small></span><button disabled={busy} onClick={async()=>{try{await call('/release',{video_path:d.video_path,audio_path:d.audio_path});await refresh();setNotice('Approval released')}catch(e){fail(e)}}}>Release approval</button></div>)}</details>}
      <section className="bottom-panels"><div><h3>Unmatched audio <span>{unmatchedAudio.length}</span></h3><p>{unmatchedAudio.map(a=>filename(a.path)).join(' · ')||'Every recording has a proposed or approved match.'}</p></div><div><h3>Verified exports <span>{state.exports.length}</span></h3>{state.exports.length?state.exports.slice(-3).map((e,i)=><p key={i} title={e.output}>✓ {filename(e.output)}</p>):<p>Approved exports and their validation manifests appear here.</p>}</div></section>
      </>}
      <footer>VisualSync <span>Human-reviewed alignment. Original media preserved.</span><span>v0.5 alpha</span></footer>
    </main>
    {dialog&&<div className="modal-backdrop"><section role="dialog" aria-modal="true" aria-labelledby="dialog-title" className="modal"><div className="panel-heading"><h2 id="dialog-title">{dialog==='new'?'New project':'Open project'}</h2><button aria-label="Close dialog" disabled={busy} onClick={()=>setDialog(null)}>×</button></div><p>{dialog==='new'?'Choose an empty project folder and your source folders. Video and audio filenames do not need to match.':'Choose the folder containing your saved VisualSync project.'}</p>{(dialog==='new'?['directory','videos','audio','models']:['directory']).map(key=>{const k=key as keyof typeof folders;const label={directory:'Project folder',videos:'Video folder',audio:'Audio folder',models:'Speech models folder'}[k];return <div key={k}><label htmlFor={'folder-'+k}>{label}</label><div className="path-picker"><input id={'folder-'+k} value={folders[k]} onChange={e=>setFolders({...folders,[k]:e.target.value})}/><button aria-label={'Choose '+label.toLowerCase()} onClick={()=>void pick(k)}>Browse</button></div></div>})}<p className="hint">Models are needed for automatic matching. You can import and review manually before adding them.</p><button className="primary" disabled={busy||!folders.directory||(dialog==='new'&&(!folders.videos||!folders.audio))} onClick={()=>void openProject()}>{dialog==='new'?'Create and import':'Open saved project'}</button></section></div>}
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>);
