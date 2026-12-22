import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../api';
import {ErrorBox} from '../UI';
import {send} from '../learning/api';
import {VisibleTarget} from '../review/VisibleTarget';
import {refreshMaterialViews} from '../expression-cache';
import type {Example} from './api';

export function Original({example}:{example:Example}){
 const [open,setOpen]=useState(false);
 const id=example.expression_id;
 const cache=useQueryClient();
 const query=useQuery({queryKey:['expression',id],enabled:open,queryFn:()=>api.read(id),retry:false});
 const data=query.data;
 const ref=data?.confirmed_links?.find(l=>l.link_id===example.link_id)?.classification;
 const add=useMutation({
  mutationFn:(index:number)=>send<{created:number}>('/api/v1/expressions/'+id+'/extensions',{
   client_request_id:crypto.randomUUID(),expected_revision:data!.revision,index,intent_id:ref!.intent_id,
  }),
  onSuccess:()=>refreshMaterialViews(cache),
  onError:()=>void query.refetch(),
 });
 return <div className="story-original">
  <button type="button" aria-expanded={open} onClick={()=>setOpen(!open)}>{open?'收起原文':'查看完整表达'}</button>
  {open&&<>
   {query.isPending&&<small>正在读取…</small>}
   <ErrorBox error={query.error||add.error}/>
   {data?.sentences.map((s,i)=><VisibleTarget key={s.id} source="sentence"
    ids={data.confirmed_links?.filter(l=>l.sentence_index===i).map(l=>l.link_id)||[]}>
    <span className="story-line" lang="en">{s.en}</span><small>{s.zh}</small>
   </VisibleTarget>)}
   {ref&&data?.optional_chunks?.map((c,i)=><button key={c.text} className="story-add"
    disabled={add.isPending||query.isFetching} onClick={()=>add.mutate(i)}>
    <span>{c.text} · {c.meaning}</span> ＋ 加入复习
   </button>)}
   {add.isSuccess&&<small role="status">{add.data.created?'已加入待首练':'已补充例句，保留已有进度'}</small>}
  </>}
 </div>;
}
