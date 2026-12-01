import {useEffect,useRef,useState} from 'react';
import {Icon} from './Icon';
export interface Choice {value:string;label:string;description?:string;child?:boolean}
export function ChoiceSheet({title,options,value,onChoose,onClose,searchable=true}:{searchable?:boolean;title:string;options:Choice[];value:string;onChoose:(value:string)=>void;onClose:()=>void}){
 const dialog=useRef<HTMLDialogElement>(null),[search,setSearch]=useState('');
 useEffect(()=>{const previous=document.activeElement as HTMLElement|null;const overflow=document.body.style.overflow;document.body.style.overflow='hidden';dialog.current?.showModal();return()=>{dialog.current?.close();document.body.style.overflow=overflow;previous?.focus()}},[]);
 const visible=options.filter(o=>(o.label+' '+(o.description||'')).toLowerCase().includes(search.trim().toLowerCase()));
 return <dialog ref={dialog} className="choice-sheet" aria-labelledby="choice-title" onCancel={e=>{e.preventDefault();onClose()}} onClick={e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)onClose()}}}>
 <div className="choice-handle"/><div className="choice-heading"><h2 id="choice-title">{title}</h2><button autoFocus type="button" className="choice-close" aria-label="关闭" onClick={onClose}>×</button></div>
 {searchable&&<div className="choice-search"><Icon name="search"/><input aria-label={'搜索'+title.replace('选择','')} placeholder={'搜索'+title.replace('选择','')} value={search} onChange={e=>setSearch(e.target.value)}/></div>}
 <div className="choice-options" role="group" aria-label={title}>{visible.map(o=><button key={o.value} type="button" aria-pressed={o.value===value} className={'choice-option'+(o.value===value?' active':'')+(o.child&&!search?' child':'')} onClick={()=>{onChoose(o.value);onClose()}}><span><strong>{o.label}</strong>{o.description&&<small>{o.description}</small>}</span>{o.value===value&&<Icon name="check"/>}</button>)}{!visible.length&&<p className="muted small">没有找到匹配项</p>}</div>
 </dialog>;
}
