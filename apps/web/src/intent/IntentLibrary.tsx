import {useContext,useState} from 'react';
import type {ReactNode} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../api';
import {Icon} from '../Icon';
import type {IconName} from '../Icon';
import {ErrorBox} from '../UI';
import {Art} from '../home/HomeSheet';
import {Listen} from '../learning/LessonParts';
import {practiceHref} from '../review/api';
import {TrainingEnabled,VisibleTarget,useDisplayQueue} from '../review/VisibleTarget';
import {categoryHref,IntentFeatures,intentHref,learnHref,libraryApi,sceneHref} from './api';
import type {ActiveScope,Counts,Example,SceneInfo,SceneItem,Usage} from './api';
import {More,RestorePosition,useDebouncedText,useLibraryPosition,usePages} from './Pagination';
import {CategoryRail} from './CategoryRail';
import {EditScene} from './SceneManagement';
import './IntentLibrary.css';

const root='#library/scenes';
const kindLabels={scene:'场景',intent:'意图',sense:'语块',expression:'表达'};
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

function SceneRow({scene,index}:{scene:SceneItem;index:number}){
 const icons:IconName[]=['cards','talk','book','folder','bookmark'];
 const {counts,display_name,direct}=scene;
 return <a className="il-row" href={sceneHref(scene.id)}>
  <span className={'il-tile tile-'+index%icons.length}><Icon name={icons[index%icons.length]}/></span>
  <span><b>{direct?display_name+' · 直属':display_name.split(' / ').at(-1)}</b>
   <small>{counts.intents?counts.intents+' 个意图 · '+counts.senses+' 个语块':counts.expressions+' 份表达'}</small>
  </span>
  {counts.due>0&&<em>待复习 {counts.due}</em>}
  {chevron}
 </a>;
}

function Results({q,restore}:{q:string;restore:()=>void}){
 const list=usePages(['search',q],cursor=>libraryApi.search(q,cursor));
 return <>
  <RestorePosition when={!!list.data} restore={restore}/>
  {list.isPending&&<p role="status">正在查找…</p>}
  {list.data&&!list.data.pages[0].items.length&&<p className="il-empty">没有找到相关内容，换个关键词试试。</p>}
  <div className="il-list">{list.data?.pages.flatMap(p=>p.items).map(item=>{
   const sid=item.scene_id||'';
   const href=item.kind==='expression'?'#expression/'+item.id:item.kind==='scene'?sceneHref(sid):intentHref(sid,item.intent_id||item.id);
   return <a key={[item.kind,sid,item.id,item.intent_id].join(':')} className="il-row" href={href}>
    <span><small>{kindLabels[item.kind]} · {item.display_name}{item.intent?' / '+item.intent:''}</small>
     <VisibleTarget ids={item.link_id?[item.link_id]:item.link_ids||[]} source="detail">
      <b>{item.title}{item.gloss_zh&&' · '+item.gloss_zh}</b>
      {item.snippet!==item.title&&item.snippet!==item.gloss_zh&&<small>{item.field==='alias'?'别名 · ':''}{item.snippet}</small>}
     </VisibleTarget>
    </span>{chevron}
   </a>;
  })}</div>
  <More list={list}/>
 </>;
}

function categoryTitle(name?:string){
 if(!name)return '我的场景';
 const length=Array.from(name).length;
 if(length>5||name.endsWith('场景'))return name;
 return (length<=3?'我的':'')+name+'场景';
}

function Overview({category}:{category?:string}){
 const list=usePages(['overview',category||''],cursor=>libraryApi.overview(category,cursor));
 const {input,setInput,restore}=useLibraryPosition();
 const q=useDebouncedText(input);
 const info=list.data?.pages[0];
 const selected=info?.selected;
 const rows=list.data?.pages.flatMap(p=>p.items)??[];
 return <Frame title="场景库">
  <div className="il-hero">
   <div><h2 title={selected?.name}>{categoryTitle(selected?.name)}</h2>
    {selected?<p>{info.scene_count} 个场景 · {selected.counts.intents?selected.counts.intents+' 个表达意图':selected.counts.expressions+' 份表达'}</p>:<p>从想说的一句话开始</p>}
   </div>
   <Art name="walk"/>
  </div>
  <label className="il-search"><Icon name="search"/>
   <input type="search" placeholder="搜索场景、意图、语块或表达" aria-label="搜索场景库" value={input}
    maxLength={80} onChange={e=>setInput(e.target.value)}/>
  </label>
  {input.trim()?q===input.trim()?<Results q={q} restore={restore}/>:<p role="status">正在查找…</p>:<>
   {info&&<CategoryRail categories={info.categories} selected={selected?.id}/>}
   <RestorePosition when={!!list.data} restore={restore}/>
   {list.isPending&&<p role="status">正在整理你的场景…</p>}
   <div className="il-list">{rows.map((s,i)=><SceneRow key={s.id} index={i} scene={s}/>)}</div>
   <More list={list}/>
   {info&&!selected&&<div className="il-empty"><p>还没有保存到场景的表达</p>
    <a className="il-button" href={learnHref()}><Icon name="plus"/>记录第一份表达</a></div>}
   {!!info?.unclassified&&<a className="il-aux" href="#library/scenes/unclassified">未归类的表达<span>{info.unclassified} 份　›</span></a>}
  </>}
 </Frame>;
}

