import type { Source, ExpressionInput } from './api';
import type { Form } from './editor';
import {fallbackNote,suggestedDraft} from './intent/assignment';
export interface Message {role:'user'|'assistant';content:string}
export interface WordChoice {text:string;meaning_zh:string;reason_zh:string}
export type Operation='tasks'|'words'|'chat'|'generate'|'complete';
export interface AiInput {intent_context?:{scope:'auto'};client_request_id:string;source:Source;scene:string;task:string;target:string;length:'sentence'|'paragraph';original_text:string;messages:Message[]}
export interface Proposal {recommendations?:import('./api-types').ChunkOption[];focus_quotes?:import('./api-types').ChunkOption[];intent_metrics?:{source:string};suggestion?:import('./intent/api').Suggestion;status:'ready'|'needs_input';missing_information:string[];warnings:string[];material:Omit<ExpressionInput,'source'|'original_text'>|null}
export interface ChatReply {reply:string;ready_to_generate:boolean;missing_information:string[]}
export interface Workflow {
  version:1; id:string; step:'context'|'words'|'chat'|'import'|'review';scene:string;task:string;target:string;length:'sentence'|'paragraph';
  tasks:string[];words:WordChoice[];messages:Message[];answer:string;original:string;ready:boolean;missing:string[];warnings:string[];
  proposal:Proposal|null;reviewForm:Form|null;reviewId:string;pending:{operation:Operation;payload:AiInput}|null;
}
export const transcript=(messages:Message[])=>messages.map(m=>(m.role==='user'?'我：':'Agent：')+m.content).join('\n');
export const count=(s:string)=>Array.from(s).length;
export function freshWorkflow(source:Source):Workflow{return {version:1,id:crypto.randomUUID(),step:source==='custom'?'import':'context',scene:'',task:'',target:'',length:'paragraph',tasks:[],words:[],messages:[],answer:'',original:'',ready:false,missing:[],warnings:[],proposal:null,reviewForm:null,reviewId:'',pending:null}}
export function changeScene(s:Workflow,scene:string):Workflow{return {...s,scene,task:'',tasks:[],target:'',words:[],messages:[],ready:false,missing:[],proposal:null,reviewForm:null}}
export function inputFor(s:Workflow,source:Source,messages=s.messages):AiInput{return {client_request_id:crypto.randomUUID(),source,scene:s.scene.trim(),task:s.task.trim(),target:source==='word'?s.target.trim():'',length:s.length,original_text:source==='custom'?s.original.trim():'',messages:source==='custom'?[]:messages}}
export function reviewForm(proposal:Proposal,input:AiInput):Form {
  if(!proposal.material)throw new Error('AI 尚未生成材料');
  const m=proposal.material;
  const grouping=input.intent_context?{...suggestedDraft(m.scenes[0]||'',proposal.suggestion),assistNote:fallbackNote(proposal)}:undefined;
  return {grouping,memory_anchor:m.memory_anchor||'',title:m.title,source:input.source,task:m.task,original_text:input.source==='custom'?input.original_text:transcript(input.messages),tags:(m.tags||[]).join('，'),scenes:m.scenes,words:m.words.join('，'),en:m.sentences.map(s=>s.en).join('\n'),zh:m.sentences.map(s=>s.zh).join('\n'),learning_support:m.learning_support,support_basis:JSON.stringify(m.sentences.map(s=>({en:s.en,zh:s.zh})))};
}
export function applyResult(s:Workflow,operation:Operation,payload:AiInput,result:unknown):Workflow {
  const next={...s,pending:null};
  if(operation==='tasks')return {...next,tasks:(result as {tasks:string[]}).tasks};
  if(operation==='words')return {...next,words:(result as {words:WordChoice[]}).words,step:'words'};
  if(operation==='chat'){const reply=result as ChatReply;return {...next,step:'chat',messages:[...payload.messages,{role:'assistant',content:reply.reply}],ready:reply.ready_to_generate,missing:reply.missing_information,answer:''}}
  const proposal=result as Proposal;
  if(proposal.status==='needs_input')return {...next,missing:proposal.missing_information,warnings:proposal.warnings};
  return {...next,step:'review',reviewId:payload.client_request_id,proposal,missing:[],warnings:proposal.warnings,reviewForm:reviewForm(proposal,payload)};
}

export function restoreWorkflow(raw:unknown,source:Source):Workflow {
  if(!raw||typeof raw!=='object')return freshWorkflow(source);
  const s=raw as Workflow;
  const strings=['id','scene','task','target','answer','original'] as const;
  if(s.version!==1||strings.some(k=>typeof s[k]!=='string')||!['context','words','chat','import','review'].includes(s.step)||!['sentence','paragraph'].includes(s.length))return freshWorkflow(source);
  if(!Array.isArray(s.tasks)||s.tasks.some(x=>typeof x!=='string')||!Array.isArray(s.words)||s.words.some(w=>!w||typeof w.text!=='string'||typeof w.meaning_zh!=='string'||typeof w.reason_zh!=='string'))return freshWorkflow(source);
  if(!Array.isArray(s.messages)||s.messages.some(m=>!m||!['user','assistant'].includes(m.role)||typeof m.content!=='string')||!Array.isArray(s.missing)||!Array.isArray(s.warnings)||[...s.missing,...s.warnings].some(x=>typeof x!=='string'))return freshWorkflow(source);
  if(s.step==='review'&&(!s.reviewForm||typeof s.reviewForm.en!=='string'||typeof s.reviewForm.zh!=='string'||!Array.isArray(s.reviewForm.scenes)))return freshWorkflow(source);
  if(s.pending&&(!['tasks','words','chat','generate','complete'].includes(s.pending.operation)||!s.pending.payload||typeof s.pending.payload.client_request_id!=='string'))return freshWorkflow(source);
  return {...s,reviewId:s.reviewId||''};
}
