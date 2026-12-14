import {useEffect,useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {Capacitor} from '@capacitor/core';
import {api,request} from '../api';
import type {Job} from '../api';
import {isIOSApp} from '../native-session';
import {PracticeRecorder} from '../practice/PracticeRecorder';
import {ErrorBox} from '../UI';
import {Icon} from '../Icon';

// Draft audio is never a practice attempt. Keep it local until a web user requests transcription.
export function VoiceNote({append,busy,disabled}:{append:(s:string)=>void;busy:(v:boolean)=>void;disabled:boolean}){
 const {data}=useQuery({queryKey:['system'],queryFn:api.system});
 const [expanded,setExpanded]=useState(false),[partial,setPartial]=useState(''),[text,setText]=useState('');
 const [clip,setClip]=useState<{audio:Blob;name:string;key:string}>();
 const [url,setUrl]=useState('');
 const device=isIOSApp&&!!data?.transcription.device_transcript_available&&Capacitor.isPluginAvailable('OwnWordsSpeech');
 const canSend=!isIOSApp&&data?.transcription.configured;
 const upload=useMutation({mutationFn:async()=>{
  if(!clip||!canSend)throw new Error('转写服务不可用');
  const form=new FormData();
  form.append('audio',clip.audio,clip.name);form.append('upload_key',clip.key);
  return request<{job_id:string}>('/api/v1/transcriptions',{method:'POST',body:form});
 }});
 const id=upload.data?.job_id;
 const job=useQuery({queryKey:['job',id],enabled:!!id,queryFn:()=>request<Job>('/api/v1/jobs/'+id),
  refetchInterval:q=>q.state.error||['failed','succeeded'].includes(q.state.data?.status||'')?false:1200});
 const waiting=!!id&&!job.error&&!['failed','succeeded'].includes(job.data?.status||'');
 useEffect(()=>{
  if(!clip)return;
  const url=URL.createObjectURL(clip.audio);setUrl(url);return ()=>URL.revokeObjectURL(url);
 },[clip]);
 const transcript=text||job.data?.text;
 if(!expanded)return <button className="voice-open" type="button" disabled={disabled} onClick={()=>setExpanded(true)}><Icon name="mic"/>说出来</button>;
 return <div className="voice-note">
  <PracticeRecorder deviceSpeech={device} webPreview={false} beforeStart={async()=>crypto.randomUUID()}
   onStarted={()=>{setText('');setClip(undefined);setUrl('');setPartial('');upload.reset()}} onStartError={()=>{}}
   onBusy={v=>busy(v)} disabled={disabled||waiting||upload.isPending} again={!!clip}
   onRecording={file=>{setClip({audio:file.audio,name:file.name,key:file.attemptId});setText(file.transcript?.text||'');setPartial('')}}
   onAudio={(audio,name,key)=>setClip({audio,name,key})} onCaption={setPartial} onUnavailable={()=>setPartial('本机暂时无法识别，可回听或输入文字。')}/>
  {partial&&<small role="status">{partial}</small>}
  {url&&<audio controls aria-label="回听这次录音" src={url}/>}
  {clip&&canSend&&!id&&<button type="button" disabled={upload.isPending} onClick={()=>upload.mutate()}>发送到已配置的语音服务转写</button>}
  {clip&&!transcript&&!canSend&&<small>录音仅在本页回听，可用键盘听写补充文字。</small>}
  {waiting&&<small role="status">正在转写，可继续输入…</small>}
  {job.data?.status==='failed'&&<small>{job.data.error_message||'未能识别，可以回听后输入。'}</small>}
  {transcript&&<><p>{transcript}</p><button type="button" disabled={disabled} onClick={()=>{append(transcript);setExpanded(false);setClip(undefined);setUrl('');setText('');upload.reset()}}>填入文字</button></>}
  <ErrorBox error={job.error||upload.error}/>
 </div>;
}
