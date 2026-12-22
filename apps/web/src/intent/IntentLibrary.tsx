import {Original} from './Original';
import {Capture} from './Capture';
import {lazy,useContext,useState} from 'react';
import type {ReactNode} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../api';
import {Icon} from '../Icon';
import {Glyph} from './NotebookIcons';
import {NoteActions} from './NoteActions';
import {Overview,SceneDetail} from './Notebook';
import {Start} from './Start';
import {ErrorBox} from '../UI';

import {Listen} from '../learning/LessonParts';
import {practiceHref} from '../review/api';
import {TrainingEnabled,VisibleTarget,useDisplayQueue} from '../review/VisibleTarget';
import {categoryHref,IntentFeatures,learnHref,libraryApi,sceneHref} from './api';
import type {Example,Usage} from './api';
import {More,RestorePosition,useLibraryPosition,usePages} from './Pagination';


import './IntentLibrary.css';
import './Notebook.css';

const Story=lazy(()=>import('./Story').then(m=>({default:m.Story})));
const root='#library/scenes';
const chevron=<span className="il-chevron" aria-hidden>›</span>;

function Frame({back,title,children,action}:{back?:string;title:string;children:ReactNode;action?:ReactNode}){
 return <div className={'il-page'+(back?' il-sub':'')}>
  <header className="il-bar">
   {back&&<a aria-label="返回上一级" href={back}><Icon name="back"/></a>}
   <h1 title={title}>{title}</h1>
   {back?action??<span aria-hidden/>:<a className="il-record" href={learnHref()}><Icon name="plus"/>记录表达</a>}
  </header>
  {children}
 </div>;
}

function ListenExample({example}:{example:Example}){
 const queue=useDisplayQueue();
 const training=useContext(TrainingEnabled);
 return <Listen text={example.en} onStart={()=>{
  if(training)queue.show([...new Set((example.citations??[example]).map(c=>c.link_id))],'sentence');
 }}/>;
}

function Quote({example:e}:{example:Example}){
 // Split only at actual citation boundaries. Seeing one line of a long sentence
 // must not count the other phrases, even if they share its training unit.
 const chars=Array.from(e.en);
 const quotes=(e.citations??[e]).filter(c=>c.start_char>=0&&c.end_char<=chars.length&&c.start_char<c.end_char);
 const cuts=[...new Set([0,chars.length,...quotes.flatMap(c=>[c.start_char,c.end_char])])].sort((a,b)=>a-b);
 const valid=chars.slice(e.start_char,e.end_char).join('')===e.quote;
 const idea=e.original_text||e.zh;
 const inIdea=quotes.filter(c=>idea.toLowerCase().includes(chars.slice(c.start_char,c.end_char).join('').toLowerCase()));
 return <div className="il-example">
  <a className="il-idea" href={'#expression/'+e.expression_id}><VisibleTarget source="detail" ids={inIdea.map(c=>c.link_id)}>{idea}</VisibleTarget></a>
  <p lang="en">{cuts.slice(0,-1).map((start,i)=>{
   const end=cuts[i+1],part=chars.slice(start,end).join('');
   const ids=quotes.filter(c=>c.start_char<=start&&c.end_char>=end).map(c=>c.link_id);
   if(!ids.length)return part;
   return <VisibleTarget source="sentence" ids={ids} key={start}>
    {valid&&start>=e.start_char&&end<=e.end_char?<mark>{part}</mark>:part}
   </VisibleTarget>;
  })}</p>
  <Original example={e}/>
  {e.original_text&&e.zh!==e.original_text&&<details><summary>中文释义</summary><p>{e.zh}</p></details>}
 </div>;
}

function OtherExamples({use}:{use:Usage}){
 const list=usePages(['examples',use.link_id],cursor=>libraryApi.examples(use.link_id,cursor));
 return <>
  {list.isPending&&<small role="status">正在读取例句…</small>}
  {list.data?.pages.flatMap(p=>p.items).filter(e=>e.example_id!==use.example.example_id).map(e=>
   <div className="il-extra" key={e.example_id}><Quote example={e}/><ListenExample example={e}/></div>)}
  <More list={list}/>
 </>;
}

function UsageCard({use}:{use:Usage}){
 const training=useContext(TrainingEnabled);
 const [open,setOpen]=useState(false);
 const inactive=use.status==='paused'||use.status==='archived';
 return <article className="il-card">
  <div className="il-use-title">
   <h3><VisibleTarget ids={[use.link_id]} source="detail">{use.text}</VisibleTarget>
    <small>{use.gloss_zh}</small>
   </h3><ListenExample example={use.example}/>
  </div>
  <Quote example={use.example}/>
  {open&&<OtherExamples use={use}/>}
  <div className="il-card-bottom">
   {use.example_count>1&&<button type="button" aria-expanded={open} onClick={()=>setOpen(!open)}>
    {open?'收起例句':'另有 '+(use.example_count-1)+' 条例句'}</button>}
   {inactive?<a href={'#settings/'+use.status}>{use.status==='paused'?'已暂停':'已归档'}</a>:training&&
    <a href={practiceHref(use.link_id,use.example.example_id)}><Glyph name="wave"/>练这个说法</a>}
  </div>
 </article>;
}

