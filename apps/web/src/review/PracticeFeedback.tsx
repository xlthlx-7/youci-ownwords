import {useContext,useState} from 'react';
import {ArchiveChoice} from './ArchiveChoice';
import {GroupsEnabled} from './groups';
import {VisibleTarget} from './VisibleTarget';
import type {Decision,Feedback,Mode} from './api';

const decisions:Record<Decision,string>={self_success:'我说清了',needs_practice:'还需练',alternative:'我换了说法',forgot:'没想起来',unsuitable:'问题不合适'};
const meanings:Record<string,string>={covered:'达意',partial:'部分达意',conflict:'与原意冲突',uncertain:'尚不确定',not_checked:'尚未核验',not_applicable:'回忆题不检查整句'};
const usage:Record<string,string>={used:'用法正确',absent:'未使用目标语块',matched:'识别到目标语块',incorrect:'用法需要调整',not_detected:'未识别到目标语块'};
export const titles:Record<Feedback['outcome'],string>={
 independent:'独立用出了这个语块',assisted:'借助提示说清了',recall_only:'想起了这个语块',prompted_recall:'提示后说出了语块',
 ask_alternative_reason:'意思说清了，你为什么这样说？',alternative:'这次主动换了说法',self_check:'请自己核对这次回答',
 check_intent:'这和你原本想说的意思一致吗？',verifying:'正在核对意思和用词…',withdrawn:'已撤回这次判定',
 unsuitable:'已标记问题不合适',needs_practice:'还需要练一练',self_success:'已记录自查结果',skipped:'已跳过',
 forgot:'这次没想起来',invalidated:'练习材料已变化',feedback_only:'本次仅作反馈',
};

function Schedule({result:r}:{result:Feedback}){
 if(r.archived)return <p role="status" className="review-date">已归档 · 不再安排复习</p>;
 if(r.revision===undefined)return <p className="muted small">本次练习不改变复习日期。</p>;
 return <div className="review-date" role="status">
  {r.pending_earlier&&<p>还有更早的回答正在核验，排期暂未确定。</p>}
  {r.outcome==='withdrawn'&&<p>纠正前　{r.previous_due_on||'尚未排期'}</p>}
  <strong>{r.outcome==='withdrawn'?'纠正后':'下次复习'}　{r.due_on||'尚未排期'}</strong>
  {r.reason==='under_12h'?<p>距上次不足 12 小时，连续次数保持不变。</p>:
   r.reason==='manual_review'?<p>已手动安排在 3 天后，不计独立使用。</p>:
   r.outcome==='withdrawn'?<p>已按有效记录重新计算。</p>:
   r.reason==='same_day'?<p>今天已有有效首答，本次补练不改变排期。</p>:
   r.reason==='early'?<p>提前练习不改变排期。</p>:
   r.settled?<p>连续独立使用 {r.independent_streak} 次</p>:<p>本次未计入排期。</p>}
  {r.can_archive&&<p>已在 30 天间隔后独立答对，符合归档条件。当前继续复习。</p>}
  {r.suggest_pause&&<p>连续两次换了说法，可以在表达库调整目标或暂停这项用法。</p>}
 </div>;
}

type Props={practiceId?:string;inGroup?:boolean;update?:(value:Feedback)=>void;linkId:string;result:Feedback;again:(mode:Mode)=>void;busy:boolean;decide:(action:string,choice?:Decision)=>void};
export function PracticeFeedback({linkId,result:r,again,busy,decide,practiceId,inGroup,update}:Props){
 const enabled=useContext(GroupsEnabled);
 const [confirm,setConfirm]=useState(false);
 const recalled=r.outcome==='recall_only'||r.outcome==='prompted_recall';
 const asking=r.outcome==='ask_alternative_reason';
 const waiting=r.outcome==='verifying';
 const self=r.outcome==='self_check';
 const hidden=asking||waiting;
 const check=r.outcome==='check_intent';
 const title=r.source==='uncertain'?'识别结果有待核对':r.source==='manual_correction'?'已按修改后的文字核对':titles[r.outcome];
 return <section className="paper link-feedback" aria-label="本次反馈">
  <h2 aria-live="polite">{title}</h2>
  {waiting&&<p>可以离开页面，稍后从用法的练习记录查看。</p>}
  {usage[r.chunk_result]&&!waiting&&r.outcome!=='withdrawn'&&<dl className="review-evidence">
   <div><dt>意思</dt><dd>{meanings[r.meaning_result]}</dd></div>
   <div><dt>用词</dt><dd>{usage[r.chunk_result]}</dd></div>
  </dl>}
  {r.quote&&!hidden&&<p className="english">“{r.quote}”</p>}
  {r.comment&&!hidden&&<p>{r.comment}</p>}
  {r.prompted&&r.outcome==='assisted'&&<p>这次看过提示，下次再试独立回答。</p>}
  {recalled&&<p>已经提取出语块，完整表达还需另练。</p>}
  {check&&<p>请核对原意和识别文字。如果识别有误，可撤回本次判定。</p>}
  {self&&<p>{r.unavailable_reason==='disabled'?<>语义核验未开启，可在<a href="#settings">设置</a>中开启。</>:
   r.unavailable_reason==='short'?'本次回答较短，无法核验整句。':
   ['AI_QUOTA_EXCEEDED','AI_SITE_BUDGET'].includes(r.unavailable_reason||'')?'AI 额度不足。':'未能可靠核验这次回答。'}自查只安排复查，不计独立使用。</p>}
  {!hidden&&r.target&&<><p className="english"><VisibleTarget ids={[linkId]} source="feedback"><strong>{r.target}</strong></VisibleTarget></p>
    <p className="muted small">你的原句</p><p className="english">{r.reference}</p></>}
  {!!r.actions?.length&&<div className="review-choices">{r.actions.map(choice=>
   <button key={choice} className="secondary" disabled={busy} onClick={()=>decide('respond',choice)}>{decisions[choice]}</button>)}</div>}
  {!hidden&&<Schedule result={r}/>}
  {enabled&&r.can_archive&&practiceId&&update&&<ArchiveChoice linkId={linkId} practiceId={practiceId} result={r} update={update}/>}
  {r.can_defer&&<button className="secondary" disabled={busy} onClick={()=>decide('manual_review')}>改为 3 天后复习</button>}
  {!hidden&&!inGroup&&!r.archived&&<div className="creation-actions">
   <button className="primary" disabled={busy} onClick={()=>again('guided')}>{recalled?'用它扩成一句话':'看语块再说一次'}</button>
   <button className="secondary" disabled={busy} onClick={()=>again('recall')}>再试一次回忆</button>
  </div>}
  {r.can_correct&&(confirm?<div className="review-choices">
   <p>撤回后会重新计算这项用法的排期。录音和原判定会保留。</p>
   <button disabled={busy} className="secondary" onClick={()=>{setConfirm(false);decide('correct')}}>确认撤回</button>
   <button disabled={busy} className="text-link" onClick={()=>setConfirm(false)}>取消</button>
  </div>:<button className="text-link" disabled={busy} onClick={()=>setConfirm(true)}>识别或判定有误</button>)}
 </section>;
}
