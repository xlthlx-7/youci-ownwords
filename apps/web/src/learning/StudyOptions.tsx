import {useEffect,useState} from 'react';
import {Icon} from '../Icon';
import {HomeSheet} from '../home/HomeSheet';
import {useWordPreferences} from '../word-api';
import type {Order} from './api';
import {normalizeScene} from './draft';

const sceneKey='ownwords:learning-scene';
const idKey='ownwords:learning-scene-id';
const orderKey='ownwords:learning-order';
export const categories=['','工作','日常','旅游'];
type Scene={id:string;name:string};
const key=(name:string)=>normalizeScene(name).toLocaleLowerCase();

export function useStudyOptions(scenes:Scene[]|undefined,initial?:{scene:string;order:Order}){
 const {preference,remember}=useWordPreferences();
 const [choice,setChoice]=useState(()=>{
  const name=preference(sceneKey,initial?.scene);
  const id=preference(idKey);
  return {name:name==='default'&&!id?'':name,id:id==='custom'?'':id};
 });
 const [order,setOrder]=useState<Order>(()=>preference(orderKey,initial?.order)==='random'?'random':'ordered');
 // Existing scenes follow their id through renames. Unused categories may have no server id yet.
 const match=scenes?.find(s=>s.id===choice.id)??scenes?.find(s=>key(s.name)===key(choice.name));
 // A newly typed category gets an id only after the first expression is saved.
 useEffect(()=>{
  if(match&&match.id!==choice.id){
   remember(idKey,match.id);
   setChoice({id:match.id,name:match.name});
  }
 },[match,choice.id,remember]);
 const scene=match?.name??(choice.id&&scenes?'':choice.name);
 function chooseScene(name:string){
  const id=scenes?.find(s=>s.name===name)?.id||'';
  remember(sceneKey,name||'default');remember(idKey,id||(name?'custom':''));
  setChoice({name,id});
 }
 return {scene,sceneId:match?.id,scenes,order,chooseScene,chooseOrder:(v:Order)=>{remember(orderKey,v);setOrder(v)}};
}

type Options=ReturnType<typeof useStudyOptions>;
function ScenePicker({options,close}:{options:Options;close:()=>void}){
 const {scene,scenes,chooseScene}=options;
 const [search,setSearch]=useState('');
 const query=normalizeScene(search);
 const names=new Map(categories.slice(1).map(name=>[key(name),name]));
 if(scene)names.set(key(scene),scene);
 for(const s of scenes||[])names.set(key(s.name),s.name);
 const needle=key(query);
 const rows=[...names.values()].filter(name=>key(name).includes(needle)).sort((a,b)=>a.localeCompare(b,'zh-CN'));
 const parts=query.split(' / ');
 const valid=parts.length<=2&&parts.every(Boolean)&&Array.from(query).length<=40;
 function pick(name:string){chooseScene(name);close()}
 return <HomeSheet title="选择学习场景" close={close}>
  <div className="scene-search">
   <Icon name="search"/>
   <input type="search" aria-label="搜索或输入学习场景" placeholder="搜索或输入新场景" value={search} onChange={e=>setSearch(e.target.value)}/>
  </div>
  {(!query||'默认'.includes(query))&&<button type="button" className="scene-option" aria-pressed={!scene} onClick={()=>pick('')}>
   <span>默认<small>新学时按词推荐场景，复习时包含所有场景</small></span>{!scene&&<Icon name="check"/>}
  </button>}
  {rows.map(name=>{
   const [parent,child]=name.split(' / ');
   const nested=child&&!query&&names.has(key(parent));
   return <button key={name} type="button" className={'scene-option'+(nested?' scene-child':'')}
    aria-label={name} aria-pressed={scene===name} onClick={()=>pick(name)}>
    <span>{nested?child:name}</span>{scene===name&&<Icon name="check"/>}
   </button>;
  })}
  {query&&!names.has(needle)&&query!=='默认'&&(valid?
   <button type="button" className="scene-option scene-custom" onClick={()=>pick(query)}>
    <Icon name="plus"/><span>使用「{query}」<small>保存表达后加入场景库</small></span>
   </button>:<p role="status">场景最多两层，共 40 字。例如「工作 / 周会」。</p>)}
 </HomeSheet>;
}

export function StudyOptions({options,disabled}:{options:Options;disabled:boolean}){
 const {scene,order,chooseOrder}=options;
 const [open,setOpen]=useState(false);
 return <>
  <div className="learn-options">
   <div><span>学习场景</span>
    <button className="scene-trigger" type="button" aria-label={'学习场景，当前'+(scene||'默认')}
     aria-haspopup="dialog" aria-expanded={open} disabled={disabled} onClick={()=>setOpen(true)}>
     <Icon name="pin"/><span>{scene||'默认'}</span><Icon name="down"/>
    </button>
   </div>
   <div><span>新学顺序</span><div role="group" aria-label="新学顺序">
    {(['ordered','random'] as const).map(v=><button type="button" key={v} aria-pressed={v===order} disabled={disabled} onClick={()=>chooseOrder(v)}>{v==='ordered'?'顺序':'乱序'}</button>)}
   </div></div>
  </div>
  {open&&<ScenePicker options={options} close={()=>setOpen(false)}/>}
 </>;
}
