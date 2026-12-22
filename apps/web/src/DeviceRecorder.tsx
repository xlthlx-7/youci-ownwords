import {useEffect,useRef,useState} from 'react';
import {registerPlugin} from '@capacitor/core';
import type {PluginListenerHandle} from '@capacitor/core';
import {Icon} from './Icon';

interface SpeechSession {sessionId:string}
export interface TranscriptRange {start:number;length:number}
interface SpeechResult {
  audioBase64:string;
  mimeType:string;
  filename:string;
  transcript:string;
  recognitionIncomplete:boolean;
  confidence?:number;
  uncertain?:boolean;
  uncertainRanges?:TranscriptRange[];
}

const speech=registerPlugin<{
  start(options:SpeechSession & {dictationLocale?:'zh-CN'|'en-US'}):Promise<{localRecognition:boolean}>;
  stop(options:SpeechSession):Promise<SpeechResult>;
  cancel(options:SpeechSession):Promise<void>;
  addListener(event:'partialTranscript',callback:(event:SpeechSession & {text:string})=>void):Promise<PluginListenerHandle>;
  addListener(event:'recordingInterrupted',callback:(event:SpeechSession)=>void):Promise<PluginListenerHandle>;
}>('OwnWordsSpeech');

interface Recording {
  sessionId:string;
  attemptId:string;
  listeners:PluginListenerHandle[];
  started:boolean;
  interrupted:boolean;
  stopping:boolean;
}

export interface DeviceRecording {
  attemptId:string;
  audio:Blob;
  name:string;
  transcript?:{text:string;confidence?:number;uncertain?:boolean;uncertainRanges?:TranscriptRange[]};
}

interface Props {
  dictationLabel?:string;
  disabled:boolean;
  again:boolean;
  beforeStart:()=>Promise<string>;
  onStarted:(attemptId:string)=>void;
  onStartError:()=>void;
  onBusy:(busy:boolean,recording?:boolean,finishing?:boolean)=>void;
  onCaption:(caption:string,attemptId:string)=>void;
  onUnavailable:()=>void;
  onRecording:(recording:DeviceRecording)=>void;
}

function release(recording:Recording){
  for(const listener of recording.listeners)void listener.remove().catch(()=>{});
  recording.listeners=[];
}

export function DeviceRecorder({disabled,again,beforeStart,onStarted,onStartError,onBusy,onCaption,onUnavailable,onRecording,dictationLabel}:Props){
  const [state,setState]=useState<'idle'|'starting'|'recording'|'finishing'>('idle');
  const [seconds,setSeconds]=useState(0);
  const [error,setError]=useState('');
  const active=useRef<Recording|null>(null);

  useEffect(()=>()=>{const recording=active.current;if(recording){
    active.current=null;
    release(recording);
    void speech.cancel({sessionId:recording.sessionId}).catch(()=>{});
  }},[]);

  useEffect(()=>{
    if(state!=='recording')return;
    const started=Date.now();
    const timer=setInterval(()=>setSeconds(Math.min(180,Math.floor((Date.now()-started)/1000))),1000);
    return ()=>clearInterval(timer);
  },[state]);

  async function finish(recording:Recording){
    if(active.current!==recording||recording.stopping)return;
    if(!recording.started){recording.interrupted=true;return;}
    const session={sessionId:recording.sessionId};
    recording.stopping=true;
    setState('finishing');
    onBusy(true,false,true);
    try{
      const result=await speech.stop(session);
      if(active.current!==recording)return;
      const bytes=Uint8Array.from(atob(result.audioBase64),character=>character.charCodeAt(0));
      if(bytes.length<=44)throw new Error('录音太短，未录到有效声音。');
      const transcript=result.transcript;
      const usable=transcript.trim()&&Array.from(transcript).length<=10000;
      if(!usable&&transcript)onCaption(transcript,recording.attemptId);
      onRecording({
        attemptId:recording.attemptId,
        audio:new Blob([bytes],{type:result.mimeType}),
        name:result.filename,
        transcript:usable?{
          text:transcript,confidence:result.confidence,uncertain:result.recognitionIncomplete||result.uncertain,
          uncertainRanges:result.uncertainRanges?.slice(0,512),
        }:undefined,
      });
    }catch(exc){
      void speech.cancel(session).catch(()=>{});
      if(active.current===recording)setError(exc instanceof Error?exc.message:'无法读取这次录音，请重试。');
    }finally{
      release(recording);
      if(active.current===recording){active.current=null;setState('idle');onBusy(false);}
    }
  }

  async function start(dictationLocale?:'zh-CN'|'en-US'){
    if(active.current||disabled)return;
    const recording:Recording={sessionId:crypto.randomUUID(),attemptId:'',listeners:[],started:false,interrupted:false,stopping:false};
    const session={sessionId:recording.sessionId};
    active.current=recording;
    setError('');setSeconds(0);setState('starting');onBusy(true);

    try{
      recording.attemptId=await beforeStart();
      if(active.current!==recording)return;

      const preview=await speech.addListener('partialTranscript',event=>{
        if(active.current===recording&&event.sessionId===recording.sessionId&&recording.started&&event.text.trim()){
          onCaption(event.text,recording.attemptId);
        }
      });
      if(active.current!==recording){await preview.remove();return;}
      recording.listeners.push(preview);

      const interruption=await speech.addListener('recordingInterrupted',event=>{
        if(event.sessionId===recording.sessionId)void finish(recording);
      });
      if(active.current!==recording){await interruption.remove();return;}
      recording.listeners.push(interruption);

      const result=await speech.start(dictationLocale?{...session,dictationLocale}:session);
      if(active.current!==recording){void speech.cancel(session).catch(()=>{});return;}
      recording.started=true;
      onStarted(recording.attemptId);
      if(!result.localRecognition)onUnavailable();
      setState('recording');onBusy(true,true);
      if(recording.interrupted)void finish(recording);
    }catch(exc){
      void speech.cancel(session).catch(()=>{});
      release(recording);
      if(active.current!==recording)return;
      active.current=null;
      setError(exc instanceof Error?exc.message:'无法开始录音，请检查麦克风权限。');
      setState('idle');onStartError();onBusy(false);
    }
  }

  return <div className="recorder-control">
    <div className="practice-recorder">{state==='recording'?<>
      <span className="record-indicator recording"/>
      <strong>录音中 · {seconds} 秒</strong>
      <button type="button" className="primary" onClick={()=>{if(active.current)void finish(active.current)}}>{dictationLabel?'说完了':'结束录音'}</button>
    </>:dictationLabel&&state==='idle'?<>
      <button type="button" className="voice-open" disabled={disabled} onClick={()=>void start('zh-CN')}><Icon name="mic"/>说中文</button>
      <button type="button" className="voice-open" disabled={disabled} onClick={()=>void start('en-US')}><Icon name="mic"/>说英文</button>
    </>:<button className="primary" disabled={disabled||state!=='idle'} onClick={()=>void start()}>
      {state==='starting'?'正在准备录音…':state==='finishing'?'正在整理文字…':again?'重练':'开始录音'}
    </button>}</div>
    {error&&<p className="error" role="alert">{error}</p>}
  </div>;
}
