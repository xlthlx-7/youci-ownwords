import {useEffect,useRef,useState} from 'react';
import {Icon} from '../Icon';
import {HomeSheet} from '../home/HomeSheet';
import {useWordPreferences} from '../word-api';
import type {Order} from './api';
import {catalog,categoryKey,displayChoice,displayScene,isMode,matchScene,normalizeScene,uniqueRoots,validScene} from './sceneCatalog';
import type {Scene} from './sceneCatalog';

const sceneKey='ownwords:learning-scene';
const idKey='ownwords:learning-scene-id';
const recentKey='ownwords:recent-scenes';
const orderKey='ownwords:learning-order';
const presets=[...catalog.core,...catalog.extra];

function readRecent(raw:string,scenes?:Scene[]):Scene[]{
 try{
  const list:Scene[]=JSON.parse(raw||'[]');
  if(!Array.isArray(list))return [];
  return uniqueRoots(list.flatMap(item=>{
   if(typeof item?.id!=='string'||typeof item.name!=='string'||!validScene(item.name))return [];
   const found=matchScene(scenes,item);
   return found?[found]:item.id&&scenes?[]:[item];
  })).slice(0,3);
 }catch{return []}
}

export function useStudyOptions(scenes:Scene[]|undefined,initial?:{scene:string;order:Order}){
 const {preference,remember}=useWordPreferences();
 const [choice,setChoice]=useState(()=>{
  const name=preference(sceneKey,initial?.scene);
  const id=preference(idKey);
  return {name:isMode(name)?'':name,id:id==='custom'||isMode(name)?'':id};
 });
 const [order,setOrder]=useState<Order>(()=>preference(orderKey,initial?.order)==='random'?'random':'ordered');
 const match=matchScene(scenes,choice);
 const recentRaw=preference(recentKey);
 const recent=readRecent(recentRaw,scenes);
 const updatedRecent=JSON.stringify(recent.map(({id,name})=>({id,name})));
 useEffect(()=>{
  if(scenes&&recentRaw&&updatedRecent!==recentRaw)remember(recentKey,updatedRecent);
  if(!scenes||(!choice.id&&!match))return;
  const id=match?.id||'',name=match?.name||'';
  if(id!==choice.id||name!==choice.name){
   remember(sceneKey,name||'default');remember(idKey,id);
   setChoice({id,name});
  }
 },[choice,match,scenes,remember,recentRaw,updatedRecent]);
 const scene=match?.name??(choice.id&&scenes?'':choice.name);
 function chooseScene(value:string){
  const selected=matchScene(scenes,{name:value,id:''});
  const name=selected?.name??displayScene(value);
  const id=selected?.id||'';
  remember(sceneKey,name||'default');remember(idKey,id||(name?'custom':''));
  if(name){
   const rest=recent.filter(s=>s.name!==name&&(!id||s.id!==id));
   remember(recentKey,JSON.stringify([{name,id},...rest.map(({id,name})=>({id,name}))].slice(0,3)));
  }
  setChoice({name,id});
 }
 return {scene,sceneId:match?.id,scenes,order,recent,chooseScene,chooseOrder:(v:Order)=>{remember(orderKey,v);setOrder(v)}};
}

