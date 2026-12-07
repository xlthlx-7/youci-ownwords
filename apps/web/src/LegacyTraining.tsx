import {useAccountStorage} from './account-context';
import {useEffect,useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api,request} from './api';
import type {Job} from './api';
import {Recorder} from './Recorder';
import {RecordingPlayback} from './RecordingPlayback';
import {chooseInitial,masteryNames,stageNames,trainingApi} from './training-api';
import type {Attempt,Feedback,Selection,TrainingData} from './training-api';
const ErrorBox=({error}:{error:unknown})=>error?<div className="error" role="alert">{error instanceof Error?error.message:'请求失败，输入已保留。'}</div>:null;
export function LegacyTraining({id}:{id:string}){const data=useQuery({queryKey:['training',id],queryFn:()=>trainingApi.read(id)});if(data.isPending)return <p>正在恢复练习……</p>;if(data.error)return <ErrorBox error={data.error}/>;return <Practice key={id} data={data.data!}/>}
interface RecordingFile {audio:Blob;name:string;attemptId:string;uploadKey:string}
function Practice({data}:{data:TrainingData}){
 const localStorage=useAccountStorage();
  const cache=useQueryClient(),key=`ownwords:training:${data.expression_id}`;
  const [selection,setSelection]=useState<Selection>(()=>{try{return chooseInitial(data,JSON.parse(localStorage.getItem(key)||'null'))}catch{return chooseInitial(data)}});
  const [reference,setReference]=useState(''),[audio,setAudio]=useState<Blob|null>(null),[audioUrl,setAudioUrl]=useState(''),[answer,setAnswer]=useState('');
  const [recording,setRecording]=useState(false),[error,setError]=useState<unknown>(null),[unsubmitted,setUnsubmitted]=useState(false),[recordingStarted,setRecordingStarted]=useState(false);
  const selectionRef=useRef(selection),attemptIdRef=useRef(selection.attemptId),startingAttempt=useRef<Promise<string>|null>(null),fileRef=useRef<RecordingFile|null>(null);
  const startKey=useRef(crypto.randomUUID()),uploadKey=useRef(crypto.randomUUID()),evaluateKey=useRef(crypto.randomUUID()),prepareKey=useRef(crypto.randomUUID()),lastHydrated=useRef(''),hydratedTranscript=useRef('');
  selectionRef.current=selection;
  const system=useQuery({queryKey:['system'],queryFn:api.system,refetchInterval:5000});
  const unit=data.units.find(u=>u.id===selection.unitId);
  const attemptQuery=useQuery({queryKey:['attempt',selection.attemptId],queryFn:()=>trainingApi.attempt(selection.attemptId),enabled:!!selection.attemptId,refetchInterval:q=>['queued','evaluating','transcribing'].includes(q.state.data?.status||'')?1200:false});
  const attempt=attemptQuery.data,transcriptId=attempt?.transcription_job_id,feedbackId=attempt?.evaluation_job_id;
  const transcript=useQuery({queryKey:['job',transcriptId],queryFn:()=>request<Job>(`/api/v1/jobs/${transcriptId}`),enabled:!!transcriptId,refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:1200});
  const evaluation=useQuery({queryKey:['job',feedbackId],queryFn:()=>request<Job>(`/api/v1/jobs/${feedbackId}`),enabled:!!feedbackId,refetchInterval:q=>q.state.error||['succeeded','failed'].includes(q.state.data?.status||'')?false:1200});
  useEffect(()=>{try{localStorage.setItem(key,JSON.stringify(selection))}catch{}},[key,selection]);
  useEffect(()=>{if(!audio){setAudioUrl('');return}const url=URL.createObjectURL(audio);setAudioUrl(url);return()=>URL.revokeObjectURL(url)},[audio]);
  useEffect(()=>{if(!attempt||lastHydrated.current===attempt.id+':'+(transcriptId||''))return;lastHydrated.current=attempt.id+':'+(transcriptId||'');try{setAnswer(localStorage.getItem(`ownwords:answer:${attempt.id}`)||attempt.answer_text||attempt.raw_transcript||'')}catch{setAnswer(attempt.answer_text||attempt.raw_transcript||'')}},[attempt,transcriptId]);
  useEffect(()=>{if(transcript.data?.status==='succeeded'&&transcriptId&&hydratedTranscript.current!==transcriptId){hydratedTranscript.current=transcriptId;let saved:string|null=null;try{saved=localStorage.getItem(`ownwords:answer:${selection.attemptId}`)}catch{}setAnswer(saved??(attempt?.answer_text||transcript.data.text))}},[transcript.data,transcriptId,attempt?.answer_text,selection.attemptId]);
  useEffect(()=>{if(attempt?.status==='succeeded'||attempt?.status==='uncertain'){void cache.invalidateQueries({queryKey:['training',data.expression_id]});void cache.invalidateQueries({queryKey:['expressions']});void cache.invalidateQueries({queryKey:['expression',data.expression_id]})}},[attempt?.status,cache,data.expression_id]);
  useEffect(()=>{if(evaluation.data?.status==='succeeded'||evaluation.data?.status==='failed')void cache.invalidateQueries({queryKey:['attempt',selection.attemptId]})},[evaluation.data?.status,cache,selection.attemptId]);
  const start=useMutation({mutationFn:({choice,clientId}:{choice:Selection;clientId:string})=>trainingApi.start(choice,clientId)});
  async function ensureAttempt(forRecording=false):Promise<string>{
    if(startingAttempt.current)return startingAttempt.current;
    const id=attemptIdRef.current;
    const previous=id?(cache.getQueryData<Attempt>(['attempt',id])||data.attempts.find(a=>a.id===id)):undefined;
    if(id&&(!forRecording||(!previous?.evaluation_job_id&&!previous?.transcription_job_id&&fileRef.current?.attemptId!==id)))return id;
    if(id)startKey.current=crypto.randomUUID();
    const choice={...selectionRef.current,attemptId:''};
    const pending=start.mutateAsync({choice,clientId:startKey.current}).then(created=>{
      cache.setQueryData(['attempt',created.id],created);
      const next={...choice,attemptId:created.id};attemptIdRef.current=created.id;selectionRef.current=next;setSelection(next);
      return created.id;
    });
    startingAttempt.current=pending;
    try{return await pending}finally{startingAttempt.current=null}
  }
  async function beforeRecording(){
    setError(null);
    const id=await ensureAttempt(true);
    setReference('');setAudio(null);setUnsubmitted(false);setAnswer('');fileRef.current=null;
    return id;
  }
  const prepare=useMutation({mutationFn:()=>trainingApi.prepare(data.expression_id,prepareKey.current),onSuccess:()=>{void cache.invalidateQueries({queryKey:['training',data.expression_id]})},onError:e=>{setError(e);prepareKey.current=crypto.randomUUID()}});
  const hint=useMutation({mutationFn:async()=>{const id=await ensureAttempt();return {id,...await trainingApi.hint(id)}},onSuccess:r=>{setReference(r.reference);void cache.invalidateQueries({queryKey:['attempt',r.id]})},onError:setError});
  const upload=useMutation({
    mutationFn:async(file:RecordingFile)=>{const form=new FormData();form.append('audio',file.audio,file.name);form.append('attempt_id',file.attemptId);form.append('upload_key',file.uploadKey);return request<{job_id:string}>('/api/v1/transcriptions',{method:'POST',body:form})},
    onSuccess:(result,file)=>{
      setUnsubmitted(false);setAnswer('');try{localStorage.removeItem(`ownwords:answer:${file.attemptId}`)}catch{}
      const current=cache.getQueryData<Attempt>(['attempt',file.attemptId]);
      if(current)cache.setQueryData(['attempt',file.attemptId],{...current,status:'transcribing',transcription_job_id:result.job_id,raw_transcript:'',answer_text:''});
      void cache.invalidateQueries({queryKey:['attempt',file.attemptId]});
    },onError:setError,
  });
  const check=useMutation({mutationFn:()=>trainingApi.evaluate(selection.attemptId,answer.trim(),transcriptId!,evaluateKey.current),onSuccess:()=>{void attemptQuery.refetch()},onError:setError});
  const retrySpeech=useMutation({mutationFn:()=>trainingApi.retrySpeech(selection.attemptId,uploadKey.current),onSuccess:()=>{void attemptQuery.refetch()},onError:setError});
  useEffect(()=>{if(transcript.data?.status==='failed')uploadKey.current=crypto.randomUUID()},[transcript.data?.status]);
  useEffect(()=>{if(evaluation.data?.status==='failed'||attempt?.status==='uncertain')evaluateKey.current=crypto.randomUUID()},[evaluation.data?.status,attempt?.status]);
  const processing=retrySpeech.isPending||upload.isPending||check.isPending||['queued','evaluating','transcribing'].includes(attempt?.status||'');
  const locked=processing||recording||start.isPending||prepare.isPending||hint.isPending;
  const frozen=!!feedbackId&&!['failed','uncertain'].includes(attempt?.status||'');
  function change(next:Partial<Selection>){
    if(locked)return;
    const merged={...selection,...next,attemptId:''},available=data.units.filter(u=>u.kind===(merged.stage===1?'sentence':'paragraph'));
    const selected=available.find(u=>u.id===merged.unitId)||available[0];merged.unitId=selected?.id||'';
    if(merged.focus==='word'&&!selected?.targets.includes(merged.target))merged.target=selected?.targets[0]||'';
    if(merged.focus==='scene')merged.target='';
    attemptIdRef.current='';selectionRef.current=merged;setSelection(merged);startKey.current=crypto.randomUUID();evaluateKey.current=crypto.randomUUID();
    setAudio(null);setUnsubmitted(false);setAnswer('');setReference('');setError(null);fileRef.current=null;
  }
  function newRound(next?:Partial<Selection>){change(next||{})}
  function selectAudio(blob:Blob,name:string,attemptId:string){
    const file={audio:blob,name,attemptId,uploadKey:crypto.randomUUID()};fileRef.current=file;uploadKey.current=file.uploadKey;
    setAudio(blob);setUnsubmitted(true);setError(null);upload.mutate(file);
  }
  function updateAnswer(value:string){setAnswer(value);evaluateKey.current=crypto.randomUUID();try{localStorage.setItem(`ownwords:answer:${selection.attemptId}`,value)}catch{}}
  const currentProgress=data.progress.find(p=>p.unit_id===unit?.id&&p.stage===selection.stage&&p.focus===selection.focus&&p.target===selection.target);
  const units=data.units.filter(u=>u.kind===(selection.stage===1?'sentence':'paragraph'));
  const ready=selection.stage===1||unit?.cues_ready;
  const jobError=transcript.data?.status==='failed'?transcript.data.error_message:evaluation.data?.status==='failed'?evaluation.data.error_message:'';
  const canRecord=!!ready&&!!unit&&(selection.focus!=='word'||!!selection.target);
  return <>
    <a className="text-link" href={`#expression/${data.expression_id}`}>返回我的表达</a><div className="page-heading"><div><h1>{data.title}</h1><p>{data.task||'把自己的内容，练到能够开口表达。'}</p></div></div>
    <nav className="training-stages" aria-label="练习阶段">{stageNames.map((name,i)=><button key={name} disabled={locked} aria-pressed={selection.stage===i+1} className={selection.stage===i+1?'active':''} onClick={()=>change({stage:i+1})}><small>阶段 {i+1}</small>{name}</button>)}</nav>
    <div className="practice-layout"><section className="paper practice-main"><div className="practice-settings"><label>练习单位<select value={selection.unitId} disabled={locked} onChange={e=>change({unitId:e.target.value})}>{units.map(u=><option key={u.id} value={u.id}>{u.kind==='sentence'?'句子':'段落'} {u.position+1}</option>)}</select></label><label>本次重点<select value={selection.focus} disabled={locked} onChange={e=>change({focus:e.target.value as 'scene'|'word'})}><option value="scene">场景表达 · 允许自然改写</option><option value="word">词组重点 · 练指定表达</option></select></label>{selection.focus==='word'&&<label>目标词组<select value={selection.target} disabled={locked} onChange={e=>change({target:e.target.value})}><option value="">请选择适用词组</option>{unit?.targets.map(w=><option key={w} value={w}>{w}</option>)}</select></label>}</div>
    <div className="row"><span className="tag quiet">{unit?.kind==='sentence'?'单句':'整段'} {units.findIndex(u=>u.id===selection.unitId)+1} / {units.length}</span><span className="tag">{currentProgress?masteryNames[currentProgress.mastery]:'尚未练习'}</span></div>
    {selection.focus==='word'&&!unit?.targets.length&&<p className="notice">当前单位没有已校验的目标词用法。请选择其他单位或切换到场景表达。{data.words.length>0&&<button className="text-button" disabled={locked||!system.data?.text_ai.configured} onClick={()=>{setError(null);prepare.mutate()}}>准备或更新目标词用法</button>}</p>}
    {!ready?<div className="notice"><strong>这段材料还没有分阶段提示</strong><p>先按已保存内容生成中文提纲、英文关键词和场景问题，不修改原文。</p><button className="secondary" disabled={locked||!system.data?.text_ai.configured} onClick={()=>{setError(null);prepare.mutate()}}>{prepare.isPending?'正在准备……':'准备练习提示'}</button></div>:<div className="practice-cue"><span className="small muted">{stageNames[selection.stage-1]} · 本阶段默认提示不计额外帮助</span>{selection.stage===1?<p>{unit?.zh}</p>:selection.stage===2?<ul>{unit?.cues.outline_zh?.map((x,i)=><li key={i}>{x}</li>)}</ul>:selection.stage===3?<div className="tags">{unit?.cues.keywords_en?.map((x,i)=><span className="tag" key={i}>{x}</span>)}</div>:<p className="english">{unit?.cues.question_en}</p>}</div>}
    <div className="row practice-status"><span className="tag quiet">{recording?(recordingStarted?'录音中':'正在准备录音'):upload.isPending?'正在自动上传':start.isPending?'正在准备本轮':attempt?.status==='transcribing'?'正在生成最终转写':attempt?.status==='awaiting_review'?'等待核对':attempt?.status==='queued'?'评价排队中':attempt?.status==='evaluating'?'评价中':attempt?.status==='failed'?'失败可重试':attempt?.status==='uncertain'?'请核对转写':attempt?.status==='succeeded'?'本轮已记录':'直接开始录音'}</span><span className="small muted">额外提示 {attempt?.hints_used||0} 次</span></div>
    {!attempt?.feedback&&<><button className="text-button" disabled={locked||!canRecord||frozen} onClick={()=>hint.mutate()}>查看英文参考（记为额外提示）</button>{reference&&<div className="reference-box english">{reference}</div>}</>}
    <Recorder disabled={processing||start.isPending||prepare.isPending||hint.isPending||!canRecord||!!selection.attemptId&&attemptQuery.isPending||!system.data?.transcription.configured||!system.data?.transcription.worker_running}
      beforeStart={beforeRecording} onAudio={selectAudio} onBusy={(busy,active=false)=>{setRecording(busy);setRecordingStarted(busy&&active)}} again={!!transcriptId||!!feedbackId}
      previewAvailable={!!system.data?.transcription.preview_available}
      onCaptionViewed={id=>{void cache.invalidateQueries({queryKey:['attempt',id]})}}/>
    {!recording&&<RecordingPlayback label="本次录音回放" localUrl={audioUrl} audioId={transcript.data?.audio_id}/>}
    {unsubmitted&&!recording&&!processing&&fileRef.current&&<button className="secondary" onClick={()=>{setError(null);upload.mutate(fileRef.current!)}}>重试上传并转写</button>}
    {!system.data?.transcription.configured&&<p className="notice">语音转写尚未配置，配置后即可开始录音。</p>}
    <p className="footnote">{system.data?.transcription.provider==='local'?'停止录音后自动在本机转写，音频不发往云端。':'停止录音后会自动上传到已配置的云端转写服务。'}确认文字并检查回答时，文本会发送给 AI 生成反馈。</p>
    {transcript.data?.status==='succeeded'&&!recording&&!unsubmitted&&!upload.isPending&&<div className="transcript-review"><label htmlFor="practice-answer">核对识别文字，可修正漏词和误识别</label><textarea id="practice-answer" rows={5} value={answer} disabled={processing||frozen} onChange={e=>updateAnswer(e.target.value)}/><details><summary>查看原始识别文字</summary><p className="english">{transcript.data.text}</p></details><p className="small muted">这里不评价发音或口音。确认文字准确后，再检查内容和目标表达。</p><button className="primary" disabled={processing||frozen||!answer.trim()||Array.from(answer).length>10000||!system.data?.text_ai.configured} onClick={()=>{setError(null);setReference('');check.mutate()}}>{check.isPending||attempt?.status==='evaluating'?'正在生成反馈……':attempt?.status==='uncertain'||attempt?.status==='failed'?'用核对后的文字重新检查':'确认文字并检查回答'}</button></div>}
    {attempt?.feedback&&!recording&&<FeedbackPanel key={attempt.id+':'+feedbackId} attempt={attempt} feedback={attempt.feedback} onNew={()=>newRound()} onNext={()=>newRound({stage:Math.min(4,selection.stage+1)})}/>}
    <ErrorBox error={attemptQuery.error||transcript.error||evaluation.error||error}/>{jobError&&<div className="error" role="alert">{jobError}</div>}
    {transcript.data?.status==='failed'&&!feedbackId&&<button className="secondary" disabled={processing||recording} onClick={()=>{setError(null);retrySpeech.mutate()}}>重试这段录音的转写</button>}
    {!!selection.attemptId&&!processing&&!recording&&<button className="text-button new-round" onClick={()=>newRound()}>撤掉额外参考，开始新一轮完整练习</button>}
    </section><aside className="practice-aside"><section className="panel"><h3>本材料的阶段进度</h3>{stageNames.map((name,i)=>{const scope=data.units.filter(u=>u.kind===(i===0?'sentence':'paragraph')&&(selection.focus==='scene'||u.targets.includes(selection.target)));const complete=new Set(data.progress.filter(p=>p.stage===i+1&&p.focus===selection.focus&&p.target===selection.target&&p.mastery==='independent').map(p=>p.unit_id));return <div className="stage-summary" key={name}><span>{name}</span><strong>{complete.size} / {scope.length} 独立</strong></div>})}<p className="footnote">按当前练习重点计数。句子通过不会自动推进段落；延迟复测与首页到期安排将在 M4 接入。</p></section><section className="panel"><h3>两步录音</h3><p className="muted small">点击开始录音，说完后自动生成最终转写。录音时自动显示实时字幕，核对最终文字后再生成反馈。</p></section></aside></div>
  </>
}

