import {HomeSheet} from '../home/HomeSheet';
import {sceneTopics as topics} from './sceneCatalog';
import {IntentFeatures} from '../intent/api';
import {useAssignmentAssistant} from '../intent/assignment';
import {useContext,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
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
 context:Context;draftId:string;group?:LearningGroup;locked?:boolean;dismiss?:()=>void;
 save:(data:Save)=>Promise<void>;skip?:()=>void;sync?:()=>void;
};
type Action='ideas'|'more'|'ai'|'compose'|'practice'|'later'|'only';
export function ExpressionLesson({context,draftId,group,save,skip,sync,dismiss,locked=false}:Props){
 const features=useContext(IntentFeatures);
 const cache=useQueryClient();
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
 const alive=useRef(true);
 const editNumber=useRef(draft.editNumber||0);
 useEffect(()=>{alive.current=true;return ()=>{alive.current=false}},[]);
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
 const sheet=useRef<HTMLDivElement>(null);
 useLayoutEffect(()=>{
  if(sheet.current?.parentElement)sheet.current.parentElement.scrollTop=0;
  else window.scrollTo(0,0);
 },[draft.stage]);
 useEffect(()=>()=>questionController.current?.abort(),[]);
 function store(next:Draft){
  try{storage.setItem(key,JSON.stringify(next));setStorageError(false);return true}
  catch{setStorageError(true);return false}
 }
 function patch(change:Partial<Draft>){
  if(!alive.current||draft.pendingSave)return;
  const changed=change.idea!==undefined&&change.idea!==draft.idea||change.scene!==undefined&&change.scene!==draft.scene
   ||change.focus!==undefined&&JSON.stringify(change.focus)!==JSON.stringify(draft.focus);
  const reset=changed&&change.stage!=='confirm';
  // JSON storage removes object identity. Compare the explicit entry reference after reload.
  const selected=draft.selection?.classification;
  const original=draft.context.preset?.classification;
  const preset=selected?.mode==='reuse'&&original?.mode==='reuse'&&selected.intent_id===original.intent_id
   &&selected.scene_id===original.scene_id&&(change.scene??draft.scene)===draft.context.scene?draft.context.preset:undefined;
  const next={...draft,...change,saveKey:crypto.randomUUID(),editNumber:++editNumber.current,
   ...(reset?{pool:undefined,options:undefined,suggestion:undefined,selection:preset,assistNote:'',task:undefined,intent:preset?.label||'',reviewScene:'',anchor:''}:{})};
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
   const revision=editNumber.current;
   const proposal=await compose(draft,question,features.assist);
   if(!alive.current||revision!==editNumber.current)return;
   if(!proposal.material){
    if(draft.followUp)throw new Error('信息还不够，请补充细节或手动填写双语表达。');
    patch({stage:'input',followUp:proposal.missing_information[0]||'可以补充一个细节吗？'});
   }else patch(reviewDraft(draft,proposal,features.confirm));
   return;
  }
  if(!features.confirm&&draft.selection&&kind!=='only'&&!draft.pendingSave)
   throw new Error('情景确认暂未开放，已保留草稿。');
  const payload=draft.pendingSave||{
   expression:saveMaterial(draft,kind==='only',features.confirm),practice_now:kind==='practice',client_request_id:draft.saveKey,
   ...(group&&context.itemId?{item_id:context.itemId,revision:group.revision}:{}),
  };
  // Until the server returns a definite result, retry exactly the same payload and request key.
  const pending={...draft,pendingSave:payload};
  store(pending);setDraft(pending);
  try{await save(payload)}
  catch(error){
   if(error instanceof ApiError&&error.status>=400&&error.status<500){
    const stale=draft.selection&&['SCENE_NOT_FOUND','INTENT_NOT_FOUND','SCENE_CHANGED','INTENT_STALE','INTENT_TERM_CONFLICT'].includes(error.code);
    if(stale){
     void cache.invalidateQueries({queryKey:['names','scenes']});
     void cache.invalidateQueries({queryKey:['scene-library']});
    }
    const again={...draft,pendingSave:undefined,...(stale?{
     selection:undefined,suggestion:undefined,saveKey:crypto.randomUUID(),
     reviewScene:['SCENE_CHANGED','SCENE_NOT_FOUND'].includes(error.code)?'':draft.reviewScene,
    }:{})};
    if(alive.current)setDraft(again);
    store(again);
   }
   throw error;
  }
  try{if(JSON.parse(storage.getItem(key)||'null')?.saveKey===draft.saveKey)storage.removeItem(key)}catch{/* The server has already accepted the request. */}
 }});
 const assistant=useAssignmentAssistant(ai,draft,draft.zh||draft.idea||draft.en,draft.focus,patch);
 const waiting=action.isPending||refreshQuestion.isPending||locked||assistant.pending;
 const busy=waiting||recording||!!draft.pendingSave;
 function changeScene(value:string){
  setQuestionError(false);setPromptIndex(0);
  patch({scene:value,reviewScene:'',question:'',followUp:'',hints:emptyHints});
 }
 function exit(){if(store(draft))location.hash='home'}
 function back(){
  if(busy)return;
  if(draft.stage==='confirm')patch({stage:word?'input':'choose',pool:undefined,options:undefined,...(target?{focus:[target],quotes:[]}:{} )});
  else if(draft.stage==='choose')patch({stage:'input'});
  else if(!storageError||store(draft))location.hash='home';
 }
 const manual=()=>patch(reviewDraft(draft,undefined,features.confirm));
 const title=draft.stage==='confirm'?'确认用法':word?'词汇新学':'场景新学';
 const buttons=<div className="lesson-links">
  {group&&<button onClick={exit} disabled={busy}>存草稿</button>}
  {skip&&draft.stage==='input'&&<button onClick={skip} disabled={busy}>暂时跳过</button>}
  {ai&&draft.stage!=='confirm'&&<button onClick={manual} disabled={busy||!word&&!scene}>手动填写双语表达</button>}
  {!word&&draft.stage==='confirm'&&draft.focus.length>0&&<button disabled={busy} onClick={()=>action.mutate('only')}>保存表达，暂不复习</button>}
 </div>;
 const content=<>
  {draft.stage==='input'&&<>
   {target?<><Hero label={context.book||'我的词汇'} book heading={<><span lang="en">{target.text}</span><Listen text={target.text}/></>} detail={target.meaning}/>
    <div className="lesson-box prompt-box">
     <div className="lesson-row"><h3>{question}</h3><Listen text={question} lang="zh-CN"/></div>
     <div className="lesson-row">
      <button disabled={busy} onClick={()=>refreshQuestion.mutate()}><Icon name="refresh"/>{refreshQuestion.isPending?'正在换问题…':'换个问题'}</button>
      <SceneField value={draft.scene} change={changeScene} disabled={busy} preference/>
     </div>
     {questionError&&<small role="status">暂时无法生成新问题，先用这个问题试试。</small>}
    </div></>:dismiss?draft.followUp&&<p>{draft.followUp}</p>:<>
    <Hero label={scene||'我的场景'} heading={draft.followUp||<>这一次，<br/>你想说什么？</>} art={/工作|会议|周会/.test(scene)?'meeting':'walk'}/>
    <SceneField value={draft.scene} disabled={busy} change={changeScene}/>
    {features.confirm&&draft.selection&&<p className="lesson-note">已选情景 · {draft.selection.label}，确认用法时可以调整</p>}
    <div className="lesson-row"><h3>从一个话题开始</h3>
     <button disabled={busy} onClick={()=>setBatch(batch===0?3:0)}><Icon name="refresh"/>换一批</button></div>
    <div className="lesson-tags">{topics(scene).slice(batch,batch+3).map(t=><button key={t} disabled={busy} onClick={()=>{
     if(!draft.idea.includes(t))patch({idea:[draft.idea.trim(),t].filter(Boolean).join('，').slice(0,500)});
    }}>{t}</button>)}</div>
   </>}
   <div className="lesson-row"><h3><label htmlFor="lesson-idea">{word?'说说你的情况':dismiss?'我想说':'用自己的话说'}</label></h3><small>中英文都可以</small></div>
   <div className="idea-field">
    <textarea id="lesson-idea" value={draft.idea} maxLength={500} rows={4} disabled={waiting}
     onChange={e=>patch({idea:e.target.value,intent:'',hints:emptyHints})}
     placeholder={word?'可以先写几个关键词，比如「客户电话，周会改到两点半」':'写下你想表达的意思，几个词也可以'}/>
    <div><small>{draft.idea.length} / 500</small>
     <VoiceNote busy={setRecording} disabled={waiting} append={text=>{
      const idea=[draft.idea,text].filter(Boolean).join(" ");
      if(idea.length>500)return false;
      patch({idea,intent:"",hints:emptyHints});return true;
     }}/>
    </div>
   </div>
   {dismiss&&<>
    <SceneField value={draft.scene} disabled={busy} change={changeScene}/>
    {features.confirm&&draft.selection&&<p className="lesson-note">已选情景 · {draft.selection.label}，确认用法时可以调整</p>}
   </>}
   <p className="lesson-note">{!word?ai?'可让 AI 整理成短段落并推荐语块，也可以先选自己的说法。':'下一步先从你的已有用法和词书里找合适的说法。':ai?features.assist?'AI 会整理双语表达，匹配已有情景或建议新建。':'点击整理后，AI 会根据你的经历生成可编辑的双语表达。':'当前未配置文本 AI，可以直接填写英文和中文。'}</p>
   <div className="lesson-footer">
    <button className="lesson-primary" disabled={busy||(!(word&&!ai)&&!ready)} onClick={()=>{
     if(word&&!ai)manual();else action.mutate(word||ai?'compose':'ideas');
    }}>{word?ai?'整理成英文表达':'手动填写双语表达':ai?'生成短段落':'看看可以怎么说'} <Icon name="arrow"/></button>
    {!word&&ai&&<button className="lesson-text" disabled={!ready||busy} onClick={()=>action.mutate('ideas')}>看看可以怎么说</button>}
    {buttons}
    {!word&&!ai&&<button className="lesson-text" disabled={busy||!scene} onClick={manual}>手动填写双语表达</button>}
   </div>
  </>}
  {draft.stage==='choose'&&<>
   <ChooseSenses draft={draft} patch={patch} busy={busy} more={()=>action.mutate('more')} askAI={ai?()=>action.mutate('ai'):undefined}/>
   {ai&&features.assist&&draft.focus.length>0&&<p className="lesson-note">AI 会同时归纳情景，保存前可以调整。</p>}
   <div className="lesson-footer">
    <button disabled={busy} className="lesson-primary" onClick={ai?()=>action.mutate('compose'):manual}>
     {ai?draft.focus.length?'用选中的说法整理表达':'生成短段落并推荐语块':'手动填写双语表达'} <Icon name="arrow"/>
    </button>
    {draft.focus.length>0&&<button className="lesson-text" disabled={busy} onClick={()=>patch(reviewDraft({...draft,focus:[],quotes:[]},undefined,features.confirm))}>跳过选词，暂不复习</button>}
    {buttons}
   </div>
  </>}
  {draft.stage==='confirm'&&<>
   <ConfirmUsage draft={draft} patch={patch} busy={busy} assistant={assistant}/>
   {!word&&features.confirm&&<p className="lesson-note">暂不复习也会保留笔记。缺少情景或语块时，AI 会根据双语原句整理。</p>}
   <div className="lesson-footer">
    {draft.focus.length?<><button className="lesson-primary" disabled={busy} onClick={()=>action.mutate('practice')}>保存并练习 <Icon name="arrow"/></button>
     <button className="lesson-secondary" disabled={busy} onClick={()=>action.mutate('later')}>{group?group.processed+1===group.total?'保存并查看本组结果':'保存并学下一个词':'保存，稍后练习'}</button>
    </>:<button className="lesson-primary" disabled={busy} onClick={()=>action.mutate('only')}>保存表达，暂不复习</button>}
    {buttons}
   </div>
  </>}
  {action.isPending&&<small role="status">{['ideas','more','ai','compose'].includes(action.variables)?'正在整理…':'正在保存…'}</small>}
  {storageError&&<p className="error" role="alert">本机无法保存草稿，请不要关闭此页，填写后直接保存表达。</p>}
  <ErrorBox error={action.error}/>
  {action.isError&&action.error instanceof ApiError&&action.error.status===409&&sync&&<button className="lesson-text" onClick={sync}>同步本组进度</button>}
  {draft.pendingSave&&!action.isPending&&<div className="lesson-box" role="status">
   <p>上次保存结果尚未确认。重试会核对同一次提交，保留原来的选择。</p>
   <button type="button" className="lesson-primary" disabled={waiting} onClick={()=>action.mutate(draft.pendingSave?.practice_now?'practice':'later')}>重试本次操作</button>
   <a className="lesson-text" href="#home">保留草稿，回到首页</a>
  </div>}
  {!draft.pendingSave&&action.isError&&action.error instanceof ApiError&&action.error.status===0&&<button className="lesson-text" disabled={busy} onClick={()=>action.mutate(action.variables)}>重试本次操作</button>}
 </>;
 if(dismiss)return <HomeSheet title={draft.stage==='confirm'?'确认表达':draft.stage==='choose'?'选择语块':context.preset?'添加表达':'记录表达'}
  back={draft.stage==='input'?undefined:back}
  close={()=>{if(!waiting&&!recording&&(!storageError||store(draft)))dismiss()}}>
  <div className="lesson-page notebook-editor" ref={sheet}>{content}</div>
 </HomeSheet>;
 return <LessonFrame title={title} group={group} back={back} action={!group?<button onClick={exit} disabled={busy}>存草稿</button>:undefined}>{content}</LessonFrame>;
}
