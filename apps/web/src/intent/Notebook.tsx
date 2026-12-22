import {Unfiled,useOrganizationUpdates} from './NotebookPhrases';
import {Capture} from './Capture';
import {useContext,useState} from 'react';
import type {ReactNode} from 'react';
import {Icon} from '../Icon';
import {useWordPreferences} from '../word-api';
import {VisibleTarget} from '../review/VisibleTarget';
import {IntentFeatures,categoryHref,intentHref,libraryApi,sceneHref} from './api';
import type {Category,SceneItem,SearchScope,Overview as FolderIndex,Card} from './api';
import {More,RestorePosition,useDebouncedText,useLibraryPosition,usePages} from './Pagination';
import {EditScene,SceneManagement} from './SceneManagement';
import {Start} from './Start';
import {Folder,Glyph} from './NotebookIcons';

const root='#library/scenes';
const viewKey='ownwords:scene-library-layout';
const kinds={scene:'场景',intent:'情景',sense:'语块',expression:'表达'};

function Highlight({value,q}:{value:string;q:string}){
 const i=value.toLowerCase().indexOf(q.toLowerCase());
 return i<0?<>{value}</>:<>{value.slice(0,i)}<mark>{value.slice(i,i+q.length)}</mark>{value.slice(i+q.length)}</>;
}

function Results({q,scope,restore}:{q:string;scope:SearchScope;restore:()=>void}){
 const list=usePages(['search',JSON.stringify(scope),q],cursor=>libraryApi.search(q,cursor,scope));
 return <>
  <RestorePosition when={!!list.data} restore={restore}/>
  {list.isPending&&<p role="status">正在查找…</p>}
  {list.data&&!list.data.pages[0].items.length&&<p className="il-empty">没有找到相关内容，换个关键词试试。</p>}
  <div className="il-list">{list.data?.pages.flatMap(p=>p.items).map(item=>{
   const sid=item.scene_id||'';
   const href=item.kind==='expression'?'#expression/'+item.id:item.kind==='scene'?
    (item.display_name.includes(' / ')?sceneHref(sid):categoryHref(sid)):intentHref(sid,item.intent_id||item.id);
   return <a key={[item.kind,sid,item.id,item.intent_id].join(':')} className="il-row" href={href}>
    {item.kind==='scene'?<Folder name={item.display_name}/>:<Glyph name="note"/>}
    <span><small>{kinds[item.kind]} · {item.display_name}{item.intent?' / '+item.intent:''}</small>
     <VisibleTarget ids={item.link_id?[item.link_id]:item.link_ids||[]} source="detail">
      <b><Highlight value={item.title} q={q}/>{item.gloss_zh&&' · '+item.gloss_zh}</b>
      {item.snippet!==item.title&&item.snippet!==item.gloss_zh&&<small>{item.field==='alias'?'别名 · ':''}<Highlight value={item.snippet} q={q}/></small>}
     </VisibleTarget>
    </span><Glyph name="arr"/>
   </a>;
  })}</div>
  <More list={list}/>
 </>;
}

