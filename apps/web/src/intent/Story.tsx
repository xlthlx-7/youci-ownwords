import {useEffect,useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Capacitor} from '@capacitor/core';
import {api,request} from '../api';
import type {Job} from '../api';
import {send} from '../learning/api';
import {ErrorBox} from '../UI';
import {isIOSApp} from '../native-session';
import {PracticeRecorder} from '../practice/PracticeRecorder';
import {usePracticeRecording} from '../practice/usePracticeRecording';
import {uploadPracticeRecording} from '../practice/recording-api';
import {VisibleTarget,useDisplayQueue} from '../review/VisibleTarget';
import {refreshMaterialViews} from '../expression-cache';
import {Glyph} from './NotebookIcons';
import {intentHref,sceneHref} from './api';
import '../learning/LearningSession.css';
import '../review/LinkPractice.css';

type Item={link_id:string;text:string;meaning:string;outcome:string;settled:boolean};
type Round={id:string;title:string;scene:string;question:string;cue:string;items?:Item[]};
const url='/api/v1/stories';
const statuses:Record<string,string>={
 independent:'独立使用',assisted:'借助提示使用',unused:'这次未用，不扣分',verifying:'正在核验…',
 feedback_only:'已识别 · 仅自查',self_check:'已识别 · 请自查',needs_practice:'用法需调整',
 invalidated:'材料已变化',unsuitable:'题目不合适',check_intent:'请核对原意',
};

export function Story({sid,iid}:{sid:string;iid:string}){
 const [key,setKey]=useState(()=>crypto.randomUUID());
 const queue=useDisplayQueue();
 const task=useQuery({queryKey:['scene-library','story',key],staleTime:Infinity,refetchOnWindowFocus:false,retry:false,
  queryFn:async()=>{
   await queue.flush();
   return send<Round>(url,{scene_id:sid,intent_id:iid,client_request_id:key});
  }});
 return <div className="lesson-page story-page">
  <header className="nb-head"><a className="nb-back" href={sceneHref(sid)}><Glyph name="back"/>返回场景</a>情景整合表达</header>
  <ErrorBox error={task.error}/>
  {task.isPending&&<p role="status">正在准备情景…</p>}
  {task.isError&&<button className="lesson-text" onClick={()=>void task.refetch()}>重试</button>}
  {task.data&&<Respond key={key} task={task.data} again={()=>setKey(crypto.randomUUID())} note={intentHref(sid,iid)}/>}
 </div>;
}

