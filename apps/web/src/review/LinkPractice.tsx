import {useEffect,useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Capacitor} from '@capacitor/core';
import {api,ApiError,request} from '../api';
import type {Job} from '../api';
import {useAccountStorage} from '../account-context';
import {isIOSApp} from '../native-session';
import {PageTitle,ErrorBox} from '../UI';
import {PracticeRecorder} from '../practice/PracticeRecorder';
import {RecordingPlayback} from '../RecordingPlayback';
import {usePracticeRecording} from '../practice/usePracticeRecording';
import {uploadPracticeRecording} from '../practice/recording-api';
import {PracticeFeedback} from './PracticeFeedback';
import {reviewApi} from './api';
import type {Decision,Feedback,Hint,Resumed,Mode} from './api';
import {VisibleTarget,useDisplayQueue} from './VisibleTarget';
import {refreshMaterialViews} from '../expression-cache';
import {Art} from '../home/HomeSheet';
import {Icon} from '../Icon';
import './LinkPractice.css';

const names={recall:'场景回忆',guided:'给词表达',free:'自由问答'};
const hintLabels={intent:'表达意图',anchor:'记忆锚点',target:'目标语块',sentence:'你的原句'};
type Choice=Mode|'auto';
type Start={mode:Choice;key:string;prepare?:boolean;resume?:string};

type GroupRound={
 itemId?:string;learningItemId?:string;learning?:boolean;modern?:boolean;extra?:boolean;
 busy:(value:boolean)=>void;next:()=>void;refresh:()=>void;last:boolean;returnLabel?:string;onFeedback?:(shown:boolean)=>void;
};
export function LinkPractice({linkId,exampleId,practiceId,group}:{linkId:string;exampleId?:string;practiceId?:string;group?:GroupRound}){
 const storage=useAccountStorage('session');
 const displays=useDisplayQueue();
 const pointer='ownwords:current-use:'+linkId+':'+(exampleId||'');
 const [prompt,setPrompt]=useState<Resumed>();
 const [locked,setLocked]=useState(false);
 const first=useRef(false);
 const [finished,setFinished]=useState(false);
 const [choosing,setChoosing]=useState(false);
 const modern=group?.learning||group?.modern;
 useEffect(()=>{group?.busy(locked)},[locked,group?.busy]);
 useEffect(()=>{group?.onFeedback?.(finished)},[finished,group?.onFeedback]);
 const opening=useMutation({
  mutationFn:async({mode,key,prepare,resume}:Start)=>{
   if(mode!=='guided'||resume)await displays.flush();
   if(resume){
    let stored:Resumed;
    try{stored=await reviewApi.resume(resume)}
    catch(error){
     if(practiceId||!(error instanceof ApiError)||![404,409].includes(error.status))throw error;
     return reviewApi.start(linkId,exampleId,mode,key);
    }
    if(stored.assessment?.link_id&&stored.assessment.link_id!==linkId)throw new Error('记录与用法不匹配');
    if(practiceId||!stored.assessment||stored.assessment.outcome==='verifying'||stored.assessment.pending_earlier||stored.assessment.actions?.length)return stored;
   }
   if(prepare)await reviewApi.prepare(linkId,exampleId,key);
   return reviewApi.start(linkId,exampleId,mode,key,group?.itemId,group?.itemId?prompt?.practice_id:undefined);
  },
  onSuccess:next=>{
   if(!practiceId&&!group)try{storage.setItem(pointer,next.practice_id)}catch{/* session storage is optional */}
   setLocked(false);setChoosing(false);setPrompt(next);
  },
 });
 function open(mode:Choice,prepare=false){
  if(!opening.isPending)opening.mutate({mode,key:crypto.randomUUID(),prepare});
 }
 useEffect(()=>{
  if(first.current)return;
  first.current=true;
  let resume:string|undefined;
  if(!group)try{resume=storage.getItem(pointer)||undefined}catch{/* start a fresh practice */}
  // The two tabs may both see a just-confirmed item before either has a practice id.
  // Only this first automatic start is shared. An explicit mode switch is a new request.
  const key=group?.learningItemId?'learn:'+group.learningItemId:crypto.randomUUID();
  opening.mutate({mode:group?.learning?'guided':'auto',key,resume:practiceId||resume});
 },[]);
 const missing=opening.error instanceof ApiError&&opening.error.code==='QUESTION_REQUIRED';
 return <>
  {!group&&<PageTitle title="练用法" backHref="#library/scenes" backLabel="返回表达库"/>}
  <div className="single-practice">
   {modern&&prompt&&!finished&&!prompt.assessment&&<div className="practice-heading">
    <div><small><Icon name="pin"/>{prompt.scene}</small>
     <h2>{prompt.mode==='guided'?'试着说一遍':prompt.mode==='recall'?'还记得怎么说吗？':'用你的话回答'}</h2>
     <button type="button" aria-expanded={choosing} className="text-link" disabled={opening.isPending||locked} onClick={()=>setChoosing(!choosing)}>
      {names[prompt.mode]} · 换练法 <Icon name="down"/>
     </button>
    </div>
    <Art name={/工作|周会|项目/.test(prompt.scene)?'meeting':'call'}/>
   </div>}
   {(!modern||choosing)&&!finished&&!prompt?.assessment?.archived&&<div className="practice-modes" aria-label="选择练法">
    {(['recall','guided','free'] as const).map(mode=><button key={mode} type="button" aria-pressed={prompt?.mode===mode}
     disabled={opening.isPending||locked} onClick={()=>open(mode)}>{names[mode]}</button>)}
   </div>}
   {opening.isPending&&<p role="status">{opening.variables.prepare?'正在准备英文问题…':'正在准备练习…'}</p>}
   {opening.isError&&<div className="notice">
    <ErrorBox error={opening.error}/>
    {opening.error instanceof ApiError&&opening.error.code==='EXPOSURE_UNSYNCED'&&
     <button type="button" className="text-link" disabled={locked} onClick={()=>open('guided')}>改用给词练习</button>}
    {missing?<button className="text-link" disabled={locked} onClick={()=>open('free',true)}>用 AI 准备英文问题</button>:
     opening.error instanceof ApiError&&opening.error.status===0&&<button className="text-link"
      onClick={()=>opening.mutate(opening.variables)}>重试本次请求</button>}
   </div>}
   {!finished&&prompt?.mode==='recall'&&prompt.question_missing&&!opening.isError&&<div className="notice">
    还没有新问题，先练场景回忆。<button className="text-link" disabled={locked||opening.isPending} onClick={()=>open('free',true)}>用 AI 准备英文问题</button>
   </div>}
   {prompt&&<Round key={prompt.practice_id} prompt={prompt} linkId={linkId} opening={opening.isPending}
     group={group} finished={setFinished} onLock={setLocked} again={open} pointer={practiceId||group?'':pointer}/>}
   {group?.returnLabel&&<button className="lesson-text" disabled={locked||opening.isPending} onClick={group.next}>{group.returnLabel}</button>}
  </div>
 </>;
}

