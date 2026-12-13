import {usePracticeJobs} from './usePracticeJobs';
import {usePracticeRecording} from './usePracticeRecording';
import {uploadPracticeRecording} from './recording-api';
import {useStartReview} from '../review-queue';
import {useAccountStorage} from '../account-context';
import {useEffect,useRef,useState} from 'react';
import {Capacitor} from '@capacitor/core';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../api';
import type {TranscriptRange} from '../DeviceRecorder';
import {isIOSApp} from '../native-session';
import {trainingApi,chooseReview} from '../training-api';
import type {Attempt,Selection,TrainingData} from '../training-api';
import {localWordChecks} from '../local-word-checks';
import {wordApi,useWordPreferences} from '../word-api';

interface SpeechMetadata {provider?:string;uncertain_ranges?:TranscriptRange[]}

export function usePracticeSession(data:TrainingData){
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
 const [error,setError]=useState<unknown>(null),[answer,setAnswer]=useState(''),[ended,setEnded]=useState(false),[editing,setEditing]=useState(false);
 const [confirmedEvaluation,setConfirmedEvaluation]=useState('');
 const idRef=useRef(selection.attemptId),choiceRef=useRef(selection),starting=useRef<Promise<string>|null>(null);
 const {
 recording,setRecording,started,setStarted,audio,setAudio,audioUrl,unsubmitted,setUnsubmitted,
 caption,setCaption,previewUnavailable,setPreviewUnavailable,held,setHeld,deviceTranscript,setDeviceTranscript,
 needsServer,setNeedsServer,finishing,setFinishing,heldRef,fileRef,selectAudio,acceptDeviceRecording
 }=usePracticeRecording({currentAttemptId:()=>idRef.current,onUpload:file=>upload.mutate(file),onNewAudio:()=>setError(null),onDeviceText:setAnswer});
 const deviceText=deviceTranscript?.text||'';
 const startKey=useRef(crypto.randomUUID()),evaluateKey=useRef(crypto.randomUUID()),prepareKey=useRef(crypto.randomUUID()),hydrated=useRef('');
 const serverRequest=useRef<{jobId:string;key:string}|undefined>(undefined);
 choiceRef.current=selection;
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const deviceSpeech=isIOSApp&&!!system.data?.transcription.device_transcript_available&&Capacitor.isPluginAvailable('OwnWordsSpeech');
 const serverSpeech=!!system.data?.transcription.configured&&system.data.transcription.worker_running;
 let queueLabel='';
 try{if(window.location.hash.split('/')[3]==='queue'){const queue=JSON.parse(localStorage.getItem('ownwords:sentence-queue')||'[]') as {expression_id:string;unit_id:string;scene_path?:string}[];const index=queue.findIndex(q=>q.expression_id===data.expression_id&&q.unit_id===selection.unitId);if(index>=0)queueLabel=(queue[index].scene_path||'全部场景')}}catch{}
 const unit=data.units.find(u=>u.id===selection.unitId),ready=selection.stage===1||!!unit?.cues.question_en;
 const {attemptQuery,attempt,transcriptId,feedbackId,transcript,evaluation}=usePracticeJobs(selection.attemptId);
 useEffect(()=>{try{localStorage.setItem(storageKey,JSON.stringify(selection))}catch{}},[storageKey,selection]);
 const nextWord=useMutation({mutationFn:async()=>{const bank=await wordApi.bank(data.word_bank_id!,data.bank_word||'');if(!bank.next_word)throw new Error('词库暂无可练词汇');remember('ownwords:word-start',JSON.stringify({bankId:bank.id,word:bank.next_word.text,scene:data.scenes?.[0]||''}));window.location.hash='new/word'},onError:setError});
 const prepare=useMutation({mutationFn:()=>trainingApi.prepareQuestions(data.expression_id,data.revision||1,prepareKey.current),onSuccess:()=>cache.invalidateQueries({queryKey:['training',data.expression_id]}),onError:()=>{}});
 const needsQuestion=data.units.some(u=>u.kind==='sentence'&&!u.cues.question_en);
 useEffect(()=>{if(!needsQuestion||prepare.isPending||prepare.isSuccess||prepare.isError||!system.data?.text_ai.configured)return;const timer=setTimeout(()=>prepare.mutate(),0);return()=>clearTimeout(timer)},[needsQuestion,system.data?.text_ai.configured,prepare.isPending,prepare.isSuccess,prepare.isError]);
 const start=useMutation({mutationFn:(choice:Selection)=>trainingApi.startPractice(choice,startKey.current)});
 async function ensureAttempt():Promise<string>{
  if(starting.current)return starting.current;
  const previous=idRef.current?(cache.getQueryData<Attempt>(['attempt',idRef.current])||data.attempts.find(a=>a.id===idRef.current)):undefined;
  if(idRef.current&&!previous?.transcription_job_id&&!previous?.evaluation_job_id&&fileRef.current?.attemptId!==idRef.current)return idRef.current;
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
  return ensureAttempt();
 }
 function recordingStarted(id:string){if(id!==idRef.current)return;heldRef.current=null;setHeld(null);setConfirmedEvaluation('');setAudio(null);setAnswer('');setCaption('');setDeviceTranscript(undefined);setNeedsServer(false);setPreviewUnavailable(false);setEditing(false);setUnsubmitted(false);fileRef.current=null;hydrated.current='';evaluateKey.current=crypto.randomUUID();evaluate.reset()}

 function recordingStartFailed(){const old=heldRef.current?.attempt;if(old){const restored={...choiceRef.current,attemptId:old.id};idRef.current=old.id;choiceRef.current=restored;setSelection(restored)}heldRef.current=null;setHeld(null)}
 const upload=useMutation({mutationFn:uploadPracticeRecording,onSuccess:async(result,file)=>{
  if(idRef.current!==file.attemptId)return;
  setUnsubmitted(false);setNeedsServer(false);
  const previous=cache.getQueryData<Attempt>(['attempt',file.attemptId]);
  if(previous)cache.setQueryData(['attempt',file.attemptId],{...previous,status:file.deviceTranscript?'awaiting_review':'transcribing',transcription_job_id:result.job_id,answer_text:'',raw_transcript:file.deviceTranscript?.text||''});
  await cache.invalidateQueries({queryKey:['attempt',file.attemptId]});
 },onError:setError});
 const evaluate=useMutation({
  mutationFn:(value:string)=>trainingApi.evaluatePractice(selection.attemptId,value,transcriptId!,evaluateKey.current,false,attempt?.status==='succeeded'?feedbackId||'':''),
  onSuccess:({job_id})=>{setConfirmedEvaluation(job_id);setEditing(false);return attemptQuery.refetch()},onError:setError,
 });
 const retrySpeech=useMutation({mutationFn:()=>trainingApi.retrySpeech(selection.attemptId,crypto.randomUUID()),onSuccess:()=>attemptQuery.refetch(),onError:setError});
 const serverTranscription=useMutation({
  mutationFn:({attemptId,jobId,key}:{attemptId:string;jobId:string;key:string})=>trainingApi.serverTranscription(attemptId,jobId,key),
  onSuccess:async({job_id},{attemptId,jobId})=>{
   if(idRef.current!==attemptId)return;
   setConfirmedEvaluation('');setEditing(false);evaluate.reset();evaluateKey.current=crypto.randomUUID();
   const previous=cache.getQueryData<Attempt>(['attempt',attemptId]);
   if(previous?.transcription_job_id===jobId)cache.setQueryData(['attempt',attemptId],{...previous,status:'transcribing',transcription_job_id:job_id,evaluation_job_id:null});
   await attemptQuery.refetch();
  },onError:setError,
 });
 useEffect(()=>{
  if(!transcriptId||transcript.data?.status!=='succeeded'||hydrated.current===transcriptId)return;
  hydrated.current=transcriptId;
  const initial=attempt?.answer_text||transcript.data.text;
  try{setAnswer(localStorage.getItem('ownwords:answer:'+selection.attemptId)??initial)}catch{setAnswer(initial)}
 },[transcriptId,transcript.data,attempt?.answer_text,selection.attemptId]);
 useEffect(()=>{if(evaluation.data?.status==='succeeded'||evaluation.data?.status==='failed')void cache.invalidateQueries({queryKey:['attempt',selection.attemptId]})},[evaluation.data?.status,cache,selection.attemptId]);
 useEffect(()=>{if(attempt?.status==='succeeded'||attempt?.status==='uncertain'){
  void cache.invalidateQueries({queryKey:['training',data.expression_id]});void cache.invalidateQueries({queryKey:['expressions']});void cache.invalidateQueries({queryKey:['expression',data.expression_id]});
  void cache.invalidateQueries({queryKey:['bank-learning']});void cache.invalidateQueries({queryKey:['bank-word-learning']});
 }},[attempt?.status,attempt?.evaluation_job_id,cache,data.expression_id]);
 const serverProcessing=retrySpeech.isPending||serverTranscription.isPending||attempt?.status==='transcribing';
 const processing=upload.isPending||evaluate.isPending||serverProcessing||['queued','evaluating'].includes(attempt?.status||'');
 const locked=processing||recording||start.isPending;
 function change(stage?:1|4,same=false){if(locked)return;const next=same?{...selection,attemptId:''}:stage?{...selection,stage,attemptId:''}:pick();idRef.current='';choiceRef.current=next;setSelection(next);setConfirmedEvaluation('');setAnswer('');setAudio(null);setUnsubmitted(false);setError(null);setEnded(false);heldRef.current=null;setHeld(null);setCaption('');setDeviceTranscript(undefined);setNeedsServer(false);setEditing(false);setPreviewUnavailable(false);fileRef.current=null;startKey.current=crypto.randomUUID();evaluateKey.current=crypto.randomUUID();hydrated.current='';evaluate.reset()}
 async function nextSentence(){
  if(window.location.hash.split('/')[3]==='queue'){try{const queue=JSON.parse(localStorage.getItem('ownwords:sentence-queue')||'[]') as {expression_id:string;unit_id:string;scene_path?:string}[];const index=queue.findIndex(q=>q.expression_id===data.expression_id&&q.unit_id===selection.unitId);if(index>=0&&queue[index+1]){const q=queue[index+1];window.location.hash='train/'+q.expression_id+'/'+q.unit_id+'/queue';return}const next=await continuing.start(queue[index]?.scene_path||'');if(next&&next.expression_id===data.expression_id&&next.unit_id===selection.unitId)change(undefined,true);return}catch(e){setError(e);return}}
const units=[...data.units].sort((a,b)=>a.position-b.position),index=units.findIndex(u=>u.id===selection.unitId);if(index===units.length-1){setEnded(true);return}const u=units[index+1];const next=chooseReview({...data,units:[u]});if(next.stage===4&&!u.cues.question_en)next.stage=1;change(undefined,true);idRef.current='';choiceRef.current=next;setSelection(next)}
 function updateAnswer(value:string){setAnswer(value);evaluateKey.current=crypto.randomUUID();try{localStorage.setItem('ownwords:answer:'+selection.attemptId,value)}catch{}}
 function manualCheck(){
  const value=answer.trim();
  if(!canConfirm||locked||!value||Array.from(value).length>10000)return;
  setError(null);evaluate.mutate(value);
 }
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
 const confirmedFeedback=!!feedback&&!!confirmedEvaluation&&displayedAttempt?.evaluation_job_id===confirmedEvaluation
  &&['succeeded','uncertain'].includes(displayedAttempt.status);
 const hasFeedback=confirmedFeedback&&!recording&&!unsubmitted&&!editing&&!processing;
 const keywordFeedback=hasFeedback&&!!feedback?.keywords;
 const referenceText=(hasFeedback?feedback?.reference_sentences?.[0]?.en:undefined)||unit?.en||'';
 const referenceTerms=[...(unit?.highlights||[]),...data.words];
 const missedKeywords=keywordFeedback&&(feedback?.counts_toward_practice===false||!!feedback?.keywords?.some(word=>!word.spoken));
 const failed=transcript.data?.status==='failed'||evaluation.data?.status==='failed';
 const finalReady=displayedTranscript?.status==='succeeded';
 const displayedMeta=displayedTranscript?.metadata as SpeechMetadata|null|undefined;
 const pendingDeviceText=deviceText||(isIOSApp?displayedAttempt?.raw_transcript||'':'');
 const deviceAnswer=finalReady?displayedMeta?.provider==='ios_on_device':!!pendingDeviceText;
 const answerText=answer||displayedAttempt?.answer_text||displayedTranscript?.text||deviceText;
 const originalText=finalReady?displayedTranscript.text:pendingDeviceText;
 const uncertainRanges=deviceAnswer&&answerText===originalText
  ? finalReady?displayedMeta?.uncertain_ranges:deviceTranscript?.uncertainRanges
  : undefined;
 const comparisonWords=feedback?.reference_words??(hasFeedback&&deviceAnswer?localWordChecks(referenceText,displayedAttempt?.answer_text||''):undefined);
 const canConfirm=!!transcriptId&&finalReady&&!unsubmitted;
 const hasTake=!!audio||!!displayedAttempt?.transcription_job_id;
 const recorderDisabled=locked||!ready||!!selection.attemptId&&attemptQuery.isPending;
 const showText=finalReady||!!pendingDeviceText;
 const showTextActions=showText&&!recording&&!evaluate.isPending&&!serverProcessing&&(finalReady||!!deviceText&&!failed);
 function recordingStatus(){
  if(finishing)return '正在整理文字…';
  if(recording)return started?'录音中':'正在准备…';
  if(upload.isPending)return '正在保存录音…';
  if(needsServer&&!upload.isError)return '手机端未生成完整文字';
  if(unsubmitted)return '上传未完成，录音已保留';
  if(serverProcessing)return '正在服务器转写…';
  if(transcript.data?.status==='failed')return '转写失败，录音已保留';
  if(processing)return '反馈生成中…';
  if(showText)return deviceAnswer?'手机端转写':'完整转写';
  return hasTake?'录音已保留':'实时字幕';
 }
 const [,,,origin,bank,word]=window.location.hash.split('/');
 const fromWordBank=origin==='wordbank'&&bank&&word;
 const backHref=fromWordBank?'#wordbanks/'+bank+'/'+word:origin==='batch'?'#new/custom/batch':'#expression/'+data.expression_id;
 const backLabel=fromWordBank?'返回词条':origin==='batch'?'返回导入列表':'返回';
 return {
 continuing,queueLabel,unit,ended,setEnded,recording,start,backHref,backLabel,nextWord,change,
 selection,idRef,locked,ready,prepare,referenceTerms,recordingStatus,confirmedFeedback,deviceSpeech,
 recorderDisabled,beforeRecording,recordingStarted,recordingStartFailed,acceptDeviceRecording,
 setRecording,setStarted,setFinishing,setCaption,setPreviewUnavailable,hasTake,serverSpeech,selectAudio,
 system,audioUrl,displayedTranscript,showText,editing,serverProcessing,evaluate,answer,updateAnswer,
 answerText,originalText,uncertainRanges,caption,started,previewUnavailable,needsServer,showTextActions,
 canConfirm,manualCheck,setEditing,displayedAttempt,hasFeedback,referenceText,comparisonWords,finalReady,
 deviceAnswer,unsubmitted,processing,useServerTranscription,fileRef,setError,upload,feedback,keywordFeedback,
 missedKeywords,nextSentence,error,attemptQuery,transcript,evaluation,failed,feedbackId,retrySpeech,
 needsQuestion,prepareKey
 };
}
