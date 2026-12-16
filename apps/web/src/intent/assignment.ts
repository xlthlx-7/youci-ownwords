import {useContext,useEffect,useRef,useState} from 'react';
import {ApiError} from '../api';
import {send} from '../learning/api';
import {normalizeScene,validScene} from '../learning/sceneCatalog';
import {IntentFeatures} from './features';
import type {Selection,Suggestion} from './api';

export type AssignmentDraft={
 reviewScene:string;intent:string;selection?:Selection;suggestion?:Suggestion;assistNote?:string;
};
type Result={suggestion?:Suggestion;intent_metrics?:{source:string}};
export type Focus={text:string;meaning:string};
export const scopeFor=(scene:string)=>!scene?'auto':normalizeScene(scene).includes(' / ')?'scene':'category';

export function fallbackNote(result?:Result){
 if(!result?.intent_metrics||result.suggestion)return '';
 switch(result.intent_metrics.source){
  case 'prefill':return '';
  case 'no_tokenizer':return '当前模型暂不支持自动归纳，可以手动选择情景。';
  case 'budget':return '这段内容较长，可以缩短后重试，或手动选择情景。';
  case 'ambiguous':return '这次想做的事还不明确，请补充细节或选择情景。';
  default:return '还没找到合适的情景，可以再试一次或手动选择。';
 }
}

export function suggestedDraft(scene:string,suggestion?:Suggestion):AssignmentDraft{
 const selection=suggestion?.cross_category?undefined:suggestion;
 return {suggestion,selection,reviewScene:selection?.scene||scene,intent:selection?.label||'',assistNote:''};
}

// Explicit retries and edits only. A render, a keystroke, and opening a
// saved expression must never send private material or incur a model call.
export function useAssignmentAssistant(
 configured:boolean, draft:AssignmentDraft, text:string, focus:Focus[],
 patch:(changes:Partial<AssignmentDraft>)=>void,
){
 const {confirm,assist}=useContext(IntentFeatures);
 const [pending,setPending]=useState(false);
 const [error,setError]=useState('');
 const lock=useRef(false);
 const active=useRef(true);
 const retry=useRef<{body:string;id:string}|null>(null);
 const enabled=confirm&&assist&&configured;
 const scene=validScene(draft.reviewScene)?normalizeScene(draft.reviewScene):'';
 const original=text.trim();
 const canRun=enabled&&!!original&&Array.from(original).length<=5000;
 const fingerprint=(items:Focus[],source=original)=>JSON.stringify([source,scene,items,draft.selection]);
 const key=fingerprint(focus);
 const latest=useRef(key);
 latest.current=key;
 useEffect(()=>{setError('')},[key]);
 useEffect(()=>{active.current=true;return ()=>{active.current=false}},[]);
 async function run(nextFocus:Focus[]=focus,source=original){
  if(lock.current||!enabled||!source.trim()||Array.from(source).length>5000)return;
  const requestKey=fingerprint(nextFocus,source);
  lock.current=true;setPending(true);setError('');
  const items=nextFocus.filter(f=>f.text.trim()&&f.meaning.trim()).slice(0,3).map(({text,meaning})=>({text,meaning}));
  const input={source:'custom',scene,original_text:source,intent_context:{scope:scopeFor(scene)},
   ...(items.length?{focus:items}:{})};
  const body=JSON.stringify(input);
  if(retry.current?.body!==body)retry.current={body,id:crypto.randomUUID()};
  try{
   const result=await send<Result>('/api/v1/ai/classify',{...input,client_request_id:retry.current.id});
   retry.current=null;
   if(!active.current||requestKey!==latest.current)return;
   if(!result.suggestion){setError(fallbackNote(result)||'暂时无法归纳，请手动选择情景。');return}
   patch(suggestedDraft(scene,result.suggestion));
  }catch(e){
   if(!(e instanceof ApiError)||!(e.status===0||e.code==='AI_IN_PROGRESS'))retry.current=null;
   if(active.current&&requestKey===latest.current)setError(e instanceof Error?e.message:'归纳失败，仍可手动选择。');
  }finally{
   lock.current=false;
   if(active.current)setPending(false);
  }
 }
 return {enabled,canRun,pending,error,run};
}
export type Assistant=ReturnType<typeof useAssignmentAssistant>;