type Options=ReturnType<typeof useStudyOptions>;
type PickerProps={scenes?:Scene[];recent?:Scene[];scene:string;pick:(name:string)=>void;temporary?:boolean};
export function SceneChoices({scene,scenes=[],recent=[],pick,temporary=false}:PickerProps){
 const [search,setSearch]=useState('');
 const input=useRef<HTMLInputElement>(null);
 const [custom,setCustom]=useState(false);
 const query=normalizeScene(search);
 const needle=categoryKey(query);
 const saved=uniqueRoots(scenes.filter(s=>!isMode(s.name)),scenes.find(s=>s.name===scene)?.id);
 const names=new Set(saved.map(s=>s.name));
 if(scene&&!isMode(scene))names.add(scene);
 const present=new Set(Array.from(names,categoryKey));
 for(const name of presets)if(!present.has(categoryKey(name)))names.add(name);
 const rows=[...names].filter(name=>categoryKey(name).includes(needle)).sort((a,b)=>a.localeCompare(b,'zh-CN'));
 function option(value:string,quick=false){
  const name=names.has(value)?value:matchScene(saved,{id:'',name:value})?.name??value;
  const title=displayChoice(name,scenes);
  const selected=scene===name;
  return <button key={name} type="button" className="scene-option"
    aria-label={(quick?'最近使用，':'')+title} aria-pressed={selected} onClick={()=>pick(name)}>
   <span>{title}</span>{selected&&<Icon name="check"/>}
  </button>;
 }
 const others=rows.filter(name=>!presets.includes(displayScene(name)));
 return <div className="scene-catalog">
  <div className="scene-search">
   <Icon name="search"/>
   <input type="search" ref={input} aria-label="搜索或输入学习场景" placeholder={custom?'例如 亲子 / 睡前聊天':'搜索或输入新场景'} value={search} onChange={e=>setSearch(e.target.value)}/>
  </div>
  {custom&&!query&&<p className="scene-help" role="status">输入场景名称，可用「/」添加第二层。确认保存表达后才会创建。</p>}
  {(!query||catalog.auto.includes(query)||isMode(query)&&!query.includes(' / '))&&<button type="button" className="scene-option" aria-pressed={!scene} onClick={()=>pick('')}>
   <span>{catalog.auto}<small>{temporary?'按这次想说的事推荐场景':'按词推荐场景，复习时包含所有场景'}</small></span>{!scene&&<Icon name="check"/>}
  </button>}
  {query?<>{rows.map(name=>option(name))}
   {!rows.some(n=>categoryKey(n)===needle)&&!isMode(query)&&(validScene(query)?
    <button type="button" className="scene-option scene-custom" onClick={()=>pick(displayScene(query))}>
     <Icon name="plus"/><span>使用「{displayScene(query)}」<small>保存表达后加入场景库</small></span>
    </button>:<p role="status">场景最多两层，共 40 字。例如「工作 / 周会」。</p>)}
   {isMode(query)&&query.includes(' / ')&&<p role="status">智能匹配是一种选择方式，请换一个场景名称。</p>}
  </>:<>
   {!!recent.length&&<><h3>最近使用</h3><div className="scene-quick">{recent.map(s=>option(s.name,true))}</div></>}
   <h3>常用场景</h3><div className="scene-grid">{catalog.core.map(n=>option(n))}</div>
   <h3>更多场景</h3><div className="scene-grid">{catalog.extra.map(n=>option(n))}</div>
   <button type="button" className="scene-option scene-custom" onClick={()=>{setCustom(true);input.current?.focus()}}>
    <Icon name="plus"/><span>自定义场景</span>
   </button>
   {!!others.length&&<><h3>我的场景</h3>{others.map(n=>option(n))}</>}
  </>}
 </div>;
}

export function StudyOptions({options,disabled}:{options:Options;disabled:boolean}){
 const {scene,order,chooseOrder}=options;
 const [open,setOpen]=useState(false);
 const label=scene?displayChoice(scene,options.scenes):catalog.auto;
 return <>
  <div className="learn-options">
   <div><span>学习场景</span>
    <button className="scene-trigger" type="button" aria-label={'学习场景，当前'+label}
     aria-haspopup="dialog" aria-expanded={open} disabled={disabled} onClick={()=>setOpen(true)}>
     <Icon name="pin"/><span>{label}</span><Icon name="down"/>
    </button>
   </div>
   <div><span>新学顺序</span><div role="group" aria-label="新学顺序">
    {(['ordered','random'] as const).map(v=><button type="button" key={v} aria-pressed={v===order} disabled={disabled} onClick={()=>chooseOrder(v)}>{v==='ordered'?'顺序':'乱序'}</button>)}
   </div></div>
  </div>
  {open&&<HomeSheet title="选择学习场景" close={()=>setOpen(false)}>
   <SceneChoices {...options} pick={name=>{options.chooseScene(name);setOpen(false)}}/>
  </HomeSheet>}
 </>;
}