function Round({prompt,linkId,opening,onLock,again,pointer,group,finished}:{group?:GroupRound;finished:(value:boolean)=>void;prompt:Resumed;pointer:string;linkId:string;opening:boolean;onLock:(busy:boolean)=>void;again:(mode:Mode)=>void}){
 const id=prompt.practice_id;
 const storage=useAccountStorage('session');
 const displays=useDisplayQueue();
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const device=isIOSApp&&!!system.data?.transcription.device_transcript_available&&Capacitor.isPluginAvailable('OwnWordsSpeech');
 const webSpeech=!isIOSApp&&!!system.data?.transcription.configured;
 const [hints,setHints]=useState<Hint[]>(prompt.hints||[]);
 const cache=useQueryClient();
 const [result,setResult]=useState<Feedback|undefined>(prompt.assessment);
 const [expanding,setExpanding]=useState(false);
 const modern=group?.learning||group?.modern;
 const checking=result?.outcome==='verifying'||!!result?.pending_earlier;
 const evaluation=useQuery({queryKey:['practice-result',id],queryFn:()=>reviewApi.resume(id),enabled:checking,
  retry:false,refetchInterval:q=>q.state.error?false:900});
 useEffect(()=>{
  const next=evaluation.data?.assessment;
  if(checking&&next&&result&&next.version>=result.version&&
    (next.version>result.version||next.pending_earlier!==result.pending_earlier))setResult(next);
 },[checking,evaluation.data,result]);
 useEffect(()=>{
  if(!result)return;
  if(!checking)void refreshMaterialViews(cache);
  if(group||result.archived)finished(true);
  if(group){
   if(!checking)void group.refresh();
  }
  if(pointer&&!checking&&!result.actions?.length)try{
    if(storage.getItem(pointer)===id)storage.removeItem(pointer);
  }catch{/* storage optional */}
 },[cache,id,result,checking,pointer,storage]);
 const [answer,setAnswer]=useState('');
 const attemptId=useRef(prompt.attempt_id||'');
 const recordKey=useRef(crypto.randomUUID());
 const [jobId,setJobId]=useState(prompt.transcription_job_id||'');
 const upload=useMutation({mutationFn:uploadPracticeRecording,onSuccess:data=>setJobId(data.job_id)});
 const clip=usePracticeRecording({
  currentAttemptId:()=>attemptId.current,
  onUpload:file=>{if(isIOSApp||webSpeech)upload.mutate(file);else clip.setLocalOnly(true)},
  onDeviceText:setAnswer,onNewAudio:()=>setJobId(''),
 });
 const transcript=useQuery({queryKey:['job',jobId],queryFn:()=>request<Job>('/api/v1/jobs/'+jobId),enabled:!!jobId,
  retry:false,refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:850});
 const job=transcript.data;
 const draftKey='ownwords:link-answer:'+id;
 useEffect(()=>{
  if(job?.status!=='succeeded')return;
  try{const saved=JSON.parse(storage.getItem(draftKey)||'null');setAnswer(saved?.jobId===jobId?saved.answer:job.text)}
  catch{setAnswer(job.text)}
 },[job,jobId,draftKey,storage]);
 const event=useMutation({
  mutationFn:async({data,key}:{data:object;key:string})=>{
   if(prompt.mode!=='guided')await displays.flush();
   return reviewApi.event<Feedback|Hint|{job_id:string}>(id,data,key);
  },
  onSuccess:value=>{
   if('job_id' in value)setJobId(value.job_id);
   else if('hint' in value)setHints(old=>[...old,value]);
   else{setResult(value);try{storage.removeItem(draftKey)}catch{/* storage optional */}}
  },
 });
 const waiting=!!jobId&&!transcript.isError&&(!job||job.status==='queued'||job.status==='running');
 const busy=clip.recording||upload.isPending||event.isPending;
 const disabled=busy||opening;
 useEffect(()=>onLock(busy),[busy,onLock]);
 async function beforeStart(){
  if(!attemptId.current){
   const media=await reviewApi.event<{attempt_id:string}>(id,{action:'record'},recordKey.current);
   attemptId.current=media.attempt_id;
  }
  return attemptId.current;
 }
 function reset(){
  setAnswer('');setJobId('');clip.setLocalOnly(false);clip.setCaption('');clip.setAudio(null);
  upload.reset();event.reset();
 }
 function send(action:string){
  if(disabled)return;
  const data=action==='submit'?{action,transcription_job_id:jobId,answer:answer.trim()}:{action};
  event.mutate({data,key:crypto.randomUUID()});
 }
 function decide(action:string,choice?:Decision){
  if(!result||disabled)return;
  event.mutate({key:crypto.randomUUID(),data:{action,choice,expected_version:result.version,
   expected_revision:action==='manual_review'?result.revision:undefined}});
 }
 const recording=clip.recording;
 const ready=job?.status==='succeeded'&&!!job.text.trim();
 if(expanding&&group)return <>
  <p className="lesson-note">用这个说法再说一句。补练不改变刚才的首答和复习日期。</p>
  <LinkPractice linkId={linkId} group={{learning:true,extra:true,busy:group.busy,last:false,refresh:group.refresh,
   returnLabel:'返回首答反馈',next:()=>setExpanding(false)}}/>
 </>;
 return <>
  {(!modern||!result)&&<section className="paper link-prompt" aria-label="练习题面">
   {!modern&&<span className="tag quiet">{prompt.scene}</span>}
   <h2 className={prompt.mode==='free'?'english':''}>{prompt.mode==='free'?prompt.question:prompt.intent}</h2>
   {prompt.mode==='guided'&&<p className="practice-target">
    <VisibleTarget ids={[linkId]} source="guided"><strong>{prompt.target}</strong></VisibleTarget> · {prompt.gloss}</p>}
   <p className="small muted">{prompt.mode==='recall'?'想起哪个词或短语？只说语块也可以。':prompt.mode==='guided'?'用这个说法，讲一句自己的经历。':'用自己的话回答，不必照背原句。'}</p>
   {hints.map(h=><p key={h.hint}><span className="small muted">{hintLabels[h.hint]}　</span>
    <VisibleTarget ids={h.shows_target?[linkId]:[]} source={h.hint}>{h.value}</VisibleTarget></p>)}
   {!result&&!hints.at(-1)?.last&&<button className="text-link" disabled={disabled} onClick={()=>send('hint')}>{hints.length?'再看一个提示':'给我提示'}</button>}
  </section>}
  {result?<><PracticeFeedback key={result.version} practiceId={id} inGroup={!!group} update={setResult} result={result} linkId={linkId} again={again} busy={disabled} decide={decide}/>
   {modern&&group&&!group.extra&&!checking&&result.settled&&['recall_only','prompted_recall'].includes(result.outcome)&&
    <button className="lesson-secondary" disabled={disabled} onClick={()=>setExpanding(true)}>用它扩成一句话</button>}
   {group&&!group.returnLabel&&!checking&&!result.actions?.length&&<button className="primary full group-next" disabled={disabled}
     onClick={group.next}>{group.last?'查看本组结果':group.learning?'下一个词':['skipped','feedback_only','withdrawn','unsuitable','invalidated'].includes(result.outcome)?'继续本组':'下一项'}</button>}
   <ErrorBox error={evaluation.error}/>
   {(evaluation.isError||event.error instanceof ApiError&&event.error.status===409)&&
    <button className="text-link" onClick={()=>void evaluation.refetch().then(({data})=>{if(data?.assessment){setResult(data.assessment);event.reset()}})}>刷新判定</button>}
  </>:<>
   <section className="paper review-answer" aria-label="我的回答">
    <h3>我的回答</h3>
    <PracticeRecorder deviceSpeech={device} webPreview={webSpeech&&!!system.data?.transcription.preview_available}
     disabled={disabled||waiting} beforeStart={beforeStart} onStarted={reset} onStartError={()=>{}}
     onRecording={clip.acceptDeviceRecording} onAudio={clip.selectAudio} again={!!clip.audio}
     onBusy={(busy,started=false,finishing=false)=>{clip.setRecording(busy);clip.setStarted(started);clip.setFinishing(finishing)}}
     onCaption={text=>clip.setCaption(text)} onUnavailable={()=>clip.setPreviewUnavailable(true)}/>
    {recording&&<p role="status">{clip.finishing?'正在整理文字…':clip.caption||'正在听…'}</p>}
    <RecordingPlayback audioId={job?.audio_id} localUrl={clip.audioUrl} label="录音回放"/>
    {webSpeech&&!system.data?.transcription.worker_running&&<p className="small muted">后台转写服务暂未就绪，录音可先回听，任务可能需要等待。</p>}
    {!isIOSApp&&!webSpeech&&<p className="small muted">未配置转写，录音仅供本地回听，不影响进度。</p>}
    {isIOSApp&&clip.localOnly&&<p>手机未识别到文字，可回听、重录或跳过。</p>}
    {(upload.isPending||waiting)&&<p role="status">{upload.isPending?'正在同步录音…':'正在转写…'}</p>}
    {(job?.status==='failed'||job?.status==='succeeded'&&!ready)&&<p>{job.error_message||'没有识别到文字，请回听或重录。'}</p>}
    <ErrorBox error={upload.error||transcript.error}/>
    {upload.isError&&clip.fileRef.current&&<button className="text-link" disabled={disabled} onClick={()=>upload.mutate(clip.fileRef.current!)}>重试上传</button>}
    {!isIOSApp&&job?.status==='failed'&&<button className="text-link" disabled={disabled} onClick={()=>send('retry')}>重试转写</button>}
    {transcript.isError&&<button className="text-link" disabled={disabled} onClick={()=>void transcript.refetch()}>重新读取识别结果</button>}
    {ready&&<><label>核对识别文字<textarea rows={3} value={answer} maxLength={10000} disabled={disabled}
     onChange={e=>{const value=e.target.value;setAnswer(value);event.reset();
       try{storage.setItem(draftKey,JSON.stringify({jobId,answer:value}))}catch{/* storage optional */}}}/></label>
     <p className="muted small">{(job.metadata as {confirmation_required?:boolean})?.confirmation_required?'识别结果存疑，请仔细核对。':'可以回听录音并核对文字。'}修改后仅提供反馈。</p>
     <button className="primary full" disabled={disabled||!answer.trim()} onClick={()=>send('submit')}>确认并提交</button></>}
   </section>
   <div className="practice-skip"><button className="text-link" disabled={disabled} onClick={()=>send('forgot')}>没想起来</button>
    <button className="text-link" disabled={disabled} onClick={()=>send('skip')}>跳过</button></div>
  </>}
  <ErrorBox error={event.error}/>
  {event.isError&&event.error instanceof ApiError&&event.error.status===0&&<button className="text-link" disabled={disabled} onClick={()=>event.mutate(event.variables)}>重试本次提交</button>}
  {result&&<RecordingPlayback audioId={job?.audio_id} localUrl={clip.audioUrl} label="录音回放"/>}
 </>;
}
