import {useAccountStorage} from './account-context';
import { useContext, useEffect, useRef, useState } from 'react';
import {IntentFeatures} from './intent/features';
import { useQuery } from '@tanstack/react-query';
import { api, ApiError, request } from './api';
import type { Source } from './api';
import type { Form } from './editor';
import { applyResult, changeScene, count, freshWorkflow, restoreWorkflow, inputFor, transcript } from './creation-state';
import type { AiInput, Message, Operation, Workflow } from './creation-state';
import { CustomImportModes } from './BatchImport';
import { PageTitle } from './UI';

interface Props {initialScene?:string;source:Source; renderReview:(form:Form,id:string,onBack:()=>void,onSaved:()=>void,notes:React.ReactNode)=>React.ReactNode}
export function Creation({source,renderReview,initialScene}:Props){
 const features=useContext(IntentFeatures);
 const localStorage=useAccountStorage();
  const key=`ownwords:creation:v1:${source}`+(initialScene?':'+encodeURIComponent(initialScene):'');
  const manualPath='#manual/'+source+(source==='scene'&&initialScene?'/'+encodeURIComponent(initialScene):'');
  const [state,setState]=useState<Workflow>(()=>{try{const saved=localStorage.getItem(key);if(saved)return restoreWorkflow(JSON.parse(saved),source)}catch{/* Use a fresh form. */}return {...freshWorkflow(source),scene:initialScene||''}});
  const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false),[draftWarning,setDraftWarning]=useState('');
  const active=useRef(true),inFlight=useRef(false),stateRef=useRef(state);
  stateRef.current=state;
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[]);
  useEffect(()=>{try{localStorage.setItem(key,JSON.stringify(state));setDraftWarning('')}catch{setDraftWarning('浏览器无法保留草稿，请先复制重要输入。')}},[state,key]);
  const system=useQuery({queryKey:['system'],queryFn:api.system});
  const unavailable=system.data?.text_ai.configured===false;
  const update=(patch:Partial<Workflow>)=>{if(!inFlight.current)setState(s=>({...s,...patch}))};
  async function run(operation:Operation,payload?:AiInput){
    if(inFlight.current)return;
    inFlight.current=true;setBusy(true);setError(null);
    const body=payload||inputFor(stateRef.current,source);
    if(!payload&&operation==='complete'&&features.confirm&&features.assist){
      body.scene='';
      body.intent_context={scope:'auto'};
    }
    const pending={operation,payload:body};
    // Persist before the network call so reload can retrieve the same durable request.
    const snapshot={...stateRef.current,pending};
    try{localStorage.setItem(key,JSON.stringify(snapshot))}catch{}
    setState(snapshot);
    try{
      const result=await request<unknown>(`/api/v1/ai/${operation}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const next=applyResult(snapshot,operation,body,result);
      // A page switch must not lose a completed result, or overwrite a different new draft.
      try{const current=JSON.parse(localStorage.getItem(key)||'null');if(current?.id===snapshot.id)localStorage.setItem(key,JSON.stringify(next))}catch{}
      if(active.current)setState(next);
    }catch(exc){if(active.current){setError(exc);if(exc instanceof ApiError&&![0,409].includes(exc.status))setState(s=>({...s,pending:null}))}}
    finally{inFlight.current=false;if(active.current)setBusy(false)}
  }
  function startChat(){run('chat',inputFor({...state,messages:[]},source,[]))}
  function send(){const content=state.answer.trim();if(!content)return;const messages:Message[]=[...state.messages,{role:'user',content}];if(count(transcript(messages))>3990){setError(new Error('对话接近上限，请精简这次回答，或用已有信息直接生成。'));return}if(messages.length>=40){setError(new Error('本次对话已达到上限，请基于已有信息生成材料。'));return}run('chat',inputFor(state,source,messages))}
  const hasFacts=state.messages.some(m=>m.role==='user');
  function clearWorkflow(){try{localStorage.removeItem(key);localStorage.removeItem(`ownwords:draft:${state.id}:${state.reviewId}`)}catch{}}
  if(state.step==='review'&&state.reviewForm)return renderReview(
    state.reviewForm,`${state.id}:${state.reviewId}`,()=>update({step:source==='custom'?'import':'chat'}),clearWorkflow,
    state.warnings.length>0&&<div className="notice"><strong>请留意</strong>{state.warnings.map((w,i)=><p key={i}>{w}</p>)}</div>,
  );
  return <>
    <PageTitle title={source==='custom'?'自定义练习':source==='word'?'词汇 / 词组练习':'场景练习'} backHref="#home" backLabel="返回首页"
      description={source==='custom'?'粘贴自己的内容，整理成可以开口练习的英文。':'先确定这次想表达什么，再聊聊属于你的内容。'}/>
    {source==='custom'&&<CustomImportModes active="ai"/>}
    {unavailable&&<div className="notice"><strong>文本 AI 尚未配置</strong><p>配置后即可推荐、聊天和补齐。现在仍可填写并保留草稿，或<a href={manualPath}>手动录入材料</a>。</p></div>}
    {system.error&&<div className="error" role="alert">无法读取 AI 配置，请检查本地服务。</div>}
    <div className="creation-progress" aria-label="创建进度"><span className={['context','import'].includes(state.step)?'current':''}>{source==='custom'?'输入材料':'场景与任务'}</span>{source==='word'&&<span className={state.step==='words'?'current':''}>目标词组</span>}{source!=='custom'&&<span className={state.step==='chat'?'current':''}>聊聊自己</span>}<span>检查与保存</span></div>
    {state.step==='import'?<section className="paper creation-paper"><div className="row"><label htmlFor="import-text">你的原始材料</label><span className={count(state.original)>5000?'error-text':'muted small'}>{count(state.original)} / 5000</span></div><textarea id="import-text" rows={9} disabled={busy||!!state.pending} value={state.original} onChange={e=>update({original:e.target.value,missing:[]})} placeholder="粘贴中文、英文或中英混合内容。不需要先选场景或准备好翻译。"/><p className="muted small">会保留原文，补齐英文、中文对照和练习提示；事实不清楚时会请你补充。</p><button className="primary" disabled={busy||unavailable||!state.original.trim()||count(state.original)>5000||!!state.pending} onClick={()=>run('complete')}>整理并补齐材料</button></section>:null}
    {state.step==='context'?<section className="paper creation-paper"><h2>在哪个场景开口？</h2><div className="tags">{['求职面试','工作会议','留学交流'].map(scene=><button type="button" disabled={busy||!!state.pending} className={'tag toggle '+(scene===state.scene?'selected':'')} aria-pressed={scene===state.scene} key={scene} onClick={()=>setState(s=>changeScene(s,scene))}>{scene}</button>)}</div><label htmlFor="scene">场景，也可以自己定义</label><input id="scene" maxLength={40} disabled={busy||!!state.pending} value={state.scene} onChange={e=>setState(s=>changeScene(s,e.target.value))} placeholder="例如：向海外同事说明项目进展"/><div className="section-heading compact"><h2>这次想练什么？</h2><button type="button" className="text-button" disabled={busy||unavailable||!state.scene.trim()||!!state.pending} onClick={()=>run('tasks')}>{state.tasks.length?'更新推荐':'AI 推荐任务'}</button></div>{!!state.tasks.length&&<div className="recommendation-list">{state.tasks.map(task=><button disabled={busy||!!state.pending} type="button" className={state.task===task?'selected':''} key={task} aria-pressed={state.task===task} onClick={()=>update({task})}>{task}</button>)}</div>}<label htmlFor="practice-task">选择推荐后可修改，也可以直接填写</label><textarea id="practice-task" rows={2} maxLength={300} disabled={busy||!!state.pending} value={state.task} onChange={e=>update({task:e.target.value})} placeholder="用英文说明一件真实的事情或观点"/><fieldset className="length-options" disabled={busy||!!state.pending}><legend>材料长度</legend>{[['sentence','单句'],['paragraph','短段落']].map(([value,label])=><label key={value}><input type="radio" name="length" checked={state.length===value} onChange={()=>update({length:value as 'sentence'|'paragraph'})}/>{label}</label>)}</fieldset><button className="primary" disabled={busy||unavailable||!state.scene.trim()||!state.task.trim()||!!state.pending} onClick={()=>source==='word'?run('words'):startChat()}>{source==='word'?'推荐适合这次任务的词组':'开始聊聊自己的内容'}</button></section>:null}
    {state.step==='words'?<section className="paper creation-paper"><div className="row"><h2>选一个想用的表达</h2><button className="text-button" disabled={busy||!!state.pending} onClick={()=>update({step:'context'})}>修改任务</button></div><p className="muted">{state.scene} · {state.task}</p><div className="recommendation-list word-recommendations">{state.words.map(word=><button type="button" key={word.text} disabled={busy||!!state.pending} aria-pressed={state.target===word.text} className={state.target===word.text?'selected':''} onClick={()=>update({target:word.text})}><strong>{word.text}</strong><span>{word.meaning_zh}</span><small>{word.reason_zh}</small></button>)}</div><label htmlFor="target-word">本次目标词组，可修改或替换</label><input id="target-word" maxLength={80} disabled={busy||!!state.pending} value={state.target} onChange={e=>update({target:e.target.value})}/><div className="creation-actions"><button className="secondary" disabled={busy||unavailable||!!state.pending} onClick={()=>run('words')}>换一组推荐</button><button className="primary" disabled={busy||unavailable||!state.target.trim()||!!state.pending} onClick={startChat}>用这个词组聊聊自己</button></div></section>:null}
    {state.step==='chat'?<section className="paper chat-paper"><div className="chat-context"><strong>{state.scene}</strong><p>{state.task}</p><div className="tags">{state.target&&<span className="tag">{state.target}</span>}<span className="tag quiet">{state.length==='sentence'?'单句':'短段落'}</span><button className="text-button" disabled={busy||!!state.pending} onClick={()=>update({step:'context'})}>修改场景与任务</button></div></div><div className="chat-messages" role="log" aria-label="与表达教练的对话">{state.messages.map((m,i)=><div key={i} className={'chat-message '+m.role}><span>{m.role==='user'?'我':'有词'}</span><p>{m.content}</p></div>)}</div><label htmlFor="chat-answer">说说你的经历或观点</label><textarea id="chat-answer" rows={3} disabled={busy||!!state.pending} value={state.answer} onChange={e=>update({answer:e.target.value})} placeholder="可以用中文，也可以中英混合。不需要先想好英文。"/><div className="row small muted"><span>{count(state.answer)} / 2000</span><span>对话依据 {count(transcript(state.messages))} / 5000</span></div><div className="creation-actions"><button className="secondary" disabled={busy||unavailable||!state.answer.trim()||count(state.answer)>2000||state.messages.length>=39||!!state.pending} onClick={send}>发送回答</button><button className="primary" disabled={busy||unavailable||(!hasFacts&&!state.answer.trim())||count(state.answer)>2000||!!state.pending} onClick={()=>{const messages=state.answer.trim()?[...state.messages,{role:'user' as const,content:state.answer.trim()}]:state.messages;if(count(transcript(messages))>5000){setError(new Error('对话依据超过 5000 字符，请精简当前输入。'));return}run('generate',inputFor(state,source,messages))}}>用已有信息生成</button></div><p className="footnote">{state.ready?'已有可表达的信息，可以直接生成，也可以继续补充。':'只写你提供的事实，不要求一定有数字或成功结果。'}</p></section>:null}
    {!!state.missing.length&&<div className="notice"><strong>可以再补充这些信息</strong>{state.missing.map((m,i)=><p key={i}>{m}</p>)}</div>}
    {busy&&<div className="notice" role="status">{state.pending?.operation==='tasks'?'正在推荐表达任务……':state.pending?.operation==='words'?'正在推荐词汇与词组……':state.pending?.operation==='chat'?'有词正在思考下一步……':'正在整理你的材料与练习提示……'}输入已保留，请稍候。</div>}
    {error&&<div className="error" role="alert">{error instanceof Error?error.message:'AI 请求失败，输入已保留。'}</div>}
    {state.pending&&!busy&&<div className="notice"><strong>上次请求尚待确认</strong><p>恢复结果会沿用同一请求编号，不会重新调用已经完成的请求。若请求已中断，可手动重新请求。</p><div className="creation-actions"><button className="secondary" onClick={()=>run(state.pending!.operation,state.pending!.payload)}>恢复上次结果</button><button className="text-button" onClick={()=>{update({pending:null});setError(null)}}>放弃等待，保留输入</button></div></div>}
    {draftWarning&&<p className="error" role="alert">{draftWarning}</p>}
    <p className="footnote">草稿保留在当前浏览器。点击 AI 按钮会把本次输入发送给已配置的服务；检查并保存后才进入表达库。也可<a href={manualPath}>手动录入材料</a>。</p>
  </>;
}
