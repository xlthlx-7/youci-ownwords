import {createContext,useContext,useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import {useAccountStorage} from '../account-context';
import {ApiError} from '../api';
import {reviewApi} from './api';
import type {Source} from './api';

export const TrainingEnabled=createContext(false);
const day=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,10);
const storageKey='ownwords:display-receipts';
type Display={ids:string[];source:Source;key:string;day:string};
type Storage=ReturnType<typeof useAccountStorage>;

// Only opaque link IDs and request keys survive a reload, never the displayed English.
export class DisplayQueue{
 private outstanding=new Map<string,Display>();
 private pending=new Map<string,Promise<void>>();
 private controller?:AbortController;
 private unknown='';
 readonly observers=new Set<()=>void>();
 constructor(private storage?:Storage){
  if(!storage)return;
  this.controller=new AbortController();
  try{
   const saved=JSON.parse(storage.getItem(storageKey)||'[]') as Display[];
   for(const row of saved)if(row.day===day()&&row.key&&Array.isArray(row.ids))this.outstanding.set(row.key,row);
  }catch{this.unknown=day()}
 }
 activate(){if(this.storage&&this.controller?.signal.aborted)this.controller=new AbortController()}
 stop(){this.controller?.abort()}
 unavailable(){this.unknown=day()}
 private persist(){
  try{
   if(this.outstanding.size)this.storage?.setItem(storageKey,JSON.stringify([...this.outstanding.values()]));
   else this.storage?.removeItem(storageKey);
  }catch{/* In-memory retries remain available when the browser denies session storage. */}
 }
 private send(entry:Display){
  const current=this.pending.get(entry.key);
  if(current)return current;
  if(this.controller?.signal.aborted)return Promise.resolve();
  const saving=this.controller
   ?reviewApi.show(entry.ids,entry.source,entry.key,this.controller.signal)
   :reviewApi.show(entry.ids,entry.source,entry.key);
  const wait=saving.then(()=>{
   if(this.controller?.signal.aborted)return;
   this.outstanding.delete(entry.key);this.persist();
  },()=>{/* A rejected transport may still have committed the same request. */})
   .finally(()=>this.pending.delete(entry.key));
  this.pending.set(entry.key,wait);
  return wait;
 }
 show(ids:string[],source:Source){
  for(let i=0;i<ids.length;i+=100){
   const entry={ids:ids.slice(i,i+100),source,key:crypto.randomUUID(),day:day()};
   this.outstanding.set(entry.key,entry);
   this.persist();
   void this.send(entry);
  }
 }
 async flush(){
  for(const check of this.observers)check();
  const today=day();
  for(const entry of this.outstanding.values())if(entry.day!==today)this.outstanding.delete(entry.key);
  this.persist();
  await Promise.all([...this.outstanding.values()].map(e=>this.send(e)));
  if(this.controller?.signal.aborted||this.unknown===today||this.outstanding.size)
   throw new ApiError(0,'EXPOSURE_UNSYNCED','还没确认今天看过的语块。请同步后重试，或选择给词练习。');
 }
}
const fallback=new DisplayQueue();
const Displays=createContext(fallback);
export const flushDisplays=()=>fallback.flush();
export const useDisplayQueue=()=>useContext(Displays);
export function DisplayProvider({children}:{children:ReactNode}){
 const storage=useAccountStorage('session');
 const [queue]=useState(()=>new DisplayQueue(storage));
 useEffect(()=>{queue.activate();return ()=>queue.stop()},[queue]);
 return <Displays.Provider value={queue}>{children}</Displays.Provider>;
}

// A prefetched or hidden target is not a sighting. Recheck still-visible targets at Beijing midnight.
export function VisibleTarget({ids,source,children}:{ids:string[];source:Source;children:ReactNode}){
 const enabled=useContext(TrainingEnabled);
 const queue=useDisplayQueue();
 const element=useRef<HTMLSpanElement>(null);
 const key=[...new Set(ids)].sort().join(',');
 useEffect(()=>{
  const el=element.current;
  if(!enabled||!el||!key)return;
  let sent='',visible=false;
  const show=()=>{
   const today=day();
   if(sent===today||!visible||document.visibilityState!=='visible'||!el.isConnected)return;
   sent=today;
   queue.show(key.split(','),source);
  };
  const measure=()=>{
   const rect=el.getBoundingClientRect();
   if(rect.width&&rect.height){
    visible=rect.bottom>0&&rect.top<window.innerHeight&&rect.right>0&&rect.left<window.innerWidth;
   }else if(!window.IntersectionObserver&&el.getClientRects().length&&document.visibilityState==='visible'){
    queue.unavailable();
   }
   show();
  };
  const observer=window.IntersectionObserver?new IntersectionObserver(([entry])=>{
   visible=entry.isIntersecting&&entry.intersectionRatio>0;show();
  },{threshold:0.01}):null;
  observer?.observe(el);
  if(!observer){
   measure();window.addEventListener('scroll',measure,true);window.addEventListener('resize',measure);
  }
  queue.observers.add(measure);
  document.addEventListener('visibilitychange',measure);
  let timer:number;
  const schedule=()=>{
   const tomorrow=Date.parse(day()+'T00:00:00+08:00')+86400000;
   timer=window.setTimeout(()=>{measure();schedule()},Math.max(tomorrow-Date.now()+100,100));
  };
  schedule();
  return ()=>{
   observer?.disconnect();queue.observers.delete(measure);clearTimeout(timer);
   window.removeEventListener('scroll',measure,true);window.removeEventListener('resize',measure);
   document.removeEventListener('visibilitychange',measure);
  };
 },[enabled,key,queue,source]);
 return enabled&&key?<span ref={element}>{children}</span>:<>{children}</>;
}
