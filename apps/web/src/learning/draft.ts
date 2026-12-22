import type {ChunkOption} from '../api-types';
import {displayScene,normalizeScene,validScene} from './sceneCatalog';
import {blankForm} from '../editor';
import {confirmedLinks,positions,suggestion,withConfirmedLinks} from '../links/LinkConfirm';
import type {Choice} from '../links/LinkConfirm';
import type {Proposal,WordChoice} from '../creation-state';
import {send} from './api';
import type {Save} from './api';
import type {Selection,Suggestion} from '../intent/api';
import {fallbackNote,scopeFor} from '../intent/assignment';

export type Sense={text:string;meaning:string;reason?:string;link_id?:string|null};
export type Hints={items:Sense[];next_offset:number|null};
export type Context={scene:string;preset?:Selection;target?:Sense;book?:string;bankId?:string;groupId?:string;itemId?:string;question?:string};
export type Draft={
 options?:ChunkOption[];pool?:Sense[];
 task?:string;selection?:Selection;suggestion?:Suggestion;assistNote?:string;editNumber?:number;pendingSave?:Save;
 context:Context;stage:'input'|'choose'|'confirm';scene:string;idea:string;intent:string;question:string;
 en:string;zh:string;focus:Sense[];quotes:Choice[];hints:Hints;anchor:string;followUp:string;
 saveKey:string;warnings:string[];reviewScene:string;
};
export const draftPrefix='ownwords:learning:v1:';
export const draftRoute=(key:string)=>'learn/draft/'+encodeURIComponent(key);
export const emptyHints:Hints={items:[],next_offset:null};
export function initialDraft(context:Context):Draft{
 return {context,stage:'input',scene:context.scene,selection:context.preset,idea:'',intent:context.preset?.label||'',question:context.question||'',en:'',zh:'',
  focus:context.target?[context.target]:[],quotes:[],hints:emptyHints,anchor:'',followUp:'',warnings:[],
  saveKey:crypto.randomUUID(),reviewScene:''};
}
export const sameSense=(a:Sense,b:Sense)=>a.text.trim().toLowerCase()===b.text.trim().toLowerCase()&&a.meaning.trim()===b.meaning.trim();
export const keyFor=(s:Sense)=>JSON.stringify([s.text,s.meaning]);
export function localQuestion(target:Sense,scene:string,index=0){
 const place=scene==='工作'?'工作中，':displayScene(scene)==='旅行'?'旅行时，':scene==='日常'?'平时，':scene?'在「'+scene+'」里，':'';
 if(index===0&&target.meaning==='推迟'){
  return place+'你最近想推迟什么安排？';
 }
 const stem=['你最近什么时候想说「'+target.meaning+'」？','跟谁聊起这件事时，你会用到 '+target.text+'？','想想「'+target.meaning+'」，当时发生了什么？'];
 return place+stem[index%stem.length];
}
export function suggestions(scene:string,text:string,offset=0){
 return send<Hints>('/api/v1/learning/suggestions',{scene,text,offset});
}
export async function moreIdeas(d:Draft){
 const avoid=[...new Set([...d.focus,...d.hints.items].map(t=>t.text))];
 const result=await send<{words:WordChoice[]}>('/api/v1/ai/suggest',{scene:d.scene,original_text:d.idea,source:'scene',avoid,client_request_id:crypto.randomUUID()});
 return result.words.map(w=>({text:w.text,meaning:w.meaning_zh,reason:w.reason_zh}));
}
export function compose(d:Draft,question:string,assist=false){
 const preset=d.selection?.classification.mode==='reuse'?d.selection.classification:undefined;
 const selected=preset&&d.selection?.scene===d.scene?{...preset,remember_alias:undefined}:undefined;
 return send<Proposal>('/api/v1/ai/generate',{
  client_request_id:crypto.randomUUID(),source:d.context.target?'word':'scene',scene:d.scene,
  original_text:d.idea,task:d.idea.trim().slice(0,300),target:d.focus[0]?.text||'',length:'paragraph',short_story:true,
  focus:d.focus.map(({text,meaning})=>({text,meaning})),
  ...(assist?{intent_context:{scope:selected?'scene':scopeFor(d.scene),
   ...(selected?{selected}:{})}}:{}),
  messages:[{role:'assistant',content:question.slice(0,500)},{role:'user',content:d.idea.trim()}],
 });
}

