import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../api';
import {ErrorBox} from '../UI';
import {Icon} from '../Icon';
import {HomeSheet} from '../home/HomeSheet';
import {refreshMaterialViews} from '../expression-cache';
import {categoryKey,displayChoice} from '../learning/sceneCatalog';
import {intentHref,libraryApi} from './api';
import type {Intent,NoteChange} from './api';
import {Glyph} from './NotebookIcons';

type Props={sid:string;note:Intent};
export function NoteActions({sid,note}:Props){
 const cache=useQueryClient();
 const [sheet,setSheet]=useState<'menu'|'rename'|'move'>();
 const [original,setOriginal]=useState(note);
 const [name,setName]=useState('');
 const [filter,setFilter]=useState('');
 const folders=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes'),enabled:sheet==='move',retry:false});
 const change=useMutation({
  mutationFn:({data,source}:{data:NoteChange;source:Intent})=>libraryApi.changeNote(sid,source,data),
  onSuccess:async result=>{
   const moved=result.scene_id!==sid;
   setSheet(undefined);
   await refreshMaterialViews(cache,moved?'none':'active');
   if(moved&&location.hash===intentHref(sid,note.id))location.replace(intentHref(result.scene_id,result.id));
  },
  onError:()=>void refreshMaterialViews(cache),
 });
 const pending=change.isPending;
 const close=()=>{if(!pending){setSheet(undefined);change.reset()}};
 const toggle=()=>change.mutate({source:note,data:{action:'pin',pinned:!note.pinned}});
 const label=note.pinned?'取消置顶':'置顶情景';
 const rows=folders.data?.items.flatMap(i=>i.name&&i.scene_version?[{id:i.id,name:i.name,version:i.scene_version}]:[])??[];
 const visible=rows.filter(i=>categoryKey(i.name).includes(categoryKey(filter)));
 return <>
  <button className="nb-tool" aria-label={label} aria-pressed={!!note.pinned} disabled={pending} onClick={toggle}><Glyph name="pin"/></button>
  <button className="nb-tool" aria-label="情景选项" disabled={pending} onClick={()=>{
   setOriginal(note);setName(note.label);setFilter('');change.reset();setSheet('menu');
  }}><Icon name="more"/></button>
  {!sheet&&change.error&&<HomeSheet title="未能置顶" close={close}><ErrorBox error={change.error}/></HomeSheet>}
  {sheet&&<HomeSheet title={sheet==='rename'?'重命名情景':sheet==='move'?'移动到':'情景选项'} close={close}
   back={sheet==='menu'?undefined:()=>{if(!pending){change.reset();setSheet('menu')}}}>
   {sheet==='menu'?<>
    <button className="il-manager-row" onClick={()=>setSheet('rename')}><Icon name="edit"/>重命名情景</button>
    <button className="il-manager-row" onClick={()=>setSheet('move')}><Icon name="folder"/>移动到…</button>
   </>:sheet==='rename'?<form className="il-form" onSubmit={e=>{e.preventDefault();
    if(!pending)change.mutate({source:original,data:{action:'rename',label:name.trim()}})}}>
    <label>情景名称<input required autoFocus maxLength={24} value={name} disabled={pending} onChange={e=>setName(e.target.value)}/></label>
    <button className="il-button" disabled={pending||Array.from(name.trim()).length<2||name.trim()===original.label}>保存名称</button>
   </form>:<>
    <p className="nb-help">「{original.label}」的全部表达和用法会一起移动，保留复习进度。</p>
    <input aria-label="搜索目标文件夹" type="search" value={filter} onChange={e=>setFilter(e.target.value)} placeholder="搜索文件夹"/>
    <ErrorBox error={folders.error}/>
    {folders.isPending?<p role="status">正在读取文件夹…</p>:!visible.length&&<p>没有匹配的文件夹</p>}
    {visible.map(r=><button key={r.id} className="il-manager-row" disabled={pending||r.id===sid}
     onClick={()=>change.mutate({source:original,data:{action:'move',scene_id:r.id,scene_version:r.version}})}>
     <Icon name="folder"/><span>{displayChoice(r.name,rows)}</span>{r.id===sid&&<small>当前位置</small>}
    </button>)}
   </>}
   <ErrorBox error={change.error}/>
  </HomeSheet>}
 </>;
}
