import {useEffect} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {refreshMaterialViews} from '../expression-cache';
import {VisibleTarget} from '../review/VisibleTarget';
import {ErrorBox} from '../UI';
import {More,usePages} from './Pagination';
import {libraryApi} from './api';
import type {Intent,Phrase} from './api';
import {Glyph} from './NotebookIcons';

export function useOrganizationUpdates(waiting:boolean){
 const cache=useQueryClient();
 useEffect(()=>{
  if(!waiting)return;
  const timer=window.setInterval(()=>{
   if(!document.hidden)void cache.invalidateQueries({queryKey:['scene-library']},{cancelRefetch:false});
  },5000);
  return ()=>window.clearInterval(timer);
 },[cache,waiting]);
}

export function Unfiled({sid}:{sid:string}){
 const cache=useQueryClient();
 const list=usePages(['unfiled',sid],cursor=>libraryApi.unfiled(sid,cursor));
 const retry=useMutation({mutationFn:(eid:string)=>libraryApi.organize(sid,eid),
  onSuccess:()=>cache.invalidateQueries({queryKey:['scene-library']})});
 const items=list.data?.pages.flatMap(page=>page.items)||[];
 const configured=list.data?.pages[0].configured;
 const active=(state?:string|null)=>state==='queued'||state==='running';
 useOrganizationUpdates(!!configured&&items.some(row=>active(row.state)));
 return <>
  <div className="il-list nb-inline">{items.map(row=>
   <div className="nb-inline-row" key={row.id}>
    <a className="il-row" href={'#expression/'+row.id}><Glyph name="note"/><span><b>{row.title}</b>
     <small>{active(row.state)&&configured?'正在整理情景…':row.state==='failed'?'需核对原句或重新整理':configured?'待归类':'可手动补充用法'}</small></span></a>
    {configured&&!active(row.state)?<button disabled={retry.isPending} onClick={()=>retry.mutate(row.id)}>
     {row.state==='failed'?'重试':'AI 整理'}</button>:<Glyph name="arr"/>}
   </div>)}</div>
  <More list={list}/><ErrorBox error={retry.error}/>
 </>;
}

function PhraseCard({item,note}:{item:Phrase;note:Intent}){
 const cache=useQueryClient();
 const add=useMutation({mutationFn:()=>libraryApi.enroll(item,note),
  onSuccess:()=>refreshMaterialViews(cache)});
 const line=Array.from(item.en);
 const start=item.start_char,end=start+Array.from(item.quote).length;
 const ids=[...new Set([...item.citations.map(c=>c.link_id),...(item.link_id?[item.link_id]:[])])];
 return <article className="il-card nb-phrase">
  <div className="il-use-title"><h3><VisibleTarget ids={ids} source="detail">{item.text}</VisibleTarget>
   <small>{item.gloss_zh}</small></h3></div>
  <div className="il-example">
   <a className="il-idea" href={'#expression/'+item.eid}>{item.zh}</a>
   <p lang="en"><VisibleTarget ids={ids} source="sentence">{line.slice(0,start).join('')}<mark>{line.slice(start,end).join('')}</mark>{line.slice(end).join('')}</VisibleTarget></p>
   <a className="text-link" href={'#expression/'+item.eid}>查看完整表达</a>
  </div>
  <div className="il-card-bottom"><small>{item.status?({archived:'已归档',paused:'已暂停',active:'复习中',pending:'待首练'})[item.status]:'未加入复习'}</small>
   <button type="button" disabled={add.isPending||add.isSuccess} onClick={()=>add.mutate()}>
    {add.isPending?'正在保存…':add.isSuccess?'已保存':item.status?'补充例句':'＋ 加入复习'}</button>
  </div>
  <ErrorBox error={add.error}/>
 </article>;
}

export function NotebookPhrases({sid,note}:{sid:string;note:Intent}){
 const list=usePages(['phrases',sid,note.id],cursor=>libraryApi.phrases(sid,note.id,cursor));
 return <><div className="il-cards">
  {list.data?.pages.flatMap(page=>page.items).map(item=><PhraseCard key={item.id} item={item} note={note}/>)}
 </div>
 {list.isPending&&<p role="status">正在读取语块…</p>}
 <More list={list}/></>;
}
