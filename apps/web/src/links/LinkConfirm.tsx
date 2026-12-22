import type {ConfirmedLink,Expression} from '../api';
import type {Form} from '../editor';
import {parseForm,supportForForm} from '../editor';
import './LinkConfirm.css';

export interface Choice {
  previousExampleId?:string;
  basisGloss?:string;
  word:string; scene:string; gloss:string; intent:string; quote:string;
  sentence:number; occurrence:number;
}

const lines=(text:string)=>text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
// Batch rows are already aligned. A line break inside one row must not shift later quotes.
const englishRows=(form:Form & {sentences?:{en:string}[]})=>form.sentences?.map(row=>row.en.trim())??lines(form.en);
const words=(form:Form)=>[...new Set(lines(form.words.replace(/[,，]/g,'\n')))];
const scenes=(form:Form)=>[...new Set(form.scenes.map(s=>s.trim()).filter(Boolean))];

export function suggestion(form:Form, word:string, meaning:string):Choice {
  const sentences=englishRows(form);
  const support=supportForForm(form);
  const cue=support?.target_usages.find(u=>u.word.toLowerCase()===word.toLowerCase());
  const sentence=cue?.sentence_index??Math.max(0,sentences.findIndex(s=>s.toLowerCase().includes(word.toLowerCase())));
  const text=sentences[sentence]||'';
  const start=text.toLowerCase().indexOf(word.toLowerCase());
  const quote=cue?.quote??(start<0?'':text.slice(start,start+word.length));
  const chunk=support?.chunks.find(c=>c.sentence_index===sentence&&c.text.toLowerCase()===quote.toLowerCase());
  const bankGloss=word.toLowerCase()===form.bank_word?.toLowerCase()?meaning:'';
  const gloss=bankGloss||chunk?.meaning_zh||'';
  return {word,scene:scenes(form)[0]||'',gloss,...(gloss?{basisGloss:gloss}:{}),
    intent:/\p{Script=Han}/u.test(form.task)?form.task:'',quote,sentence,occurrence:0};
}

// DOM indices address UTF-16. Only convert at the API boundary, after slicing the exact quote.
export function positions(text:string, quote:string) {
  const starts:number[]=[];
  if(quote)for(let i=text.indexOf(quote);i>=0;i=text.indexOf(quote,i+1))starts.push(i);
  return starts;
}

export function confirmedLinks(form:Form, choices:Choice[]):ConfirmedLink[] {
  const sentences=englishRows(form);
  return choices.map((choice,index)=>{
    const {word,scene,gloss,intent,sentence,occurrence}=choice;
    const quote=choice.quote.trim(),text=sentences[sentence]||'';
    if(!words(form).includes(word)||!scenes(form).includes(scene)||!gloss.trim()||!intent.trim())
      throw new Error('请补全第 '+(index+1)+' 项用法的场景、语块、义项和情景。');
    const offset=positions(text,quote)[occurrence];
    if(offset===undefined)throw new Error('第 '+(index+1)+' 项引用已变化，请重新选择英文原文。');
    const start=Array.from(text.slice(0,offset)).length;
    return {word,scene,gloss_zh:gloss.trim(),intent_zh:intent.trim(),sentence_index:sentence,
      quote,start_char:start,end_char:start+Array.from(quote).length};
  });
}

export function withConfirmedLinks(form:Form, choices:Choice[], existing?:Expression){
  const input=parseForm(form);
  if(!choices.length)return input;
  // Match the server's first-unused identical bilingual sentence on reorder.
  const remaining=[...(existing?.sentences||[])];
  const units=input.sentences.map(s=>{
    const i=remaining.findIndex(old=>old.en===s.en&&old.zh===s.zh);
    return i<0?undefined:remaining.splice(i,1)[0].unit_id;
  });
  input.confirmed_links=confirmedLinks(form,choices).map(link=>({...link,unit_id:units[link.sentence_index]}));
  return input;
}

