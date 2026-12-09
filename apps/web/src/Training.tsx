import {useStartReview} from './review-queue';
import {useAccountStorage} from './account-context';
import {useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import {Capacitor} from '@capacitor/core';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api,request} from './api';
import type {Job} from './api';
import {Recorder} from './Recorder';
import {DeviceRecorder} from './DeviceRecorder';
import type {DeviceRecording,TranscriptRange} from './DeviceRecorder';
import {isIOSApp} from './native-session';
import {RecordingPlayback} from './RecordingPlayback';
import {trainingApi,chooseReview} from './training-api';
import type {Attempt,Feedback,Selection,TrainingData,WordMatch} from './training-api';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
import {HighlightedText} from './HighlightedText';
import {localWordChecks} from './local-word-checks';
import {PracticeStatus} from './PracticeStatus';
import {wordApi,useWordPreferences} from './word-api';

export function Training({id}:{id:string}){
 const data=useQuery({queryKey:['training',id],queryFn:()=>trainingApi.readPractice(id)});
 if(data.isPending||data.error)return <>
  <PageTitle title="单句复习" backHref={data.error?'#library/scenes':'#expression/'+id} backLabel="返回"/>
  {data.isPending?<p className="muted">正在读取…</p>:<ErrorBox error={data.error}/>}
 </>;
 return <Review key={id+':'+data.data?.revision+':'+window.location.hash.split('/')[2]} data={data.data!}/>;
}
interface RecordingFile {audio:Blob;name:string;attemptId:string;uploadKey:string;deviceTranscript?:DeviceRecording['transcript']}
interface SpeechMetadata {provider?:string;confirmation_required?:boolean;confidence?:number;uncertain?:boolean;uncertain_ranges?:TranscriptRange[]}

function TranscriptText({text,ranges}:{text:string;ranges?:TranscriptRange[]}){
 const parts:ReactNode[]=[];
 let cursor=0;
 for(const {start,length} of ranges||[]){
  const end=start+length;
  if(!Number.isInteger(start)||!Number.isInteger(length)||start<cursor||length<=0||end>text.length)continue;
  parts.push(text.slice(cursor,start),<mark className="transcript-uncertain" key={start}>{text.slice(start,end)}<span className="sr-only">（识别存疑）</span></mark>);
  cursor=end;
 }
 return <><p className="english">{parts}{text.slice(cursor)}</p>{cursor>0&&<small className="review-recognition-note muted">虚线处可能识别有误。</small>}</>;
}

function KeywordFeedback({feedback}:{feedback:Feedback}){
 const spoken=feedback.keywords?.filter(word=>word.spoken)||[];
 const missing=feedback.keywords?.filter(word=>!word.spoken)||[];
 return <>
  {spoken.length>0&&<div className="review-keywords"><strong><Icon name="check"/>已说到</strong><ul>{spoken.map(word=><li key={word.text}>{word.text}</li>)}</ul></div>}
  {missing.length>0&&<div className="review-keywords missing"><strong>待补练</strong><ul>{missing.map(word=><li key={word.text}>{word.text}</li>)}</ul></div>}
 </>;
}

