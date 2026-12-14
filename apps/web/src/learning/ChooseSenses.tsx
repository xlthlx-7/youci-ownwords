import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {wordApi} from '../word-api';
import {Icon} from '../Icon';
import {VisibleTarget} from '../review/VisibleTarget';
import {keyFor,sameSense} from './draft';
import type {Draft,Sense} from './draft';

type Props={draft:Draft;patch:(next:Partial<Draft>)=>void;busy:boolean;more:()=>void;askAI?:()=>void};
export function ChooseSenses({draft,patch,busy,more,askAI}:Props){
 const [manual,setManual]=useState(false);
 const [text,setText]=useState(''),[meaning,setMeaning]=useState('');
 const term=text.trim();
 const lookup=useQuery({queryKey:['meanings',term],queryFn:()=>wordApi.meanings(term),enabled:manual&&!!term,staleTime:60000});
 const {focus,hints}=draft;
 const candidates=[...focus,...hints.items.filter(t=>!focus.some(f=>sameSense(t,f)))];
 function toggle(s:Sense){
  const exists=focus.some(t=>sameSense(t,s));
  const rest=focus.filter(t=>t.text.toLowerCase()!==s.text.toLowerCase());
  if(exists||rest.length<3)patch({focus:exists?rest:[...rest,s],quotes:[]});
 }
 return <>
  <h2>你想练哪个说法？</h2>
  <p className="lesson-note">可以选 1 至 3 个语块，也可以只保存表达。</p>
  <div className="lesson-box"><small>你刚才说</small><p>{draft.idea}</p></div>
  <div className="lesson-row"><h3>适合这次表达的说法</h3>
   {hints.next_offset!==null&&<button disabled={busy} onClick={more}><Icon name="refresh"/>换一批</button>}
  </div>
  <div className="sense-list">{candidates.map(item=>{
   const active=focus.some(t=>sameSense(t,item));
   return <button key={keyFor(item)} type="button" aria-pressed={active} onClick={()=>toggle(item)}
    disabled={busy||(!active&&focus.length===3&&!focus.some(t=>t.text.toLowerCase()===item.text.toLowerCase()))}>
    <span><VisibleTarget ids={item.link_id?[item.link_id]:[]} source="target"><strong>{item.text}</strong> · {item.meaning}</VisibleTarget>
     {item.reason&&<small>{item.reason}</small>}</span><i>{active&&<Icon name="check"/>}</i>
   </button>;
  })}</div>
  {!candidates.length&&<p className="lesson-note">暂时没找到贴切的说法，可以自己填一个。</p>}
  <div className="lesson-links">
   {focus.length<3&&<button onClick={()=>setManual(!manual)} disabled={busy}>{manual?'收起':'＋ 添加自己的说法'}</button>}
   {askAI&&<button disabled={busy} onClick={askAI}>让 AI 再推荐</button>}
  </div>
  {manual&&focus.length<3&&<form className="lesson-box" onSubmit={e=>{
   e.preventDefault();if(!term||!meaning.trim())return;
   const item={text:term,meaning:meaning.trim()};
   if(!focus.some(s=>sameSense(s,item)))toggle(item);
   setText('');setMeaning('');setManual(false);
  }}>
   <label>单词或短语<input value={text} maxLength={80} onChange={e=>{setText(e.target.value);setMeaning('')}} placeholder="push back"/></label>
   <label>这里的意思<input value={meaning} maxLength={200} onChange={e=>setMeaning(e.target.value)} placeholder="推迟"/></label>
   {!!lookup.data?.meanings.length&&<div className="lesson-tags"><small>沿用已有义项</small>
    {lookup.data.meanings.map(s=><button key={s} type="button" onClick={()=>setMeaning(s)}>{s}</button>)}</div>}
   <button className="lesson-secondary" type="submit" disabled={busy||!term||!meaning.trim()}>加入这次表达</button>
  </form>}
 </>;
}