function Browse({scope={},name,ready,header,children}:{scope?:SearchScope;name?:string;ready:boolean;header:(search:()=>void)=>ReactNode;children:ReactNode}){
 const {input,setInput,only,setOnly,restore}=useLibraryPosition();
 const [open,setOpen]=useState(!!input);
 const q=useDebouncedText(input);
 const label=name?'在「'+name+'」中搜索':'搜索场景、情景、语块或表达';
 const cancel=()=>{setOpen(false);setOnly(false);setInput('')};
 return <div className={'il-page nb-page'+(name||open?' il-sub':' nb-index')}>
  {!open&&header(()=>setOpen(true))}
  {(open||!scope.scene_id)&&<div className="nb-find">
   <label className="il-search"><Icon name="search"/>
    <input autoFocus={open} type="search" placeholder={label} aria-label={label} value={input}
     maxLength={80} onFocus={()=>setOpen(true)} onKeyDown={e=>{if(e.key==='Escape')cancel()}}
     onChange={e=>{setInput(e.target.value);setOpen(true)}}/>
   </label>
   {open&&<button onClick={cancel}>取消</button>}
  </div>}
  {open?<div className="nb-results">
   <div className="nb-filters">
    <button aria-pressed={!only} onClick={()=>setOnly(false)}>{name||'场景库'}</button>
    <button aria-pressed={only} onClick={()=>setOnly(true)}>只搜语块</button>
   </div>
   {!input.trim()?<p className="nb-help">{only?'输入单词、短语或中文释义':'输入关键词，查找相关场景或个人表达。'}</p>:
    q===input.trim()?<Results q={q} restore={restore} scope={only?{...scope,kind:'sense'}:scope}/>:<p role="status">正在查找…</p>}
  </div>:<><RestorePosition when={ready} restore={restore}/>{children}</>}
 </div>;
}

function NewFolder({parent}:{parent?:string}){
 const [open,setOpen]=useState(false);
 return <>
  <button className="nb-tool" aria-label={parent?'新建子场景':'新建场景'} onClick={()=>setOpen(true)}><Glyph name="create"/></button>
  {open&&<SceneManagement initial="create" parent={parent} close={()=>setOpen(false)}/>}
 </>;
}

function Subfolders({items,tree=false}:{items:SceneItem[];tree?:boolean}){
 return <>{items.map(s=><a className={'il-row nb-dir'+(tree?' nb-child':'')} key={s.id} href={sceneHref(s.id)}>
  {tree?<Icon name="folder"/>:<Folder/>}
  <b>{s.display_name.split(' / ').at(-1)}</b><Glyph name="arr"/>
 </a>)}</>;
}

function Branch({folder}:{folder:Category}){
 const list=usePages(['overview',folder.id],cursor=>libraryApi.overview(folder.id,cursor));
 const children=list.data?.pages.flatMap(p=>p.items.filter(s=>!s.direct))??[];
 return <div className="nb-branch">
  {list.isPending&&<small>正在读取…</small>}
  {!children.length&&list.data&&<a className="nb-leaf" href={categoryHref(folder.id)}>查看文件夹内容</a>}
  <Subfolders items={children} tree/>
  <More list={list}/>
 </div>;
}

function Shelves({info}:{info:FolderIndex}){
 const {preference,remember}=useWordPreferences();
 const [tree,setTree]=useState(()=>preference(viewKey)==='tree');
 const [expanded,setExpanded]=useState(()=>preference('ownwords:scene-expanded'));
 const {categories,pins,organization:org}=info;
 useOrganizationUpdates(!!org?.configured&&org.waiting>0);
 return <>
  <div className="nb-line"><h2>我的场景</h2><button onClick={()=>{
   setTree(!tree);remember(viewKey,tree?'grid':'tree');
  }}><Glyph name={tree?'tiles':'list'}/>{tree?'网格':'目录'}</button></div>
  {org&&!!(org.waiting||org.failed||org.done)&&<p className="nb-progress" role="status">
   已整理 {org.done} 份{org.waiting>0&&(org.configured?' · 整理中 '+org.waiting:' · 待配置文本 AI 后整理 '+org.waiting)}
   {org.failed>0&&' · 需核对 '+org.failed}　未自动加入复习
  </p>}
  {!categories.length&&<div className="il-empty"><p>还没有保存到场景的表达</p><p>新建一个场景，或者先记录你想说的话。</p>
   <Capture className="il-button"><Icon name="plus"/>记录第一份表达</Capture></div>}
  <nav aria-label="场景分类" className={tree?'il-list nb-tree':'nb-grid'}>
   {categories.map(c=>{
    const show=expanded===c.id;
    return tree?<div key={c.id}>
     <div className="nb-parent">
      <a className="nb-dir" href={categoryHref(c.id)}><Folder name={c.name} color={c.color}/><b>{c.name}</b></a>
      <button aria-expanded={show} aria-label={(show?'收起':'展开')+c.name} onClick={()=>{
       const next=show?'':c.id;setExpanded(next);remember('ownwords:scene-expanded',next);
      }}>{show?<Icon name="down"/>:<Glyph name="arr"/>}</button>
     </div>
     {show&&<Branch folder={c}/>}
    </div>:<a key={c.id} href={categoryHref(c.id)} aria-label={c.name} title={c.name}>
     <Folder name={c.name} color={c.color} cover/><b>{c.name}</b>
    </a>;
   })}
  </nav>
  {!!pins?.length&&<>
   <div className="nb-line"><h2>置顶情景</h2></div>
   <div className="il-list nb-pins">{pins.map(n=><a className="il-row" key={n.id} href={intentHref(n.scene_id,n.id)}>
    <Glyph name="note"/><span><b>{n.label}</b><small>{n.path}</small></span><Glyph name="arr"/>
   </a>)}</div>
  </>}
  {!!info.unclassified&&<a className="il-aux" href="#library/scenes/unclassified">未归类的表达<span>{info.unclassified} 份　›</span></a>}
 </>;
}

