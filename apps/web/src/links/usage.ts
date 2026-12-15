import {createContext} from 'react';
import {request} from '../api';
import type {SavedLink} from '../api';

export const LinkMode=createContext(false);
export const states={pending:'待首练',active:'在练',paused:'已暂停',archived:'已归档'};
export type LinkState=keyof typeof states;
export interface Usage extends Pick<SavedLink,'scene'|'word'|'intent_zh'|'gloss_zh'|'status'|'due_on'> {
 id:string;revision:number;scene_id:string;word_id:string;sense_id:string;example_count:number;scene_removed?:boolean;
}
interface Example {example_id:string;unit_id:string;expression_id:string;title:string;memory_anchor:string;en:string;zh:string;quote:string}
export interface Scope {sense_id?:string;word_id?:string;scene_path?:string;direct?:'true';status?:LinkState}
export const linkApi={
 list:(scope:Scope,offset:number)=>request<{items:Usage[];total:number}>('/api/v1/links?'+
    new URLSearchParams({...scope,offset:String(offset),limit:'10'})),
 detail:(id:string,offset:number)=>request<Usage & {examples:Example[]}>('/api/v1/links/'+encodeURIComponent(id)+'?offset='+offset),
 change:(link:Usage)=>request('/api/v1/links/'+encodeURIComponent(link.id)+'/actions',{
   method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({client_request_id:crypto.randomUUID(),expected_revision:link.revision,
     action:link.status==='paused'?'resume':'pause'}),
 }),
};