function FeedbackPanel({attempt,feedback,onNew,onNext}:{attempt:Attempt;feedback:Feedback;onNew:()=>void;onNext:()=>void}){
  const [drillIndex,setDrillIndex]=useState<number|null>(null),[value,setValue]=useState(''),[revealed,setRevealed]=useState(false),[note,setNote]=useState(''),[error,setError]=useState<unknown>(null);
  const drill=useMutation({mutationFn:()=>trainingApi.drill(attempt.id,drillIndex!,value),onSuccess:r=>setNote(r.message),onError:setError});
  const revealDrill=useMutation({mutationFn:()=>trainingApi.drillHint(attempt.id,drillIndex!),onSuccess:r=>{setRevealed(true);setNote(`补练提示已记录 ${r.hints} 次；之后仍需撤掉参考完整复测。`)},onError:setError});
  const weak=drillIndex===null?null:feedback.weak_spots[drillIndex];
  function masked(){if(!weak)return '';const text=feedback.reference_sentences[weak.sentence_index]?.en||'';const index=text.indexOf(weak.quote);return index<0?'':text.slice(0,index)+'〔回忆这个片段〕'+text.slice(index+weak.quote.length)}
  return <section className="practice-feedback"><div className="section-heading compact"><h2>本轮反馈</h2><span className="tag">{attempt.mastery?masteryNames[attempt.mastery]:'暂不判定'}</span></div><p>{feedback.summary_zh}</p><div className="feedback-dimensions"><div><h3>内容</h3><strong>{feedback.content==='complete'?'主要内容已表达':feedback.content==='incomplete'?'还有内容需要补充':'请先核对，不计答错'}</strong>{feedback.points.map((p,i)=><div className="feedback-point" key={i}><span className="tag quiet">{p.status==='covered'?'已表达':p.status==='missing'?'遗漏':p.status==='changed'?'事实偏离':'待核对'}</span><p>{p.point_zh}</p>{p.evidence&&<small className="english">“{p.evidence}”</small>}</div>)}</div><div><h3>目标词组</h3><p>{feedback.target.explanation_zh}</p>{feedback.target.quote&&<p className="english">“{feedback.target.quote}”</p>}</div><div><h3>识别与转写</h3><p>{feedback.recognition_note_zh}</p><p className="small muted">基于你核对的文字，不是发音分数。</p></div></div>
    {drillIndex===null?<><details open={feedback.weak_spots.length>0}><summary>完整参考 · 先核对需要补练的片段</summary>{feedback.reference_sentences.map((s,i)=><div className="reference-box" key={i}><p className="english">{s.en}</p><p className="small muted">{s.zh}</p></div>)}</details>{feedback.weak_spots.map((w,i)=><div className="weak-spot" key={i}><strong>{w.quote}</strong><p>{w.reason_zh}</p><button className="secondary" onClick={()=>{setDrillIndex(i);setValue('');setRevealed(false);setNote('')}}>遮住这个片段，试着回忆</button></div>)}</>:<div className="local-drill"><div className="row"><h3>定点补练</h3><button className="text-button" onClick={()=>setDrillIndex(null)}>返回反馈</button></div><p className="english masked-context">{masked()}</p>{revealed&&<p className="reference-box english">{weak?.quote}</p>}<label>回忆被遮住的片段<input value={value} onChange={e=>setValue(e.target.value)} placeholder="输入你记起的英文片段"/></label><div className="creation-actions"><button className="secondary" disabled={!value.trim()||drill.isPending} onClick={()=>{setError(null);drill.mutate()}}>检查片段</button><button className="text-button" disabled={revealDrill.isPending} onClick={()=>revealDrill.mutate()}>再看一次片段</button></div>{note&&<p className="notice">{note}</p>}<ErrorBox error={error}/><p className="footnote">这里只练片段，不更新整段掌握状态。</p></div>}
    <div className="creation-actions"><button className="primary" onClick={onNew}>{attempt.mastery==='independent'?'再做一轮完整练习':'撤掉英文参考，完整复测'}</button>{attempt.mastery==='independent'&&attempt.stage<4&&<button className="secondary" onClick={onNext}>继续下一阶段</button>}</div><p className="footnote">本轮结果已记录。新一轮单独计提示，不会因为以前看过提示而永久无法独立完成。</p>
  </section>
}
