import type {LearningBrief} from '../learning/api';
import {createContext} from 'react';
import {request} from '../api';
import type {Feedback} from './api';

export const GroupsEnabled=createContext(false);
type Stock={remaining:number;pending:number;due:number;early:number;next_due_on:string|null};
export type StudyMode='new'|'review';
export type HomeScope={total?:number;covered?:number;unseen?:number;unresolved?:number;id:string;name:string;practiced:number;pending:number;due:number;next_due_on:string|null};
export type HomeData={learning_enabled?:boolean;learning?:LearningBrief|null;group_size:number;study_day:string;active:Progress|null;banks:HomeScope[];scenes:HomeScope[];
 recent:{id:string;title:string;scene:string|null;day:string}[]};
type Progress={intent_id?:string;direct_only?:boolean;mode?:StudyMode|'mixed';bank_id?:string|null;id:string;status:'active'|'completed'|'ended'|'expired';scene_id:string|null;scene:string;
 group_size:number;processed:number;spoken:number;total:number;invalid:number;study_day:string};
export type Summary=Stock&{group_size:number;active:Progress|null;scenes:{id:string;name:string}[]};
export type Item={id:string;link_id:string;example_id:string;practice_id:string|null;reason:'first'|'early'|'due'};
export type Group=Progress&Stock&{independent:number;current:Item|null;successor_id:string|null;next_size:number;
 items:{id:string;state:'spoken'|'forgot'|'pending';position:number;reason:Item['reason']}[]};
const base='/api/v1/review';
function send<T>(url:string,body:object,method='POST'){
 return request<T>(url,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
}
export const groupApi={
 home:()=>request<HomeData>(base+'/home'),
 filteredHome:(sceneId:string)=>request<HomeData>(base+'/home?scene_id='+encodeURIComponent(sceneId)),
 startHome:(scope:{bank_id:string;scene_id?:string}|{scene_id:string},mode:StudyMode,client_request_id:string)=>
  send<{group:Group|null}>(base+'/groups',{...scope,mode,client_request_id}),
 summary:(sceneId?:string)=>request<Summary>(base+'/summary'+(sceneId?'?scene_id='+encodeURIComponent(sceneId):'')),
 size:(group_size:number,client_request_id:string)=>send<{group_size:number}>(base+'/preferences',{group_size,client_request_id},'PUT'),
 start:(scene_id:string|null,previous_group_id:string|undefined,allow_early:boolean,client_request_id:string)=>
  send<{group:Group|null}>(base+'/groups',{scene_id,previous_group_id,allow_early,client_request_id}),
 get:(id:string)=>request<Group>(base+'/groups/'+encodeURIComponent(id)),
 end:(id:string,client_request_id:string)=>send<Group>(base+'/groups/'+encodeURIComponent(id)+'/end',{client_request_id}),
 archive:(linkId:string,practice_id:string,result:Feedback,client_request_id:string)=>
  send('/api/v1/links/'+encodeURIComponent(linkId)+'/actions',{action:'archive',expected_revision:result.revision,
    assessment_version:result.version,study_day:result.study_day,practice_id,client_request_id}),
};
