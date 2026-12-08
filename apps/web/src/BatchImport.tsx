import {useEffect,useRef,useState} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import {useAccountStorage} from './account-context';
import {api,ApiError} from './api';
import type {ExpressionInput} from './api';
import {parseBatchImport} from './batch-import';
import type {BatchDraft} from './batch-import';
import {count} from './creation-state';
import {Icon} from './Icon';

const storageKey='ownwords:batch-import:v1';
interface SavedSection {id:string;title:string;firstSentenceId:string;sentenceCount:number}
interface Draft {
 text:string;
 reviewing:boolean;
 preview?:ReturnType<typeof parseBatchImport>;
 pendingId?:string;
 saved?:SavedSection[];
}
const emptyDraft:Draft={text:'',reviewing:false};

export function CustomImportModes({active}:{active:'ai'|'batch'}){
 return <nav className="custom-import-modes" aria-label="自定义材料方式">
  <a href="#new/custom" aria-current={active==='ai'?'page':undefined}>AI 补齐</a>
  <a href="#new/custom/batch" aria-current={active==='batch'?'page':undefined}>批量导入</a>
 </nav>;
}

function materialError(item:BatchDraft){
 if(!item.title.trim())return '请填写标题。';
 if(count(item.title.trim())>120)return '标题最多 120 字。';
 if(count(item.task.trim())>300||count(item.original_text.trim())>5000)return '原文过长，请缩短这份材料后重新预览。';
 if(!item.sentences.length)return '请添加至少一句中英对照。';
 if(item.sentences.length>100)return '每份材料最多 100 句。';
 const bad=item.sentences.findIndex(s=>!s.en.trim()||!s.zh.trim()||count(s.en.trim())>4000||count(s.zh.trim())>4000);
 if(bad>=0)return `请核对第 ${bad+1} 句的中英文，每种语言最多 4000 字。`;
 return '';
}

function BatchSection({item,index,onChange,onRemove,locked}:{item:BatchDraft;index:number;onChange:(item:BatchDraft)=>void;onRemove:()=>void;locked:boolean}){
 const issue=materialError(item);
 function changeSentence(position:number,language:'en'|'zh',value:string){
  onChange({...item,sentences:item.sentences.map((sentence,i)=>i===position?{...sentence,[language]:value}:sentence)});
 }
 return <li className="batch-section">
  <details>
   <summary>
    <span className="batch-section-name"><strong>{item.title||'未命名材料'}</strong><small className="muted">{item.sentences.length} 句</small></span>
    {(issue||item.issues?.length)?<span className={'batch-check-label '+(issue?'needs-edit':'')}>待核对</span>:null}
    {item.sentences[0]&&<span className="batch-section-excerpt">
     {item.sentences[0].en&&<span lang="en">{item.sentences[0].en}</span>}
     {item.sentences[0].zh&&<span>{item.sentences[0].zh}</span>}
    </span>}
   </summary>
   <fieldset disabled={locked} className="batch-section-fields" aria-label={`第 ${index+1} 份材料`}>
    {item.issues?.map(issue=><p className="small muted batch-parsing-note" key={issue}>{issue}</p>)}
    {issue&&<p className="small error-text">{issue}</p>}
    <label>标题<input value={item.title} onChange={event=>onChange({...item,title:event.target.value})}/></label>
    <ol className="batch-sentence-list">
     {item.sentences.map((sentence,i)=><li key={i}>
      <div className="batch-sentence-heading"><strong>第 {i+1} 句</strong><button type="button" className="text-button" onClick={()=>onChange({...item,sentences:item.sentences.filter((_,j)=>j!==i)})}>移除本句</button></div>
      <label>英文<textarea lang="en" rows={2} value={sentence.en} onChange={event=>changeSentence(i,'en',event.target.value)}/></label>
      <label>中文<textarea rows={2} value={sentence.zh} onChange={event=>changeSentence(i,'zh',event.target.value)}/></label>
     </li>)}
    </ol>
    <div className="batch-section-buttons">
     <button type="button" className="text-button" disabled={item.sentences.length>=100} onClick={()=>onChange({...item,sentences:[...item.sentences,{en:'',zh:''}]})}><Icon name="plus"/>添加一句</button>
     <button type="button" className="text-button" onClick={onRemove}>移除材料</button>
    </div>
   </fieldset>
  </details>
  {issue&&<p className="small batch-row-error error-text">{issue}</p>}
 </li>;
}

