import {useEffect,useRef,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {Art} from '../home/HomeSheet';
import {Icon} from '../Icon';
import '../learning/LearningSession.css';
import {PageTitle,ErrorBox} from '../UI';
import {LinkPractice} from './LinkPractice';
import {EndGroup,StartControls} from './GroupControls';
import {groupApi} from './groups';
import type {Group,Item} from './groups';

export function GroupView({id,modern=false}:{id:string;modern?:boolean}){
 const query=useQuery({queryKey:['review','group',id],queryFn:()=>groupApi.get(id),refetchOnWindowFocus:true,retry:false});
 const g=query.data;
 // Keep the just-answered prompt in place until the learner has read their feedback.
 const [presented,setPresented]=useState<Item|null>(null);
 const [round,setRound]=useState(0);
 const [busy,setBusy]=useState(false);
 const [reading,setReading]=useState(false);
 const heading=useRef<HTMLHeadingElement>(null);
 const valid=presented&&g?.items.some(row=>row.id===presented.id);
 const item=valid?presented:g?.current;
 useEffect(()=>{
  if(!valid&&g?.current)setPresented(g.current);
 },[valid,g?.current]);
 async function next(){
  const latest=await query.refetch();
  setBusy(false);setReading(false);
  if(latest.error)return;
  setPresented(latest.data?.current||null);
  setRound(x=>x+1);
  heading.current?.focus();
  window.scrollTo(0,0);
 }
 const leave=()=>{window.location.hash='home'};
 const title=g?.mode==='new'?'待首练':g?.bank_id?'词汇复习':'场景复习';
 return <div className={modern?'lesson-page review-session':undefined}>
  {modern?<header className="lesson-nav">
   <button aria-label="返回首页" onClick={leave}><Icon name="back"/></button>
   <h1>{title}</h1><span>{g&&g.total>0&&Math.min(g.total,g.processed+(reading?0:1))+' / '+g.total}</span>
  </header>:<PageTitle title={g?.mode==='new'?'用法新学':'用法复习'} backHref="#home" backLabel="返回首页"/>}
  <div className="single-practice group-view">
   <ErrorBox error={query.error}/>
   {query.isError&&<button className="text-link" onClick={next}>重新读取本组</button>}
   {query.isPending&&<p role="status">正在恢复本组…</p>}
   {g&&<>
    <section className="paper group-progress">
     {modern&&g.total>0&&<div className="lesson-steps" aria-hidden="true">
      {Array.from({length:g.total},(_,i)=><i key={i} className={i<g.processed?'done':i===g.processed?'current':''}/>)}
     </div>}
     <h2 tabIndex={-1} ref={heading}>{g.scene}</h2>
     <p aria-live="polite">本组已处理 {g.processed}/{g.total} · 开口 {g.spoken} 项</p>
     {!modern&&<progress aria-label="本组已处理" max={g.total||1} value={g.processed}/>}
     {!!g.invalid&&<p className="muted small">已移除 {g.invalid} 项失效用法，本组不补题。</p>}
     {g.status==='completed'&&item&&!reading&&<button className="text-link" disabled={busy} onClick={next}>同步本组结果</button>}
     {g.status==='active'&&<div className="group-tools">
      <button className="text-link" disabled={busy||query.isFetching} onClick={next}>同步本组进度</button>
      {!busy&&<EndGroup id={id} done={false} onEnd={leave}/>}
     </div>}
    </section>
    {g.status==='expired'||g.status==='ended'?<section className="paper">
     <p>{g.status==='expired'?'已进入新的学习日，请重新开始复习。':'本组已结束。'}</p>
     <a href="#home" className="text-link">返回首页</a>
    </section>:item?<div>
     {item.reason==='early'&&<p className="muted">提前练习 · 本次不改变复习日期</p>}
     <LinkPractice key={item.id+':'+round} linkId={item.link_id} exampleId={item.example_id} practiceId={item.practice_id||undefined}
       group={{modern,itemId:item.id,next,busy:setBusy,refresh:()=>{setReading(true);void query.refetch()},last:g.status==='completed'}}/>
    </div>:<GroupEnd group={g} leave={leave} modern={modern}/>}
   </>}
  </div>
 </div>;
}

function GroupEnd({group:g,leave,modern}:{group:Group;leave:()=>void;modern:boolean}){
 return <section className="paper group-entry" aria-label="本组结果">
  {modern&&<Art name="call"/>}
  <h2>{g.total?'本组完成':'本组已无可练用法'}</h2>
  <p>独立使用 {g.independent} 项，没想起来 {g.processed-g.spoken} 项。范围内还剩 {g.remaining} 项。</p>
  {g.successor_id?<a className="button primary full" href={'#review/'+g.successor_id}>查看下一组</a>:
   <StartControls info={g} previous={g.id} sceneId={g.scene_id} label="下一组"/>}
  <div className="group-tools"><a className="text-link" href={modern?'#home/'+(g.bank_id?'change-book':'change-scene'):'#home'}>{g.bank_id?'换词库':'换场景'}</a><EndGroup id={g.id} done onEnd={leave}/></div>
 </section>;
}
