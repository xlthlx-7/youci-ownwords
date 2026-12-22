import {useEffect,useRef,useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api,ApiError} from './api';
import {wordApi,useWordPreferences} from './word-api';
import {ErrorBox,PageTitle} from './UI';
import {reviewForm,transcript} from './creation-state';
import type {AiInput,Message} from './creation-state';
import type {Form} from './editor';
import {blankForm,parseForm} from './editor';
import {practiceHref} from './review/api';
import {VisibleTarget} from './review/VisibleTarget';
import type {SavedLink} from './api';
import {LinkConfirm,confirmedLinks} from './links/LinkConfirm';
import type {Choice} from './links/LinkConfirm';
import type {LinkSummary} from './api';
import {streamQuestion} from './question-stream';
import {streamAnchor} from './anchor-stream';
import type {AnchorPreview} from './anchor-stream';
import type {QuestionRequest} from './question-stream';
const KEY='ownwords:anchor-draft:v1';
interface Draft {choices?:Choice[];manual?:boolean;id:string;bankId:string;word:string;scene:string;messages:Message[];question?:string;questionRequest?:QuestionRequest;warnings?:string[];answer:string;form:Form|null;pending:AiInput|null;failed?:boolean;preview?:AnchorPreview;saveId:string}
function fresh(bankId:string,word:string,scene:string):Draft{return {id:crypto.randomUUID(),bankId,word,scene,messages:[],answer:'',form:null,pending:null,saveId:crypto.randomUUID()}}
function initial(preference:(key:string,fallback?:string)=>string):Draft{let start:{bankId:string;word:string;scene:string};try{start=JSON.parse(preference('ownwords:word-start','{}'))}catch{start={bankId:'',word:'',scene:''}};try{const d=JSON.parse(preference(KEY,'null'));if(d&&typeof d.id==='string'&&Array.isArray(d.messages)&&d.messages.length<=40&&typeof d.answer==='string'&&d.bankId===start.bankId&&d.word===start.word&&d.scene===(start.scene||''))return d}catch{}return fresh(start.bankId||preference('ownwords:bank','builtin-work'),start.word||'',start.scene||'')}
import {useAccountStorage} from './account-context';
export function WordPractice(){
 const {preference,remember}=useWordPreferences();const localStorage=useAccountStorage();
 const [draft,setDraft]=useState(()=>initial(preference)),[busy,setBusy]=useState(false),[error,setError]=useState<unknown>(null),[hint,setHint]=useState(false),[saved,setSaved]=useState('');
 const preview=draft.preview;
 const answerRef=useRef<HTMLTextAreaElement|null>(null);
 const anchorAbort=useRef<AbortController|null>(null);
 const active=useRef(true),lock=useRef(false),cache=useQueryClient();
 const bank=useQuery({queryKey:['bank',draft.bankId,'compact',draft.word],queryFn:()=>wordApi.bank(draft.bankId,'',draft.word)});
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const linksEnabled=system.data?.capabilities?.link_confirmation===true;
 const [receipt,setReceipt]=useState<{id:string;summary?:LinkSummary;links?:SavedLink[]}>();
 const manualOnly=linksEnabled&&system.data?.text_ai.configured===false&&!draft.pending&&!draft.messages.length;
 const current=bank.data?.words.find(w=>w.text===draft.word)||(!draft.word?bank.data?.next_word:null);
 useEffect(()=>{active.current=true;return()=>{active.current=false}},[]);
 useEffect(()=>{remember(KEY,JSON.stringify(draft))},[draft]);
 const [questionBusy,setQuestionBusy]=useState(false),[questionLive,setQuestionLive]=useState(''),[questionError,setQuestionError]=useState<unknown>(null);
 const questionAbort=useRef<AbortController|null>(null),questionLock=useRef(false),questionTask=useRef<(regenerate?:boolean)=>void>(()=>{}),latestDraft=useRef(draft);latestDraft.current=draft;
 const question=draft.question||'';
 questionTask.current=async(regenerate=false)=>{
  if(!current||questionLock.current||draft.messages.length||draft.form)return;
  questionLock.current=true;setQuestionBusy(true);setQuestionLive('');setQuestionError(null);
  const input:QuestionRequest=!regenerate&&draft.questionRequest?draft.questionRequest:{client_request_id:crypto.randomUUID(),bank_id:draft.bankId,target:current.text,scene:draft.scene,previous_question:draft.question||''};
  const controller=new AbortController();questionAbort.current=controller;const identity=draft.id;
  update({...latestDraft.current,questionRequest:input});
  try{const result=await streamQuestion(input,text=>{if(active.current&&latestDraft.current.id===identity)setQuestionLive(text)},controller.signal);
   if(active.current&&latestDraft.current.id===identity)update({...latestDraft.current,question:result,questionRequest:undefined});
  }catch(e){if(active.current&&latestDraft.current.id===identity&&!controller.signal.aborted){setQuestionError(e);setQuestionLive('')}}
  finally{questionLock.current=false;if(active.current&&latestDraft.current.id===identity)setQuestionBusy(false)}
 };
 useEffect(()=>{if(!current||!system.data?.text_ai.configured||draft.question||draft.messages.length||draft.form)return;
  const timer=setTimeout(()=>questionTask.current(false),0);
  return()=>{clearTimeout(timer);questionAbort.current?.abort()};
 // The draft identity changes for the next word. Streaming progress must not restart the request.
 },[draft.id,current?.text,system.data?.text_ai.configured]);
 useEffect(()=>()=>{questionAbort.current?.abort();anchorAbort.current?.abort()},[]);
 function update(next:Draft){if(!active.current)return;remember(KEY,JSON.stringify(next));latestDraft.current=next;setDraft(next)}
 async function generate(recover=false){if(questionBusy||(!draft.messages.length&&!question)||lock.current||!current||(!recover&&!draft.answer.trim()))return;lock.current=true;setBusy(true);setError(null);let snapshot=draft;
  try{const messages:Message[]=draft.messages.length?draft.messages:[{role:'assistant',content:question}];const input:AiInput=recover&&draft.pending?draft.pending:{client_request_id:crypto.randomUUID(),source:'word',scene:draft.scene,task:'',target:current.text,length:'sentence',original_text:'',messages:[...messages,{role:'user',content:draft.answer.trim()}]};
   if(input.messages.length>40||transcript(input.messages).length>5000)throw new Error('本次对话已到上限，请精简回答，或换一个词重新开始。');
   snapshot={...draft,word:current.text,pending:input,failed:false};update(snapshot);
   const controller=new AbortController();anchorAbort.current=controller;
   const result=await streamAnchor(input,value=>{if(active.current&&latestDraft.current.id===snapshot.id)update({...latestDraft.current,preview:value})},controller.signal);
   const next:Draft=result.status==='ready'?{...snapshot,warnings:result.warnings,answer:'',pending:null,messages:input.messages,form:{...reviewForm(result,input),word_bank_id:draft.bankId,bank_word:current.text}}:{...snapshot,warnings:result.warnings,answer:'',pending:null,messages:[...input.messages,{role:'assistant',content:result.missing_information[0]||'可以说说你的看法、感受或打算。'}]};
   if(!active.current){try{const stored=JSON.parse(preference(KEY,'null'));if(stored?.id===snapshot.id)remember(KEY,JSON.stringify(next))}catch{}}else update(next);
  }catch(e){if(active.current){
   const failed=e instanceof ApiError&&e.status===502;
   if(failed)update({...latestDraft.current,failed:true});
   setError(failed?new Error('整理失败，内容已保留。'):e);
  }}finally{lock.current=false;if(active.current){setBusy(false)}}
 }
 async function save(action:'next'|'train'|'confirm'|'material'){
  if(lock.current||!draft.form)return;
  lock.current=true;setBusy(true);setError(null);
  try{
   const input=parseForm(draft.form);
   if(action==='confirm'){
    input.confirmed_links=confirmedLinks(draft.form,draft.choices||[]);
    if(!input.confirmed_links.length)throw new Error('请至少选择一项用法。');
   }
   const result=await api.save(input,draft.saveId);
   if(!active.current)return;
   setSaved(result.id);
   if(action==='confirm'||action==='material'){
    setReceipt({id:result.id,summary:result.link_summary,links:result.confirmed_links});
    if(window.scrollY>0)window.scrollTo(0,0);
    try{localStorage.removeItem(KEY)}catch{/* Draft storage may be disabled. */}
    void cache.invalidateQueries();
    return;
   }
   await cache.invalidateQueries();
   if(action==='next'){
    const detail=await wordApi.bank(draft.bankId,draft.word,'');
    const w=detail.next_word;
    if(!w)throw new Error('词库暂无可练词汇');
    remember('ownwords:word-start',JSON.stringify({bankId:draft.bankId,word:w.text,scene:draft.scene}));
    update(fresh(draft.bankId,w.text,draft.scene));setHint(false);
   }else{
    try{localStorage.removeItem(KEY)}catch{}
    window.location.hash='train/'+result.id;
   }
  }catch(e){if(active.current)setError(e)}
  finally{lock.current=false;if(active.current)setBusy(false)}
 }
 function manual(){
  if(!current||busy||draft.pending)return;
  questionAbort.current?.abort();
  setError(null);
  update({...draft,word:current.text,manual:true,form:{...blankForm('word'),title:current.text,
    word_bank_id:draft.bankId,bank_word:current.text,words:current.text,scenes:draft.scene?[draft.scene]:[],
    original_text:draft.answer,zh:draft.answer}});
 }
 if(receipt)return <>
  <PageTitle title="表达已保存" backHref="#home" backLabel="返回首页"/>
  <section className="paper anchor-practice">
   <p role="status">{receipt.summary?
    <>新增 {receipt.summary.created} 项用法，复用 {receipt.summary.reused} 项，新增 {receipt.summary.examples_added} 条例句。</>:
    '表达已保存，未加入复习。'}</p>
   {system.data?.capabilities?.link_training&&receipt.links?.filter(link=>['pending','active'].includes(link.status)).map(link=>
    <p key={link.link_id+link.unit_id+link.start_char}><VisibleTarget source="saved" ids={[link.link_id]}>{link.word}</VisibleTarget> · {link.scene}　
     <a className="text-link" href={practiceHref(link.link_id,link.example_id)}>练用法</a></p>)}
   <div className="creation-actions">
    <a className="primary button" href={'#expression/'+receipt.id}>查看表达</a>
    <a className="secondary button" href={'#train/'+receipt.id}>练原句</a>
   </div>
  </section>
 </>;
 function edit(key:keyof Form,value:string){if(draft.form)update({...draft,form:{...draft.form,[key]:value}})}
 return <><PageTitle title="词汇 / 词组练习" backHref="#home" backLabel="返回首页" description={bank.data?.name||'从一个词开始，聊聊自己的事。'}/>{saved&&!draft.form&&<p className="notice" role="status">上一份记忆已保存。<a className="text-link" href={'#expression/'+saved}>查看材料</a></p>}<ErrorBox error={bank.error}/>{!current&&!bank.isPending&&<p className="error">未找到所选词汇，请返回首页重新选择。</p>}{current&&<section className="paper anchor-practice"><div className="anchor-word"><h2>{current.text}</h2><span className="muted">{current.meaning}</span></div><p className="small muted">{draft.scene||'不限场景'} · 中文、英文或混合回答都可以</p>
 {draft.warnings?.map((w,i)=><p className="notice small" key={i}>{w}</p>)}
 {draft.form?<><div className="notice"><strong>你的记忆锚点</strong><textarea aria-label="记忆锚点" maxLength={300} rows={2} value={draft.form.memory_anchor||''} disabled={busy} onChange={e=>edit('memory_anchor',e.target.value)}/></div><label htmlFor="anchor-en">属于你的英文</label><textarea id="anchor-en" className="english-input" rows={3} value={draft.form.en} disabled={busy} onChange={e=>edit('en',e.target.value)}/><label htmlFor="anchor-zh">中文对照</label><textarea id="anchor-zh" rows={2} value={draft.form.zh} disabled={busy} onChange={e=>edit('zh',e.target.value)}/>
 <details className="anchor-details" open={(linksEnabled&&!draft.form.scenes.some(s=>s.trim()))||undefined}>
  <summary>修改标题、场景和标签</summary>
  <label>标题<input value={draft.form.title} maxLength={120} disabled={busy} onChange={e=>edit('title',e.target.value)}/></label>
  <label>场景分类（每行一个，最多两层）<textarea rows={2} value={draft.form.scenes.join('\n')} disabled={busy}
    onChange={e=>update({...draft,form:{...draft.form!,scenes:e.target.value.split('\n')}})}/></label>
  <label>表达标签<textarea rows={2} value={draft.form.tags||''} disabled={busy} onChange={e=>edit('tags',e.target.value)}/></label>
 </details>
 {linksEnabled&&<LinkConfirm form={draft.form} choices={draft.choices||[]} meaning={current.meaning}
   disabled={busy} onChange={choices=>{setError(null);update({...draft,choices})}}/>}
 <ErrorBox error={error}/>
 {linksEnabled||draft.choices?.length?<div className="creation-actions">
  {linksEnabled?<button className="primary" disabled={busy||!draft.choices?.length} onClick={()=>save('confirm')}>{busy?'正在保存……':'确认用法并保存'}</button>:
   <p className="muted">用法确认暂不可用，已保留选择。</p>}
  <button className="secondary" disabled={busy} onClick={()=>save('material')}>保存表达，暂不复习</button>
 </div>:<div className="creation-actions">
  <button className="primary" disabled={busy} onClick={()=>save('next')}>{busy?'正在保存……':'下一个'}</button>
  <button className="secondary" disabled={busy} onClick={()=>save('train')}>开始复习</button>
 </div>}
 {!draft.manual&&<button className="text-button" disabled={busy}
   onClick={()=>update({...draft,form:null,choices:[],answer:'',saveId:crypto.randomUUID()})}>继续补充内容</button>}
</>:<>
 {manualOnly&&<p className="muted">未配置 AI。填写一句自己的表达，选出想记住的用法。</p>}
 {linksEnabled&&!draft.pending&&<button className={manualOnly?'primary full':'text-button'} disabled={busy} onClick={manual}>手动填写双语表达</button>}
 {!manualOnly&&<>
 <div className="anchor-messages">{(draft.messages.length?draft.messages:[{role:'assistant',content:questionBusy?(questionLive||'正在结合词义和场景想一个具体问题……'):(question||'正在准备提问……')}]).map((m,i)=><div className={'chat-message '+(m.role==='user'?'user':'')} key={i}><span>{m.role==='user'?'我':'有词'}</span><p>{m.content}</p></div>)}</div>
 {!draft.messages.length&&<div className="question-actions"><button className="text-button" disabled={busy||questionBusy||system.data?.text_ai.configured===false} onClick={()=>questionTask.current(true)}>{questionBusy?'正在生成问题……':questionError?'重新生成问题':'换个问题'}</button>{draft.answer&&<span className="small muted">已保留你输入的回答</span>}</div>}
 <ErrorBox error={questionError}/>
 {preview&&<section className="anchor-stream-preview" aria-label="正在生成的记忆"><p className="small muted" role="status">{busy?'正在生成，完成后即可修改并保存……':'已保留生成预览，尚未保存。'}</p>{preview?.memory_anchor&&<div><h3>记忆锚点</h3><p>{preview.memory_anchor}</p></div>}{preview?.sentences.some(s=>s.en)&&<div><h3>属于你的英文</h3>{preview.sentences.map((s,i)=><p className="english" key={i}>{s.en}</p>)}</div>}{preview?.sentences.some(s=>s.zh)&&<div><h3>中文对照</h3>{preview.sentences.map((s,i)=><p key={i}>{s.zh}</p>)}</div>}</section>}
 <label htmlFor="anchor-answer">说说你的想法或经历</label><textarea id="anchor-answer" ref={answerRef} rows={3} maxLength={2000} disabled={busy||!!draft.pending} value={draft.answer} onChange={e=>update({...draft,answer:e.target.value})} placeholder="一句话也可以，说说你的感受、看法或打算。"/>
 <ErrorBox error={error||(draft.failed?new Error('整理失败，内容已保留。'):null)}/>{!linksEnabled&&system.data?.text_ai.configured===false&&<p className="error">请先在设置中查看 AI 服务配置。</p>}
 {draft.pending?<div className="creation-actions"><button className="primary" disabled={busy} onClick={()=>generate(!draft.failed)}>{busy?'正在生成……':draft.failed?'重新生成':'恢复生成'}</button><button className="secondary" disabled={busy} onClick={()=>{update({...draft,pending:null,failed:false});setError(null);setTimeout(()=>answerRef.current?.focus(),0)}}>修改回答</button></div>:<button className="primary full" disabled={busy||questionBusy||(!draft.messages.length&&!question)||!draft.answer.trim()||system.data?.text_ai.configured===false} onClick={()=>generate()}>{busy?'正在生成……':'发送，生成我的记忆'}</button>}

 </>}
 <div className="row"><button className="text-button" onClick={()=>setHint(!hint)}>帮我想想</button><button className="text-button" disabled={busy||questionBusy} onClick={async()=>{const detail=await wordApi.bank(draft.bankId,current.text,'').catch(e=>{setError(e);return null});if(detail?.next_word){const next=detail.next_word;remember('ownwords:word-start',JSON.stringify({bankId:draft.bankId,word:next.text,scene:draft.scene}));update(fresh(draft.bankId,next.text,draft.scene));setHint(false)}}}>换个词</button></div>{hint&&<p className="notice small">不一定要有经历，也可以说说自己的感受、看法或打算。设想也可以，告诉有词“如果是我……”即可。</p>}
 </>}
 </section>}</>;
}