function Detail({sid,iid}:{sid:string;iid:string}){
 const features=useContext(IntentFeatures);
 const {restore}=useLibraryPosition();
 const list=usePages(['intent',sid,iid],cursor=>libraryApi.intent(sid,iid,cursor));
 const info=list.data?.pages[0];
 const [parent,child]=info?.scene.display_name.split(' / ')||[];
 const folder=child?sceneHref(sid):categoryHref(sid);
 return <div className="il-page il-sub nb-paper">
  <header className="nb-head">
   <a href={info?folder:root} className="nb-back"><Glyph name="back"/><span>{child||parent||'场景库'}</span></a>
   {info&&<NoteActions sid={sid} note={info.intent}/>}
  </header>
  <RestorePosition when={!!list.data} restore={restore}/>
  {info&&<>
   <div className="il-focus">
    <div className="nb-path"><Icon name="folder"/><a href={categoryHref(sid)}>{parent}</a>
     {child&&<><Glyph name="arr"/><a href={folder}>{child}</a></>}
    </div>
    <h1>{info.intent.label}</h1>
    <p>{info.counts.expressions} 条个人表达　·　{info.counts.senses} 个语块</p>
   </div>
   {features.practice&&<a className="story-link" href={'#library/story/'+sid+'/'+iid}><Glyph name="wave"/>情景整合表达<Glyph name="arr"/></a>}
   <div className="il-cards">{list.data?.pages.flatMap(p=>p.items).map(use=><UsageCard key={use.link_id} use={use}/>)}</div>
   <More list={list}/>
   <div className="il-actions il-footer">
    <Capture className="il-button il-secondary" path={info.scene.name} note={features.confirm?info.intent:undefined}><Icon name="plus"/>添加表达</Capture>
    {features.practice&&<Start active={info.active} scene={info.scene} iid={iid} counts={info.counts}/>}
   </div>
  </>}
  {!info&&(list.isPending?<p role="status">正在读取个人表达…</p>:<More list={list}/>)}
 </div>;
}

function Saved({sid}:{sid:string}){
 const {restore}=useLibraryPosition();
 const list=usePages(['saved',sid],cursor=>libraryApi.saved(sid,cursor));
 const data=list.data?.pages[0];
 return <Frame title="仅保存的表达" back={sceneHref(sid)}>
  <RestorePosition when={!!list.data} restore={restore}/>
  <p>{data?.scene.display_name}</p>
  {list.isPending&&<p role="status">正在查找…</p>}
  {data&&!data.items.length&&<p className="il-empty">这个场景没有仅保存的表达。</p>}
  <div className="il-list">{list.data?.pages.flatMap(p=>p.items).map(e=>
   <a className="il-row" key={e.id} href={'#expression/'+e.id}><span>{e.title}</span>{chevron}</a>)}</div>
  <More list={list}/>
 </Frame>;
}

// Existing word and expression links use #library/scenes/{id}. A parent opens
// its category, while a direct link keeps the original exact scene scope.
function LegacyScene({sid}:{sid:string}){
 const tree=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes')});
 if(tree.isPending)return <p role="status">正在读取场景…</p>;
 const scene=tree.data?.items.find(s=>s.id===sid);
 if(!scene?.name)return <Frame title="场景库" back={root}>
  {tree.error?<ErrorBox error={tree.error}/>:<p className="il-empty">原场景已不存在，请返回场景库重新选择。</p>}
 </Frame>;
 if(!scene.name.includes(' / ')&&tree.data?.items.some(s=>s.name?.startsWith(scene.name+' / ')))
  return <Overview category={sid}/>;
 return <SceneDetail sid={sid}/>;
}

export function IntentLibrary({section,id,arg}:{section:string;id?:string;arg?:string}){
 if(section==='scenes'&&id&&arg!=='direct')return <LegacyScene sid={id}/>;
 if((section==='scene'||section==='scenes')&&id)return <SceneDetail sid={id}/>;
 if(section==='saved'&&id)return <Saved sid={id}/>;
 if(section==='story'&&id&&arg)return <Story key={id+arg} sid={id} iid={arg}/>;
 if(section==='intent'&&id&&arg)return <Detail sid={id} iid={arg}/>;
 return <Overview category={section==='category'?id:undefined}/>;
}
