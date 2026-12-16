import type {Expression,ExpressionInput,SavedLink} from '../api';
import type {Form} from '../editor';
import {normalizeScene,pathKey,validScene} from '../learning/sceneCatalog';
import {positions,withConfirmedLinks} from '../links/LinkConfirm';
import type {Choice} from '../links/LinkConfirm';
import {suggestedDraft} from './assignment';
import type {AssignmentDraft} from './assignment';

export type EditableGroup={grouping:AssignmentDraft;choices:Choice[]};
export type Evidence='zh'|'en'|'original_text';

// A document may cover several purposes. Send just the selected sentences
// unless the user explicitly edits the unaligned original material.
export function selectedEvidence(form:Form,evidence:Evidence,choices:Choice[]){
 const source=form[evidence].trim();
 if(source&&evidence!=='original_text'&&choices.length){
  const lines=source.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
  const selected=[...new Set(choices.map(c=>c.sentence))].sort((a,b)=>a-b);
  if(selected.every(i=>lines[i]))return selected.map(i=>lines[i]).join('\n');
  return '';
 }
 return source||form.zh.trim()||form.original_text.trim()||form.en.trim();
}

// The saved offsets are Unicode code points. An occurrence picker in the DOM
// works in UTF-16, so reconstruct its exact index, even for repeated quotes.
function restoreChoice(item:SavedLink,expression:Expression):Choice{
 const line=expression.sentences[item.sentence_index]?.en||'';
 const start=Array.from(line).slice(0,item.start_char).join('').length;
 return {word:item.word,scene:item.scene,gloss:item.gloss_zh,basisGloss:item.gloss_zh,intent:item.intent_zh,quote:item.quote,
  sentence:item.sentence_index,occurrence:positions(line,item.quote).indexOf(start),previousExampleId:item.example_id};
}

export function existingGroups(expression?:Expression){
 const groups:EditableGroup[]=[];
 if(!expression)return groups;
 for(const item of expression.confirmed_links||[]){
  const ref=item.classification;
  if(!ref||!item.example_id)continue;
  let current=groups.find(g=>{
   const existing=g.grouping.selection?.classification;
   return existing?.mode==='reuse'&&existing.intent_id===ref.intent_id&&g.choices.length<3;
  });
  if(!current){
   const selection={scene:item.scene,label:item.intent_zh,classification:ref};
   current={grouping:{reviewScene:item.scene,intent:item.intent_zh,selection},choices:[]};
   groups.push(current);
  }
  current.choices.push(restoreChoice(item,expression));
 }
 return groups;
}

export function emptyGrouping(form:Form){
 return suggestedDraft(form.scenes[0]||'');
}

// Keep the editorial metadata independent of a draft suggestion. A bare
// material save must not attach an unconfirmed use or replace past evidence.
export function groupedInput(form:Form,choices:Choice[],group:AssignmentDraft,existing?:Expression):ExpressionInput{
 const selected=group.selection;
 if(!selected||!validScene(selected.scene)||selected.label!==group.intent||pathKey(selected.scene)!==pathKey(group.reviewScene))
  throw new Error('请先确认这次表达的情景。');
 if(!choices.length)throw new Error('请先选择一个要练的语块。');
 const scene=normalizeScene(selected.scene);
 const scenes=[scene,...form.scenes.filter(name=>pathKey(name)!==pathKey(scene))];
 if(scenes.length>10)throw new Error('最多保留 10 个场景，请先移除一个场景标签。');
 const links=choices.map(item=>({...item,scene,intent:selected.label}));
 const input=withConfirmedLinks({...form,scenes},links,existing);
 input.classification=selected.classification;
 const replaced=choices.flatMap(item=>item.previousExampleId?[item.previousExampleId]:[]);
 if(existing&&replaced.length)input.replace_example_ids=replaced;
 return input;
}
