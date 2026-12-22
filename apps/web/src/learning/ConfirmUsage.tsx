import {useContext,useState} from 'react';
import {IntentControls} from '../intent/IntentControls';
import {IntentFeatures} from '../intent/api';
import type {Assistant} from '../intent/assignment';
import {positions} from '../links/LinkConfirm';
import {Icon} from '../Icon';
import {Listen,SceneField} from './LessonParts';
import {highlights,quotesFor,sameSense} from './draft';
import type {Draft} from './draft';

export function ConfirmUsage({draft:d,patch,busy,assistant}:{draft:Draft;patch:(value:Partial<Draft>)=>void;busy:boolean;assistant:Assistant}){
 const features=useContext(IntentFeatures);
 const [editing,setEditing]=useState(!d.en||!d.zh);
 const lines=d.en.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 const quotes=quotesFor(d);
 function update(index:number,patchQuote:Partial<typeof quotes[number]>){
  const next={...quotes[index],...patchQuote};
  if(features.confirm&&patchQuote.occurrence===undefined){
   next.occurrence=positions(lines[next.sentence]||'',next.quote.trim()).length>1?-1:0;
  }
  patch({quotes:quotes.map((q,i)=>index===i?next:q)});
 }
 const ambiguous=quotes.some(q=>q.sentence<0||q.occurrence<0);
 const missing=quotes.some(q=>positions(lines[q.sentence]||'',q.quote.trim())[q.occurrence]===undefined);
 return <>
  <h2>这就是你想说的吗？</h2>
  {d.idea&&<p className="lesson-note">你的原意 · {d.idea}</p>}
  <div className="lesson-box">
   <div className="lesson-row"><h3>我的表达</h3>
    {d.en&&<Listen text={d.en}/>}
    <button disabled={busy} onClick={()=>setEditing(!editing)}><Icon name="edit"/>{editing?'预览':'修改'}</button>
   </div>
   {editing&&<>
    <label>英文<textarea lang="en" placeholder="每行一句，与中文逐行对应" rows={3} maxLength={4000} value={d.en} disabled={busy}
     onChange={e=>{const en=e.target.value;patch({en,quotes:quotesFor({...d,en},true)})}}/></label>
    <label>中文<textarea rows={2} value={d.zh} maxLength={4000} placeholder="每行写下对应的中文" disabled={busy} onChange={e=>patch({
     zh:e.target.value,...(d.suggestion?{selection:undefined,suggestion:undefined,intent:'',assistNote:'中文已修改，请重新归纳或手动选择情景。'}:{})
    })}/></label>
   </>}
   {d.en&&(!editing||quotes.length>0)&&<div lang="en" className="lesson-example">
    {highlights({...d,quotes}).map((row,i)=><p key={i}>{row.map((s,j)=>s.marked?<mark key={j}>{s.text}</mark>:s.text)}</p>)}
   </div>}
   {!editing&&<p className="lesson-note">{d.zh}</p>}
   {missing&&d.en&&<small role="status">{ambiguous?'同一个语块出现多次，请选择要练习的那一处。':'有语块还未在英文中找到。可修改英文，或在下方填写实际出现的词形。'}</small>}
  </div>
  {!!d.pool?.length&&<fieldset className="story-pool" disabled={busy}>
   <legend>加入复习 · 已选 {d.focus.length} 项</legend>
   {d.pool.map((option,i)=>{
    const locked=!!d.context.target&&sameSense(option,d.context.target);
    const active=d.focus.some(f=>sameSense(f,option));
    const hint=d.options?.find(o=>sameSense(o,option));
    const missingHint=hint&&!lines[hint.sentence_index]?.includes(hint.quote);
    return <label key={option.text}>
     <input type="checkbox" disabled={locked||(!active&&!!missingHint)} checked={active} onChange={()=>{
      const focus=active?d.focus.filter(f=>!sameSense(f,option)):[...d.focus,option];
      patch({stage:'confirm',focus,quotes:quotesFor({...d,focus},true)});
     }}/>
     <span><b lang="en">{option.text}</b> {option.meaning}</span>
     <small>{locked?'目标词':missingHint?'原文已改':hint?'第 '+(hint.sentence_index+1)+' 句':i===0?'核心语块':'自选'}</small>
    </label>;
   })}
   <p className="lesson-note">{d.context.target?'目标词固定，其他语块按需勾选。':'可以自由增减，取消全部只保存表达。'}</p>
  </fieldset>}
  <div className="lesson-row"><h3>{quotes.length?'这次练什么':'这次说什么'}</h3></div>
  <div className="lesson-box usage-fields">
   {features.confirm&&quotes.length?<IntentControls draft={d} patch={patch} busy={busy} assistant={assistant}/>:<>
   <SceneField value={d.reviewScene} change={reviewScene=>patch({reviewScene})} disabled={busy}/>
   {!features.confirm&&<label>情景<input value={d.intent} maxLength={300} disabled={busy} placeholder="例如 把周会推迟半小时" onChange={e=>patch({intent:e.target.value})}/></label>}
   </>}
   {quotes.map((q,i)=>{
    const matches=positions(lines[q.sentence]||'',q.quote.trim());
    const invalid=matches[q.occurrence]===undefined;
    if(d.pool?.length&&!editing&&!invalid&&matches.length===1)return null;
    return <div key={q.word} className="quote-field">
     <strong>{q.word} <span>· {q.gloss}</span></strong>
     {(editing||invalid||lines.length>1||matches.length>1)&&<>
      {lines.length>1&&<label>所在句<select value={q.sentence} disabled={busy} onChange={e=>update(i,{sentence:Number(e.target.value)})}>
       {q.sentence<0&&<option value={-1} disabled>选择所在句</option>}
       {lines.map((line,n)=><option key={n} value={n}>第 {n+1} 句 · {line}</option>)}
      </select></label>}
      <label>原句中的词形<input aria-invalid={invalid} maxLength={1000} value={q.quote} disabled={busy} placeholder="从英文原句中摘取" onChange={e=>update(i,{quote:e.target.value})}/></label>
      {matches.length>1&&<label>引用位置<select value={q.occurrence} disabled={busy} onChange={e=>update(i,{occurrence:Number(e.target.value)})}>
       {q.occurrence<0&&<option value={-1} disabled>选择引用位置</option>}
       {matches.map((_,n)=><option key={n} value={n}>第 {n+1} 处</option>)}</select></label>}
     </>}
    </div>;
   })}
  </div>
  {d.warnings.map((text,i)=><p className="lesson-note" key={i}>{text}</p>)}
 </>;
}
