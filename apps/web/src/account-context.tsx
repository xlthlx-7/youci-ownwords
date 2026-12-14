import {createContext,useContext,useMemo} from 'react';
export interface Account {id:string;username:string;is_admin:boolean;active:boolean;daily_limit:number;legacy_data?:boolean}
export interface AuthState {enabled:boolean;user:Account|null;usage?:{remaining:number|null;used:number;limit:number;unlimited?:boolean};logout:()=>Promise<void>;refresh:()=>void}
export const AccountContext=createContext<AuthState>({enabled:false,user:null,logout:async()=>{},refresh:()=>{}});
export function useAccount(){return useContext(AccountContext)}
export function scopedStorage(owner:string,kind:'local'|'session'='local'){
 const prefix=owner?'ownwords:user:'+owner+':':'';
 const native=()=>kind==='local'?window.localStorage:window.sessionStorage;
 return {keys:(match:string)=>Object.keys(native()).filter(k=>k.startsWith(prefix+match)).map(k=>k.slice(prefix.length)),
 getItem:(key:string)=>native().getItem(prefix+key),setItem:(key:string,value:string)=>native().setItem(prefix+key,value),removeItem:(key:string)=>native().removeItem(prefix+key)};
}
export function useAccountStorage(kind:'local'|'session'='local'){
 const account=useAccount(),owner=account.enabled?account.user?.id||'anonymous':'';
 return useMemo(()=>scopedStorage(owner,kind),[owner,kind]);
}
export function migrateLegacyDrafts(user:Account){
 if(!user.legacy_data)return;
 for(const kind of ['local','session'] as const){try{
  const raw=kind==='local'?window.localStorage:window.sessionStorage,prefix='ownwords:user:'+user.id+':';
  if(raw.getItem(prefix+'migration-done'))continue;
  for(const key of Object.keys(raw))if(key.startsWith('ownwords:')&&!key.startsWith('ownwords:user:'))raw.setItem(prefix+key,raw.getItem(key)||'');
  raw.setItem(prefix+'migration-done','1');
 }catch{/* Disabled storage must not block login. */}}
}
