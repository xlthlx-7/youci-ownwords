import {TrainingEnabled,VisibleTarget} from '../review/VisibleTarget';
import {UsageHistory} from '../review/UsageHistory';
import {practiceHref} from '../review/api';
import {useContext,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import {refreshMaterialViews} from '../expression-cache';
import {linkApi,states} from './usage';
import type {LinkState,Scope,Usage} from './usage';
import './UsageList.css';

function Pages({page,total,onChange}:{page:number;total:number;onChange:(page:number)=>void}){
 if(total<=10&&!page)return null;
 return <div className="usage-pages"><button type="button" disabled={!page} onClick={()=>onChange(page-1)}>上一页</button>
  <span>{page+1} / {Math.max(1,Math.ceil(total/10))}</span>
  <button type="button" disabled={(page+1)*10>=total} onClick={()=>onChange(page+1)}>下一页</button></div>;
}

function UsageRow({link,fromWord,showGloss}:{link:Usage;fromWord:boolean;showGloss:boolean}){
 const cache=useQueryClient();
 const [open,setOpen]=useState(false),[page,setPage]=useState(0);
 const detail=useQuery({queryKey:['links','detail',link.id,page],queryFn:()=>linkApi.detail(link.id,page*10),enabled:open});
 const change=useMutation({mutationFn:()=>linkApi.change(link),onSettled:()=>refreshMaterialViews(cache)});
 const canPractice=useContext(TrainingEnabled)&&['pending','active'].includes(link.status);
 const paused=link.status==='paused';
 const removed=link.scene_removed||detail.data?.scene_removed;
 return <li>
  {showGloss&&<h4><VisibleTarget ids={[link.id]} source="detail">{link.word}</VisibleTarget> · {link.gloss_zh}</h4>}
  <button type="button" className="usage-row" aria-expanded={open} onClick={()=>setOpen(!open)}>
   <span><strong>{fromWord?link.scene:<VisibleTarget ids={[link.id]} source="detail">{link.word}</VisibleTarget>}</strong>{!fromWord&&' · '+link.gloss_zh}{!fromWord&&(paused||link.status==='archived')&&' · '+link.scene}
    <small>{link.intent_zh}</small></span>
   <span>{removed?'场景已删除':states[link.status]}<small>{link.example_count} 条例句 {open?'⌃':'⌄'}</small></span>
  </button>
  {open&&<div className="usage-content">
   {(!removed||!fromWord)&&<a className="text-link" href={fromWord?'#library/scenes/'+link.scene_id:'#library/words/'+link.word_id}>
    {fromWord?'查看场景 · '+link.scene:'查看语块 · '+link.word}</a>}
   {removed&&<p className="small">原场景已删除，历史成绩保留。这条用法不再参加复习。</p>}
   {!removed&&link.due_on&&<p>下次复习　{link.due_on}{paused?'（暂停中）':''}</p>}
   {detail.isPending&&<p role="status">正在读取例句…</p>}
   <ErrorBox error={detail.error||change.error}/>
   {detail.data?.examples.map((example,i)=><article key={example.unit_id+'-'+i}>
    <p className="english"><VisibleTarget ids={[link.id]} source="sentence">{example.en}</VisibleTarget></p><p>{example.zh}</p>
    {example.memory_anchor&&<p className="small muted">记忆锚点 · {example.memory_anchor}</p>}
    <a className="text-link" href={'#expression/'+example.expression_id}>查看原材料</a>
    {canPractice&&<a className="text-link" href={practiceHref(link.id,example.example_id)}>练用法</a>}
    <a className="text-link" href={'#train/'+example.expression_id+'/'+example.unit_id}>练原句</a>
   </article>)}
   <Pages page={page} total={link.example_count} onChange={setPage}/>
   {(canPractice||link.status==='archived'||paused)&&<UsageHistory linkId={link.id} readOnly={removed}/>}
   {!removed&&paused&&!link.example_count&&<p className="small">暂无有效例句。请在表达中补充同一场景、情景和义项的例句后恢复。</p>}
   {!removed&&link.status!=='archived'&&<button type="button" className="text-button" disabled={change.isPending||(paused&&!link.example_count)}
     onClick={()=>change.mutate()}>{paused?'恢复用法':'暂停用法'}</button>}
  </div>}
 </li>;
}

export function UsageList({scope}:{scope:Scope}){
 const [page,setPage]=useState(0),[state,setState]=useState<LinkState|''>(scope.status||'');
 const filter=state?{...scope,status:state}:scope;
 const query=useQuery({queryKey:['links','list',filter,page],queryFn:()=>linkApi.list(filter,page*10)});
 return <section className="usage-list">
  <div className="usage-heading"><h3>{scope.word_id?'关联场景':'我能用的语块'}{query.data?' · '+query.data.total:''}</h3>
   {!scope.status&&<select aria-label="用法状态" value={state} onChange={e=>{setPage(0);setState(e.target.value as LinkState|'')}}>
    <option value="">未归档</option>
    {Object.entries(states).map(([id,label])=><option key={id} value={id}>{label}</option>)}
   </select>}
  </div>
  <ErrorBox error={query.error}/>
  {query.isPending&&<p role="status">正在读取用法…</p>}
  {query.data&&!query.data.total&&<p className="muted small">{state?'暂无匹配用法':'还没有确认用法。可以从已有表达中挑选一句。'}</p>}
  <ul>{query.data?.items.map((link,i,items)=><UsageRow key={link.id} link={link} fromWord={!!scope.word_id}
    showGloss={!!scope.word_id&&items[i-1]?.sense_id!==link.sense_id}/>)}</ul>
  <Pages page={page} total={query.data?.total||0} onChange={setPage}/>
 </section>;
}
