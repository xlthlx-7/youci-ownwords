import {useEffect,useRef,useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {useAccountStorage} from './account-context';
import {api,ApiError} from './api';
import {practiceHref} from './review/api';
import {LinkConfirm,confirmedLinks} from './links/LinkConfirm';
import type {Choice} from './links/LinkConfirm';
import {blankForm} from './editor';
import {batchExpressionInput,batchHighlightTerms,batchMetadataError,batchParsingIssues,mergeBatchEnrichment,normalizeBatchDraftText,parseBatchImport,withBatchSentences} from './batch-import';
import type {BatchDraft} from './batch-import';
import {count} from './creation-state';
import {Icon} from './Icon';
import {PageTitle} from './UI';
import {containsHighlight,HighlightedText} from './HighlightedText';
import './BatchEnrichment.css';

function batchForm(item:BatchDraft){
 const input=batchExpressionInput(item);
 return {...blankForm(),...input,tags:input.tags?.join('，'),words:input.words.join('，'),
   en:input.sentences.map(s=>s.en).join('\n'),zh:input.sentences.map(s=>s.zh).join('\n'),
   support_basis:JSON.stringify(input.sentences)};
}

const storageKey='ownwords:batch-import:v1';
interface SavedSection {practice?:string;confirmed?:number;id:string;title:string;firstSentenceId:string;sentenceCount:number}
interface EnrichmentState {status:'pending'|'done'|'failed';requestId?:string;error?:string}
interface ReviewItem extends BatchDraft {choices?:Choice[];key:string;enrichment?:EnrichmentState}
interface EnrichmentProgress {total:number;finished:number;current?:string;message?:string}
interface Draft {
 text:string;
 reviewing:boolean;
 preview?:{items:ReviewItem[];warning?:string};
 pendingId?:string;
 preserveOriginal?:boolean;
 saved?:SavedSection[];
}
const emptyDraft:Draft={text:'',reviewing:false};

export function CustomImportModes({active}:{active:'ai'|'batch'}){
 return <nav className="custom-import-modes" aria-label="自定义材料方式">
  <a href="#new/custom" aria-current={active==='ai'?'page':undefined}>AI 补齐</a>
  <a href="#new/custom/batch" aria-current={active==='batch'?'page':undefined}>批量导入</a>
 </nav>;
}

function materialError(item:BatchDraft,forEnrichment=false){
 if(!item.title.trim())return '请填写标题。';
 if(count(item.title.trim())>120)return '标题最多 120 字。';
 if(count(item.task.trim())>300||count(item.original_text.trim())>5000)return '原文过长，请缩短这份材料后重新预览。';
 if(!item.sentences.length)return '请添加至少一句中英对照。';
 if(item.sentences.length>100)return '每份材料最多 100 句。';
 const bad=item.sentences.findIndex(s=>(!forEnrichment&&(!s.en.trim()||!s.zh.trim()))||count(s.en.trim())>4000||count(s.zh.trim())>4000);
 if(bad>=0)return `请核对第 ${bad+1} 句的中英文，每种语言最多 4000 字。`;
 if(forEnrichment)return item.sentences.some(sentence=>sentence.en.trim()||sentence.zh.trim())?'':'请先填写一句英文或中文。';
 return batchMetadataError(item);
}

function sameEnrichmentInput(a:BatchDraft,b:BatchDraft){
 return a.title===b.title&&a.task===b.task&&a.original_text===b.original_text&&a.sentences.length===b.sentences.length
  &&a.sentences.every((sentence,index)=>sentence.en===b.sentences[index].en&&sentence.zh===b.sentences[index].zh);
}

function hasMissingTranslation(item:BatchDraft){
 return item.sentences.some(sentence=>!sentence.en.trim()||!sentence.zh.trim());
}

function wantsEnrichment(item:ReviewItem){
 return (item.enrichment?.status!=='done'||hasMissingTranslation(item))&&!materialError(item,true);
}

function reconcilePreview(items:BatchDraft[],previous:ReviewItem[]){
 const byOriginal=new Map<string,ReviewItem[]>();
 for(const item of previous){
  const matches=byOriginal.get(item.original_text)||[];
  matches.push(item);
  byOriginal.set(item.original_text,matches);
 }
 return items.map(item=>byOriginal.get(item.original_text)?.shift()||{...item,key:crypto.randomUUID()});
}

function MetadataField({label,values,onChange}:{label:string;values?:string[];onChange:(values:string[])=>void}){
 const value=(values||[]).join('\n');
 const [raw,setRaw]=useState(value);
 const synchronized=useRef(value);
 useEffect(()=>{if(value!==synchronized.current){synchronized.current=value;setRaw(value)}},[value]);
 return <label>{label}<textarea rows={2} value={raw} onChange={event=>{
  const next=event.target.value;
  const items=next.split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
  synchronized.current=items.join('\n');setRaw(next);onChange(items);
 }}/></label>;
}

function BatchSection({linkMode,item,index,onChange,onRemove,onEnrich,locked,canEnrich,running}:{linkMode:boolean;item:ReviewItem;index:number;onChange:(item:BatchDraft & {choices?:Choice[]})=>void;onRemove:()=>void;onEnrich:()=>void;locked:boolean;canEnrich:boolean;running:boolean}){
 const issue=materialError(item);
 const notices=batchParsingIssues(item);
 function changeSentence(position:number,language:'en'|'zh',value:string){
  onChange(withBatchSentences(item,item.sentences.map((sentence,i)=>i===position?{...sentence,[language]:value}:sentence)));
 }
 const state=running?'补齐中':item.enrichment?.status==='done'&&!issue&&!notices.length?'已补齐':item.enrichment?.status==='failed'?'补齐失败':item.enrichment?.status==='pending'?'待重试':'';
 const enrichLabel=item.enrichment?.status==='failed'||item.enrichment?.status==='pending'?'重试 AI 补齐':item.enrichment?.status==='done'?'重新补齐':'AI 补齐这份';
 const sceneSummary=item.scenes?.join(' · '),tagSummary=item.tags?.join('、');
 return <li className="batch-section">
  <details>
   <summary>
    <span className="batch-section-name"><strong>{item.title||'未命名材料'}</strong><small className="muted">{item.sentences.length} 句</small></span>
    <span className="batch-review-status">
     {(issue||notices.length>0)?<span className={'batch-check-label '+(issue?'needs-edit':'')}>待核对</span>:null}
     {state&&<span className="batch-ai-badge" data-state={running?'running':item.enrichment?.status}>{state}</span>}
    </span>
    {item.sentences[0]&&<span className="batch-section-excerpt">
     {item.sentences[0].en&&<span lang="en"><HighlightedText text={item.sentences[0].en} terms={batchHighlightTerms(item,0)}/></span>}
     {item.sentences[0].zh&&<span>{item.sentences[0].zh}</span>}
    </span>}
    {(sceneSummary||tagSummary)&&<span className="batch-metadata-summary">
     {sceneSummary&&<span><Icon name="folder"/><span title={sceneSummary}><span className="sr-only">场景 </span>{sceneSummary}</span></span>}
     {tagSummary&&<span><Icon name="tag"/><span title={tagSummary}><span className="sr-only">标签 </span>{tagSummary}</span></span>}
    </span>}
   </summary>
   <fieldset disabled={locked} className="batch-section-fields" aria-label={`第 ${index+1} 份材料`}>
    {notices.map(notice=><p className="small muted batch-parsing-note" key={notice}>{notice}</p>)}
    {item.aiWarnings?.map(warning=><p className="small muted batch-parsing-note" key={warning}>{warning}</p>)}
    {issue&&<p className="small error-text">{issue}</p>}
    <label>标题<input value={item.title} onChange={event=>onChange({...item,title:event.target.value})}/></label>
    <ol className="batch-sentence-list">
     {item.sentences.map((sentence,i)=>{
      const terms=batchHighlightTerms(item,i);
      return <li key={i}>
       <div className="batch-sentence-heading"><strong>第 {i+1} 句</strong><button type="button" className="text-button" onClick={()=>onChange(withBatchSentences(item,item.sentences.filter((_,j)=>j!==i)))}>移除本句</button></div>
       <label>英文<textarea lang="en" rows={2} value={sentence.en} onChange={event=>changeSentence(i,'en',event.target.value)}/></label>
       {containsHighlight(sentence.en,terms)&&<p className="small batch-highlight-preview" lang="en"><HighlightedText text={sentence.en} terms={terms}/></p>}
       <label>中文<textarea rows={2} value={sentence.zh} onChange={event=>changeSentence(i,'zh',event.target.value)}/></label>
      </li>;
     })}
    </ol>
    <div className="batch-section-buttons">
     <button type="button" className="text-button" disabled={item.sentences.length>=100} onClick={()=>onChange(withBatchSentences(item,[...item.sentences,{en:'',zh:''}]))}><Icon name="plus"/>添加一句</button>
     <button type="button" className="text-button" onClick={onRemove}>移除材料</button>
    </div>
    <div className="batch-metadata">
     <p className="small muted">每行填一个。场景可用「工作 / 讨论项目」这样的两级写法。</p>
     <MetadataField label="场景分类" values={item.scenes} onChange={scenes=>onChange({...item,scenes})}/>
     <MetadataField label="表达标签" values={item.tags} onChange={tags=>onChange({...item,tags})}/>
     <MetadataField label="重点词汇 / 词组" values={item.words} onChange={words=>onChange({...item,words})}/>
    </div>
    {!linkMode&&!!item.choices?.length&&<button type="button" disabled={locked} onClick={()=>onChange({...item,choices:[]})}>用法确认暂不可用，移除选择后仅保存材料</button>}
    {linkMode&&<LinkConfirm form={batchForm(item)} choices={item.choices||[]} meaning="" disabled={locked||running}
      onChange={choices=>onChange({...item,choices})}/>}
   </fieldset>
  </details>
  {issue&&<p className="small batch-row-error error-text">{issue}</p>}
  <div className="batch-item-ai">
   {item.enrichment?.error&&<p className="small error-text">{item.enrichment.error}</p>}
   <button type="button" className="text-button" aria-label={enrichLabel+' '+(item.title||'第 '+(index+1)+' 份材料')} disabled={!canEnrich} onClick={onEnrich}><Icon name="refresh"/>{enrichLabel}</button>
  </div>
 </li>;
}

export function BatchImport(){
 const storage=useAccountStorage();
 const cache=useQueryClient();
 const [draft,setDraft]=useState<Draft>(()=>{
  try{
   const saved=JSON.parse(storage.getItem(storageKey)||'null') as Draft|null;
   if(typeof saved?.text!=='string')return emptyDraft;
   if(saved.preview)saved.preview={...saved.preview,items:saved.preview.items.map(item=>{
    const restored=saved.pendingId||item.enrichment?.requestId?item:normalizeBatchDraftText(item);
    return restored.key?restored:{...restored,key:crypto.randomUUID()};
   })};
   return saved;
  }
  catch{return emptyDraft}
 });
 const draftRef=useRef(draft);
 const [error,setError]=useState('');
 const [saving,setSaving]=useState(false);
 const [progress,setProgress]=useState<EnrichmentProgress|null>(null);
 const inFlight=useRef(false),mounted=useRef(true),heading=useRef<HTMLHeadingElement>(null);
 const enrichmentRequest=useRef<AbortController|null>(null);
 const items=draft.preview?.items||[];
 const sentenceCount=items.reduce((total,item)=>total+item.sentences.length,0);
 const firstInvalid=items.findIndex(item=>!!materialError(item));
 const batchError=items.length>50?'每批最多 50 份材料。':sentenceCount>200?'每批最多 200 句，请分批导入。':'';
 const phase=draft.saved?'saved':draft.reviewing?'review':'paste';
 const locked=saving||!!draft.pendingId;
 const enriching=!!progress?.current;
 const system=useQuery({queryKey:['system'],queryFn:api.system,enabled:phase==='review'});
 const aiAvailable=system.data?.text_ai.configured!==false;
 const hasPendingEnrichment=items.some(wantsEnrichment);

 function persist(next:Draft){try{storage.setItem(storageKey,JSON.stringify(next))}catch{/* Draft remains available in the current screen. */}}
 function updateDraft(next:Draft){
  if(next===draftRef.current)return;
  draftRef.current=next;persist(next);
  if(mounted.current)setDraft(next);
 }
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;enrichmentRequest.current?.abort()}},[]);
 useEffect(()=>{heading.current?.focus()},[phase]);

 function preview(){
  setError('');
  try{
   const next=parseBatchImport(draft.text);
   if(!next.items.length)throw new Error('没有找到可预览的材料，请检查标题和中英文正文。');
   setProgress(null);
   const previous=draftRef.current;
   updateDraft({...previous,reviewing:true,preview:{...next,items:reconcilePreview(next.items,previous.preview?.items||[])}});
  }catch(err){setError(err instanceof Error?err.message:'无法预览，请检查输入格式。')}
 }

 function updateItem(key:string,apply:(item:ReviewItem)=>ReviewItem|undefined){
  const latest=draftRef.current;
  if(!latest.preview)return;
  const previous=latest.preview.items.find(item=>item.key===key);
  if(!previous)return;
  const next=apply(previous);
  if(next===previous)return;
  updateDraft({...latest,preview:{...latest.preview,items:latest.preview.items.flatMap(item=>item.key!==key?[item]:next?[next]:[])}});
 }

 function changeItem(key:string,item?:BatchDraft){
  if(inFlight.current||draftRef.current.pendingId)return;
  setError('');
  updateItem(key,previous=>item?{
   ...item,key,enrichment:sameEnrichmentInput(previous,item)?previous.enrichment:previous.enrichment?.status==='done'?{status:'done'}:undefined,
  }:undefined);
 }

 async function enrich(keys:string[]){
  if(enrichmentRequest.current||inFlight.current||draftRef.current.pendingId||!aiAvailable||!keys.length)return;
  const controller=new AbortController();
  enrichmentRequest.current=controller;
  const total=keys.length;
  let finished=0;
  let message:string|undefined;
  setProgress({total,finished,current:keys[0]});
  try{
   for(const key of keys){
    if(controller.signal.aborted)break;
    const current=draftRef.current.preview?.items.find(item=>item.key===key);
    if(!current){finished++;continue}
    const item=current.enrichment?.requestId?current:normalizeBatchDraftText(current);
    if(materialError(item,true)){finished++;continue}
    setProgress({total,finished,current:key});
    const requestId=item.enrichment?.requestId||crypto.randomUUID();
    const requested:ReviewItem={...item,enrichment:{status:'pending',requestId}};
    updateItem(key,()=>requested);
    try{
     const result=await api.enrichBatchItem({...item,original_text:item.plain_original_text??item.original_text},requestId,controller.signal);
     if(controller.signal.aborted)break;
     updateItem(key,current=>current.enrichment?.requestId===requestId&&sameEnrichmentInput(requested,current)
      ?{...mergeBatchEnrichment(current,result),key,enrichment:{status:'done'}}:current);
    }catch(err){
     if(controller.signal.aborted)break;
     const reason=err instanceof Error?err.message:'AI 补齐失败，材料已保留。';
     const uncertain=!(err instanceof ApiError)||err.status===0||err.status===408||err.code==='AI_IN_PROGRESS'||(err.status>=500&&err.code==='REQUEST_FAILED');
     updateItem(key,current=>current.enrichment?.requestId===requestId&&sameEnrichmentInput(requested,current)
      ?{...current,enrichment:{status:'failed',error:reason,requestId:uncertain?requestId:undefined}}:current);
     if(err instanceof ApiError&&([401,403,404].includes(err.status)||err.code==='TEXT_NOT_CONFIGURED'||(err.status===429&&err.code!=='AI_IN_PROGRESS'))){
      finished++;
      message=finished<total?'补齐已暂停，未处理的材料已保留。':undefined;
      break;
     }
    }
    finished++;
   }
  }finally{
   if(enrichmentRequest.current===controller)enrichmentRequest.current=null;
   if(mounted.current)setProgress({total,finished,message:controller.signal.aborted?'补齐已停止，已完成的材料已保留。':message});
  }
 }

 async function save(){
  if(inFlight.current||enrichmentRequest.current||!items.length||firstInvalid>=0||batchError)return;
  const current=draftRef.current;
  if(!current.preview)return;
  // Reuse the submitted snapshot so a network retry keeps the same request body.
  const prepared=current.pendingId?current.preview.items:current.preview.items.map(normalizeBatchDraftText);
  const preview={...current.preview,items:prepared};
  const invalid=prepared.find(item=>materialError(item));
  if(invalid){
   updateDraft({...current,preview});
   setError(materialError(invalid));
   return;
  }
  const preserveOriginal=current.pendingId?!!current.preserveOriginal:!!system.data?.capabilities?.link_confirmation;
  let input;
  try{
   input=prepared.map((item,index)=>{
    const payload=batchExpressionInput(item);
    if(preserveOriginal)payload.original_text=item.original_text;
    if(!item.choices?.length)return payload;
    try{payload.confirmed_links=confirmedLinks(batchForm(item),item.choices)}
    catch(error){throw new Error('第 '+(index+1)+' 份材料 · '+(error instanceof Error?error.message:'请重新确认用法'))}
    return payload;
   });
  }catch(error){setError((error as Error).message);return}
  const pending={...current,preview,preserveOriginal,pendingId:current.pendingId||crypto.randomUUID()};
  inFlight.current=true;setSaving(true);setError('');updateDraft(pending);
  try{
   const result=await api.saveBatch(input,pending.pendingId);
   if(!Array.isArray(result?.items)||result.items.length!==items.length||result.items.some(item=>!item.id||!item.sentences?.[0]?.id)){
    throw new Error('未能确认保存结果，请重试原批次。');
   }
   const saved=result.items.map(item=>{
    const link=item.confirmed_links?.find(l=>['pending','active'].includes(l.status));
    return {practice:link?practiceHref(link.link_id,link.example_id):undefined,id:item.id,title:item.title,firstSentenceId:item.sentences[0].id,sentenceCount:item.sentences.length,confirmed:item.link_summary?item.link_summary.created+item.link_summary.reused:0}});
   const completed={...emptyDraft,saved};
   updateDraft(completed);
   void cache.invalidateQueries({predicate:query=>['expressions','names','tags','words','bank-learning','bank-word-learning','training','links','bank'].includes(String(query.queryKey[0]))});
  }catch(err){
   if(err instanceof ApiError&&err.status>=400&&err.status<500&&err.status!==408){
    const editable={...pending,pendingId:undefined};
    updateDraft(editable);
   }
   if(mounted.current)setError(err instanceof Error?err.message:'保存失败，材料已保留。');
  }finally{inFlight.current=false;if(mounted.current)setSaving(false)}
 }

 return <div className="batch-import">
  <PageTitle title="自定义练习" description="一次导入多份中英材料，按原顺序逐句练。" backHref="#home" backLabel="返回首页"/>
  <CustomImportModes active="batch"/>
  {phase==='paste'&&<section className="paper batch-paste">
   <h2 ref={heading} tabIndex={-1}>粘贴材料</h2>
   <label className="sr-only" htmlFor="batch-paste-text">粘贴中英对照材料</label>
   <textarea id="batch-paste-text" rows={9} placeholder="1. 自我介绍｜Tell me about yourself&#10;&#10;I work in product development.&#10;我从事产品开发。" value={draft.text} onChange={event=>{setError('');updateDraft({...draftRef.current,text:event.target.value})}}/>
   <p className="muted small">用 Markdown 标题或编号分隔材料。加粗的英文词组会自动高亮。</p>
   {error&&<p className="error" role="alert">{error}</p>}
   <button className="primary" disabled={!draft.text.trim()} onClick={preview}>预览拆分</button>
  </section>}
  {phase==='review'&&<section className="paper batch-review">
   <div className="batch-heading"><div><h2 ref={heading} tabIndex={-1}>核对材料</h2><p className="muted small">{items.length} 份材料 · {sentenceCount} 句</p></div><button className="text-button" disabled={locked||enriching} onClick={()=>{setError('');updateDraft({...draftRef.current,reviewing:false})}}>修改原文</button></div>
   {draft.preview?.warning&&<p className="notice small">{draft.preview.warning}</p>}
   {!!items.length&&<div className="batch-ai-toolbar">
    <div className="batch-ai-actions">
     <button type="button" className="secondary" disabled={locked||enriching||!aiAvailable||!hasPendingEnrichment} onClick={()=>void enrich(items.filter(wantsEnrichment).map(item=>item.key))}><Icon name="refresh"/>AI 补齐全部</button>
     {enriching&&<button type="button" className="text-link" onClick={()=>enrichmentRequest.current?.abort()}>停止补齐</button>}
    </div>
    <p className="small muted">{aiAvailable?'点击补齐后，对应材料会发送给已配置的 AI 服务。':'文本 AI 尚未配置，可手动核对后保存。'}</p>
    {progress&&<div className="batch-ai-progress" role="status">
     <span>{enriching?'补齐中，':''}已处理 {progress.finished} / {progress.total} 份</span>
     {progress.message&&<span>{progress.message}</span>}
    </div>}
   </div>}
   <ol className="batch-list">{items.map((item,index)=><BatchSection linkMode={!!system.data?.capabilities?.link_confirmation} key={item.key} item={item} index={index} locked={locked}
    running={progress?.current===item.key} canEnrich={!locked&&!enriching&&aiAvailable&&!materialError(item,true)}
    onChange={next=>changeItem(item.key,next)} onRemove={()=>changeItem(item.key)} onEnrich={()=>void enrich([item.key])}/>)}</ol>
   {firstInvalid>=0&&<p className="error-text small">核对第 {firstInvalid+1} 份材料后即可保存。</p>}
   {batchError&&<p className="error" role="alert">{batchError}</p>}
   {!items.length&&<p className="muted">没有待保存材料。可修改原文后重新预览。</p>}
   {error&&<p className="error" role="alert">{error}</p>}
   {draft.pendingId&&!saving&&<p className="muted small">上次保存结果待确认，重试会沿用原批次。</p>}
   <button className="primary" disabled={saving||enriching||!items.length||firstInvalid>=0||!!batchError} onClick={()=>void save()}>{saving?'正在保存…':draft.pendingId?'重试保存':`保存 ${items.length} 份材料`}</button>
  </section>}
  {phase==='saved'&&<section className="paper batch-review">
   <div className="batch-heading"><div><h2 ref={heading} tabIndex={-1}>已保存 {draft.saved?.length} 份材料</h2><p className="muted small">按导入顺序排列</p></div><button className="text-button" onClick={()=>updateDraft(emptyDraft)}>继续导入</button></div>
   <ol className="batch-list batch-saved-list">
    {draft.saved?.map(item=><li key={item.id} className="batch-section">
     <span className="batch-section-name"><strong>{item.title}</strong><small className="muted">{item.sentenceCount} 句</small>{!!item.confirmed&&<a href={'#expression/'+item.id} className="text-link">查看 {item.confirmed} 项用法</a>}</span>
     {item.practice&&system.data?.capabilities?.link_training&&<a className="text-link" href={item.practice}>练用法</a>}
     <a className="text-link" href={`#train/${encodeURIComponent(item.id)}/${encodeURIComponent(item.firstSentenceId)}/batch`}><Icon name="arrow"/>开始逐句练<span className="sr-only"> {item.title}</span></a>
    </li>)}
   </ol>
  </section>}
 </div>;
}
