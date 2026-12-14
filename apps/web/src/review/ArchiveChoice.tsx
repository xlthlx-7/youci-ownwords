import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {ApiError} from '../api';
import {ErrorBox} from '../UI';
import {groupApi} from './groups';
import {reviewApi} from './api';
import type {Feedback} from './api';

export function ArchiveChoice({linkId,practiceId,result,update}:{linkId:string;practiceId:string;result:Feedback;update:(r:Feedback)=>void}){
 const [stage,setStage]=useState<'choose'|'confirm'|'keep'>('choose');
 const cache=useQueryClient();
 const archive=useMutation({
  mutationFn:(key:string)=>groupApi.archive(linkId,practiceId,result,key),
  onSuccess:()=>{
   update({...result,archived:true,can_archive:false,can_correct:false,due_on:null});
   void cache.invalidateQueries({queryKey:['links']});
   void cache.invalidateQueries({queryKey:['review']});
  },
 });
 const reload=useMutation({mutationFn:()=>reviewApi.resume(practiceId),onSuccess:r=>{
  if(r.assessment)update(r.assessment);
  archive.reset();setStage('choose');
 }});
 if(stage==='keep')return <p role="status">已保留复习计划，下一次在 {result.due_on}。</p>;
 const stale=archive.error instanceof ApiError&&archive.error.status===409;
 return <section className="archive-choice" aria-label="归档选择">
  {stage==='choose'?<div className="review-choices">
   <button className="secondary" onClick={()=>setStage('confirm')}>归档此用法</button>
   <button className="text-link" onClick={()=>setStage('keep')}>继续复习</button>
  </div>:<div className="review-choices">
   <p role="alert">确认后，这项用法将停止复习。例句和练习记录会保留，其他场景不受影响。</p>
   {stale?<button className="secondary" onClick={()=>reload.mutate()} disabled={reload.isPending}>重新核对资格</button>:
    <button className="primary" disabled={archive.isPending}
      onClick={()=>archive.mutate(archive.variables||crypto.randomUUID())}>确认归档</button>}
   <button className="text-link" disabled={archive.isPending} onClick={()=>setStage('choose')}>取消</button>
  </div>}
  <ErrorBox error={archive.error||reload.error}/>
 </section>;
}
