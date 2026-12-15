import {api} from '../api';
import {IntentFeatures} from '../intent/api';
import {useContext,useEffect,useId,useState} from 'react';
import type {ReactNode} from 'react';
import {useQuery} from '@tanstack/react-query';
import {Icon} from '../Icon';
import {Art,HomeSheet} from '../home/HomeSheet';
import {groupApi} from '../review/groups';
import {SceneChoices} from './StudyOptions';
import {catalog,displayChoice,matchScene,normalizeScene,pathKey,validScene} from './sceneCatalog';
import type {LearningBrief} from './api';

export function LessonFrame({title,group,children,back,action}:{title:string;group?:LearningBrief;children:ReactNode;back?:()=>void;action?:ReactNode}){
 const step=group?Math.min(group.total,group.processed+1):0;
 return <div className="lesson-page">
  <header className="lesson-nav">
   <button aria-label={back?'返回上一步':'返回首页'} onClick={back||(()=>{location.hash='home'})}><Icon name="back"/></button>
   <h1>{title}</h1>
   {action??(group?<span>{step} / {group.total}</span>:<span/>)}
  </header>
  {group&&group.total>0&&<div className="lesson-steps" aria-label={'第 '+step+' 词，共 '+group.total+' 词'}>
   {Array.from({length:group.total},(_,i)=><i key={i} className={i<group.processed?'done':i===group.processed?'current':''}/>)}
  </div>}
  {!!group?.invalid&&<p className="lesson-note" role="status">{group.invalid} 个词已在别处确认或词书有变动，已从本组移除。</p>}
  {children}
 </div>;
}
export function Hero({label,heading,detail,art='agenda',book=false}:{label:string;heading:ReactNode;detail?:ReactNode;art?:string;book?:boolean}){
 return <div className="lesson-hero">
  <div><span><Icon name={book?'cards':'pin'}/>{label}</span><h2>{heading}</h2>{detail&&<p>{detail}</p>}</div>
  <Art name={art}/>
 </div>;
}
export function Listen({text,lang='en-US',onStart}:{text:string;lang?:string;onStart?:()=>void}){
 const [error,setError]=useState('');
 useEffect(()=>{
  // Some browsers populate their voice list asynchronously after the first call.
  window.speechSynthesis?.getVoices();
  return ()=>window.speechSynthesis?.cancel();
 },[text]);
 function play(){
  const synth=window.speechSynthesis;
  if(!synth||!window.SpeechSynthesisUtterance){setError('当前设备不支持朗读');return}
  synth.cancel();setError('');
  const voices=synth.getVoices().filter(v=>v.localService);
  const voice=voices.find(v=>v.lang===lang)||voices.find(v=>v.lang.split(/[-_]/)[0]===lang.split('-')[0]);
  // Never let a browser choose an unverified default voice for personal sentences.
  if(!voice){setError('暂未找到对应的本地语音，可稍后再试。');return}
  const line=new SpeechSynthesisUtterance(text);
  line.lang=lang;line.rate=.9;line.voice=voice;
  if(onStart)line.onstart=onStart;
  line.onerror=e=>{if(!['canceled','interrupted'].includes(e.error))setError('暂时无法朗读，可继续学习')};
  synth.speak(line);
 }
 return <><button type="button" className="lesson-listen" aria-label={lang==='en-US'?'听发音':'朗读问题'} onClick={play}>
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" aria-hidden="true">
   <path d="M3 9h4l5-5v16l-5-5H3zM16 8q4 4 0 8M19 5q7 7 0 14"/>
  </svg>
 </button>{error&&<small role="status">{error}</small>}</>;
}
export function SceneField({value,change,disabled,preference=false}:{value:string;change:(s:string)=>void;disabled:boolean;preference?:boolean}){
 const features=useContext(IntentFeatures);
 const home=useQuery({queryKey:['review','home'],queryFn:groupApi.home,staleTime:15000,enabled:!features.confirm});
 const saved=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes'),staleTime:15000,enabled:features.confirm});
 const data=features.confirm?{scenes:saved.data?.items.flatMap(s=>s.name?[{id:s.id,name:s.name}]:[])??[]}:home.data;
 const [open,setOpen]=useState(false);
 const [edit,setEdit]=useState('');
 const id=useId();
 const parent=normalizeScene(value).split(' / ')[0] as keyof typeof catalog.paths;
 const examples=features.confirm&&Object.hasOwn(catalog.paths,parent)?catalog.paths[parent].map(n=>parent+' / '+n):[];
 const choices=[...new Set([...catalog.core,...catalog.extra,...(data?.scenes.map(s=>s.name)??[]),...examples])];
 const key=pathKey;
 const selected=(s:string)=>matchScene(data?.scenes,{id:'',name:s})?.name||normalizeScene(s);
 const normalized=key(preference?edit:value);
 const related=normalized&&!choices.some(v=>key(v)===normalized&&v.includes(' / '))?choices.filter(s=>key(s)!==normalized&&(key(s).includes(normalized)||normalized.includes(key(s))||key(s).split(' / ').at(-1)===normalized.split(' / ').at(-1))).slice(0,4):[];
 const options=<datalist id={id}>{choices.map(s=><option key={s} value={s}/>)}</datalist>;
 const relatedScenes=related.length>0&&<div className="lesson-tags" aria-label="相关场景">
  {related.map(s=><button type="button" key={s} disabled={disabled} onClick={()=>preference?setEdit(s):change(s)}>{s}</button>)}
 </div>;
 if(!preference)return <>
  <label>具体场景<input list={id} placeholder="例如 工作 / 周会" maxLength={40} value={value} disabled={disabled}
   onChange={e=>change(e.target.value)} onBlur={()=>{if(value&&selected(value)!==value)change(selected(value))}}/></label>
  {options}{relatedScenes}
 </>;
 return <>
  <button type="button" disabled={disabled} className="lesson-change" onClick={()=>{setEdit(value);setOpen(true)}}><Icon name="pin"/>{value?displayChoice(value,data?.scenes):catalog.auto} <Icon name="down"/></button>
  {open&&<HomeSheet title="只为当前词换场景" close={()=>setOpen(false)}>
   <p>下一个词沿用本组的学习场景。</p>
   <SceneChoices scene={edit} scenes={data?.scenes} pick={setEdit} temporary/>
   <div className="scene-apply"><small>本词使用 · {edit?displayChoice(edit,data?.scenes):catalog.auto}</small>
    <button type="button" className="primary full" disabled={!!edit&&!validScene(edit)} onClick={()=>{change(edit?selected(edit):'');setOpen(false)}}>用这个场景</button>
   </div>
  </HomeSheet>}
 </>;
}
