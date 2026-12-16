import type { Expression, ExpressionInput, Source, LearningSupport } from './api';
export interface Form {grouping?:import('./intent/assignment').AssignmentDraft;title:string; source:Source; memory_anchor?:string;word_bank_id?:string;bank_word?:string; task:string; original_text:string; scenes:string[]; tags?:string; words:string; en:string; zh:string; learning_support?:LearningSupport|null; support_basis?:string}
export const blankForm=(source:Source='custom'):Form=>({title:'',source,task:'',original_text:'',scenes:[],tags:'',words:'',en:'',zh:''});
export function formFromExpression(e:Expression):Form {return {memory_anchor:e.memory_anchor||'',word_bank_id:e.word_bank_id||'',bank_word:e.bank_word||'',title:e.title,source:e.source,task:e.task,original_text:e.original_text,tags:(e.tags||[]).map(t=>t.name).join('，'),scenes:e.scenes.map(s=>s.name),words:e.words.map(w=>w.text).join('，'),en:e.sentences.map(s=>s.en).join('\n'),zh:e.sentences.map(s=>s.zh).join('\n'),learning_support:e.learning_support,support_basis:JSON.stringify(e.sentences.map(s=>({en:s.en,zh:s.zh})))}}
export function supportForForm(form:Form):LearningSupport|null {
  const en=form.en.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),zh=form.zh.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
  if(!form.learning_support||JSON.stringify(en.map((text,i)=>({en:text,zh:zh[i]})))!==form.support_basis)return null;
  const words=new Set(form.words.split(/[,，\n]/).map(w=>w.trim().toLocaleLowerCase()));
  return {...form.learning_support,target_usages:form.learning_support.target_usages.filter(u=>words.has(u.word.toLocaleLowerCase()))};
}
export function parseForm(form:Form):ExpressionInput {
  const en=form.en.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),zh=form.zh.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
  if(!form.title.trim())throw new Error('请给这份材料起一个标题。');
  if(Array.from(form.original_text).length>5000)throw new Error('原始材料请控制在 5000 字符以内。');
  if(!en.length||!zh.length)throw new Error('请填写英文和中文对照；可以返回上一步使用 AI 补齐。');
  if(en.length!==zh.length)throw new Error(`中英文行数不一致（${en.length} / ${zh.length}），请一行对应一句。`);
  if(en.length>100)throw new Error('每份材料最多 100 个对照单位。');
  const tags=(form.tags||'').split(/[,，\n]/).map(t=>t.trim()).filter(Boolean);
  if(tags.length>10||tags.some(t=>Array.from(t).length>30))throw new Error('表达标签最多10个，每个不超过30字符。');
  const unique=(items:string[])=>{const seen=new Set<string>();return items.filter(x=>{const key=x.toLocaleLowerCase();if(seen.has(key))return false;seen.add(key);return true})};
  return {memory_anchor:form.memory_anchor||'',word_bank_id:form.word_bank_id||'',bank_word:form.bank_word||'',title:form.title.trim(),source:form.source,task:form.task.trim(),original_text:form.original_text.trim(),scenes:unique(form.scenes.map(s=>s.trim()).filter(Boolean)),tags:unique((form.tags||'').split(/[,，\n]/).map(t=>t.trim()).filter(Boolean)),words:unique(form.words.split(/[,，\n]/).map(w=>w.trim()).filter(Boolean)),sentences:en.map((text,i)=>({en:text,zh:zh[i]})),learning_support:supportForForm(form)};
}
