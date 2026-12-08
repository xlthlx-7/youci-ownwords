import {appServerOrigin,isIOSApp,readAppSession} from './native-session';

export interface LearningSupport {
  outline_zh:string[]; keywords_en:string[]; question_en:string; paragraphs:number[][];
  chunks:{sentence_index:number;text:string;meaning_zh:string}[];
  target_usages:{word:string;sentence_index:number;quote:string}[];
}
export type Source = 'word' | 'scene' | 'custom';
export interface Sentence {practice_summary?:PracticeSummary;highlights?:string[]; id: string; position: number; en: string; zh: string }
export interface PracticeSummary {level:1|2|3;chinese_count:number;english_count:number}
export interface Expression {
  practice_summary?:PracticeSummary;
  id: string; title: string; source: Source; memory_anchor?:string;word_bank_id?:string;bank_word?:string; task: string; original_text: string; revision: number;
  tags?: {id:string;name:string}[]; scenes: { id: string; name: string }[]; words: { id: string; text: string }[];
  sentences: Sentence[]; created_at: string; updated_at: string; training_status: 'not_started'; training_summary:{stage:number;focus:string;target:string;total:number;independent:number;assisted:number;needs_practice:number}[]; learning_support:LearningSupport|null;
}
export interface ExpressionInput {
  title: string; source: Source; memory_anchor?:string;word_bank_id?:string;bank_word?:string; task: string; original_text: string; tags?:string[]; scenes: string[]; words: string[];
  sentences: { en: string; zh: string }[]; learning_support?:LearningSupport|null;
}
type BatchEnrichmentInput = Pick<ExpressionInput,'title'|'task'|'original_text'|'sentences'>;
export interface BatchEnrichmentResult {
  sentences: BatchEnrichmentInput['sentences'];
  scenes: string[];
  tags: string[];
  words: string[];
  learning_support: LearningSupport|null;
  warnings: string[];
}
export interface Stats { expressions: number; scenes: number; words: number }
export interface SystemStatus { mobile_access?:boolean; mobile_network?:'lan'|'tailscale'|'server'|null; app: string; stage: string; mode: string; data_persistent: boolean; transcription: {configured: boolean; provider:'local'|'cloud'; preview_available:boolean; worker_running: boolean;device_transcript_available?:boolean}; text_ai: {implemented: boolean; configured:boolean} }
export interface CollectedWord {id:string;text:string;meaning:string;expression_count:number;collected_at:string;banks:{id:string;name:string}[];tags?:{id:string;name:string}[];learning_bank_id?:string}
export interface NamedItem {id: string; name?: string; text?: string; expression_count: number;tags?:{id:string;name:string}[]}
export interface SelectedMaterial {id:string;revision:number}
export type BulkMaterialOperation = 'delete'|'scenes'|'tags';
export type BulkMaterialMode = 'add'|'remove'|'replace';
export type BulkMaterialInput =
  | {items:SelectedMaterial[];operation:'delete'}
  | {items:SelectedMaterial[];operation:'scenes'|'tags';mode:BulkMaterialMode;names:string[]};
export interface Job {id: string; status: 'queued'|'running'|'succeeded'|'failed'; text: string; elapsed_ms: number|null; error_code: string; error_message: string;audio_id?:string;metadata?:unknown}
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {super(message)}
}
export async function apiFetch(path:string, options?:RequestInit):Promise<Response>{
  let url=path;
  if(isIOSApp){
    const origin=appServerOrigin();
    const endpoint=new URL(path,origin);
    if(endpoint.origin!==origin||!endpoint.pathname.startsWith('/api/v1/')){
      throw new Error('无法访问该有词接口。');
    }
    const headers=new Headers(options?.headers);
    const token=await readAppSession();
    headers.delete('Authorization');
    if(token)headers.set('Authorization','Bearer '+token);
    options={...options,headers,credentials:'omit',redirect:'error'};
    url=endpoint.href;
  }
  try{return await fetch(url,options)}
  catch(error){
    if(options?.signal?.aborted)throw error;
    const message=isIOSApp?'无法连接有词服务器，请检查网络后重试。':'无法连接本地服务，请确认应用仍在运行。';
    throw new ApiError(0,'NETWORK_ERROR',message);
  }
}

