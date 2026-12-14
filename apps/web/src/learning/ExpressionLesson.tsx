import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api,ApiError} from '../api';
import {useAccountStorage} from '../account-context';
import {Icon} from '../Icon';
import {ErrorBox} from '../UI';
import {streamQuestion} from '../question-stream';
import {ChooseSenses} from './ChooseSenses';
import {ConfirmUsage} from './ConfirmUsage';
import {Hero,LessonFrame,Listen,SceneField} from './LessonParts';
import {VoiceNote} from './VoiceNote';
import {compose,draftPrefix,initialDraft,localQuestion,moreIdeas,reviewDraft,saveMaterial,suggestions,emptyHints} from './draft';
import type {Context,Draft} from './draft';
import type {LearningGroup,Save} from './api';

type Props={
 context:Context;draftId:string;group?:LearningGroup;locked?:boolean;
 save:(data:Save)=>Promise<void>;skip?:()=>void;sync?:()=>void;
};
type Action='ideas'|'more'|'ai'|'compose'|'practice'|'later'|'only';
const topics=(name:string)=>/工作|会议|上班|同事|周会/.test(name)?
 ['调整会议时间','同步进度','说明遇到的困难','请同事帮忙','讨论下一步','提出不同意见']:
 /旅游|旅行|机场|酒店/.test(name)?['更改行程','询问路线','确认预订','办理入住','购买车票','请求帮助']:
 ['约个时间','介绍近况','说说自己的喜好','请朋友帮忙','分享计划','解释原因'];

