export type Asset={id:string;kind:'video'|'audio';path:string;sha256:string;thumbnail?:string};
export type Evidence={video_id:string;audio_id:string;offset?:string;status?:string;method?:string;reason?:string;candidates?:{offset:string;mean_distance?:number}[];intervals?:{video_start?:string|number;video_time?:string|number}[];speech?:Evidence;slate?:Evidence;visual_events?:{first_closed:string|number}[]};
export type Decision={video_path:string;audio_path:string;video_sha256:string;audio_sha256:string;offset:string;status:'draft'|'approved'|'rejected'};
export type Run={run_id:string;method:string;status:string;assets:Asset[];predictions:Evidence[];pair_evidence:Evidence[];asset_errors?:{asset_id:string;error:string}[];unmatched_videos?:string[];unmatched_audio?:string[];decision_warnings?:{reason:string}[]};
export type Preview={media:string;duration:number;offset:string;effective_offset:string;waveform:number[];notice:string};
export type Job={id:string;kind:string;status:string;error?:string;result?:any};
export type State={startup_error?:string|null;project:null|{directory:string;videos:string;audio:string;models:string};job:Job|null;run:Run|null;runs:{id:string;status:string;error?:string}[];decisions:Decision[];exports:any[];progress?:{extraction?:unknown[];pair_evidence?:unknown[]};inventory?:{path:string;metadata:{duration:string;streams:{codec_type:string;channels?:number;sample_rate?:string}[]}}[]};
export type Connection={url:string;token:string};
declare global {interface Window {__VISUALSYNC_CONNECTION__?:Connection;__TAURI_INTERNALS__?:unknown}}
export const seconds=(s:string|number)=>{if(typeof s==='number')return s;const [n,d]=s.split('/').map(Number);return n/(d??1)};
export const filename=(path:string)=>path.split(/[\\/]/).pop()||path;
export const clock=(n:number)=>`${Math.floor(n/60).toString().padStart(2,'0')}:${(n%60).toFixed(2).padStart(5,'0')}`;
