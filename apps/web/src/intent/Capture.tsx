import {lazy,Suspense,useState} from 'react';
import type {ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {useQueryClient} from '@tanstack/react-query';
import {api} from '../api';
import {refreshMaterialViews} from '../expression-cache';
import {practiceHref} from '../review/api';
import {intentHref,learnHref} from './api';
import type {Intent} from './api';
import type {Save} from '../learning/api';

const Editor=lazy(async()=>{
 const [module]=await Promise.all([import('../learning/ExpressionLesson'),import('../learning/LearningSession.css')]);
 return {default:module.ExpressionLesson};
});

type Props={path?:string;note?:Intent;className:string;label?:string;children:ReactNode};

export function Capture({path='',note,className,label,children}:Props){
 const [open,setOpen]=useState(false);
 const cache=useQueryClient();
 const ref=note?.classification;
 const href=ref?'#learn/intent/'+encodeURIComponent(ref.scene_id)+'/'+encodeURIComponent(ref.intent_id):learnHref(path);
 const preset=note?{scene:path,label:note.label,classification:note.classification}:undefined;
 const draftId=ref?'intent:'+ref.scene_id+':'+ref.intent_id:'scene:'+encodeURIComponent(path);
 async function save(data:Save){
  const source=location.hash;
  const result=await api.save(data.expression,data.client_request_id);
  void refreshMaterialViews(cache);
  if(location.hash!==source)return;
  setOpen(false);
  const links=result.confirmed_links??[];
  const first=links.find(l=>l.status==='pending')??links.find(l=>l.status==='active');
  const saved=result.confirmation;
  const next=data.practice_now&&first?practiceHref(first.link_id,first.example_id):
   saved?intentHref(saved.scene_id,saved.intent_id):'#expression/'+result.id;
  if(next!==source)location.hash=next;
 }
 return <>
  <a href={href} aria-label={label} className={className} aria-haspopup="dialog" onClick={e=>{
   if(e.button!==0||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return;
   e.preventDefault();setOpen(true);
  }}>{children}</a>
  {open&&createPortal(<Suspense fallback={<p role="status">正在打开编辑器…</p>}>
   <Editor context={{scene:path,preset}} draftId={draftId} save={save} dismiss={()=>setOpen(false)}/>
  </Suspense>,document.body)}
 </>;
}
