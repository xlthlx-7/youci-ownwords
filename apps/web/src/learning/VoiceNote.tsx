import {useEffect,useRef,useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {Capacitor} from '@capacitor/core';
import {api,request} from '../api';
import type {Job} from '../api';
import {isIOSApp} from '../native-session';
import {PracticeRecorder} from '../practice/PracticeRecorder';
import {ErrorBox} from '../UI';

type Clip={audio:Blob;name:string;key:string};
type Props={append:(s:string)=>boolean;busy:(v:boolean)=>void;disabled:boolean};

// A draft is never a practice attempt. Native dictation stays on the phone.
export function VoiceNote({append,busy,disabled}:Props){
 const {data}=useQuery({queryKey:['system'],queryFn:api.system});
 const speech=data?.transcription;
 const device=isIOSApp&&!!speech?.device_transcript_available&&Capacitor.isPluginAvailable('OwnWordsSpeech');
 const local=!!speech?.draft_dictation;
 const [recording,setRecording]=useState(false);
 const [partial,setPartial]=useState('');
 const [clip,setClip]=useState<Clip>();
 const [url,setUrl]=useState('');
 const [deviceText,setDeviceText]=useState('');
 const [overflow,setOverflow]=useState('');
 const applied=useRef('');
 const upload=useMutation({retry:false,mutationFn:async(take:Clip)=>{
  const form=new FormData();
  form.append('audio',take.audio,take.name);
  if(local)return request<{text:string}>('/api/v1/dictation',{method:'POST',body:form});
  form.append('upload_key',take.key);
  return request<{job_id:string}>('/api/v1/transcriptions',{method:'POST',body:form});
 }});
 const id=upload.data&&'job_id' in upload.data?upload.data.job_id:undefined;
 const job=useQuery({queryKey:['job',id],enabled:!!id,retry:false,queryFn:()=>request<Job>('/api/v1/jobs/'+id),
  refetchInterval:q=>q.state.error||['failed','succeeded'].includes(q.state.data?.status||'')?false:1000});
 const waiting=upload.isPending||!!id&&!job.error&&!['failed','succeeded'].includes(job.data?.status||'');
 const transcript=(deviceText||(upload.data&&'text' in upload.data?upload.data.text:job.data?.status==='succeeded'?job.data.text:'')||'').trim();
 useEffect(()=>{busy(recording||waiting)},[busy,recording,waiting]);
 useEffect(()=>{
  if(!clip)return;
  const url=URL.createObjectURL(clip.audio);setUrl(url);return ()=>URL.revokeObjectURL(url);
 },[clip]);
 // The latest append callback includes any edits made while waiting for recognition.
 useEffect(()=>{
  if(!clip||!transcript||applied.current===clip.key)return;
  applied.current=clip.key;
  if(!append(transcript))setOverflow(transcript);
 },[clip,transcript,append]);

 if(!speech)return <small>正在检查听写服务…</small>;
 if(!isIOSApp&&!local&&(!speech.configured||!speech.worker_running))
  return <small>听写暂不可用，可使用键盘听写。</small>;
 const label=local||isIOSApp?'说出来':speech.provider==='cloud'?'说出来 · 云端转写':'说英文';
 return <div className="voice-note">
  <PracticeRecorder dictationLabel={label} deviceSpeech={device} webPreview={false} beforeStart={async()=>crypto.randomUUID()}
   onStarted={()=>{setDeviceText('');setClip(undefined);setUrl('');setPartial('');setOverflow('');upload.reset()}} onStartError={()=>{}}
   onBusy={setRecording} disabled={disabled||waiting} again={false}
   onRecording={file=>{
    setClip({audio:file.audio,name:file.name,key:file.attemptId});
    setDeviceText(file.transcript?.text||'');setPartial('');
   }}
   onAudio={(audio,name,key)=>{
    if(isIOSApp)return;
    const take={audio,name,key};setClip(take);upload.mutate(take);
   }}
   onCaption={setPartial} onUnavailable={()=>setPartial('本机暂时无法识别，可回听或输入文字。')}/>
  {partial&&<small role="status">{partial}</small>}
  {waiting&&<small role="status">正在转写…</small>}
  {job.data?.status==='failed'&&<small role="alert">{job.data.error_message||'未能识别，请重试。'}</small>}
  {clip&&!waiting&&!transcript&&!upload.error&&!job.error&&!job.data?.error_message&&<small role="status">没听清，请重说或键入。</small>}
  {overflow?<div role="status">超过 500 字，已保留原输入。可复制需要的部分。<p>{overflow}</p></div>:
   transcript&&<small role="status">已填入，可直接修改。</small>}
  {url&&!waiting&&<details><summary>回听录音</summary><audio controls aria-label="回听这次录音" src={url}/></details>}
  <ErrorBox error={job.error||upload.error}/>
 </div>;
}