function dateLabel(value:string,today:string){
 const date=new Date(value);
 const day=date.toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'});
 if(day===today)return '今天';
 if(Date.parse(today)-Date.parse(day)===86400000)return '昨天';
 return day.slice(0,4)===today.slice(0,4)?day.slice(5).replace('-','/'):day;
}
type Pages=ReturnType<typeof usePages<Awaited<ReturnType<typeof libraryApi.scene>>>>;
function NoteRows({list,sid,direct=false}:{list:Pages;sid:string;direct?:boolean}){
 const features=useContext(IntentFeatures);
 const [visible,setVisible]=useState(false);
 const info=list.data?.pages[0];
 const cards=list.data?.pages.flatMap(p=>p.items)??[];
 const pins=cards.filter(c=>c.pinned);
 const others=cards.filter(c=>!c.pinned);
 function section(rows:Card[],title:ReactNode,control:boolean){
  return rows.length>0&&<>
   <div className="nb-line"><h2>{title}</h2>
    {control&&<button aria-pressed={visible} onClick={()=>setVisible(!visible)}>
     {visible?<Glyph name="hide"/>:<Icon name="eye"/>}{visible?'隐藏语块':'显示语块'}
    </button>}
   </div>
   <div className="il-list">{rows.map(c=><div key={c.id} className="story-row"><a className="il-row nb-file" href={intentHref(sid,c.id)}>
    <Glyph name="note"/><span><span className="nb-title"><b>{c.label}</b>
     {c.updated_at&&info&&<time dateTime={c.updated_at}>{dateLabel(c.updated_at,info.study_day)}</time>}</span>
     {c.excerpt&&<small>{c.excerpt}</small>}
     {visible&&<span className="il-chunks">{c.preview.map(t=><span key={t.sense_id}>
      <VisibleTarget ids={t.link_id?[t.link_id]:[]} source="detail">{t.text}</VisibleTarget></span>)}
      {c.counts.senses>c.preview.length&&<small>另 {c.counts.senses-c.preview.length} 个</small>}</span>}
    </span>
   </a>{features.practice&&c.counts.links>0&&<a className="story-quick" href={'#library/story/'+sid+'/'+c.id}
    aria-label={'整合练习 · '+c.label} title="情景整合表达"><Glyph name="wave"/></a>}</div>)}</div>
  </>;
 }
 return <>
  {section(pins,<><Glyph name="pin"/>置顶</>,true)}
  {section(others,direct?'直接保存在这里':pins.length?'其他情景':'情景',!pins.length)}
  {list.isPending&&<p role="status">正在读取情景…</p>}
  <More list={list}/>
  {!!info?.counts.saved&&<Unfiled sid={sid}/>}
 </>;
}

