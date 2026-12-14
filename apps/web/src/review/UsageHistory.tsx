import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import {reviewApi,practiceHref} from './api';
import {titles} from './PracticeFeedback';

export function UsageHistory({linkId}:{linkId:string}){
 const [open,setOpen]=useState(false),[offset,setOffset]=useState(0);
 const q=useQuery({queryKey:['links','history',linkId,offset],queryFn:()=>reviewApi.history(linkId,offset),enabled:open});
 return <div>
  <button type="button" aria-expanded={open} className="text-button" onClick={()=>setOpen(!open)}>练习记录</button>
  {open&&<>
   <ErrorBox error={q.error}/>
   {q.isPending&&<p>正在读取记录…</p>}
   {q.data?.items.length===0&&<p>还没有练习记录。</p>}
   {q.data?.items.map(item=><p key={item.practice_id}><a className="text-link"
    href={practiceHref(linkId,item.example_id)+'/'+item.practice_id}>
    {item.study_day} · {titles[item.outcome]}</a></p>)}
   {offset>0&&<button className="text-link" onClick={()=>setOffset(offset-10)}>上一页</button>}
   {q.data?.more&&<button className="text-link" onClick={()=>setOffset(offset+10)}>下一页</button>}
  </>}
 </div>;
}