export async function requireOk(response:Response,path:string,code='REQUEST_FAILED',message='请求失败，请稍后重试。'){
  if(response.ok)return;
  const data=await response.json().catch(()=>null);
  const detail=data?.detail;
  if(typeof window!=='undefined'&&path!=='/api/v1/auth/me'&&response.status===401&&detail?.code==='AUTH_REQUIRED'){
    window.dispatchEvent(new Event('ownwords:auth-required'));
  }
  throw new ApiError(response.status,detail?.code||code,detail?.message||message);
}

export async function request<T>(path:string,options?:RequestInit):Promise<T>{
  const response=await apiFetch(path,options);
  await requireOk(response,path);
  return await response.json().catch(()=>null) as T;
}
export const api = {
  system: ()=>request<SystemStatus>('/api/v1/system'),
  stats: ()=>request<Stats>('/api/v1/library/stats'),
  list: (q='',scene='',word='',offset=0,scenePath='',tagId='')=>request<{items:Expression[];total:number}>(`/api/v1/expressions?${new URLSearchParams({q,scene_id:scene,word_id:word,scene_path:scenePath,tag_id:tagId,offset:String(offset)})}`),
  unclassified: (q='',offset=0)=>request<{items:Expression[];total:number}>(`/api/v1/expressions?${new URLSearchParams({unclassified:'true',q,offset:String(offset)})}`),
  read: (id:string)=>request<Expression>(`/api/v1/expressions/${encodeURIComponent(id)}`),
  deleteExpression: (id:string)=>request<void>(`/api/v1/expressions/${encodeURIComponent(id)}`,{method:'DELETE'}),
  bulkMaterials: (input:BulkMaterialInput)=>request<{count:number}>('/api/v1/expressions/bulk',{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input),
  }),
  names: (kind:'scenes'|'words')=>request<{items:NamedItem[];version:string;unclassified_count?:number}>(`/api/v1/${kind}`),
  tags: ()=>request<{items:NamedItem[]}>('/api/v1/tags'),
  saveTag: (name:string,existing?:NamedItem)=>request('/api/v1/tags'+(existing?`/${existing.id}`:''),{method:existing?'PATCH':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,...(existing?{expected_name:existing.name}:{})})}),
  changeScene: (payload:{name:string;parent_path:string;expected_version:string;source_path?:string})=>request<{path:string}>('/api/v1/scenes', {method:payload.source_path?'PATCH':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}),
  collectedWord:(id:string)=>request<CollectedWord>(`/api/v1/words/${encodeURIComponent(id)}`),
  words: (sort:string,offset:number,bank_id='',q='')=>request<{items:CollectedWord[];total:number}>(`/api/v1/words?${new URLSearchParams({sort,offset:String(offset),limit:'20',bank_id,q})}`),
  save: (input:ExpressionInput, clientId:string, existing?:Expression)=>request<Expression>(existing?`/api/v1/expressions/${existing.id}`:'/api/v1/expressions',{
    method:existing?'PUT':'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...input,...(existing?{expected_revision:existing.revision}:{client_request_id:clientId})}),
  }),
  saveBatch: (items:ExpressionInput[],clientId:string)=>request<{items:Expression[]}>('/api/v1/expressions/batch',{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({client_request_id:clientId,items}),
  }),
  enrichBatchItem: ({title,task,original_text,sentences}:BatchEnrichmentInput,clientId:string,signal?:AbortSignal)=>
    request<BatchEnrichmentResult>('/api/v1/ai/batch-enrich',{
      method:'POST',headers:{'Content-Type':'application/json'},signal,
      body:JSON.stringify({
        client_request_id:clientId,title:title.trim(),task:task.trim(),original_text:original_text.trim(),
        sentences:sentences.map(({en,zh})=>({en:en.trim(),zh:zh.trim()})),
      }),
    }),
};
export const sourceNames: Record<Source,string> = {word:'词汇练习',scene:'场景练习',custom:'自定义练习'};
