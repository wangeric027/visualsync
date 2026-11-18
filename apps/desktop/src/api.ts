import {invoke} from '@tauri-apps/api/core';
import type {Connection} from './types';
export async function connect():Promise<Connection>{
  if(window.__TAURI_INTERNALS__)return invoke('connection');
  if(import.meta.env.DEV && window.__VISUALSYNC_CONNECTION__)return window.__VISUALSYNC_CONNECTION__;
  throw new Error('Open VisualSync from the desktop app to connect to its local service.');
}
export async function request<T>(connection:Connection,path:string,data?:unknown):Promise<T>{
  const response=await fetch(connection.url+path,{method:data===undefined?'GET':'POST',headers:{Authorization:`Bearer ${connection.token}`,...(data===undefined?{}:{'Content-Type':'application/json'})},body:data===undefined?undefined:JSON.stringify(data)});
  const result=await response.json();if(!response.ok)throw new Error(result.error||result.detail||'Operation failed');return result;
}
export async function chooseFolder():Promise<string|null>{return window.__TAURI_INTERNALS__?invoke('choose_folder'):null}
export async function chooseExport(name:string):Promise<string|null>{return window.__TAURI_INTERNALS__?invoke('choose_export',{name}):null}
