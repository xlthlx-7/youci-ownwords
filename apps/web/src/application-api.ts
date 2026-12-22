import {request} from './http';
import type {SystemStatus,Stats,Expression,ExpressionInput,BulkMaterialInput,NamedItem,CollectedWord,BatchEnrichmentInput,BatchEnrichmentResult,Source} from './api-types';

type PreviewPage = {
  items:(Pick<Expression,'id'|'title'|'revision'|'scenes'> & {sentences:{en:string}[]})[];
  total:number;
};
export const EXPRESSION_PAGE_SIZE=20;

export const api = {
  system: ()=>request<SystemStatus>('/api/v1/system'),
  stats: ()=>request<Stats>('/api/v1/library/stats'),
  list: (q='',scene='',word='',offset=0,scenePath='',tagId='')=>request<{items:Expression[];total:number}>(`/api/v1/expressions?${new URLSearchParams({q,scene_id:scene,word_id:word,scene_path:scenePath,tag_id:tagId,offset:String(offset)})}`),
  previews: (q='',scene='',offset=0,scenePath='',tagId='',limit=EXPRESSION_PAGE_SIZE)=>
    request<PreviewPage>(`/api/v1/expressions?${new URLSearchParams({preview:'true',q,scene_id:scene,scene_path:scenePath,tag_id:tagId,offset:String(offset),limit:String(limit)})}`),
  unclassified: (q='',offset=0)=>request<PreviewPage>(`/api/v1/expressions?${new URLSearchParams({preview:'true',unclassified:'true',q,offset:String(offset),limit:String(EXPRESSION_PAGE_SIZE)})}`),
  read: (id:string)=>request<Expression>(`/api/v1/expressions/${encodeURIComponent(id)}`),
  deleteExpression: (id:string)=>request<void>(`/api/v1/expressions/${encodeURIComponent(id)}`,{method:'DELETE'}),
  bulkMaterials: (input:BulkMaterialInput)=>request<{count:number}>('/api/v1/expressions/bulk',{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input),
  }),
  names: (kind:'scenes'|'words')=>request<{items:NamedItem[];version:string;unclassified_count?:number}>(`/api/v1/${kind}`),
  tags: ()=>request<{items:NamedItem[]}>('/api/v1/tags'),
  saveTag: (name:string,existing?:NamedItem)=>request('/api/v1/tags'+(existing?`/${existing.id}`:''),{method:existing?'PATCH':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,...(existing?{expected_name:existing.name}:{})})}),
  changeScene: (payload:{name:string;folder_color?:number;parent_path:string;expected_version:string;source_path?:string})=>request<{path:string}>('/api/v1/scenes', {method:payload.source_path?'PATCH':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}),
  collectedWord:(id:string)=>request<CollectedWord>(`/api/v1/words/${encodeURIComponent(id)}`),
  words: (sort:string,offset:number,bank_id='',q='')=>request<{items:CollectedWord[];total:number}>(`/api/v1/words?${new URLSearchParams({sort,offset:String(offset),limit:'20',bank_id,q})}`),
  save: (input:ExpressionInput, clientId:string, existing?:Expression)=>request<Expression>(existing?`/api/v1/expressions/${existing.id}`:'/api/v1/expressions',{
    method:existing?'PUT':'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...input,...(existing?{expected_revision:existing.revision,...(input.confirmed_links?.length?{client_request_id:clientId}:{})}:{client_request_id:clientId})}),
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