function DirectNotes({sid}:{sid:string}){
 const list=usePages(['scene',sid],cursor=>libraryApi.scene(sid,cursor));
 return <NoteRows list={list} sid={sid} direct/>;
}

function Back({to,name}:{to:string;name:string}){
 return <a href={to} className="nb-back"><Glyph name="back"/><span>{name}</span></a>;
}
function Record({path}:{path:string}){
 return <Capture path={path} className="nb-record"><Glyph name="edit"/>记录表达</Capture>;
}
const blank=<p className="il-empty">文件夹还是空的。记录一条表达，试试第一个情景。</p>;

export function Overview({category}:{category?:string}){
 const list=usePages(['overview',category||''],cursor=>libraryApi.overview(category,cursor));
 const info=list.data?.pages[0];
 const folder=info?.selected;
 const rows=list.data?.pages.flatMap(p=>p.items)??[];
 const children=rows.filter(s=>!s.direct),direct=rows.filter(s=>s.direct&&s.counts.expressions);
 if(!category)return <Browse ready={!!info} header={()=><header className="nb-head nb-home">
  <h1>场景库</h1><NewFolder/><Capture className="nb-tool" label="记录表达"><Glyph name="edit"/></Capture>
 </header>}>
  {info&&<Shelves info={info}/>}
  {list.isPending&&<p role="status">正在读取场景…</p>}
  {list.error&&<More list={list}/>}
 </Browse>;
 if(!info||!folder)return <div className="il-page il-sub"><Back to={root} name="场景库"/>
  {list.isPending?'正在读取场景…':list.error?<More list={list}/>:'场景已变化，请返回场景库'}</div>;
 const name=folder.path||folder.name;
 return <Browse scope={{category:folder.name}} name={folder.name} ready header={()=><>
  <header className="nb-head"><Back to={root} name="场景库"/><NewFolder parent={name}/>
   <EditScene scene={{id:folder.virtual?'':folder.id,name}}/></header>
  <h1 className="nb-heading">{folder.name}</h1>
 </>}>
  {!!children.length&&<>
   <div className="nb-line"><h2>子场景</h2><small>{info.scene_count-rows.filter(s=>s.direct).length} 个文件夹</small></div>
   <div className="il-list"><Subfolders items={children}/></div>
  </>}
  <More list={list}/>
  {direct.map(s=><DirectNotes key={s.id} sid={s.id}/>)}
  {!folder.counts.expressions&&!children.length&&blank}
  <div className="il-actions il-footer">
   <Record path={name}/>
   <Start active={info.active??null} scene={{id:folder.id,name}} counts={folder.counts} folder virtual={folder.virtual}/>
  </div>
 </Browse>;
}

export function SceneDetail({sid}:{sid:string}){
 const list=usePages(['scene',sid],cursor=>libraryApi.scene(sid,cursor));
 const info=list.data?.pages[0];
 if(!info)return <div className="il-page il-sub"><Back to={root} name="场景库"/>
  {list.isPending?'正在读取场景…':<More list={list}/>}</div>;
 const [parent,child]=info.scene.display_name.split(' / ');
 return <Browse name={child||parent} scope={{scene_id:sid}} ready header={search=><>
  <header className="nb-head">
   <Back name={child?parent:'场景库'} to={child?categoryHref(sid):root}/>
   <button className="nb-tool" aria-label="在此搜索" onClick={search}><Icon name="search"/></button>
   <EditScene scene={info.scene}/>
  </header>
  <h1 className="nb-heading">{child||parent}</h1>
 </>}>
  <NoteRows list={list} sid={sid}/>
  {!info.counts.expressions&&blank}
  <div className="il-actions il-footer">
   <Record path={info.scene.name}/>
   <Start active={info.active} scene={info.scene} counts={info.counts}/>
  </div>
 </Browse>;
}