function ReferenceComparison({text,words=[],terms}:{text:string;words?:WordMatch[];terms:string[]}){
 if(!text&&!words.length)return null;
 const original=text||words.map(word=>word.text).join(' ');
 const tokens=Array.from(original.matchAll(/[\p{L}\p{N}]+(?:['’‘][\p{L}\p{N}]+)*/gu));
 const aligned=tokens.length===words.length&&tokens.every(([token],i)=>token.normalize('NFKC')===words[i].text);
 let cursor=0;
 const parts:ReactNode[]=[];
 if(aligned)for(const [index,match] of tokens.entries()){
  if(words[index].spoken)continue;
  const offset=match.index;
  parts.push(original.slice(cursor,offset),<span key={offset} className="comparison-missing"><span className="sr-only">未说到 </span>{match[0]}</span>);
  cursor=offset+match[0].length;
 }
 parts.push(original.slice(cursor));
 return <details className="review-comparison" open><summary>原文对照</summary><p className="english">
  {cursor>0?parts:<HighlightedText text={original} terms={terms}/>}
 </p></details>;
}

function Review({data}:{data:TrainingData}){
 const continuing=useStartReview();
 const localStorage=useAccountStorage();const {remember}=useWordPreferences();
 const cache=useQueryClient(),storageKey='ownwords:review:v2:'+data.expression_id;
 function pick(stage?:1|4){
  let methods:number[]=[];try{methods=JSON.parse(localStorage.getItem(storageKey+':methods')||'[]')}catch{}
  const chosen=stage??(methods.length>=2&&methods.at(-1)===methods.at(-2)?methods.at(-1)===1?4:1:Math.random()<.5?1:4);
  try{localStorage.setItem(storageKey+':methods',JSON.stringify([...methods,chosen].slice(-2)))}catch{}
  const requested=window.location.hash.split('/')[2];
  const sentence=data.units.find(u=>u.id===requested||u.sentence_ids?.includes(requested));
  const available=sentence?{...data,units:[sentence]}:data;
  const choice=chooseReview(available,chosen);
  return choice.stage===4&&!available.units.find(u=>u.id===choice.unitId)?.cues.question_en?chooseReview(available,1):choice;
 }
 const [selection,setSelection]=useState<Selection>(()=>{
  try{const saved=JSON.parse(localStorage.getItem(storageKey)||'null');const previous=data.attempts.find(a=>a.id===saved?.attemptId);
   if(previous&&(!window.location.hash.split('/')[2]||previous.unit_id===window.location.hash.split('/')[2]||data.units.find(u=>u.id===previous.unit_id)?.sentence_ids?.includes(window.location.hash.split('/')[2]))&&[1,4].includes(previous.stage)&&['draft','transcribing','awaiting_review','queued','evaluating','uncertain','failed'].includes(previous.status)&&data.units.some(u=>u.id===previous.unit_id))return {...saved,stage:previous.stage,unitId:previous.unit_id,focus:previous.focus,target:previous.target};
  }catch{}return pick();
 });
 const [recording,setRecording]=useState(false),[started,setStarted]=useState(false),[error,setError]=useState<unknown>(null),[answer,setAnswer]=useState(''),[reference,setReference]=useState(''),[audio,setAudio]=useState<Blob|null>(null),[audioUrl,setAudioUrl]=useState(''),[unsubmitted,setUnsubmitted]=useState(false),[ended,setEnded]=useState(false);
 const [caption,setCaption]=useState(''),[previewUnavailable,setPreviewUnavailable]=useState(false),[editing,setEditing]=useState(false),[held,setHeld]=useState<{attempt?:Attempt;transcript?:Job}|null>(null);
 const [deviceTranscript,setDeviceTranscript]=useState<DeviceRecording['transcript']>();
 const [needsServer,setNeedsServer]=useState(false),[finishing,setFinishing]=useState(false),[retrying,setRetrying]=useState(false);
 const deviceText=deviceTranscript?.text||'';
 const heldRef=useRef<{attempt?:Attempt;transcript?:Job}|null>(null);
 const idRef=useRef(selection.attemptId),choiceRef=useRef(selection),starting=useRef<Promise<string>|null>(null),fileRef=useRef<RecordingFile|null>(null);
 const startKey=useRef(crypto.randomUUID()),evaluateKey=useRef(crypto.randomUUID()),prepareKey=useRef(crypto.randomUUID()),autoSent=useRef(new Set<string>()),hydrated=useRef('');
 const serverRequest=useRef<{jobId:string;key:string}|undefined>(undefined);
 choiceRef.current=selection;
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const deviceSpeech=isIOSApp&&!!system.data?.transcription.device_transcript_available&&Capacitor.isPluginAvailable('OwnWordsSpeech');
 const serverSpeech=!!system.data?.transcription.configured&&system.data.transcription.worker_running;
 let queueLabel='';
 try{if(window.location.hash.split('/')[3]==='queue'){const queue=JSON.parse(localStorage.getItem('ownwords:sentence-queue')||'[]') as {expression_id:string;unit_id:string;scene_path?:string}[];const index=queue.findIndex(q=>q.expression_id===data.expression_id&&q.unit_id===selection.unitId);if(index>=0)queueLabel=(queue[index].scene_path||'全部场景')}}catch{}
 const unit=data.units.find(u=>u.id===selection.unitId),ready=selection.stage===1||!!unit?.cues.question_en;
 const attemptQuery=useQuery({queryKey:['attempt',selection.attemptId],queryFn:()=>trainingApi.attempt(selection.attemptId),enabled:!!selection.attemptId,refetchInterval:q=>['draft','transcribing','awaiting_review','queued','evaluating'].includes(q.state.data?.status||'')?1000:false});
 const attempt=attemptQuery.data;
 const transcriptId=attempt?.transcription_job_id,feedbackId=attempt?.evaluation_job_id;
 const transcript=useQuery({queryKey:['job',transcriptId],queryFn:()=>request<Job>(`/api/v1/jobs/${transcriptId}`),enabled:!!transcriptId,refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:1000});
 const evaluation=useQuery({queryKey:['job',feedbackId],queryFn:()=>request<Job>(`/api/v1/jobs/${feedbackId}`),enabled:!!feedbackId&&!['succeeded','uncertain'].includes(attempt?.status||''),refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:1000});
 useEffect(()=>{try{localStorage.setItem(storageKey,JSON.stringify(selection))}catch{}},[storageKey,selection]);
 useEffect(()=>{if(!audio){setAudioUrl('');return}const url=URL.createObjectURL(audio);setAudioUrl(url);return()=>URL.revokeObjectURL(url)},[audio]);
 const nextWord=useMutation({mutationFn:async()=>{const bank=await wordApi.bank(data.word_bank_id!,data.bank_word||'');if(!bank.next_word)throw new Error('词库暂无可练词汇');remember('ownwords:word-start',JSON.stringify({bankId:bank.id,word:bank.next_word.text,scene:data.scenes?.[0]||''}));window.location.hash='new/word'},onError:setError});
 const nextAction=data.source==='word'&&data.word_bank_id?<button className="text-link" disabled={nextWord.isPending} onClick={()=>nextWord.mutate()}>下一个<Icon name="arrow"/></button>:null;
 const prepare=useMutation({mutationFn:()=>trainingApi.prepareQuestions(data.expression_id,data.revision||1,prepareKey.current),onSuccess:()=>cache.invalidateQueries({queryKey:['training',data.expression_id]}),onError:()=>{}});
 const needsQuestion=data.units.some(u=>u.kind==='sentence'&&!u.cues.question_en);
 useEffect(()=>{if(!needsQuestion||prepare.isPending||prepare.isSuccess||prepare.isError||!system.data?.text_ai.configured)return;const timer=setTimeout(()=>prepare.mutate(),0);return()=>clearTimeout(timer)},[needsQuestion,system.data?.text_ai.configured,prepare.isPending,prepare.isSuccess,prepare.isError]);
 const start=useMutation({mutationFn:(choice:Selection)=>trainingApi.startPractice(choice,startKey.current)});
 async function ensureAttempt(forRecording=false):Promise<string>{
  if(starting.current)return starting.current;
  const previous=idRef.current?(cache.getQueryData<Attempt>(['attempt',idRef.current])||data.attempts.find(a=>a.id===idRef.current)):undefined;
  if(idRef.current&&(!forRecording||(!previous?.transcription_job_id&&!previous?.evaluation_job_id&&fileRef.current?.attemptId!==idRef.current)))return idRef.current;
  if(idRef.current)startKey.current=crypto.randomUUID();
  const choice={...choiceRef.current,attemptId:''};
  const pending=start.mutateAsync(choice).then(a=>{cache.setQueryData(['attempt',a.id],a);const next={...choice,attemptId:a.id};idRef.current=a.id;choiceRef.current=next;setSelection(next);return a.id});
  starting.current=pending;try{return await pending}finally{starting.current=null}
 }
 function holdTake(){
  if(heldRef.current||!(audio||attempt?.transcription_job_id))return;
  const old={attempt:attempt||cache.getQueryData<Attempt>(['attempt',idRef.current]),transcript:transcript.data};
  heldRef.current=old;setHeld(old);
 }
 async function beforeRecording(){
  setError(null);holdTake();
  return ensureAttempt(true);
 }
 function recordingStarted(id:string){if(id!==idRef.current)return;heldRef.current=null;setHeld(null);setRetrying(false);setReference('');setAudio(null);setAnswer('');setCaption('');setDeviceTranscript(undefined);setNeedsServer(false);setPreviewUnavailable(false);setEditing(false);setUnsubmitted(false);fileRef.current=null;hydrated.current='';evaluateKey.current=crypto.randomUUID();evaluate.reset()}

 function recordingStartFailed(){const old=heldRef.current?.attempt;if(old){const restored={...choiceRef.current,attemptId:old.id};idRef.current=old.id;choiceRef.current=restored;setSelection(restored)}heldRef.current=null;setHeld(null)}
 const upload=useMutation({mutationFn:async(file:RecordingFile)=>{
  const form=new FormData();
  form.append('audio',file.audio,file.name);form.append('attempt_id',file.attemptId);form.append('upload_key',file.uploadKey);
  const device=file.deviceTranscript;
  if(device){
    form.append('device_transcript',device.text);
    form.append('device_transcript_source','ios_on_device');
    if(device.confidence!==undefined)form.append('device_transcript_confidence',String(device.confidence));
    if(device.uncertain!==undefined)form.append('device_transcript_uncertain',String(device.uncertain));
    if(device.uncertainRanges?.length)form.append('device_transcript_uncertain_ranges',JSON.stringify(device.uncertainRanges));
  }
  return request<{job_id:string}>('/api/v1/transcriptions',{method:'POST',body:form});
 },onSuccess:async(result,file)=>{
  if(idRef.current!==file.attemptId)return;
  setUnsubmitted(false);setNeedsServer(false);
  const previous=cache.getQueryData<Attempt>(['attempt',file.attemptId]);
  if(previous)cache.setQueryData(['attempt',file.attemptId],{...previous,status:file.deviceTranscript?'awaiting_review':'transcribing',transcription_job_id:result.job_id,answer_text:'',raw_transcript:file.deviceTranscript?.text||''});
  await cache.invalidateQueries({queryKey:['attempt',file.attemptId]});
 },onError:setError});
 const evaluate=useMutation({mutationFn:({value,automatic}:{value:string;automatic:boolean})=>trainingApi.evaluatePractice(selection.attemptId,value,transcriptId!,evaluateKey.current,automatic,automatic?'':attempt?.status==='succeeded'?feedbackId||'':''),onSuccess:()=>{setEditing(false);return attemptQuery.refetch()},onError:setError});
 const retrySpeech=useMutation({mutationFn:()=>trainingApi.retrySpeech(selection.attemptId,crypto.randomUUID()),onSuccess:()=>attemptQuery.refetch(),onError:setError});
 const serverTranscription=useMutation({
  mutationFn:({attemptId,jobId,key}:{attemptId:string;jobId:string;key:string})=>trainingApi.serverTranscription(attemptId,jobId,key),
  onSuccess:async({job_id},{attemptId,jobId})=>{
   if(idRef.current!==attemptId)return;
   setEditing(false);evaluate.reset();evaluateKey.current=crypto.randomUUID();
   const previous=cache.getQueryData<Attempt>(['attempt',attemptId]);
   if(previous?.transcription_job_id===jobId)cache.setQueryData(['attempt',attemptId],{...previous,status:'transcribing',transcription_job_id:job_id,evaluation_job_id:null});
   await attemptQuery.refetch();
  },onError:setError,
 });
 const hint=useMutation({mutationFn:async()=>{if(retrying)holdTake();const id=await ensureAttempt(retrying);return trainingApi.hint(id)},onSuccess:r=>{setReference(r.reference)},onError:setError});
 useEffect(()=>{
  if(!transcriptId||transcript.data?.status!=='succeeded'||hydrated.current===transcriptId)return;
  hydrated.current=transcriptId;
  const initial=attempt?.answer_text||transcript.data.text;
  try{setAnswer(localStorage.getItem('ownwords:answer:'+selection.attemptId)??initial)}catch{setAnswer(initial)}
 },[transcriptId,transcript.data,attempt?.answer_text,selection.attemptId]);
 const meta=transcript.data?.metadata as SpeechMetadata|null|undefined;
 const recognitionUncertain=meta?.provider==='ios_on_device'
  ? meta?.confirmation_required!==false
  : meta?.confirmation_required===true||!!meta?.uncertain||(typeof meta?.confidence==='number'&&meta.confidence<.5);
 useEffect(()=>{
  if(!transcriptId||transcript.data?.status!=='succeeded'||recognitionUncertain||feedbackId||unsubmitted||recording||editing||retrying||upload.isPending||serverTranscription.isPending||evaluate.isPending||autoSent.current.has(transcriptId))return;
  const value=transcript.data.text.trim();
  if(!value)return;
  try{const edited=localStorage.getItem('ownwords:answer:'+selection.attemptId);if(edited!==null&&edited.trim()!==value)return}catch{}
  const timer=setTimeout(()=>{if(autoSent.current.has(transcriptId)||idRef.current!==selection.attemptId)return;autoSent.current.add(transcriptId);evaluate.mutate({value,automatic:true})},0);
  return()=>clearTimeout(timer);
 },[transcriptId,transcript.data,recognitionUncertain,feedbackId,unsubmitted,recording,editing,retrying,upload.isPending,serverTranscription.isPending,evaluate.isPending,selection.attemptId]);
 useEffect(()=>{if(evaluation.data?.status==='succeeded'||evaluation.data?.status==='failed')void cache.invalidateQueries({queryKey:['attempt',selection.attemptId]})},[evaluation.data?.status,cache,selection.attemptId]);
 useEffect(()=>{if(attempt?.status==='succeeded'||attempt?.status==='uncertain'){
  void cache.invalidateQueries({queryKey:['training',data.expression_id]});void cache.invalidateQueries({queryKey:['expressions']});void cache.invalidateQueries({queryKey:['expression',data.expression_id]});
  void cache.invalidateQueries({queryKey:['bank-learning']});void cache.invalidateQueries({queryKey:['bank-word-learning']});
 }},[attempt?.status,cache,data.expression_id]);
 const processing=upload.isPending||evaluate.isPending||retrySpeech.isPending||serverTranscription.isPending||['transcribing','queued','evaluating'].includes(attempt?.status||'');
 const locked=processing||recording||start.isPending||hint.isPending;
 function change(stage?:1|4,same=false){if(locked)return;const next=same?{...selection,attemptId:''}:stage?{...selection,stage,attemptId:''}:pick();idRef.current='';choiceRef.current=next;setSelection(next);setReference('');setAnswer('');setAudio(null);setUnsubmitted(false);setError(null);setEnded(false);heldRef.current=null;setHeld(null);setCaption('');setDeviceTranscript(undefined);setNeedsServer(false);setEditing(false);setRetrying(false);setPreviewUnavailable(false);fileRef.current=null;startKey.current=crypto.randomUUID();evaluateKey.current=crypto.randomUUID();hydrated.current='';evaluate.reset()}
 async function nextSentence(){
  if(window.location.hash.split('/')[3]==='queue'){try{const queue=JSON.parse(localStorage.getItem('ownwords:sentence-queue')||'[]') as {expression_id:string;unit_id:string;scene_path?:string}[];const index=queue.findIndex(q=>q.expression_id===data.expression_id&&q.unit_id===selection.unitId);if(index>=0&&queue[index+1]){const q=queue[index+1];window.location.hash='train/'+q.expression_id+'/'+q.unit_id+'/queue';return}const next=await continuing.start(queue[index]?.scene_path||'');if(next&&next.expression_id===data.expression_id&&next.unit_id===selection.unitId)change(undefined,true);return}catch(e){setError(e);return}}
const units=[...data.units].sort((a,b)=>a.position-b.position),index=units.findIndex(u=>u.id===selection.unitId);if(index===units.length-1){setEnded(true);return}const u=units[index+1];const next=chooseReview({...data,units:[u]});if(next.stage===4&&!u.cues.question_en)next.stage=1;change(undefined,true);idRef.current='';choiceRef.current=next;setSelection(next)}
 function takeAudio(audioFile:{audio:Blob;name:string;attemptId:string},deviceTranscript?:DeviceRecording['transcript']){
  if(audioFile.attemptId!==idRef.current)return;
  const file={...audioFile,uploadKey:crypto.randomUUID(),deviceTranscript};
  fileRef.current=file;
  setAudio(file.audio);setUnsubmitted(true);setError(null);
  return file;
 }
 function selectAudio(audio:Blob,name:string,attemptId:string){
  const file=takeAudio({audio,name,attemptId});
  if(!file)return;
  if(isIOSApp)setNeedsServer(true);
  else upload.mutate(file);
 }
 function acceptDeviceRecording({transcript,...recording}:DeviceRecording){
  const file=takeAudio(recording,transcript);
  if(!file)return;
  if(!transcript){setNeedsServer(true);return;}
  setDeviceTranscript(transcript);setAnswer(transcript.text);
  upload.mutate(file);
 }
 function updateAnswer(value:string){setAnswer(value);evaluateKey.current=crypto.randomUUID();try{localStorage.setItem('ownwords:answer:'+selection.attemptId,value)}catch{}}
 function manualCheck(){setError(null);evaluateKey.current=crypto.randomUUID();evaluate.mutate({value:answer.trim(),automatic:false})}
 function useServerTranscription(){
  if(!transcriptId||!selection.attemptId)return;
  setError(null);
  if(serverRequest.current?.jobId!==transcriptId)serverRequest.current={jobId:transcriptId,key:crypto.randomUUID()};
  // Discard the local draft even if the server starts the job but its response is lost.
  try{localStorage.removeItem('ownwords:answer:'+selection.attemptId)}catch{}
  serverTranscription.mutate({attemptId:selection.attemptId,...serverRequest.current});
 }
 const displayedAttempt=held?held.attempt:attempt,displayedTranscript=held?held.transcript:transcript.data;
 const feedback=displayedAttempt?.feedback;
 const hasFeedback=!!feedback&&!started&&!unsubmitted&&!evaluate.isPending&&['succeeded','uncertain'].includes(displayedAttempt?.status||'');
 const keywordFeedback=hasFeedback&&!!feedback?.keywords;
 const referenceText=(hasFeedback?feedback?.reference_sentences?.[0]?.en:undefined)||unit?.en||'';
 const referenceTerms=[...(unit?.highlights||[]),...data.words];
 const missedKeywords=keywordFeedback&&!!feedback?.keywords?.some(word=>!word.spoken);
 const failed=transcript.data?.status==='failed'||evaluation.data?.status==='failed';
 const needsCheck=transcript.data?.status==='succeeded'&&!processing&&(!hasFeedback||attempt?.status==='uncertain')&&(recognitionUncertain||!transcript.data.text.trim()||answer.trim()!==transcript.data.text.trim()||evaluate.isError||attempt?.status==='uncertain'||attempt?.status==='failed');
 const finalReady=displayedTranscript?.status==='succeeded';
 const displayedMeta=displayedTranscript?.metadata as SpeechMetadata|null|undefined;
 const pendingDeviceText=deviceText||(isIOSApp?displayedAttempt?.raw_transcript||'':'');
 const deviceAnswer=finalReady?displayedMeta?.provider==='ios_on_device':!!pendingDeviceText;
 const answerText=answer||displayedAttempt?.answer_text||displayedTranscript?.text||deviceText;
 const originalText=finalReady?displayedTranscript.text:pendingDeviceText;
 const uncertainRanges=deviceAnswer&&answerText===originalText
  ? finalReady?displayedMeta?.uncertain_ranges:deviceTranscript?.uncertainRanges
  : undefined;
 const comparisonWords=deviceAnswer?localWordChecks(referenceText,editing?answer:answerText||originalText)
  :hasFeedback?feedback?.reference_words:undefined;
 const editorOpen=editing||needsCheck&&!deviceAnswer;
 const canConfirm=!!transcriptId&&finalReady&&!unsubmitted;
 const hasTake=!!audio||!!displayedAttempt?.transcription_job_id;
 const recorderDisabled=locked||!ready||!!selection.attemptId&&attemptQuery.isPending;
 const showText=finalReady||!!pendingDeviceText;
 const showTextActions=showText&&!retrying&&!recording&&!evaluate.isPending&&(!processing||!!deviceText);
 function recordingStatus(){
  if(finishing)return '正在整理文字…';
  if(recording)return started?'录音中':'正在准备…';
  if(upload.isPending)return '正在保存录音…';
  if(needsServer&&!upload.isError)return '手机端未生成完整文字';
  if(unsubmitted)return '上传未完成，录音已保留';
  if(retrySpeech.isPending||serverTranscription.isPending||attempt?.status==='transcribing')return '正在服务器转写…';
  if(transcript.data?.status==='failed')return '转写失败，录音已保留';
  if(processing)return '反馈生成中…';
  if(showText)return deviceAnswer?'手机端转写':'完整转写';
  return hasTake?'录音已保留':'实时字幕';
 }
 const [,,,origin,bank,word]=window.location.hash.split('/');
 const fromWordBank=origin==='wordbank'&&bank&&word;
 const backHref=fromWordBank?'#wordbanks/'+bank+'/'+word:origin==='batch'?'#new/custom/batch':'#expression/'+data.expression_id;
 const backLabel=fromWordBank?'返回词条':origin==='batch'?'返回导入列表':'返回';
 return <><PageTitle title={data.title} backHref={backHref} backLabel={backLabel}
  description={queueLabel||`第 ${(unit?.position||0)+1} / ${data.units.length} 句`}
  mobileAction={!ended&&<button className="toolbar-button toolbar-button-text" disabled={recording||start.isPending} onClick={()=>setEnded(true)}>结束练习</button>}/>
 {ended?<><h2>已结束</h2><PracticeStatus summary={unit?.practice_summary}/><div className="creation-actions"><a className="secondary" href={backHref}><Icon name="back"/>{backLabel}</a><button className="primary" onClick={()=>change()}><Icon name="refresh"/>重练</button></div>{nextAction}</>:<>

 <div className="review-method"><h2>{selection.stage===1?'看中文说英文':'看问题自由回答'}</h2>{!idRef.current&&!recording&&<button className="text-link" disabled={locked||(selection.stage===1&&!unit?.cues.question_en)} onClick={()=>change(selection.stage===1?4:1)}><Icon name="swap"/>换练法</button>}</div>
 {!ready?<p className="muted small">{prepare.isPending?'准备问题中…':'问题尚未准备好'}</p>:<section className="paper review-cue">
  {selection.stage===1?<p className="review-chinese">{unit?.zh}</p>:<p className="english"><HighlightedText text={unit?.cues.question_en||''} terms={referenceTerms}/></p>}
  {(retrying||!hasTake&&!feedbackId)&&!reference&&<button className="text-button" disabled={locked} onClick={()=>hint.mutate()}><Icon name="eye"/>看英文</button>}
  {reference&&(retrying||!hasTake)&&<p className="reference-box english"><HighlightedText text={reference} terms={referenceTerms}/></p>}
 </section>}
 <section className="paper review-answer" aria-label="我的回答">
 <div className="row review-answer-heading"><h3>我的回答</h3><span className="small muted" role="status">{recordingStatus()}</span></div>
 {(!keywordFeedback||retrying)&&(deviceSpeech?<DeviceRecorder disabled={recorderDisabled} beforeStart={beforeRecording} onStarted={recordingStarted} onStartError={recordingStartFailed} onRecording={acceptDeviceRecording} onBusy={(busy,active=false,saving=false)=>{setRecording(busy);setStarted(busy&&active);setFinishing(saving)}} onCaption={(text,id)=>{if(id===idRef.current)setCaption(text)}} onUnavailable={()=>setPreviewUnavailable(true)} again={!retrying&&hasTake}/>
 :<Recorder disabled={recorderDisabled||!serverSpeech} beforeStart={beforeRecording} onStarted={recordingStarted} onStartError={recordingStartFailed} onAudio={selectAudio} onBusy={(busy,active=false)=>{setRecording(busy);setStarted(busy&&active)}} previewAvailable={!isIOSApp&&!!system.data?.transcription.preview_available} onCaptionViewed={()=>{}} onCaption={(text,id)=>{if(id===idRef.current)setCaption(text)}} onPreviewUnavailable={()=>setPreviewUnavailable(true)} again={!retrying&&hasTake} compact hideCaption/>)}
 <RecordingPlayback label="录音回放" localUrl={audioUrl} audioId={displayedTranscript?.audio_id}/>
 <div className="review-answer-text" aria-live="polite">
 {showText?(editorOpen
  ?<textarea aria-label="识别文字" autoFocus={editing} rows={4} disabled={recording||(deviceText?evaluate.isPending||['queued','evaluating'].includes(attempt?.status||''):processing)} value={answer} onChange={e=>updateAnswer(e.target.value)}/>
  :<TranscriptText text={answerText||originalText} ranges={uncertainRanges}/>
 ):<><span className="small muted">{hasTake?'字幕预览':'实时字幕'}</span><p className={caption?'english':'small muted'}>{caption||(started?(previewUnavailable||(!deviceSpeech&&!system.data?.transcription.preview_available)?(deviceSpeech?'手机端字幕暂不可用，录音仍在继续。':'实时字幕暂不可用，结束后仍会生成完整文字。'):'正在听…'):needsServer?'录音已保留，可回听或使用服务器转写。':hasTake?(transcript.data?.status==='failed'?'可回听录音，或重试转写。':'等待完整转写…'):'开始录音后，字幕会自动显示。')}</p></>}
 </div>
 {showTextActions&&(editing||needsCheck)&&<div className="creation-actions">
  <button className="primary" disabled={processing||!canConfirm||!answer.trim()||Array.from(answer.trim()).length>10000} onClick={manualCheck}><Icon name="check"/>{needsCheck||!hasFeedback?'确认并获取反馈':'更新反馈'}</button>
  {editing&&(deviceAnswer||!needsCheck)&&<button className="secondary" onClick={()=>{setEditing(false);updateAnswer(displayedAttempt?.answer_text||originalText)}}>取消</button>}
 </div>}
 {showTextActions&&!editorOpen&&<button className="text-link review-answer-edit" onClick={()=>setEditing(true)}><Icon name="edit"/>修改文字</button>}
 {hasTake&&!recording&&!retrying&&<ReferenceComparison text={referenceText} words={comparisonWords} terms={referenceTerms}/>}
 {isIOSApp&&finalReady&&deviceAnswer&&serverSpeech&&!unsubmitted&&!recording&&!retrying&&!editing&&
  <button className="text-link" disabled={processing} onClick={useServerTranscription}><Icon name="refresh"/>用服务器转写</button>}
 </section>
 {unsubmitted&&!processing&&!recording&&fileRef.current&&<button className="secondary" disabled={needsServer&&!serverSpeech} onClick={()=>{setError(null);upload.mutate(fileRef.current!)}}><Icon name="refresh"/>{needsServer?(upload.isError?'重试服务器转写':'用服务器转写'):'重试上传'}</button>}
 {needsServer&&!serverSpeech&&<p className="muted small">服务器转写暂不可用，仍可回听这段录音。</p>}
 {hasFeedback&&feedback&&<section className="paper gentle-feedback" aria-label="练习反馈">
  <h3>{keywordFeedback?'练习反馈':displayedAttempt?.status==='uncertain'?'确认一下':'练习完成'}</h3>
  {keywordFeedback?<KeywordFeedback feedback={feedback}/>:<><p>{feedback.summary_zh}</p>{feedback.weak_spots[0]&&<div className="notice"><strong>小提醒</strong><p>{feedback.weak_spots[0].reason_zh}</p></div>}</>}
 </section>}
 {!started&&<PracticeStatus summary={unit?.practice_summary}/>}
 {hasTake&&!processing&&!recording&&<div className="creation-actions">
  {missedKeywords&&!retrying&&<button className="primary" disabled={locked} onClick={()=>{setEditing(false);setRetrying(true)}}><Icon name="refresh"/>再说一次</button>}
  <button className={missedKeywords?'secondary':'primary'} disabled={continuing.busy||locked} onClick={()=>void nextSentence()}>下一句<Icon name="arrow"/></button>
  {!keywordFeedback&&<button className="secondary" onClick={()=>change(undefined,true)}>再说一次</button>}
 </div>}
 <ErrorBox error={error||continuing.error||attemptQuery.error||transcript.error||evaluation.error}/>
 {failed&&<div className="notice"><p>{transcript.data?.status==='failed'?transcript.data.error_message:evaluation.data?.error_message}</p>{transcript.data?.status==='failed'&&!feedbackId?<button className="secondary" disabled={locked} onClick={()=>retrySpeech.mutate()}><Icon name="refresh"/>重试转写</button>:<button className="secondary" disabled={locked||!answer.trim()} onClick={manualCheck}><Icon name="refresh"/>重试反馈</button>}</div>}
 {needsQuestion&&<p className="notice small">{prepare.isPending?'问题准备中，可先练中译英。':system.data&&!system.data.text_ai.configured?'可先练中译英。配置文本 AI 后可补齐英文问题。':'问题暂未准备好，可先练中译英。'}{prepare.isError&&<button className="text-link" disabled={recording} onClick={()=>{prepareKey.current=crypto.randomUUID();prepare.mutate()}}>重试问题</button>}</p>}
 {(!deviceSpeech||needsServer)&&!system.data?.transcription.configured&&<p className="notice">请先在设置中配置语音服务。</p>}
 </>}
 </>;
}