function Respond({task,again,note}:{task:Round;again:()=>void;note:string}){
 const cache=useQueryClient();
 const queue=useDisplayQueue();
 const base=url+'/'+task.id;
 const [answer,setAnswer]=useState('');
 const [jobId,setJobId]=useState('');
 const [key,setKey]=useState(()=>crypto.randomUUID());
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const device=isIOSApp&&!!system.data?.transcription.device_transcript_available&&Capacitor.isPluginAvailable('OwnWordsSpeech');
 const canUpload=isIOSApp||!!system.data?.transcription.configured;
 const aid=useRef('');
 const upload=useMutation({mutationFn:uploadPracticeRecording,onSuccess:r=>setJobId(r.job_id)});
 const clip=usePracticeRecording({currentAttemptId:()=>aid.current,onDeviceText:setAnswer,
  onUpload:file=>{if(canUpload)upload.mutate(file);else clip.setLocalOnly(true)},onNewAudio:()=>setJobId('')});
 const transcript=useQuery({queryKey:['job',jobId],queryFn:()=>request<Job>('/api/v1/jobs/'+jobId),enabled:!!jobId,retry:false,
  refetchInterval:q=>q.state.error||['failed','succeeded'].includes(q.state.data?.status||'')?false:900});
 const job=transcript.data;
 const waiting=!!jobId&&!transcript.isError&&job?.status!=='succeeded'&&job?.status!=='failed';
 useEffect(()=>{if(job?.status==='succeeded')setAnswer(job.text)},[job]);
 const submit=useMutation({mutationFn:async()=>{
  await queue.flush();
  return send(base+'/answer',{answer:answer.trim(),client_request_id:key,transcription_job_id:job?.status==='succeeded'?jobId:undefined});
 }});
 const feedback=useQuery({queryKey:['story-result',task.id],enabled:submit.isSuccess,queryFn:()=>request<Round>(base),retry:false,
  refetchInterval:q=>!q.state.error&&q.state.data?.items?.some(i=>i.outcome==='verifying')?1000:false});
 const items=feedback.data?.items;
 useEffect(()=>{if(items&&!items.some(i=>i.outcome==='verifying'))void refreshMaterialViews(cache)},[cache,items]);
 async function record(){
  if(!aid.current)aid.current=canUpload?(await send<{attempt_id:string}>(base+'/record',{client_request_id:crypto.randomUUID()})).attempt_id:task.id;
  return aid.current;
 }
 const busy=waiting||submit.isPending||upload.isPending;
 return <>
  <div className="story-task">
   <small>{task.scene}</small><h1>{task.title}</h1>
   {task.cue&&<p>{task.cue}</p>}
   <h2 lang="en">{task.question}</h2>
  </div>
  <section className="lesson-box">
   <h3>我的回答</h3>
   {!submit.isSuccess&&<>
    <p className="lesson-note">按自己的思路说完整。不必用上所有语块。</p>
    <PracticeRecorder deviceSpeech={device} webPreview={false} disabled={busy} beforeStart={record}
     onStarted={()=>{setJobId('');setAnswer('');setKey(crypto.randomUUID());upload.reset();clip.setAudio(null)}}
     onStartError={()=>{}} onRecording={clip.acceptDeviceRecording} onAudio={clip.selectAudio} again={!!clip.audio}
     onBusy={clip.setRecording} onCaption={clip.setCaption} onUnavailable={()=>clip.setPreviewUnavailable(true)}/>
    {clip.recording&&<small role="status">{clip.caption||'正在听…'}</small>}
    {(waiting||upload.isPending)&&<small role="status">正在转写…</small>}
    {!canUpload&&<small>未配置转写，可回听后手动输入。</small>}
    {job?.status==='failed'&&<small>转写失败，请重录或键入。</small>}
    <ErrorBox error={upload.error||transcript.error}/>
   </>}
   {clip.audioUrl&&<audio controls src={clip.audioUrl}/>}
   {submit.isSuccess?<p lang="en">{answer}</p>:<>
    <label>英文回答<textarea value={answer} rows={4} maxLength={4000} placeholder="录音后核对文字，或直接输入英语…" disabled={busy||clip.recording}
     onChange={e=>{setAnswer(e.target.value);setKey(crypto.randomUUID())}}/></label>
    <small>键入和修改后的转写只供自查，未使用的语块不影响进度。</small>
   </>}
  </section>
  <ErrorBox error={submit.error||feedback.error}/>
  {!submit.isSuccess?<button className="lesson-primary" disabled={!answer.trim()||busy||clip.recording} onClick={()=>submit.mutate()}>核对我的表达</button>:<>
   {feedback.isError?<button className="lesson-text" onClick={()=>void feedback.refetch()}>重新读取结果</button>:!items?<p>正在核对…</p>:<>
    <h3>这次用到的语块 · {items.filter(i=>i.outcome!=='unused').length} / {items.length}</h3>
    {items.map(i=><div key={i.link_id} className="story-verdict">
     <VisibleTarget ids={[i.link_id]} source="feedback"><b>{i.text}</b> · {i.meaning}</VisibleTarget>
     <small>{statuses[i.outcome]||'请自查'}{i.settled?' · 已更新排期':''}</small>
    </div>)}
    <p className="lesson-note">识别到词形不代表用法正确。只有通过语义核验的口述才可能更新排期。</p>
    <a className="lesson-primary" href={note}>对照原文</a>
    <button className="lesson-text" onClick={again}>再说一次</button>
   </>}
  </>}
 </>;
}
