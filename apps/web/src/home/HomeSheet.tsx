import {useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import {useQuery} from '@tanstack/react-query';
import {wordApi,useWordPreferences} from '../word-api';
import {useAccountStorage} from '../account-context';
import {Icon} from '../Icon';
import {ErrorBox} from '../UI';
import type {HomeScope} from '../review/groups';
import {draftPrefix,draftRoute} from '../learning/draft';

export function Art({name}:{name:string}){
 return <svg aria-hidden="true" className="study-art"><use href={'/home-art.svg#'+name}/></svg>;
}

export function HomeSheet({title,close,children}:{title:string;close:()=>void;children:ReactNode}){
 const ref=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
  const dialog=ref.current!;
  const overflow=document.body.style.overflow;
  document.body.style.overflow='hidden';
  dialog.showModal();
  return ()=>{dialog.close();document.body.style.overflow=overflow};
 },[]);
 return <dialog ref={ref} className="choice-sheet study-sheet" aria-label={title}
  onCancel={e=>{e.preventDefault();close()}} onClick={e=>{
   const r=e.currentTarget.getBoundingClientRect();
   if(e.target===e.currentTarget&&(e.clientY<r.top||e.clientY>r.bottom||e.clientX<r.left||e.clientX>r.right))close();
  }}>
  <div className="choice-handle"/>
  <div className="choice-heading"><h2>{title}</h2><button type="button" className="choice-close" aria-label="关闭" onClick={close}>×</button></div>
  <div className="study-list">{children}</div>
 </dialog>;
}

export function Option({title,detail,art,choose,selected}:{title:string;detail?:string;art?:string;choose:()=>void;selected?:boolean}){
 return <button className="study-option" onClick={choose} aria-pressed={selected}>
  {art&&<Art name={art}/>}<span>{title}{detail&&<small>{detail}</small>}</span>
  <Icon name={selected?'check':'arrow'}/>
 </button>;
}

export function ScopeList({items,bank,id,choose,senseMode}:{items:HomeScope[];bank:boolean;senseMode?:boolean;id?:string;choose:(id:string)=>void}){
 const [search,setSearch]=useState('');
 const rows=items.filter(s=>s.name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
 return <>
  {items.length>5&&<input type="search" aria-label="搜索范围" placeholder={bank?'搜索词库':'搜索场景'} value={search} onChange={e=>setSearch(e.target.value)}/>}
  {rows.map(s=><Option key={s.id} title={s.name} selected={id===s.id} art={bank?'words':'scene'}
   detail={s.total!==undefined?'已学 '+s.covered+' / '+s.total+' 词 · 未学 '+s.unseen+' 词':s.pending+s.due?(senseMode?'待首练 ':'新学 ')+s.pending+' 项 · 复习 '+s.due+' 项':s.next_due_on?'下次复习 · '+s.next_due_on:bank?'选词，添加自己的场景':'记录一条新表达'}
   choose={()=>choose(s.id)}/>)}
  {!rows.length&&<p className="muted small">没有匹配的{bank?'词库':'场景'}</p>}
  <a href={bank?'#wordbanks':'#library/scenes'} className="text-link">{bank?'管理词库':'管理场景'}</a>
 </>;
}

type Draft={title:string;route:string;wordStart?:string};
export function useHomeDrafts(){
 const storage=useAccountStorage();
 const drafts:Draft[]=[];
 try{
  for(const key of storage.keys('ownwords:')){
   const creation=key.match(/^ownwords:creation:v1:(scene|custom|word)(?::([^/]+))?$/);
   const manual=key.match(/^ownwords:draft:((?:manual\/(?:scene|word)\/[^/]+)|scene|custom|word)$/);
   if(!key.startsWith(draftPrefix)&&!creation&&!manual&&key!=='ownwords:anchor-draft:v1'&&key!=='ownwords:batch-import:v1')continue;
   try{
    const d=JSON.parse(storage.getItem(key)||'null');
    if(!d)continue;
    if(key.startsWith(draftPrefix)&&d.context){
     drafts.push({title:[d.context.target?.text||d.scene||'场景表达',d.idea||d.zh||'继续填写'].join(' · ').slice(0,44),
      route:draftRoute(key.slice(draftPrefix.length))});
    }else if(creation&&(d.original||d.scene||d.task||d.messages?.length||d.reviewForm||d.pending)){
     drafts.push({title:d.scene||d.reviewForm?.title||(creation[1]==='custom'?'导入材料':'个人表达'),
      route:(creation[1]==='word'?'legacy/word':'new/'+creation[1])+(creation[2]?'/'+creation[2]:'')});
    }else if(manual&&(d.form?.en||d.form?.zh||d.form?.original_text||d.form?.title)){
     drafts.push({title:d.form.title||'手动录入',route:manual[1].startsWith('manual/')?manual[1]:'manual/'+manual[1]});
    }else if(key==='ownwords:anchor-draft:v1'&&(d.form||d.answer||d.messages?.length||d.pending)){
     drafts.push({title:'词汇表达草稿',route:'new/word',wordStart:JSON.stringify({bankId:d.bankId,word:d.word,scene:d.scene})});
    }else if(key==='ownwords:batch-import:v1'&&d.text){
     drafts.push({title:'批量导入',route:'new/custom/batch'});
    }
   }catch{/* A corrupt local draft must not hide other entries. */}
  }
 }catch{/* Storage may be unavailable in private browsing. */}
 return drafts;
}

export function WordPicker({bank,draft}:{bank:HomeScope;draft?:string}){
 const {remember}=useWordPreferences();
 const [text,setText]=useState(''),[term,setTerm]=useState(''),[offset,setOffset]=useState(0);
 useEffect(()=>{const timer=setTimeout(()=>{setTerm(text.trim());setOffset(0)},180);return ()=>clearTimeout(timer)},[text]);
 const list=useQuery({queryKey:['bank-learning',bank.id,'all','bank',term,offset/20],
  queryFn:()=>wordApi.learning(bank.id,'all','bank',term,offset)});
 function choose(word:string,meaning:string){
  if(list.data?.sense_mode){
   window.location.hash='learn/word/'+encodeURIComponent(word)+'/'+encodeURIComponent(meaning);
   return;
  }
  if(bank.id==='unassigned'){window.location.hash='manual/word/'+encodeURIComponent(word);return}
  const next=JSON.stringify({bankId:bank.id,word,scene:''});
  if(draft&&draft!==next&&!window.confirm('已有未保存的词汇草稿。确定用这个词开始并替换原草稿吗？'))return;
  remember('ownwords:word-start',next);
  window.location.hash='new/word';
 }
 return <>
  <input type="search" aria-label="搜索单词或释义" placeholder="搜索单词或释义" value={text} onChange={e=>setText(e.target.value)}/>
  <ErrorBox error={list.error}/>
  {list.isPending?<p role="status">正在读取词汇…</p>:list.data?.items.map(w=>
   <Option key={JSON.stringify([w.text,w.meaning])} title={w.text} detail={w.meaning} choose={()=>choose(w.text,w.meaning)}/>)}
  {list.data&&!list.data.items.length&&<p>{term?'没有找到词汇':'这个词库还没有词汇。'} <a className="text-link" href={'#wordbanks/'+bank.id}>查看词库</a></p>}
  {list.data&&list.data.total>20&&<div className="pagination">
   <button disabled={!offset} onClick={()=>setOffset(offset-20)}>上一页</button>
   <span>{offset/20+1} / {Math.ceil(list.data.total/20)}</span>
   <button disabled={offset+20>=list.data.total} onClick={()=>setOffset(offset+20)}>下一页</button>
  </div>}
 </>;
}
