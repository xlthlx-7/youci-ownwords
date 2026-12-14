import {createContext,useContext,useEffect,useRef} from 'react';
import type {ReactNode} from 'react';
import {reviewApi} from './api';
import type {Source} from './api';

export const TrainingEnabled=createContext(false);
const pending=new Set<Promise<unknown>>();
export const flushDisplays=()=>Promise.allSettled([...pending]);

// Rendering, prefetching and scrolling an answer out of view do not count as seeing it.
export function VisibleTarget({ids,source,children}:{ids:string[];source:Source;children:ReactNode}){
 const enabled=useContext(TrainingEnabled);
 const element=useRef<HTMLSpanElement>(null);
 const key=[...new Set(ids)].sort().join(',');
 useEffect(()=>{
  const el=element.current;
  if(!enabled||!el||!key||!window.IntersectionObserver)return;
  let sent=false,visible=false;
  const show=()=>{
   if(sent||!visible||document.visibilityState!=='visible'||!el.isConnected)return;
   sent=true;
   const save=reviewApi.show(key.split(','),source,crypto.randomUUID());
   pending.add(save);
   void save.then(()=>pending.delete(save),()=>pending.delete(save));
  };
  const observer=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting&&entry.intersectionRatio>0;show()},{threshold:0.01});
  observer.observe(el);
  document.addEventListener('visibilitychange',show);
  return ()=>{observer.disconnect();document.removeEventListener('visibilitychange',show)};
 },[enabled,key,source]);
 return enabled&&key?<span ref={element}>{children}</span>:<>{children}</>;
}
