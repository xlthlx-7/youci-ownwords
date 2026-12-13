import {useQuery} from '@tanstack/react-query';
import {trainingApi} from './training-api';
import type {TrainingData} from './training-api';
import {Recorder} from './Recorder';
import {DeviceRecorder} from './DeviceRecorder';
import {isIOSApp} from './native-session';
import {RecordingPlayback} from './RecordingPlayback';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
import {HighlightedText} from './HighlightedText';
import {PracticeStatus} from './PracticeStatus';
import {TranscriptText} from './practice/TranscriptText';
import {KeywordFeedback} from './practice/KeywordFeedback';
import {ReferenceComparison} from './practice/ReferenceComparison';
import {usePracticeSession} from './practice/usePracticeSession';

export function Training({id}:{id:string}){
 const data=useQuery({queryKey:['training',id],queryFn:()=>trainingApi.readPractice(id)});
 if(data.isPending||data.error)return <>
  <PageTitle title="单句复习" backHref={data.error?'#library/scenes':'#expression/'+id} backLabel="返回"/>
  {data.isPending?<p className="muted">正在读取…</p>:<ErrorBox error={data.error}/>}
 </>;
 return <Review key={id+':'+data.data?.revision+':'+window.location.hash.split('/')[2]} data={data.data!}/>;
}
function Review({data}:{data:TrainingData}){
 const {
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
 }=usePracticeSession(data);
 const nextAction=data.source==='word'&&data.word_bank_id?<button className="text-link" disabled={nextWord.isPending} onClick={()=>nextWord.mutate()}>下一个<Icon name="arrow"/></button>:null;
 return <><PageTitle title={data.title} backHref={backHref} backLabel={backLabel}
  description={queueLabel||`第 ${(unit?.position||0)+1} / ${data.units.length} 句`}
  mobileAction={!ended&&<button className="toolbar-button toolbar-button-text" disabled={recording||start.isPending} onClick={()=>setEnded(true)}>结束练习</button>}/>
 {ended?<><h2>已结束</h2><PracticeStatus summary={unit?.practice_summary}/><div className="creation-actions"><a className="secondary" href={backHref}><Icon name="back"/>{backLabel}</a><button className="primary" onClick={()=>change()}><Icon name="refresh"/>重练</button></div>{nextAction}</>:<>

 <div className="review-method"><h2>{selection.stage===1?'看中文说英文':'看问题自由回答'}</h2>{!idRef.current&&!recording&&<button className="text-link" disabled={locked||(selection.stage===1&&!unit?.cues.question_en)} onClick={()=>change(selection.stage===1?4:1)}><Icon name="swap"/>换练法</button>}</div>
 {!ready?<p className="muted small">{prepare.isPending?'准备问题中…':'问题尚未准备好'}</p>:<section className="paper review-cue">
  {selection.stage===1?<p className="review-chinese">{unit?.zh}</p>:<p className="english"><HighlightedText text={unit?.cues.question_en||''} terms={referenceTerms}/></p>}
 </section>}
 <section className="paper review-answer" aria-label="我的回答">
 <div className="row review-answer-heading"><h3>我的回答</h3><span className="small muted" role="status">{recordingStatus()}</span></div>
 {(!confirmedFeedback||recording)&&(deviceSpeech?<DeviceRecorder disabled={recorderDisabled} beforeStart={beforeRecording} onStarted={recordingStarted} onStartError={recordingStartFailed} onRecording={acceptDeviceRecording} onBusy={(busy,active=false,saving=false)=>{setRecording(busy);setStarted(busy&&active);setFinishing(saving)}} onCaption={(text,id)=>{if(id===idRef.current)setCaption(text)}} onUnavailable={()=>setPreviewUnavailable(true)} again={hasTake}/>
 :<Recorder disabled={recorderDisabled||!serverSpeech} beforeStart={beforeRecording} onStarted={recordingStarted} onStartError={recordingStartFailed} onAudio={selectAudio} onBusy={(busy,active=false)=>{setRecording(busy);setStarted(busy&&active)}} previewAvailable={!isIOSApp&&!!system.data?.transcription.preview_available} onCaptionViewed={()=>{}} onCaption={(text,id)=>{if(id===idRef.current)setCaption(text)}} onPreviewUnavailable={()=>setPreviewUnavailable(true)} again={hasTake} compact hideCaption/>)}
 <RecordingPlayback label="录音回放" localUrl={audioUrl} audioId={displayedTranscript?.audio_id}/>
 <div className="review-answer-text" aria-live="polite">
 {showText?(editing
  ?<textarea aria-label="识别文字" autoFocus rows={4} disabled={recording||serverProcessing||evaluate.isPending} value={answer} onChange={e=>updateAnswer(e.target.value)}/>
  :<TranscriptText text={answerText||originalText} ranges={uncertainRanges}/>
 ):<><span className="small muted">{hasTake?'字幕预览':'实时字幕'}</span><p className={caption?'english':'small muted'}>{caption||(started?(previewUnavailable||(!deviceSpeech&&!system.data?.transcription.preview_available)?(deviceSpeech?'手机端字幕暂不可用，录音仍在继续。':'实时字幕暂不可用，结束后仍会生成完整文字。'):'正在听…'):needsServer?'录音已保留，可回听或使用服务器转写。':hasTake?(transcript.data?.status==='failed'?'可回听录音，或重试转写。':'等待完整转写…'):'开始录音后，字幕会自动显示。')}</p></>}
 </div>
 {showTextActions&&(!confirmedFeedback||editing)&&<div className="creation-actions">
  <button className="primary" disabled={locked||!canConfirm||!answer.trim()||Array.from(answer.trim()).length>10000} onClick={manualCheck}><Icon name="check"/>{confirmedFeedback?'更新反馈':'确认并获取反馈'}</button>
  {editing&&<button className="secondary" onClick={()=>{setEditing(false);updateAnswer(displayedAttempt?.answer_text||originalText)}}>取消</button>}
 </div>}
 {showTextActions&&!editing&&<button className="text-link review-answer-edit" onClick={()=>setEditing(true)}><Icon name="edit"/>修改文字</button>}
 {hasFeedback&&<ReferenceComparison text={referenceText} words={comparisonWords} terms={referenceTerms}/>}
 {isIOSApp&&finalReady&&deviceAnswer&&serverSpeech&&!unsubmitted&&!recording&&!editing&&
  <button className="text-link" disabled={processing} onClick={useServerTranscription}><Icon name="refresh"/>用服务器转写</button>}
 </section>
 {unsubmitted&&!processing&&!recording&&fileRef.current&&<button className="secondary" disabled={needsServer&&!serverSpeech} onClick={()=>{setError(null);upload.mutate(fileRef.current!)}}><Icon name="refresh"/>{needsServer?(upload.isError?'重试服务器转写':'用服务器转写'):'重试上传'}</button>}
 {needsServer&&!serverSpeech&&<p className="muted small">服务器转写暂不可用，仍可回听这段录音。</p>}
 {hasFeedback&&feedback&&<section className="paper gentle-feedback" aria-label="练习反馈">
  <h3>{keywordFeedback?'练习反馈':displayedAttempt?.status==='uncertain'?'确认一下':'练习完成'}</h3>
  {keywordFeedback?<KeywordFeedback feedback={feedback}/>:<><p>{feedback.summary_zh}</p>{feedback.weak_spots[0]&&<div className="notice"><strong>小提醒</strong><p>{feedback.weak_spots[0].reason_zh}</p></div>}</>}
 </section>}
 {!started&&<PracticeStatus summary={unit?.practice_summary}/>}
 {hasFeedback&&<div className="creation-actions">
  {missedKeywords&&<button className="primary" disabled={locked} onClick={()=>change(undefined,true)}><Icon name="refresh"/>再说一次</button>}
  <button className={missedKeywords?'secondary':'primary'} disabled={continuing.busy||locked} onClick={()=>void nextSentence()}>下一句<Icon name="arrow"/></button>
  {!missedKeywords&&<button className="secondary" onClick={()=>change(undefined,true)}>再说一次</button>}
 </div>}
 <ErrorBox error={error||continuing.error||attemptQuery.error||transcript.error||evaluation.error}/>
 {failed&&<div className="notice"><p>{transcript.data?.status==='failed'?transcript.data.error_message:evaluation.data?.error_message}</p>{transcript.data?.status==='failed'&&!feedbackId?<button className="secondary" disabled={locked} onClick={()=>retrySpeech.mutate()}><Icon name="refresh"/>重试转写</button>:<button className="secondary" disabled={locked||!answer.trim()} onClick={manualCheck}><Icon name="refresh"/>重试反馈</button>}</div>}
 {needsQuestion&&<p className="notice small">{prepare.isPending?'问题准备中，可先练中译英。':system.data&&!system.data.text_ai.configured?'可先练中译英。配置文本 AI 后可补齐英文问题。':'问题暂未准备好，可先练中译英。'}{prepare.isError&&<button className="text-link" disabled={recording} onClick={()=>{prepareKey.current=crypto.randomUUID();prepare.mutate()}}>重试问题</button>}</p>}
 {(!deviceSpeech||needsServer)&&!system.data?.transcription.configured&&<p className="notice">请先在设置中配置语音服务。</p>}
 </>}
 </>;
}
