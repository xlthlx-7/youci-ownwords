import {request} from './api';
export type Mastery='needs_practice'|'assisted'|'independent';
export const masteryNames:Record<Mastery,string>={needs_practice:'需要补练',assisted:'提示辅助完成',independent:'独立完成'};
export const stageNames=['看中文说单句','中文提纲说整段','英文关键词说整段','英文问题自由回答'];
export interface Unit {sentence_ids?:string[];highlights?:string[];practice_summary?:import('./api').PracticeSummary;en?:string;id:string;kind:'sentence'|'paragraph';position:number;zh:string;targets:string[];cues_ready:boolean;cues:{outline_zh?:string[];keywords_en?:string[];question_en?:string}}
export interface Point {point_zh:string;status:'covered'|'missing'|'changed'|'uncertain';evidence:string}
export interface WordMatch {text:string;spoken:boolean}
export interface Feedback {content:'complete'|'incomplete'|'uncertain';summary_zh:string;points:Point[];target:{status:'used'|'missing'|'not_applicable'|'uncertain';quote:string;explanation_zh:string};recognition_note_zh:string;weak_spots:{sentence_index:number;quote:string;reason_zh:string}[];reference_sentences:{en:string;zh:string}[];keywords?:WordMatch[];reference_words?:WordMatch[];counts_toward_practice?:boolean}
export interface Attempt {id:string;unit_id:string;stage:number;focus:'scene'|'word';target:string;status:string;hints_used:number;transcription_job_id:string|null;evaluation_job_id:string|null;raw_transcript:string;answer_text:string;feedback:Feedback|null;mastery:Mastery|null;drills:Record<string,{answer:string;recalled:boolean}>}
export interface TrainingData {revision?:number;practice_summary?:import('./api').PracticeSummary;bank_word?:string;word_bank_id?:string|null;scenes?:string[];expression_id:string;title:string;source:string;task:string;words:string[];units:Unit[];progress:{unit_id:string;stage:number;focus:string;target:string;mastery:Mastery}[];attempts:Attempt[]}
export interface Selection {stage:number;unitId:string;focus:'scene'|'word';target:string;attemptId:string}
export function chooseInitial(data:TrainingData,saved?:Partial<Selection>|null):Selection {
  const previous=data.attempts.find(a=>a.id===saved?.attemptId)||(!saved?data.attempts[0]:undefined);
  const stage=saved?.stage||previous?.stage||1;
  const available=data.units.filter(u=>u.kind===(stage===1?'sentence':'paragraph'));
  const unit=available.find(u=>u.id===(saved?.unitId||previous?.unit_id))||available.find(u=>data.source==='word'&&u.targets.length)||available[0];
  const focus=saved?.focus||previous?.focus||(data.source==='word'&&unit?.targets.length?'word':'scene');
  return {stage,unitId:unit?.id||'',focus,target:focus==='word'?(saved?.target||previous?.target||unit?.targets[0]||''):'',attemptId:previous?.unit_id===unit?.id?previous.id:''};
}
const post=<T>(path:string,body:unknown={})=>request<T>(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
export const trainingApi={
  readPractice:(id:string)=>request<TrainingData>(`/api/v1/expressions/${id}/practice`),
  startPractice:(selection:Selection,clientId:string)=>post<Attempt>('/api/v1/practice/attempts',{client_request_id:clientId,unit_id:selection.unitId,stage:selection.stage,focus:selection.focus,target:selection.target}),
  read:(id:string)=>request<TrainingData>(`/api/v1/expressions/${id}/training`),
  prepareQuestions:(id:string,revision:number,clientId:string)=>post(`/api/v1/expressions/${id}/practice/prepare`,{client_request_id:clientId,expected_revision:revision}),
  prepare:(id:string,clientId:string)=>post(`/api/v1/expressions/${id}/training/prepare`,{client_request_id:clientId}),
  start:(selection:Selection,clientId:string)=>post<Attempt>('/api/v1/training/attempts',{client_request_id:clientId,unit_id:selection.unitId,stage:selection.stage,focus:selection.focus,target:selection.target}),
  attempt:(id:string)=>request<Attempt>(`/api/v1/training/attempts/${id}`),
  preview:(id:string,audio:Blob,signal:AbortSignal)=>{const form=new FormData();form.append('audio',audio,'preview.wav');return request<{text:string;skipped:boolean}>(`/api/v1/training/attempts/${id}/preview`,{method:'POST',body:form,signal})},
  captionViewed:(id:string)=>post<{hints_used:number}>(`/api/v1/training/attempts/${id}/caption-viewed`),
  hint:(id:string)=>post<{reference:string;hints_used:number}>(`/api/v1/training/attempts/${id}/hint`),
  retrySpeech:(id:string,clientId:string)=>post<{job_id:string}>(`/api/v1/training/attempts/${id}/retry-transcription`,{client_request_id:clientId}),
  serverTranscription:(id:string,jobId:string,clientId:string)=>post<{job_id:string}>(`/api/v1/practice/attempts/${id}/server-transcription`,{transcription_job_id:jobId,client_request_id:clientId}),
  evaluate:(id:string,answer:string,jobId:string,clientId:string,automatic=false,replaceJobId='')=>post<{job_id:string}>(`/api/v1/training/attempts/${id}/evaluate`,{answer,transcription_job_id:jobId,client_request_id:clientId,automatic,replace_job_id:replaceJobId}),
  evaluatePractice:(id:string,answer:string,jobId:string,clientId:string,automatic=false,replaceJobId='')=>post<{job_id:string}>(`/api/v1/practice/attempts/${id}/evaluate`,{answer,transcription_job_id:jobId,client_request_id:clientId,automatic,replace_job_id:replaceJobId}),
  drillHint:(id:string,index:number)=>post<{quote:string;hints:number}>(`/api/v1/training/attempts/${id}/drills/${index}/hint`),
  drill:(id:string,index:number,answer:string)=>post<{recalled:boolean;message:string}>(`/api/v1/training/attempts/${id}/drills/${index}`,{answer}),
};

export function chooseReview(data:TrainingData,stage?:1|4,rng:()=>number=Math.random):Selection {
 const method=stage??(rng()<.5?1:4);
 const units=data.units.filter(u=>u.kind==='sentence');
 const counts=(id:string)=>{const summary=units.find(u=>u.id===id)?.practice_summary;return summary?(method===1?summary.chinese_count:summary.english_count):data.attempts.filter(a=>a.unit_id===id&&a.stage===method&&a.status==='succeeded').length};
 const pool=[...units].sort((a,b)=>counts(a.id)-counts(b.id)||a.position-b.position);
 const preferred=data.source==='word'&&data.bank_word?pool.filter(u=>u.targets.includes(data.bank_word!)):[];
 const unit=preferred[0]||pool[0];
 const target=data.source==='word'?(unit?.targets.find(t=>t===data.bank_word)||unit?.targets[0]||''):'';
 return {stage:method,unitId:unit?.id||'',focus:target?'word':'scene',target,attemptId:''};
}
