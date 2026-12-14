import {LinkMode} from './links/usage';
import {useContext,useRef,useState} from 'react';
import {request} from './api';
import {useWordPreferences} from './word-api';
export interface QueueItem {expression_id:string;unit_id:string;scene_path?:string}
export function useStartReview(){
 const queueKey=useContext(LinkMode)?'ownwords:sentence-queue:v3':'ownwords:sentence-queue';
 const {remember}=useWordPreferences(),lock=useRef(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState<unknown>(null);
 async function start(scene=''){
  if(lock.current)return;
  lock.current=true;setBusy(true);setError(null);
  try{
   const query=scene?'?scene_path='+encodeURIComponent(scene):'';
   const result=await request<{items:QueueItem[];scene_path:string}>('/api/v1/practice/queue'+query);
   if(!result.items.length)throw new Error(scene?'这个场景还没有可复习的句子。':'先保存一句自己的表达。');
   const items=result.items.map(item=>({...item,scene_path:result.scene_path}));
   remember(queueKey,JSON.stringify(items));
   const first=items[0];window.location.hash='train/'+first.expression_id+'/'+first.unit_id+'/queue';
   return first;
  }catch(e){setError(e)}finally{lock.current=false;setBusy(false)}
 }
 return {start,busy,error,queueKey};
}