function Start({scene,iid,counts,active}:{active:ActiveScope|null;scene:SceneInfo;iid?:string;counts:Counts}){
 const cache=useQueryClient();
 const [empty,setEmpty]=useState(false);
 const start=useMutation({
  mutationFn:(key:string)=>libraryApi.start(scene.id,iid,!iid&&!scene.name.includes(' / '),key),
  onSuccess:({group})=>{
   if(!group){setEmpty(true);return}
   cache.setQueryData(['review','group',group.id],group);
   location.hash='review/'+group.id;
  },onSettled:()=>{void cache.invalidateQueries({queryKey:['review']});void cache.invalidateQueries({queryKey:['scene-library']})},
 });
 const same=active&&active.scene_id===scene.id&&!active.bank_id&&(active.intent_id??undefined)===iid&&
  (iid||active.mode==='review'&&(scene.name.includes(' / ')||active.direct_only));
 const count=counts.due+(iid?counts.pending:0);
 return <>
  {active?<a className={'il-button'+(same?'':' il-secondary')} href={'#review/'+active.id}>{same?'继续本组':'继续其他组'}</a>:
   count&&!empty?<button className="il-button" type="button" disabled={start.isPending} onClick={()=>start.mutate(crypto.randomUUID())}>
    <Icon name="mic"/>{iid?'练这个意图':'复习 '+count+' 项'}
   </button>:<small className="il-next">{counts.next_due_on?'下次复习 '+counts.next_due_on:iid?'暂无可练用法':'暂无到期用法'}</small>}
  {start.error&&<div className="il-warning"><ErrorBox error={start.error}/><a href="#home">回首页查看进度</a></div>}
 </>;
}

function SceneDetail({sid}:{sid:string}){
 const {restore}=useLibraryPosition();
 const list=usePages(['scene',sid],cursor=>libraryApi.scene(sid,cursor));
 const info=list.data?.pages[0];
 const scene=info?.scene;
 const [parent,child]=scene?.display_name.split(' / ')||[];
 return <Frame title={parent||'场景'} back={parent&&child?categoryHref(sid):root}
  action={scene&&<EditScene scene={scene}/>}>
  <RestorePosition when={!!list.data} restore={restore}/>
  {info&&scene&&<>
   <div className="il-hero">
    <div><h2 title={scene.display_name}>{child||'直属表达'}</h2>
     <p>{info.counts.intents} 个意图 · {info.counts.senses} 个语块 · {info.counts.expressions} 份表达</p>
    </div><Art name={parent==='工作'?'meeting':'walk'}/>
   </div>
   <div className="il-actions">
    <a className="il-button il-secondary" href={learnHref(scene.name)}><Icon name="plus"/>记录表达</a>
    <Start active={info.active} scene={scene} counts={info.counts}/>
   </div>
   {info.counts.intents>0?<h3 className="il-section">我想说什么<small>按表达意图查看</small></h3>:
    <p className="il-empty">还没有确认过用法。保存表达时选好意图，就能按想说的事找回来。</p>}
   <div className="il-cards">
    {list.data?.pages.flatMap(p=>p.items).map(i=><a className="il-card" key={i.id} href={intentHref(sid,i.id)}>
     <strong>{i.label}{chevron}</strong>
     <span className="il-chunks">{i.preview.map(c=><span key={c.link_id}>
       <VisibleTarget ids={[c.link_id]} source="detail">{c.text}</VisibleTarget></span>)}
      {i.counts.senses>i.preview.length&&<small>另 {i.counts.senses-i.preview.length} 个</small>}</span>
    </a>)}
   </div>
   {!!info.counts.saved&&<a className="il-aux" href={'#library/saved/'+sid}>仅保存的表达<span>{info.counts.saved} 份　›</span></a>}
  </>}
  {list.isPending&&<p role="status">正在读取场景…</p>}<More list={list}/>
 </Frame>;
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
    <a href={practiceHref(use.link_id,use.example.example_id)}>练这个说法<Icon name="mic"/></a>}
  </div>
 </article>;
}

function Detail({sid,iid}:{sid:string;iid:string}){
 const features=useContext(IntentFeatures);
 const {restore}=useLibraryPosition();
 const list=usePages(['intent',sid,iid],cursor=>libraryApi.intent(sid,iid,cursor));
 const info=list.data?.pages[0];
 return <Frame title={info?.scene.display_name.split(' / ').at(-1)||'场景'} back={sceneHref(sid)}>
  <RestorePosition when={!!list.data} restore={restore}/>
  {info&&<>
   <div className="il-focus"><small>表达意图</small><h2>{info.intent.label}</h2>
    <p>{info.counts.senses} 个说法 · {info.counts.expressions} 份个人表达</p>
   </div>
   <div className="il-cards">{list.data?.pages.flatMap(p=>p.items).map(use=><UsageCard key={use.link_id} use={use}/>)}</div>
   <More list={list}/>
   <div className="il-actions il-footer">
    <a className="il-button il-secondary" href={features.confirm?'#learn/intent/'+sid+'/'+iid:learnHref(info.scene.name)}>添加表达</a>
    {features.practice&&<Start active={info.active} scene={info.scene} iid={iid} counts={info.counts}/>}
   </div>
  </>}
  {!info&&(list.isPending?<p role="status">正在读取个人表达…</p>:<More list={list}/>)}
 </Frame>;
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
 if(section==='intent'&&id&&arg)return <Detail sid={id} iid={arg}/>;
 return <Overview category={section==='category'?id:undefined}/>;
}
