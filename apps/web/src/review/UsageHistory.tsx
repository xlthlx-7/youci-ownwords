import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import {reviewApi,practiceHref} from './api';
import {titles} from './PracticeFeedback';

export function UsageHistory({linkId,readOnly=false}:{linkId:string;readOnly?:boolean}){
 const [open,setOpen]=useState(false),[offset,setOffset]=useState(0);
 const q=useQuery({queryKey:['links','history',linkId,offset],queryFn:()=>reviewApi.history(linkId,offset),enabled:open});
 return <div>
  <button type="button" aria-expanded={open} className="text-button" onClick={()=>setOpen(!open)}>练习记录</button>
  {open&&<>
   <ErrorBox error={q.error}/>
   {q.isPending&&<p>正在读取记录…</p>}
   {q.data?.items.length===0&&<p>还没有练习记录。</p>}
   {q.data?.items.map(item=>{
    const label=item.study_day+' · '+titles[item.outcome];
    return <p key={item.practice_id}>{readOnly?label:<a className="text-link"
     href={practiceHref(linkId,item.example_id)+'/'+item.practice_id}>{label}</a>}</p>;
   })}
   {offset>0&&<button className="text-link" onClick={()=>setOffset(offset-10)}>上一页</button>}
   {q.data?.more&&<button className="text-link" onClick={()=>setOffset(offset+10)}>下一页</button>}
  </>}
 </div>;
}
