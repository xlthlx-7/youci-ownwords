import {request} from '../api';
import type {ExpressionInput} from '../api-types';

export type Order='ordered'|'random';
export type WordItem={step:'pending';id:string;text:string;meaning:string;question:string;position:number;skips:number};
type PracticeItem={step:'practice';id:string;link_id:string;example_id:string;practice_id:string|null;position:number;skips:number};
export type LearningBrief={
 id:string;bank_id:string;book:string;scene:string;order:Order;status:'active'|'completed'|'ended';
 group_size:number;revision:number;total:number;invalid:number;confirmed:number;processed:number;step:'pending'|'practice'|null;
};
export type LearningGroup=LearningBrief & {
 confirmation?:import('../intent/api').Receipt;
 draft_items:string[];current:WordItem|PracticeItem|null;remaining:number|null;next_size:number;successor_id:string|null;
 pending_first:number;spoken:number;all_skipped:boolean;
};
export type Start={bank_id?:string;scene?:string;order?:Order;previous_group_id?:string};
export type Save={expression:ExpressionInput;practice_now:boolean;client_request_id:string};
const path='/api/v1/learning/groups';
const url=(id:string)=>path+'/'+encodeURIComponent(id);
export const groupKey=(id:string)=>['learning','group',id];
export const learningPath=(id:string)=>'learn/group/'+encodeURIComponent(id);
export function send<T>(url:string,body:object){
 return request<T>(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
}
export const learningApi={
 start:(scope:Start,client_request_id:string)=>send<{group:LearningGroup|null}>(path,{...scope,client_request_id}),
 get:(id:string)=>request<LearningGroup>(url(id)),
 step:(g:LearningGroup,action:'skip'|'next',client_request_id:string)=>
  send<LearningGroup>(url(g.id)+'/step',{item_id:g.current!.id,revision:g.revision,action,client_request_id}),
 end:(g:LearningBrief,client_request_id:string)=>send<LearningGroup>(url(g.id)+'/end',{revision:g.revision,client_request_id}),
 confirm:(g:LearningGroup,save:Save)=>send<LearningGroup>(url(g.id)+'/confirm',{item_id:g.current!.id,revision:g.revision,...save}),
};