export function ExpressionLesson({context,draftId,group,save,skip,sync,locked=false}:Props){
 const storage=useAccountStorage();
 const key=draftPrefix+draftId;
 const [draft,setDraft]=useState<Draft>(()=>{
  try{
   const value=JSON.parse(storage.getItem(key)||'null') as Draft|null;
   if(value?.saveKey&&value.context.itemId===context.itemId&&value.context.target?.text===context.target?.text&&
      value.context.target?.meaning===context.target?.meaning&&['input','choose','confirm'].includes(value.stage))return value;
  }catch{/* An unreadable draft cannot change the server-side step. */}
  return initialDraft(context);
 });
 const {target,bankId}=context;
 const [storageError,setStorageError]=useState(false);
 const [recording,setRecording]=useState(false);
 const [batch,setBatch]=useState(0);
 const [questionError,setQuestionError]=useState(false);
 const [promptIndex,setPromptIndex]=useState(0);
 const questionController=useRef<AbortController|null>(null);
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const ai=!!system.data?.text_ai.configured;
 const scene=draft.scene.trim(),word=!!target;
 const question=draft.followUp||draft.question||(target?localQuestion(target,scene,promptIndex):'在这个场景里，你想说什么？');
 const ready=!!draft.idea.trim()&&(word||!!scene);
 useLayoutEffect(()=>{window.scrollTo(0,0)},[draft.stage]);
 useEffect(()=>()=>questionController.current?.abort(),[]);
 function store(next:Draft){
  try{storage.setItem(key,JSON.stringify(next));setStorageError(false);return true}
  catch{setStorageError(true);return false}
 }
 function patch(change:Partial<Draft>){
  const next={...draft,...change,saveKey:crypto.randomUUID()};
  setDraft(next);store(next);
  if(!action.isPending)action.reset();
 }
 const refreshQuestion=useMutation({
  mutationFn:async()=>{
   if(!target)return '';
   if(!ai||!bankId||bankId==='unassigned')return localQuestion(target,scene,promptIndex+1);
   const controller=new AbortController();
   questionController.current=controller;
   return streamQuestion({client_request_id:crypto.randomUUID(),bank_id:bankId,target:target.text,
    meaning:target.meaning,scene,previous_question:question.slice(0,300)},()=>{},controller.signal);
  },
  onSuccess:question=>{setPromptIndex(promptIndex+1);setQuestionError(false);patch({question,followUp:''})},
  onError:()=>{if(!questionController.current?.signal.aborted&&target){
   setQuestionError(true);setPromptIndex(promptIndex+1);patch({question:localQuestion(target,scene,promptIndex+1),followUp:''});
  }},
 });
 const action=useMutation({mutationFn:async(kind:Action)=>{
  if(kind==='ideas'||kind==='more'){
   if(!ready)throw new Error('先填好场景和想说的事。');
   const offset=kind==='more'?draft.hints.next_offset??0:0;
   let hints=emptyHints;
   try{hints=await suggestions(scene,draft.idea.trim(),offset)}
   catch(error){patch({stage:'choose',hints});throw error}
   patch({stage:'choose',hints});
   return;
  }
  if(kind==='ai'){
   const items=await moreIdeas(draft);
   patch({hints:{items,next_offset:draft.hints.next_offset}});
   return;
  }
  if(kind==='compose'){
   const proposal=await compose(draft,question);
   if(!proposal.material){
    if(draft.followUp)throw new Error('信息还不够，请补充细节或手动填写双语表达。');
    patch({stage:'input',followUp:proposal.missing_information[0]||'可以补充一个细节吗？'});
   }else patch(reviewDraft(draft,proposal));
   return;
  }
  const expression=saveMaterial(draft,kind==='only');
  // The persisted request key remains stable across reloads until the user edits this draft.
  await save({expression,practice_now:kind==='practice',client_request_id:draft.saveKey});
  try{if(JSON.parse(storage.getItem(key)||'null')?.saveKey===draft.saveKey)storage.removeItem(key)}catch{/* The server has already accepted the request. */}
 }});
 const waiting=action.isPending||refreshQuestion.isPending||locked;
 const busy=waiting||recording;
 function changeScene(value:string){
  setQuestionError(false);setPromptIndex(0);
  patch({scene:value,reviewScene:'',question:'',followUp:'',hints:emptyHints});
 }
 function exit(){if(store(draft))location.hash='home'}
 function back(){
  if(busy)return;
  if(draft.stage==='confirm')patch({stage:word?'input':'choose'});
  else if(draft.stage==='choose')patch({stage:'input'});
  else if(!storageError||store(draft))location.hash='home';
 }
 const manual=()=>patch(reviewDraft(draft));
 const title=draft.stage==='confirm'?'确认用法':word?'词汇新学':'场景新学';
 const buttons=<div className="lesson-links">
  {group&&<button onClick={exit} disabled={busy}>存草稿</button>}
  {skip&&draft.stage==='input'&&<button onClick={skip} disabled={busy}>暂时跳过</button>}
  {ai&&draft.stage!=='confirm'&&<button onClick={manual} disabled={busy||!word&&!scene}>手动填写双语表达</button>}
  {!word&&draft.stage==='confirm'&&draft.focus.length>0&&<button disabled={busy} onClick={()=>action.mutate('only')}>仅保存表达</button>}
 </div>;
 return <LessonFrame title={title} group={group} back={back} action={!group?<button onClick={exit} disabled={busy}>存草稿</button>:undefined}>
  {draft.stage==='input'&&<>
   {target?<><Hero label={context.book||'我的词汇'} book heading={<><span lang="en">{target.text}</span><Listen text={target.text}/></>} detail={target.meaning}/>
    <div className="lesson-box prompt-box">
     <div className="lesson-row"><h3>{question}</h3><Listen text={question} lang="zh-CN"/></div>
     <div className="lesson-row">
      <button disabled={busy} onClick={()=>refreshQuestion.mutate()}><Icon name="refresh"/>{refreshQuestion.isPending?'正在换问题…':'换个问题'}</button>
      <SceneField value={draft.scene} change={changeScene} disabled={busy} preference/>
     </div>
     {questionError&&<small role="status">暂时无法生成新问题，先用这个问题试试。</small>}
    </div></>:<>
    <Hero label={scene||'我的场景'} heading={draft.followUp||<>这一次，<br/>你想说什么？</>} art={/工作|会议|周会/.test(scene)?'meeting':'walk'}/>
    <SceneField value={draft.scene} disabled={busy} change={changeScene}/>
    <div className="lesson-row"><h3>从一个话题开始</h3>
     <button disabled={busy} onClick={()=>setBatch(batch===0?3:0)}><Icon name="refresh"/>换一批</button></div>
    <div className="lesson-tags">{topics(scene).slice(batch,batch+3).map(t=><button key={t} disabled={busy} onClick={()=>{
     if(!draft.idea.includes(t))patch({idea:[draft.idea.trim(),t].filter(Boolean).join('，').slice(0,500)});
    }}>{t}</button>)}</div>
   </>}
   <div className="lesson-row"><h3><label htmlFor="lesson-idea">{word?'说说你的情况':'用自己的话说'}</label></h3><small>中英文都可以</small></div>
   <div className="idea-field">
    <textarea id="lesson-idea" value={draft.idea} maxLength={500} rows={4} disabled={waiting}
     onChange={e=>patch({idea:e.target.value,intent:'',hints:emptyHints})}
     placeholder={word?'可以先写几个关键词，比如「客户电话，周会改到两点半」':'写下你想表达的意思，几个词也可以'}/>
    <div><small>{draft.idea.length} / 500</small>
     <VoiceNote busy={setRecording} disabled={waiting} append={text=>patch({idea:[draft.idea,text].filter(Boolean).join(' ').slice(0,500)})}/>
    </div>
   </div>
   <p className="lesson-note">{!word?'下一步先从你的已有用法和词书里找合适的说法。':ai?'点击整理后，AI 会根据你的经历生成可编辑的双语表达。':'当前未配置文本 AI，可以直接填写英文和中文。'}</p>
   <div className="lesson-footer">
    <button className="lesson-primary" disabled={busy||(!(word&&!ai)&&!ready)} onClick={()=>{
     if(word&&!ai)manual();else action.mutate(word?'compose':'ideas');
    }}>{word?ai?'整理成英文表达':'手动填写双语表达':'看看可以怎么说'} <Icon name="arrow"/></button>
    {buttons}
    {!word&&!ai&&<button className="lesson-text" disabled={busy||!scene} onClick={manual}>手动填写双语表达</button>}
   </div>
  </>}
  {draft.stage==='choose'&&<>
   <ChooseSenses draft={draft} patch={patch} busy={busy} more={()=>action.mutate('more')} askAI={ai?()=>action.mutate('ai'):undefined}/>
   <div className="lesson-footer">
    <button disabled={busy} className="lesson-primary" onClick={ai?()=>action.mutate('compose'):manual}>
     {ai?draft.focus.length?'用选中的说法整理表达':'只整理表达':'手动填写双语表达'} <Icon name="arrow"/>
    </button>
    {draft.focus.length>0&&<button className="lesson-text" disabled={busy} onClick={()=>patch(reviewDraft({...draft,focus:[],quotes:[]}))}>跳过选词，只保存表达</button>}
    {buttons}
   </div>
  </>}
  {draft.stage==='confirm'&&<>
   <ConfirmUsage draft={draft} patch={patch} busy={busy}/>
   <div className="lesson-footer">
    {draft.focus.length?<><button className="lesson-primary" disabled={busy} onClick={()=>action.mutate('practice')}>保存并练习 <Icon name="arrow"/></button>
     <button className="lesson-secondary" disabled={busy} onClick={()=>action.mutate('later')}>{group?group.processed+1===group.total?'保存并查看本组结果':'保存并学下一个词':'保存，稍后练习'}</button>
    </>:<button className="lesson-primary" disabled={busy} onClick={()=>action.mutate('only')}>仅保存表达</button>}
    {buttons}
   </div>
  </>}
  {action.isPending&&<small role="status">{['ideas','more','ai','compose'].includes(action.variables)?'正在整理…':'正在保存…'}</small>}
  {storageError&&<p className="error" role="alert">本机无法保存草稿，请不要关闭此页，填写后直接保存表达。</p>}
  <ErrorBox error={action.error}/>
  {action.isError&&action.error instanceof ApiError&&action.error.status===409&&sync&&<button className="lesson-text" onClick={sync}>同步本组进度</button>}
  {action.isError&&action.error instanceof ApiError&&action.error.status===0&&<button className="lesson-text" disabled={busy} onClick={()=>action.mutate(action.variables)}>重试本次操作</button>}
 </LessonFrame>;
}