export function BatchImport(){
 const storage=useAccountStorage();
 const cache=useQueryClient();
 const [draft,setDraft]=useState<Draft>(()=>{
  try{const saved=JSON.parse(storage.getItem(storageKey)||'null') as Draft|null;return typeof saved?.text==='string'?saved:emptyDraft}
  catch{return emptyDraft}
 });
 const [error,setError]=useState('');
 const [saving,setSaving]=useState(false);
 const inFlight=useRef(false),mounted=useRef(true),heading=useRef<HTMLHeadingElement>(null);
 const items=draft.preview?.items||[];
 const sentenceCount=items.reduce((total,item)=>total+item.sentences.length,0);
 const firstInvalid=items.findIndex(item=>!!materialError(item));
 const batchError=items.length>50?'每批最多 50 份材料。':sentenceCount>200?'每批最多 200 句，请分批导入。':'';
 const phase=draft.saved?'saved':draft.reviewing?'review':'paste';
 const locked=saving||!!draft.pendingId;

 function persist(next:Draft){try{storage.setItem(storageKey,JSON.stringify(next))}catch{/* Draft remains available in the current screen. */}}
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[]);
 useEffect(()=>{persist(draft)},[draft,storage]);
 useEffect(()=>{heading.current?.focus()},[phase]);

 function preview(){
  setError('');
  try{
   const next=parseBatchImport(draft.text);
   if(!next.items.length)throw new Error('没有找到可预览的材料，请检查标题和中英文正文。');
   setDraft(s=>({...s,reviewing:true,preview:next}));
  }catch(err){setError(err instanceof Error?err.message:'无法预览，请检查输入格式。')}
 }

 function changeItem(index:number,item?:BatchDraft){
  const preview=draft.preview;
  if(!preview||locked)return;
  setError('');
  setDraft({...draft,preview:{...preview,items:preview.items.flatMap((s,i)=>i!==index?[s]:item?[item]:[])}});
 }

 async function save(){
  if(inFlight.current||!items.length||firstInvalid>=0||batchError)return;
  const input:ExpressionInput[]=items.map(({title,task,original_text,sentences})=>({
   source:'custom',title:title.trim(),task:task.trim(),original_text:original_text.trim(),scenes:[],words:[],
   sentences:sentences.map(({en,zh})=>({en:en.trim(),zh:zh.trim()})),
  }));
  const pending={...draft,pendingId:draft.pendingId||crypto.randomUUID()};
  inFlight.current=true;setSaving(true);setError('');setDraft(pending);persist(pending);
  try{
   const result=await api.saveBatch(input,pending.pendingId);
   if(!Array.isArray(result?.items)||result.items.length!==items.length||result.items.some(item=>!item.id||!item.sentences?.[0]?.id)){
    throw new Error('未能确认保存结果，请重试原批次。');
   }
   const saved=result.items.map(item=>({id:item.id,title:item.title,firstSentenceId:item.sentences[0].id,sentenceCount:item.sentences.length}));
   const completed={...emptyDraft,saved};
   persist(completed);
   if(mounted.current)setDraft(completed);
   void cache.invalidateQueries({queryKey:['expressions']});
  }catch(err){
   if(err instanceof ApiError&&err.status>=400&&err.status<500&&err.status!==408){
    const editable={...pending,pendingId:undefined};
    persist(editable);
    if(mounted.current)setDraft(editable);
   }
   if(mounted.current)setError(err instanceof Error?err.message:'保存失败，材料已保留。');
  }finally{inFlight.current=false;if(mounted.current)setSaving(false)}
 }

 return <div className="batch-import">
  <a className="text-link" href="#home">返回首页</a>
  <div className="page-heading"><div><h1>自定义练习</h1><p>一次导入多份中英材料，按原顺序逐句练。</p></div></div>
  <CustomImportModes active="batch"/>
  {phase==='paste'&&<section className="paper batch-paste">
   <h2 ref={heading} tabIndex={-1}>粘贴材料</h2>
   <label className="sr-only" htmlFor="batch-paste-text">粘贴中英对照材料</label>
   <textarea id="batch-paste-text" rows={9} placeholder="1. 自我介绍｜Tell me about yourself&#10;&#10;I work in product development.&#10;我从事产品开发。" value={draft.text} onChange={event=>{setError('');setDraft({...draft,text:event.target.value})}}/>
   <p className="muted small">每份材料用独立标题分开，在标题下粘贴对应的英文和中文。支持 Markdown 标题和编号标题。</p>
   {error&&<p className="error" role="alert">{error}</p>}
   <button className="primary" disabled={!draft.text.trim()} onClick={preview}>预览拆分</button>
  </section>}
  {phase==='review'&&<section className="paper batch-review">
   <div className="batch-heading"><div><h2 ref={heading} tabIndex={-1}>核对材料</h2><p className="muted small">{items.length} 份材料 · {sentenceCount} 句</p></div><button className="text-button" disabled={locked} onClick={()=>{setError('');setDraft({...draft,reviewing:false})}}>修改原文</button></div>
   {draft.preview?.warning&&<p className="notice small">{draft.preview.warning}</p>}
   <ol className="batch-list">{items.map((item,index)=><BatchSection key={index} item={item} index={index} locked={locked} onChange={next=>changeItem(index,next)} onRemove={()=>changeItem(index)}/>)}</ol>
   {firstInvalid>=0&&<p className="error-text small">核对第 {firstInvalid+1} 份材料后即可保存。</p>}
   {batchError&&<p className="error" role="alert">{batchError}</p>}
   {!items.length&&<p className="muted">没有待保存材料。可修改原文后重新预览。</p>}
   {error&&<p className="error" role="alert">{error}</p>}
   {draft.pendingId&&!saving&&<p className="muted small">上次保存结果待确认，重试会沿用原批次。</p>}
   <button className="primary" disabled={saving||!items.length||firstInvalid>=0||!!batchError} onClick={()=>void save()}>{saving?'正在保存…':draft.pendingId?'重试保存':`保存 ${items.length} 份材料`}</button>
  </section>}
  {phase==='saved'&&<section className="paper batch-review">
   <div className="batch-heading"><div><h2 ref={heading} tabIndex={-1}>已保存 {draft.saved?.length} 份材料</h2><p className="muted small">按导入顺序排列</p></div><button className="text-button" onClick={()=>setDraft(emptyDraft)}>继续导入</button></div>
   <ol className="batch-list batch-saved-list">
    {draft.saved?.map(item=><li key={item.id} className="batch-section">
     <span className="batch-section-name"><strong>{item.title}</strong><small className="muted">{item.sentenceCount} 句</small></span>
     <a className="text-link" href={`#train/${encodeURIComponent(item.id)}/${encodeURIComponent(item.firstSentenceId)}/batch`}><Icon name="arrow"/>开始逐句练<span className="sr-only"> {item.title}</span></a>
    </li>)}
   </ol>
  </section>}
 </div>;
}
