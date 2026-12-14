import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {ApiError} from '../api';
import {ErrorBox} from '../UI';
import {groupApi} from './groups';
import type {Group,Summary} from './groups';
import './Groups.css';

function refresh(cache:ReturnType<typeof useQueryClient>){
 return cache.invalidateQueries({queryKey:['review']});
}
function Retry({error,retry}:{error:unknown;retry:()=>void}){
 return <><ErrorBox error={error}/>{error instanceof ApiError&&error.status===0&&
  <button type="button" className="text-link" onClick={retry}>重试本次操作</button>}</>;
}

export function GroupSize({size,onBusy}:{size:number;onBusy?:(v:boolean)=>void}){
 const cache=useQueryClient();
 const save=useMutation({
  mutationFn:({value,key}:{value:number;key:string})=>groupApi.size(value,key),
  onMutate:()=>onBusy?.(true),
  onSettled:async()=>{await refresh(cache);onBusy?.(false)},
 });
 return <div><label className="review-size">每组
  <select aria-label="每组用法数" value={save.isPending?save.variables.value:size} disabled={save.isPending}
   onChange={e=>{const value=Number(e.target.value);if(Number.isInteger(value)&&value>=3&&value<=10)save.mutate({value,key:crypto.randomUUID()})}}>
   {Array.from({length:8},(_,i)=><option key={i} value={i+3}>{i+3} 项</option>)}
  </select>
 </label>
 <span className="small muted" role="status">{save.isPending?'保存中…':save.isSuccess?'已保存，下组生效':''}</span>
 <Retry error={save.error} retry={()=>save.variables&&save.mutate(save.variables)}/></div>;
}

export function ReviewSettings(){
 const info=useQuery({queryKey:['review','summary',''],queryFn:()=>groupApi.summary()});
 return <section className="settings-group"><h2>复习偏好</h2><div className="settings-list">
  <div>{info.data&&<GroupSize size={info.data.group_size}/>}<p className="footnote">可选 3 至 10 项，进行中的组保持原大小。</p>
   <ErrorBox error={info.error}/></div>
  <a href="#settings/paused">已暂停的用法</a><a href="#settings/archived">已归档的用法</a>
 </div></section>;
}

export function StartControls({info,sceneId,previous,label}:{info:Group|Summary;sceneId:string|null;previous?:string;label:string}){
 const cache=useQueryClient();
 const [early,setEarly]=useState(false),[saving,setSaving]=useState(false);
 const start=useMutation({
  mutationFn:({key,allow}:{key:string;allow:boolean})=>groupApi.start(sceneId,previous,allow,key),
  onSuccess:r=>{
   if(r.group){cache.setQueryData(['review','group',r.group.id],r.group);window.location.hash='review/'+r.group.id}
   void refresh(cache);
  },
  onError:()=>void refresh(cache),
 });
 const mode='mode' in info?info.mode:'mixed';
 const ready=!!info.remaining||!!(sceneId&&early&&info.early);
 return <>
  <div className="review-options">
   <span>{mode!=='new'&&info.due+' 项到期'}{mode==='mixed'&&' · '}{mode!=='review'&&info.pending+' 项待首练'}</span>
   <GroupSize size={'next_size' in info?info.next_size:info.group_size} onBusy={setSaving}/>
  </div>
  {sceneId&&info.early>0&&<label className="review-early">
   <input type="checkbox" checked={early} onChange={e=>setEarly(e.target.checked)}/>
   <span>不足一组时加入提前练习（可选 {info.early} 项）<small>原复习日期保持不变</small></span>
  </label>}
  {!info.remaining&&<p className="muted" role="status">{mode==='new'?'本范围暂无待首练用法。':mode==='review'?'本范围暂无到期用法。':'本范围暂无到期或待首练用法。'}{mode!=='new'&&info.next_due_on&&'最近到期日 '+info.next_due_on}</p>}
  {ready&&<button className="primary full" disabled={saving||start.isPending}
   onClick={()=>start.mutate({key:crypto.randomUUID(),allow:early})}>{start.isPending?'准备中…':label}</button>}
  {start.isSuccess&&!start.data.group&&<p role="status">此范围已练完。</p>}
  <Retry error={start.error} retry={()=>start.variables&&start.mutate(start.variables)}/>
 </>;
}

export function EndGroup({id,done,onEnd}:{id:string;done:boolean;onEnd:()=>void}){
 const cache=useQueryClient();
 const [confirm,setConfirm]=useState(false);
 const end=useMutation({mutationFn:(key:string)=>groupApi.end(id,key),onSuccess:async()=>{
  onEnd();await refresh(cache);
 }});
 const finish=()=>end.mutate(crypto.randomUUID());
 return <div>{confirm?<div className="review-choices">
  <p>保留已完成的练习，未做项会回到原复习计划。</p>
  <button className="secondary" disabled={end.isPending} onClick={finish}>确认结束本组</button>
  <button className="text-link" disabled={end.isPending} onClick={()=>setConfirm(false)}>取消</button>
 </div>:<button className="text-link" disabled={end.isPending} onClick={()=>done?finish():setConfirm(true)}>{done?'结束':'结束本组'}</button>}
 <Retry error={end.error} retry={()=>end.variables&&end.mutate(end.variables)}/></div>;
}

export function GroupEntry({scenePath}:{scenePath?:string}){
 const [choice,setChoice]=useState<string|null>(null);
 const base=useQuery({queryKey:['review','summary',''],queryFn:()=>groupApi.summary(),refetchOnWindowFocus:true});
 const data=base.data;
 const active=data?.active;
 const selected=scenePath?data?.scenes.find(s=>s.name===scenePath)?.id:choice??active?.scene_id??'';
 const scoped=useQuery({queryKey:['review','summary',selected],queryFn:()=>groupApi.summary(selected),enabled:!!selected,refetchOnWindowFocus:true});
 const info=selected?scoped.data:data;
 const heading=scenePath?'集中练这个场景':'用法复习';
 return <section className="panel group-entry" aria-label={heading}>
  <h2>{heading}</h2>
  {!scenePath&&data&&<select aria-label="用法复习范围" value={selected||''} onChange={e=>setChoice(e.target.value)}>
   <option value="">全部场景</option>
   {data.scenes.map(s=><option value={s.id} key={s.id}>{s.name}</option>)}
  </select>}
  <ErrorBox error={base.error||scoped.error}/>
  {(base.isPending||!!selected&&scoped.isPending)&&<p role="status">正在读取复习进度…</p>}
  {active?<div className="group-resume">
   <p>{active.scene} · 本组已处理 {active.processed}/{active.total}，开口 {active.spoken} 项</p>
   {(selected||null)!==active.scene_id&&<p>要切换范围，请先结束当前组。</p>}
   <a className="button primary full" href={'#review/'+active.id}>继续本组</a>
   <GroupSize size={data.group_size}/><small>修改后从下一组生效</small>
   <EndGroup id={active.id} done={false} onEnd={()=>setChoice(selected||'')}/>
  </div>:info&&(!scenePath||selected)?<StartControls key={selected} info={info} sceneId={selected||null}
   label={scenePath?'开始集中练习':'开始一组'}/>:data&&scenePath&&<p>这个场景还没有用法。</p>}
  {scenePath&&info&&!info.remaining&&<a className="text-link" href={'#manual/scene/'+encodeURIComponent(scenePath)}>从这里添加表达</a>}
 </section>;
}
