import {useContext,useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {useAccountStorage} from './account-context';
import {api,ApiError,sourceNames} from './api';
import type {Expression,Source} from './api';
import {blankForm,formFromExpression,parseForm,supportForForm} from './editor';
import type {Form} from './editor';
import {ErrorBox,PageTitle} from './UI';
import {LinkMode} from './links/usage';
import {LinkConfirm,withConfirmedLinks} from './links/LinkConfirm';
import type {Choice} from './links/LinkConfirm';
import {IntentFeatures} from './intent/features';
import {IntentControls} from './intent/IntentControls';
import {useAssignmentAssistant} from './intent/assignment';
import type {AssignmentDraft} from './intent/assignment';
import {emptyGrouping,existingGroups,groupedInput,selectedEvidence} from './intent/editorAssignment';
import type {Evidence} from './intent/editorAssignment';
import {displayScene} from './learning/sceneCatalog';

export function DraftEditor({id,source}:{id?:string;source:Source}){
 const query=useQuery({queryKey:['expression',id],queryFn:()=>api.read(id!),enabled:!!id});
 if(id&&query.isPending)return <p>正在读取材料……</p>;
 if(id&&query.error)return <ErrorBox error={query.error}/>;
 return <EditorForm existing={query.data} source={source}/>;
}

type Props={existing?:Expression;source:Source;initialForm?:Form;draftId?:string;onBack?:()=>void;onSaved?:()=>void;notes?:ReactNode};
type StoredDraft={
 form:Form;clientId:string;revision?:number;choices?:Choice[];grouping?:AssignmentDraft;
 evidence?:Evidence;groupIndex?:number;
};
const focusOf=(items:Choice[])=>items.map(c=>({text:c.word,meaning:c.gloss}));

export function EditorForm({existing,source,initialForm,draftId,onBack,onSaved,notes}:Props){
 const storage=useAccountStorage();
 const cache=useQueryClient();
 const linkMode=useContext(LinkMode);
 const features=useContext(IntentFeatures);
 const grouped=features.confirm&&linkMode;
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const draftKey=`ownwords:draft:${existing?.id||draftId||source}`;
 const groups=grouped?existingGroups(existing):[];
 const [initial]=useState<StoredDraft>(()=>{
  try{
   const saved=JSON.parse(storage.getItem(draftKey)||'null') as StoredDraft|null;
   if(saved?.form&&saved.clientId&&(!existing||saved.revision===existing.revision))return saved;
  }catch{/* An unreadable local draft cannot affect the original expression. */}
  return {form:existing?formFromExpression(existing):initialForm||blankForm(source),clientId:crypto.randomUUID()};
 });
 const [form,setForm]=useState(initial.form);
 const [groupIndex,setGroupIndex]=useState(initial.groupIndex??0);
 const preset=groups[groupIndex];
 const [grouping,setGrouping]=useState<AssignmentDraft>(initial.grouping||initial.form.grouping||preset?.grouping||emptyGrouping(form));
 const [choices,setChoices]=useState<Choice[]>(initial.choices?.length||initial.grouping?initial.choices||[]:preset?.choices||[]);
 const [evidence,setEvidence]=useState<Evidence>(initial.evidence||'zh');
 const [newScene,setNewScene]=useState('');
 const [error,setError]=useState<unknown>(null);
 const [draftNote,setDraftNote]=useState('');
 const savedRef=useRef(false);
 const startAfterSave=useRef(false);
 function patch(changes:Partial<AssignmentDraft>){
  setGrouping(current=>({...current,...changes}));
  setError(null);
 }
 const text=selectedEvidence(form,evidence,choices);
 const assistant=useAssignmentAssistant(!!system.data?.text_ai.configured,grouping,text,focusOf(choices),patch);
 const autoClassify=grouped&&assistant.canRun&&!choices.length&&!grouping.selection&&!grouping.suggestion&&!grouping.assistNote;
 useEffect(()=>{
  if(savedRef.current)return;
  try{
   storage.setItem(draftKey,JSON.stringify({form,choices,clientId:initial.clientId,revision:existing?.revision,
    ...(grouped?{grouping,groupIndex,evidence}:{})}));
   setDraftNote('草稿已保留，确认保存后生效。');
  }catch{setDraftNote('此设备无法保留草稿，请直接保存表达。')}
 },[form,choices,draftKey,initial.clientId,existing?.revision,storage,grouped,grouping,groupIndex,evidence]);

 const save=useMutation({mutationFn:(materialOnly:boolean)=>{
  if(!materialOnly&&choices.length&&!linkMode)throw new Error('暂时无法确认用法，请保存表达，暂不复习或稍后重试。');
  if(!materialOnly&&!grouped&&initial.grouping?.selection)throw new Error('情景确认暂未开放，已保留草稿。');
  const input=materialOnly?parseForm(form):grouped?groupedInput(form,choices,grouping,existing):withConfirmedLinks(form,choices,existing);
  if(materialOnly&&grouped){
   const selected=grouping.selection;
   const scene=selected?.scene||input.scenes[0];
   if(scene){
    if(!input.scenes.includes(scene))input.scenes.push(scene);
    input.notebook={scene,label:selected?.label,classification:selected?.classification,
     chunks:choices.filter(c=>c.quote&&c.gloss&&c.sentence>=0).map(c=>({text:c.word,meaning:c.gloss,quote:c.quote,sentence_index:c.sentence}))};
   }
  }
  return api.save(input,initial.clientId,existing);
 },onSuccess:async result=>{
  savedRef.current=true;
  try{storage.removeItem(draftKey)}catch{/* The server already has this expression. */}
  onSaved?.();
  await cache.invalidateQueries();
  location.hash=(startAfterSave.current?'train/':'expression/')+result.id;
 },onError:err=>{
  setError(err);
  if(err instanceof ApiError&&['SCENE_NOT_FOUND','INTENT_NOT_FOUND','SCENE_CHANGED','INTENT_STALE','INTENT_TERM_CONFLICT'].includes(err.code)){
   void cache.invalidateQueries({queryKey:['names','scenes']});
   void cache.invalidateQueries({queryKey:['scene-library']});
   setGrouping(emptyGrouping(form));
  }
 }});
 const busy=save.isPending||assistant.pending;
 function update<K extends keyof Form>(key:K,value:Form[K]){
  const next={...form,[key]:value};
  if(key==='original_text'||key==='en'||key==='zh')setEvidence(key);
  if(grouped&&['scenes','original_text','zh','en'].includes(key)){
   setGrouping(emptyGrouping(next));
  }
  setForm(next);setError(null);
 }
 function changeChoices(next:Choice[]){
  if(autoClassify&&next.length)void assistant.run(focusOf(next),selectedEvidence(form,evidence,next));
  // A new gloss is entered one character at a time. Only a previously
  // supplied sense can invalidate the evidence behind a recommendation.
  if(grouped&&next.length===choices.length&&next.some((item,i)=>item.word!==choices[i].word||
    item.sentence!==choices[i].sentence||
    (choices[i].basisGloss&&item.gloss!==choices[i].gloss))){
   setGrouping(emptyGrouping(form));
  }
  setChoices(next);setError(null);
 }
 function selectGroup(index:number){
  setGroupIndex(index);
  setGrouping(groups[index]?.grouping||emptyGrouping(form));
  setChoices(groups[index]?.choices||[]);
  setError(null);
 }
 function submit(materialOnly:boolean){
  if(busy)return;
  startAfterSave.current=!linkMode&&!materialOnly;
  setError(null);
  if(!materialOnly&&grouped&&!grouping.selection&&assistant.canRun&&!grouping.suggestion){
   void assistant.run();return;
  }
  save.mutate(materialOnly);
 }
 const toggleScene=(name:string)=>update('scenes',form.scenes.includes(name)?form.scenes.filter(s=>s!==name):[...form.scenes,name]);
 const sceneChoices=[...new Set([...form.scenes,...(grouped?[]:['求职面试','工作会议','留学交流'])])];
 const needsAI=grouped&&!grouping.selection&&assistant.canRun&&!grouping.suggestion;
 return <>
  <PageTitle onBack={onBack} backHref={existing?'#expression/'+existing.id:'#home'}
   backLabel={onBack?'返回补充内容':existing?'返回表达详情':'返回首页'}
   title={existing?'编辑我的表达':initialForm&&onBack?'确认表达':sourceNames[source]}
   description={existing?'修改表达或调整情景，保存后生效。':initialForm&&onBack?'核对双语表达和情景，保留你自己的说法。':'手动录入自己的中英材料。'}/>
  {notes}
  <form onSubmit={e=>{
   e.preventDefault();
   submit((e.nativeEvent as SubmitEvent).submitter?.dataset.action==='material');
  }}>
   <fieldset className="expression-fields" disabled={busy}>
    <div className="editor-columns">
     <div className="paper">
      <label htmlFor="title">材料标题</label>
      <input id="title" required maxLength={120} value={form.title} onChange={e=>update('title',e.target.value)} placeholder="例如 介绍我的项目经历"/>
      <div className="row field-heading">
       <label htmlFor="original">原始材料</label>
       <span className={Array.from(form.original_text).length>5000?'error-text small':'muted small'}>{Array.from(form.original_text).length} / 5000</span>
      </div>
      <textarea id="original" rows={3} value={form.original_text} onChange={e=>update('original_text',e.target.value)} placeholder="保留自己的经历、已有英文稿或中英混合内容。"/>
      <div className="section-heading compact"><h2>中英文练习材料</h2><span className="small muted">一行对应一句，空行忽略</span></div>
      <label htmlFor="english">英文表达</label>
      <textarea id="english" className="english-input" rows={3} required value={form.en} onChange={e=>update('en',e.target.value)} placeholder="Could we postpone our meeting?"/>
      <label htmlFor="chinese">中文对照</label>
      <textarea id="chinese" rows={3} required value={form.zh} onChange={e=>update('zh',e.target.value)} placeholder="能把会议推迟吗？"/>
      {linkMode&&<p className="muted small">修改中英正文后，请重新核对情景和原句中的语块。</p>}
      <details className="expression-extra">
       <summary>记忆锚点和表达任务（可选）</summary>
       <label htmlFor="memory-anchor">记忆锚点（可选）</label>
       <textarea id="memory-anchor" rows={2} maxLength={300} value={form.memory_anchor||''} onChange={e=>update('memory_anchor',e.target.value)}/>
       <label htmlFor="task">表达任务（可选）</label>
       <input id="task" maxLength={300} value={form.task} onChange={e=>update('task',e.target.value)} placeholder="例如 在面试中说明我的个人贡献"/>
      </details>
     </div>
     <aside className="detail-aside">
      {grouped&&<div className="panel">
       {groups.length>1&&<label>当前调整的用法
        <select aria-label="当前调整的用法" value={groupIndex} onChange={e=>selectGroup(Number(e.target.value))}>
         {groups.map((g,i)=><option key={i} value={i}>{displayScene(g.grouping.reviewScene)} · {g.grouping.intent} · {g.choices.map(c=>c.word).join('、')}</option>)}
        </select>
       </label>}
       <IntentControls draft={grouping} patch={patch} busy={busy} assistant={assistant}/>
       {choices.some(c=>c.previousExampleId)&&<p className="muted small">调整归类只影响本次选中的例句。其他表达和原有复习记录会保留。</p>}
      </div>}
      <div className="panel">
       <label htmlFor="words">关联词汇 / 词组</label>
       <textarea id="words" rows={2} value={form.words} onChange={e=>update('words',e.target.value)} placeholder="take ownership，work with"/>
       <p className="small muted">用逗号或换行分隔，短语内部保留空格。</p>
       {linkMode&&<LinkConfirm form={form} choices={choices} meaning="" grouped={grouped} autoClassify={autoClassify} disabled={busy} onChange={changeChoices}/>}
      </div>
      <details className="panel" open={!grouped||undefined}>
       <summary>场景和表达标签</summary>
       <p className="muted small">{grouped?'情景所属的场景会在确认用法时一并保存。还可以添加其他场景。':'用 / 分隔场景层级，最多两层。'}</p>
       <div className="tags">{sceneChoices.map(name=><button type="button" key={name}
        className={'tag toggle '+(form.scenes.includes(name)?'selected':'')} aria-pressed={form.scenes.includes(name)}
        onClick={()=>toggleScene(name)}>{name}</button>)}</div>
       <div className="input-action">
        <input aria-label="添加自定义场景" value={newScene} maxLength={40} onChange={e=>setNewScene(e.target.value)} placeholder="工作 / 项目讨论"/>
        <button className="secondary" type="button" onClick={()=>{
         const tag=newScene.trim();if(tag){if(!form.scenes.includes(tag))update('scenes',[...form.scenes,tag]);setNewScene('')}
        }}>添加</button>
       </div>
       <label htmlFor="expression-tags">表达标签</label>
       <textarea id="expression-tags" rows={2} value={form.tags||''} onChange={e=>update('tags',e.target.value)} placeholder="主动担责，解释原因，推进协作"/>
       <p className="small muted">用逗号或换行分隔，最多 10 个标签，可跨场景使用。</p>
      </details>
      <LearningCues support={supportForForm(form)}/>
     </aside>
    </div>
   </fieldset>
   {grouped&&<p className="muted small">暂不复习会保留已有进度。场景中缺少情景或语块时，AI 会根据双语原句整理。</p>}
   <div className="save-bar">
    <div><ErrorBox error={error}/><p className="small muted">{draftNote}</p></div>
    <div className="creation-actions">
     <button className="secondary" type={linkMode&&choices.length?'button':'submit'} data-action="material" disabled={busy}
      onClick={e=>{if(e.currentTarget.type==='button'&&e.currentTarget.form?.reportValidity())submit(true)}}>
      {linkMode?'保存表达，暂不复习':'只保存，稍后练习'}
     </button>
     <button className="primary" type="submit" disabled={busy||(linkMode&&!choices.length)}>
      {save.isPending?'正在保存……':assistant.pending?'正在归纳…':!linkMode?'保存并复习':needsAI?'先用 AI 归纳':'确认用法并保存'}
     </button>
    </div>
   </div>
  </form>
 </>;
}

function LearningCues({support}:{support:Expression['learning_support']}){if(!support)return null;return <section className="panel learning-cues"><h3>练习提示</h3><p className="english">{support.question_en}</p><h4>中文提纲</h4><ul>{support.outline_zh.map((x,i)=><li key={i}>{x}</li>)}</ul><h4>英文关键词</h4><p>{support.keywords_en.join(' · ')}</p><h4>表达分块</h4>{support.chunks.map((x,i)=><p key={i}><strong>{x.text}</strong><span className="muted"> · {x.meaning_zh}</span></p>)}{!!support.target_usages.length&&<><h4>目标词的实际用法</h4>{support.target_usages.map((x,i)=><p key={i}>{x.word}：<span className="english">{x.quote}</span></p>)}</>}</section>}
