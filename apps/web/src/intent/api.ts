import {request} from '../api';
import {send} from '../learning/api';
import type {Group} from '../review/groups';

export {IntentFeatures} from './features';
export type Reference={mode:'reuse';intent_id:string;scene_id:string;scene_version:string;ref_version:string;matched_alias?:string;remember_alias?:string};
export type Assignment=Reference|{mode:'create';scene_id?:string;scene_version?:string};
export type Selection={scene:string;label:string;classification:Assignment};
export type Suggestion=Selection&{why:string;cross_category:boolean};
export type Receipt={scene_id:string;intent_id:string;items:{link_id:string;created:boolean;status:Use['status'];example_id:string;added:boolean}[]};
export type Counts={expressions:number;intents:number;senses:number;links:number;pending:number;due:number;saved:number;next_due_on:string|null};
export type SceneInfo={id:string;name:string;display_name:string;scene_version:string};
export type Category={virtual?:boolean;path?:string;color?:number|null;id:string;name:string;counts:Counts};
export type SceneItem={id:string;name:string;display_name:string;direct:boolean;counts:Counts};
export type Intent={pinned?:boolean;id:string;label:string;classification:Reference};
export type Use={link_id:string;sense_id:string;intent_id:string;text:string;gloss_zh:string;status:'pending'|'active'|'archived'|'paused';revision:number;due_on:string|null};
export type Citation={link_id:string;start_char:number;end_char:number};
export type Example={citations?:Citation[];expression_id:string;example_id:string;link_id:string;unit_id:string;original_text:string;title:string;en:string;zh:string;quote:string;start_char:number;end_char:number};
export type Usage=Use&{example:Example;example_count:number};
export type Card=Intent&{excerpt?:string;updated_at?:string;counts:Counts;preview:{text:string;sense_id:string;link_id:string|null}[]};
type Match={kind:'scene'|'intent'|'sense'|'expression';scene_id:string|null;id:string;display_name:string;field:string;title:string;snippet:string;intent?:string;intent_id?:string;link_id?:string;link_ids?:string[];gloss_zh?:string};
export type Phrase={id:string;eid:string;revision:number;text:string;gloss_zh:string;en:string;zh:string;quote:string;
 start_char:number;citations:Citation[];link_id:string|null;status:Use['status']|null};
export type Page<T>={items:T[];next_cursor:string|null};
export type Overview=Page<SceneItem>&{organization?:{waiting:number;done:number;failed:number;configured:boolean};active?:ActiveScope|null;pins?:{id:string;label:string;scene_id:string;path:string}[];scene_count:number;categories:Category[];selected:Category|null;unclassified:number;study_day:string};
export type ActiveScope={id:string;scene_id:string|null;intent_id:string|null;bank_id:string|null;mode:string;direct_only:boolean};
type Detail<T>=Page<T>&{active:ActiveScope|null;scene:SceneInfo;counts:Counts;study_day:string};
const base='/api/v1/scene-library';
const part=encodeURIComponent;
const url=(sid:string)=>base+'/scenes/'+part(sid);
const query=(cursor?:string,category?:string)=>{
 const search=new URLSearchParams();
 if(category)search.set('category_id',category);
 if(cursor)search.set('cursor',cursor);
 return search.size?'?'+search.toString():'';
};
export type NoteChange={action:'pin';pinned:boolean}|{action:'rename';label:string}|{action:'move';scene_id:string;scene_version:string};
export type SearchScope={category?:string;scene_id?:string;kind?:'sense'};
export const libraryApi={
 changeNote:(sid:string,intent:Intent,change:NoteChange)=>request<{scene_id:string;id:string;pinned:boolean}>(
  url(sid)+'/intents/'+part(intent.id),{method:'PATCH',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({...change,ref_version:intent.classification.ref_version})}),
 removal:(sid:string)=>request<{name:string;expressions:number;unclassified:number;version:string}>('/api/v1/scenes/'+part(sid)+'/removal'),
 removeScene:(sid:string,version:string)=>request<{removed:string;expressions:number}>(
  '/api/v1/scenes/'+part(sid)+'?expected_version='+part(version),{method:'DELETE'}),
 overview:(category?:string,cursor?:string)=>request<Overview>(base+'/overview?folders=true&'+query(cursor,category).slice(1)),
 scene:(sid:string,cursor?:string)=>request<Detail<Card>>(url(sid)+query(cursor)),
 intent:(sid:string,iid:string,cursor?:string)=>request<Detail<Usage>&{intent:Intent;has_phrases?:boolean}>(url(sid)+'/intents/'+part(iid)+query(cursor)),
 unfiled:(sid:string,cursor?:string)=>request<Page<{id:string;title:string;state?:string|null}>&{configured:boolean}>(url(sid)+'/unfiled'+query(cursor)),
 organize:(sid:string,eid:string)=>send(url(sid)+'/organize/'+part(eid),{}),
 phrases:(sid:string,iid:string,cursor?:string)=>request<Page<Phrase>>(url(sid)+'/intents/'+part(iid)+'/phrases'+query(cursor)),
 enroll:(item:Phrase,note:Intent)=>send<{created:number}>(base+'/phrases/'+part(item.id)+'/enroll',{
  client_request_id:crypto.randomUUID(),expected_revision:item.revision,intent_id:note.id,ref_version:note.classification.ref_version}),
 examples:(lid:string,cursor?:string)=>request<Page<Example>>(base+'/links/'+part(lid)+'/examples'+query(cursor)),
 search:(q:string,cursor?:string,scope?:SearchScope)=>send<Page<Match>>(base+'/search',{q,cursor,folders:true,...scope}),
 choices:(scene_id:string,q='',cursor?:string)=>send<Page<Intent&{aliases:string[]}>&{scene:SceneInfo}>(base+'/choices',{scene_id,q,cursor}),
 start:(scene_id:string,intent_id:string|undefined,direct:boolean,client_request_id:string)=>
  send<{group:Group|null}>('/api/v1/review/groups',{scene_id,mode:intent_id?'mixed':'review',intent_id,direct_only:direct||undefined,client_request_id}),
};
export const sceneHref=(sid:string)=>'#library/scene/'+part(sid);
export const intentHref=(sid:string,iid:string)=>'#library/intent/'+part(sid)+'/'+part(iid);
export const categoryHref=(sid:string)=>'#library/category/'+part(sid);
export const learnHref=(scene='')=>'#learn/scene'+(scene?'/'+part(scene):'');