export function LinkConfirm({form,meaning,choices,disabled,onChange,grouped=false,autoClassify=false}:{
  form:Form;meaning:string;choices:Choice[];disabled:boolean;onChange:(next:Choice[])=>void;
  grouped?:boolean;autoClassify?:boolean;
}) {
  const sentences=englishRows(form),targets=words(form),options=scenes(form);
  const candidates=form.bank_word?[]:targets.filter(word=>!choices.some(c=>c.word===word))
    .slice(0,3).map(word=>suggestion(form,word,meaning)).filter(c=>c.quote);
  const add=()=>{
    const source=targets.find(w=>w.toLowerCase()===form.bank_word?.toLowerCase());
    const word=(!choices.length&&source)||targets.find(w=>!choices.some(c=>c.word===w))||targets[0];
    onChange([...choices,suggestion(form,word,meaning)]);
  };
  return <section className="link-confirm" aria-label="确认用法">
    <h3>{grouped?'这次练什么':'想在哪个场景用上它？'}</h3>
    <p className="muted small">{grouped?'同一情景最多选 3 个语块。保存笔记时可以暂不加入复习。':'每次最多选 3 项。相同场景、情景和义项共用一份进度。'}</p>
    {autoClassify&&<p className="muted small">选择语块时，AI 会根据这次表达归纳情景。</p>}
    {!targets.length&&<p className="small">请先填写要练的单词或短语。</p>}
    {!grouped&&!options.length&&<p className="small">请先在上方填写场景，或保存表达，暂不复习。</p>}
    {choices.length<3&&(grouped||options.length>0)&&candidates.length>0&&<div className="tags" aria-label="原文中的候选语块">
      {candidates.map(c=><button key={c.word} type="button" className="tag toggle" disabled={disabled}
        onClick={()=>onChange([...choices,c])}>＋ {c.quote}{c.gloss?' · '+c.gloss:''} · 第 {c.sentence+1} 句</button>)}
    </div>}
    {choices.map((choice,index)=>{
      const patch=(next:Partial<Choice>)=>onChange(choices.map((c,i)=>i===index?{...c,...next}:c));
      const text=sentences[choice.sentence]||'',quote=choice.quote.trim();
      const matches=positions(text,quote),start=matches[choice.occurrence];
      return <fieldset key={index} disabled={disabled}>
        <legend>用法 {index+1}</legend>
        {!grouped&&<><label>使用场景<select value={choice.scene} onChange={e=>patch({scene:e.target.value})}>
          {!options.includes(choice.scene)&&<option value={choice.scene}>请重新选择场景</option>}
          {options.map(s=><option key={s}>{s}</option>)}
        </select></label>
        <label>表达情景<input value={choice.intent} maxLength={300} onChange={e=>patch({intent:e.target.value})} placeholder="例如，分享下班后的放松方式"/></label></>}
        <div className="link-pair">
          <label>语块<select value={choice.word} onChange={e=>patch({basisGloss:undefined,...suggestion(form,e.target.value,meaning),intent:choice.intent,scene:choice.scene})}>
            {!targets.includes(choice.word)&&<option value={choice.word}>请重新选择语块</option>}
            {targets.map(w=><option key={w}>{w}</option>)}
          </select></label>
          <label>这个语块的意思<input value={choice.gloss} maxLength={200} onChange={e=>patch({gloss:e.target.value})} placeholder="例如，放松"/></label>
        </div>
        {(sentences.length>1||choice.sentence>=sentences.length)&&<label>所在句子<select value={choice.sentence} onChange={e=>patch({sentence:Number(e.target.value),occurrence:0})}>
          {choice.sentence>=sentences.length&&<option value={choice.sentence}>请重新选择句子</option>}
          {sentences.map((_,i)=><option key={i} value={i}>第 {i+1} 句</option>)}
        </select></label>}
        <label>英文原文片段<input value={choice.quote} maxLength={1000} onChange={e=>patch({quote:e.target.value,occurrence:0})} placeholder="填入句中实际使用的词形"/></label>
        {(matches.length>1||choice.occurrence>0)&&<label>引用位置<select value={choice.occurrence} onChange={e=>patch({occurrence:Number(e.target.value)})}>
          {start===undefined&&<option value={choice.occurrence}>请重新选择位置</option>}
          {matches.map((_,i)=><option key={i} value={i}>第 {i+1} 处</option>)}
        </select></label>}
        {start===undefined?<p className="small">在这句英文里没找到对应片段，请核对大小写与词形。</p>:
          <p lang="en" className="link-quote">{text.slice(0,start)}<mark>{quote}</mark>{text.slice(start+quote.length)}</p>}
        <button type="button" className="text-button" onClick={()=>onChange(choices.filter((_,i)=>i!==index))}>移除此项</button>
      </fieldset>;
    })}
    {choices.length<3&&<button type="button" disabled={disabled||!targets.length||(!grouped&&!options.length)||!sentences.length}
      className="text-button" onClick={add}>{choices.length?'再选一项':'选择要练的用法'}</button>}
  </section>;
}