function form(d:Draft){
 return {...blankForm(d.context.target?'word':'scene'),title:(d.task||d.intent||d.idea||d.zh).trim().slice(0,120),
  task:d.task??d.intent,original_text:d.idea,scenes:[normalizeScene(d.reviewScene)],words:d.focus.map(t=>t.text).join('\n'),
  en:d.en,zh:d.zh,memory_anchor:d.anchor};
}
export function quotesFor(d:Draft,recalculate=false){
 const base=form(d);
 const lines=base.en.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 return d.focus.map(target=>{
  const choice=suggestion(base,target.text,target.meaning);
  const hint=d.options?.find(c=>sameSense(c,target));
  const saved=d.quotes.find(q=>q.word===target.text&&q.gloss===target.meaning)??
   (hint?{...choice,sentence:hint.sentence_index,quote:hint.quote,occurrence:0}:undefined);
  const sentence=lines[saved?.sentence??0]||'';
  const matched=saved&&(!recalculate||positions(sentence,saved.quote)[saved.occurrence]!==undefined);
  const result={...(matched?saved:choice),gloss:target.meaning,intent:d.intent,scene:base.scenes[0]};
  if(d.task!==undefined&&recalculate&&result.quote){
   // An edit can move the intended evidence, even if a different occurrence still matches.
   const hits=lines.map(line=>positions(line,result.quote).length);
   if(hits.filter(Boolean).length>1)result.sentence=-1;
   result.occurrence=hits[result.sentence]>1?-1:0;
  }
  return result;
 });
}
export function reviewDraft(d:Draft,proposal?:Proposal,classified=false){
 const m=proposal?.material;
 if(m){
  const options=[...(proposal?.focus_quotes||[]),...(proposal?.recommendations||[])];
  const extra=(proposal?.recommendations||[]).map(({text,meaning})=>({text,meaning}));
  const pool=[...d.focus,...extra].slice(0,3);
  d={...d,options,pool,quotes:[],focus:d.focus.length?d.focus:pool.slice(0,1)};
 }
 const suggested=m?.scenes.map(normalizeScene).find(s=>!d.scene||s===d.scene||s.startsWith(d.scene+' / '));
 const useIntent=classified;
 const suggestion=useIntent?proposal?.suggestion:undefined;
 const selection=useIntent?(d.selection??(suggestion?.cross_category?undefined:suggestion)):undefined;
 const task=(m?.task||d.idea.trim()).slice(0,300);
 const draft={...d,stage:'confirm' as const,reviewScene:selection?.scene||suggested||d.reviewScene||d.scene,
  selection,suggestion,assistNote:useIntent&&!selection?fallbackNote(proposal):'',task:classified?task:undefined,
  intent:useIntent?(selection?.label??d.intent):m?.task||d.intent||task,en:m?.sentences.map(s=>s.en).join('\n')??d.en,
  zh:m?.sentences.map(s=>s.zh).join('\n')??(d.zh||(/\p{Script=Han}/u.test(d.idea)?d.idea.replace(/\s*\n\s*/g,' '):'')),
  warnings:proposal?.warnings||[],anchor:m?.memory_anchor||'',followUp:''};
 return {...draft,quotes:quotesFor(draft,true)};
}
export function saveMaterial(d:Draft,only=false,classified=false){
 const scene=d.reviewScene.trim();
 if(!validScene(scene))throw new Error('请填写这句话的实际场景。');
 if(classified&&!only){
  if(!d.selection||d.selection.label!==d.intent||normalizeScene(d.selection.scene)!==normalizeScene(scene))
   throw new Error('请先确认这次表达的情景。');
 }
 const quotes=only?[]:quotesFor(d);
 if(quotes.some(q=>q.sentence<0||q.occurrence<0))throw new Error('同一个语块出现多次，请选择要练习的那一处。');
 const result=withConfirmedLinks(form(d),quotes);
 if(!only&&d.options?.length){
  result.optional_chunks=d.options.filter(o=>!d.focus.some(f=>sameSense(f,o))&&result.sentences[o.sentence_index]?.en.includes(o.quote));
 }
 if(only){
  result.words=[];
  if(classified){
   const selected=d.selection&&normalizeScene(d.selection.scene)===normalizeScene(scene)&&d.selection.label===d.intent?d.selection:undefined;
   const chunks=quotesFor(d,true).filter(q=>q.sentence>=0&&q.quote&&q.gloss&&q.occurrence>=0)
    .map(q=>({text:q.word,meaning:q.gloss,quote:q.quote,sentence_index:q.sentence}));
   for(const c of d.options||[])if(!chunks.some(q=>sameSense(q,c)))chunks.push(c);
   result.notebook={scene:normalizeScene(scene),label:selected?.label,classification:selected?.classification,chunks:chunks.slice(0,3)};
  }
 }
 else if(classified&&d.selection)result.classification=d.selection.classification;
 if(d.context.target&&!result.confirmed_links?.length)throw new Error('请确认本词在原句中的用法。');
 return result;
}
export function highlights(d:Draft){
 const lines=d.en.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 const spans=d.quotes.flatMap(q=>{
  try{return confirmedLinks(form(d),[{...q,intent:'预览',scene:normalizeScene(d.reviewScene)||'预览'}])}
  catch{return []}
 });
 return lines.map((line,i)=>{
  const chars=Array.from(line),parts:{text:string;marked:boolean}[]=[];
  chars.forEach((char,offset)=>{
   const marked=spans.some(s=>s.sentence_index===i&&s.start_char<=offset&&offset<s.end_char);
   if(parts.at(-1)?.marked===marked)parts[parts.length-1].text+=char;else parts.push({text:char,marked});
  });
  return parts;
 });
}
