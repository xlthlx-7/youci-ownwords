import {request} from '../api';

export type Mode='guided'|'recall'|'free';
export type Prompt={practice_id:string;scene:string}&(
 |{mode:'free';question:string}
 |{mode:'recall';intent:string;question_missing?:boolean}
 |{mode:'guided';intent:string;target:string;gloss:string}
);
export type Resumed=Prompt&{attempt_id?:string;transcription_job_id?:string;hints?:Hint[];assessment?:Feedback};
export type Hint={hint:'intent'|'anchor'|'target'|'sentence';value:string;last:boolean;shows_target:boolean};
export type Decision='self_success'|'needs_practice'|'alternative'|'forgot'|'unsuitable';
export type Feedback={
 outcome:Decision|'skipped'|'recall_only'|'prompted_recall'|'feedback_only'|'verifying'|'check_intent'|
  'independent'|'assisted'|'ask_alternative_reason'|'self_check'|'withdrawn'|'invalidated';
 version:number;revision?:number;link_id?:string;source:string;chunk_result:string;meaning_result:string;target?:string;reference?:string;
 settled:boolean;due_on?:string|null;previous_due_on?:string|null;independent_streak?:number;study_day:string;reason?:string;
 archived?:boolean;can_archive?:boolean;can_defer?:boolean;can_correct?:boolean;suggest_pause?:boolean;pending_earlier?:boolean;
 actions?:Decision[];prompted?:boolean;comment?:string;quote?:string;unavailable_reason?:string;
};
type Preferences={available:boolean;semantic_enabled:boolean;revision:number};
type History={items:{practice_id:string;example_id:string;study_day:string;outcome:Feedback['outcome'];mode:Mode}[];more:boolean};
export type Source=Hint['hint']|'guided'|'detail'|'feedback'|'saved';

function post<T>(path:string,body:object,signal?:AbortSignal){
 return request<T>('/api/v1/'+path,{signal,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
}
export const reviewApi={
 next:()=>request<{link_id:string|null}>('/api/v1/review-next'),
 preferences:()=>request<Preferences>('/api/v1/review-preferences'),
 consent:(semantic_enabled:boolean,expected_revision:number)=>post<Preferences>('review-preferences',
   {semantic_enabled,expected_revision,client_request_id:crypto.randomUUID()}),
 history:(linkId:string,offset:number)=>request<History>('/api/v1/links/'+encodeURIComponent(linkId)+'/history?offset='+offset),
 resume:(id:string)=>request<Resumed>('/api/v1/link-practices/'+encodeURIComponent(id)),
 start:(link_id:string,example_id:string|undefined,mode:Mode|'auto',client_request_id:string,group_item_id?:string,replace_practice_id?:string)=>
  post<Resumed>('link-practices',{link_id,example_id,mode,client_request_id,group_item_id,replace_practice_id}),
 prepare:(linkId:string,example_id:string|undefined,client_request_id:string)=>
  post<{ready:boolean}>('links/'+encodeURIComponent(linkId)+'/prepare',{example_id,client_request_id}),
 event:<T>(id:string,data:object,client_request_id:string)=>
  post<T>('link-practices/'+encodeURIComponent(id)+'/events',{...data,client_request_id}),
 show:(link_ids:string[],source:Source,client_request_id:string,signal?:AbortSignal)=>
  post('sense-exposures',{link_ids,source,client_request_id},signal),
};
export const practiceHref=(linkId:string,exampleId?:string)=>'#usage/'+linkId+(exampleId?'/'+exampleId:'');

