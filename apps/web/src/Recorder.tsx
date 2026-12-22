import {useEffect,useRef,useState} from 'react';
import {startAudioPreview} from './audio-preview';
import {trainingApi} from './training-api';
import {Icon} from './Icon';
interface Props {
  dictationLabel?:string;
  disabled:boolean;beforeStart:()=>Promise<string>;onAudio:(audio:Blob,name:string,attemptId:string)=>void;onBusy:(busy:boolean,active?:boolean)=>void;
  previewAvailable:boolean;onCaptionViewed:(id:string)=>void;again?:boolean;compact?:boolean;hideCaption?:boolean;onStarted?:(id:string)=>void;onCaption?:(text:string,id:string)=>void;onPreviewUnavailable?:()=>void;onStartError?:()=>void;
}
export function Recorder({disabled,beforeStart,onAudio,onBusy,previewAvailable,onCaptionViewed,again,compact=false,hideCaption=false,onStarted,onCaption,onPreviewUnavailable,onStartError,dictationLabel}:Props){
  const [recording,setRecording]=useState(false),[starting,setStarting]=useState(false),[seconds,setSeconds]=useState(0),[error,setError]=useState(''),[caption,setCaption]=useState('');
  const media=useRef<MediaRecorder|null>(null),stream=useRef<MediaStream|null>(null),alive=useRef(true),lock=useRef(false),stopPreview=useRef<(()=>void)|null>(null),contextRef=useRef<AudioContext|null>(null);
  const supported=window.isSecureContext&&!!navigator.mediaDevices?.getUserMedia&&typeof MediaRecorder!=='undefined';
  const captionsSupported=previewAvailable&&typeof AudioContext!=='undefined'&&typeof AudioWorkletNode!=='undefined';
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;stopPreview.current?.();void contextRef.current?.close().catch(()=>{});if(media.current?.state==='recording')media.current.stop();stream.current?.getTracks().forEach(t=>t.stop())}},[]);
  useEffect(()=>{if(!recording)return;const id=setInterval(()=>setSeconds(n=>{if(n>=179)media.current?.stop();return n+1}),1000);return()=>clearInterval(id)},[recording]);
  useEffect(()=>{const stop=()=>{if(media.current?.state==='recording'){setError('录音已暂停，已录内容会保留。');media.current.stop()}};const hidden=()=>{if(document.visibilityState==='hidden')stop()};document.addEventListener('visibilitychange',hidden);window.addEventListener('pagehide',stop);return()=>{document.removeEventListener('visibilitychange',hidden);window.removeEventListener('pagehide',stop)}},[]);
  async function start(){
    if(lock.current)return;lock.current=true;setStarting(true);setError('');onBusy(true);
    try{
      // Resume audio during the click gesture; preview failure never blocks the full recording.
      if(captionsSupported){try{contextRef.current=new AudioContext();void contextRef.current.resume().catch(()=>{})}catch{contextRef.current=null}}
      const input=await navigator.mediaDevices.getUserMedia({audio:true});stream.current=input;
      if(!alive.current){input.getTracks().forEach(t=>t.stop());void contextRef.current?.close().catch(()=>{});return}
      const attemptId=await beforeStart();
      if(!alive.current){input.getTracks().forEach(t=>t.stop());void contextRef.current?.close().catch(()=>{});return}
      if(document.visibilityState==='hidden')throw new Error('请回到页面后开始录音。');
      const mime=['audio/webm;codecs=opus','audio/mp4','audio/webm','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t));
      const recorder=new MediaRecorder(input,mime?{mimeType:mime}:undefined);media.current=recorder;const chunks:Blob[]=[];let failed=false;
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
      recorder.onstop=()=>{
        stopPreview.current?.();stopPreview.current=null;void contextRef.current?.close().catch(()=>{});contextRef.current=null;
        input.getTracks().forEach(t=>t.stop());lock.current=false;if(!alive.current)return;
        setRecording(false);setStarting(false);onBusy(false);if(failed)return;
        const blob=new Blob(chunks,{type:recorder.mimeType});if(blob.size<32){setError('未录到有效声音，请重试。');return}
        onAudio(blob,'practice.'+(blob.type.includes('mp4')?'m4a':blob.type.includes('ogg')?'ogg':'webm'),attemptId);
      };
      recorder.onerror=()=>{failed=true;stopPreview.current?.();input.getTracks().forEach(t=>t.stop());lock.current=false;if(alive.current){setRecording(false);setStarting(false);onBusy(false);setError('录音失败，请检查麦克风后重试。')}};
      input.getTracks().forEach(track=>track.addEventListener?.('ended',()=>{if(recorder.state==='recording'){setError('麦克风已中断，已录内容会保留。');recorder.stop()}},{once:true}));
      recorder.start(1000);setCaption('');setSeconds(0);onStarted?.(attemptId);setRecording(true);setStarting(false);onBusy(true,true);
      if(contextRef.current){
        setCaption('正在听……');
        stopPreview.current=startAudioPreview(contextRef.current,input,{
          request:(audio,signal)=>trainingApi.preview(attemptId,audio,signal),
          acknowledge:async()=>{await trainingApi.captionViewed(attemptId);onCaptionViewed(attemptId)},
          display:text=>{if(alive.current&&recorder.state==='recording'){setCaption(text);onCaption?.(text,attemptId)}},
          unavailable:()=>{if(alive.current&&recorder.state==='recording'){setCaption('实时字幕暂不可用，结束后仍会生成最终稿。');onPreviewUnavailable?.()}},
        });
      }
    }catch(exc){
      stopPreview.current?.();void contextRef.current?.close().catch(()=>{});stream.current?.getTracks().forEach(t=>t.stop());lock.current=false;
      if(alive.current){onStartError?.();setStarting(false);onBusy(false);setError(exc instanceof DOMException?'无法录音，请检查麦克风权限，或选择已有音频文件。':exc instanceof Error?exc.message:'无法开始录音，请稍后重试。')}
    }
  }
  async function choose(file:File){
    if(lock.current)return;if(file.size>24*1024*1024){setError('音频不能超过 24 MB。');return}
    lock.current=true;setStarting(true);setError('');onBusy(true);
    try{const attemptId=await beforeStart();if(alive.current){setCaption('');onStarted?.(attemptId);onAudio(file,file.name,attemptId)}}catch(exc){if(alive.current){onStartError?.();setError(exc instanceof Error?exc.message:'无法准备这次录音，请重试。')}}
    finally{lock.current=false;if(alive.current){setStarting(false);onBusy(false)}}
  }
  return <div className="recorder-control">
    <div className="practice-recorder">{recording?<><span className="record-indicator recording"/><strong>录音中 · {seconds} 秒</strong><button type="button" className="primary" onClick={()=>media.current?.stop()}>{compact&&!dictationLabel?'结束录音':'说完了'}</button></>:
      <button type="button" className={dictationLabel?'voice-open':'primary'} disabled={disabled||starting||!supported} onClick={start}>
        {starting?'正在准备录音……':dictationLabel?<><Icon name="mic"/>{dictationLabel}</>:again?(compact?'重练':'重新录音'):'开始录音'}
      </button>}
    </div>
    {!hideCaption&&<div className="live-caption" aria-live="polite"><span className="small muted">{compact?'实时字幕':'实时字幕 · 最近几秒，可能继续修正'}</span><p className={recording?'english':''}>{recording?(caption||(captionsSupported?'正在听……':'实时字幕暂不可用，结束后仍会生成最终稿。')):(caption||'开始录音后，字幕会自动显示。')}</p></div>}
    {!supported&&<p className="small muted">当前环境不支持录音。手机访问电脑需要可信 HTTPS；也可选择录音文件。</p>}
    {(!dictationLabel||!supported||error)&&<details className="recorder-file"><summary>上传录音</summary><label className="file-picker">或选择已有录音<input type="file" accept="audio/*,.webm,.m4a,.mp4,.wav,.mp3,.ogg,.flac" disabled={disabled||recording||starting} onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void choose(file)}}/></label></details>}
    {error&&<p className="error" role="alert">{error}</p>}
    {!compact&&<p className="footnote">最长 3 分钟。说完或选择文件后自动转写，仍可回听、修正后再检查回答。</p>}
  </div>
}
