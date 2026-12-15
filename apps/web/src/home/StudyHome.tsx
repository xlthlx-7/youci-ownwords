import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Icon} from '../Icon';
import {ErrorBox} from '../UI';
import {useWordPreferences} from '../word-api';
import {groupApi} from '../review/groups';
import type {HomeScope,StudyMode} from '../review/groups';
import {Art,HomeSheet,Option,ScopeList,WordPicker,useHomeDrafts} from './HomeSheet';
import {LearningCard} from './LearningCard';
import './StudyHome.css';

type Tab='bank'|'scene';
type Sheet='word'|'record'|'draft'|'scope'|'size'|'words'|'end'|'empty';
const go=(route:string)=>{window.location.hash=route};
const tabKey='ownwords:study-tab';
const bankKey='ownwords:study-bank';
const sceneKey='ownwords:study-scene';

function selectedScope(list:HomeScope[],id:string){
 const saved=list.find(s=>s.id===id);
 if(saved||!list.length)return saved;
 // Until the first explicit choice, surface the range with the most usable material.
 const count=(s:HomeScope)=>s.pending+s.due+s.practiced;
 return list.reduce((best,s)=>{
  if(count(s)!==count(best))return count(s)>count(best)?s:best;
  if((s.covered??0)!==(best.covered??0))return (s.covered??0)>(best.covered??0)?s:best;
  return !best.unseen&&s.unseen?s:best;
 });
}

export function StudyHome(){
 const {preference,remember}=useWordPreferences();
 const cache=useQueryClient();
 const info=useQuery({queryKey:['review','home'],queryFn:groupApi.home,refetchOnWindowFocus:true});
 const data=info.data;
 const active=data?.active;
 const changingBook=location.hash==='#home/change-book',changingScene=location.hash==='#home/change-scene';
 const [tab,setTab]=useState<Tab>(()=>changingBook?'bank':changingScene||preference(tabKey)==='scene'?'scene':'bank');
 const [bankId,setBankId]=useState(()=>preference(bankKey));
 const [sceneId,setSceneId]=useState(()=>preference(sceneKey));
 const [sheet,setSheet]=useState<Sheet|null>(()=>changingBook||changingScene?'scope':null);
 const [word,setWord]=useState('');
 const bank=tab==='bank';
 const list=(bank?data?.banks:data?.scenes)??[];
 const selected=selectedScope(list,bank?data?.learning?.bank_id||bankId:sceneId);
 const drafts=useHomeDrafts();
 const refresh=()=>cache.invalidateQueries({queryKey:['review']});
 const save=useMutation({mutationFn:(size:number)=>groupApi.size(size,crypto.randomUUID()),onSuccess:refresh});
 const end=useMutation({mutationFn:(id:string)=>groupApi.end(id,crypto.randomUUID()),onSettled:refresh});
 const start=useMutation({
  mutationFn:({mode,scope,key}:{mode:StudyMode;scope:{bank_id:string}|{scene_id:string};key:string})=>groupApi.startHome(scope,mode,key),
  onSuccess:({group})=>{
   if(group){
    cache.setQueryData(['review','group',group.id],group);
    go('review/'+group.id);
   }else setSheet('empty');
  },
  onSettled:refresh,
 });
 const busy=start.isPending||end.isPending||save.isPending;
 function select(id:string){
  if(bank)setBankId(id);else setSceneId(id);
  remember(bank?bankKey:sceneKey,id);remember(tabKey,tab);
  setSheet(null);
 }
 function switchTo(next:Tab){
  if(next===tab)return;
  setTab(next);remember(tabKey,next);
  start.reset();
 }
 function begin(mode:StudyMode,sceneId?:string){
  if(!selected||active||busy)return;
  select(selected.id);
  start.mutate({mode,scope:bank?{bank_id:selected.id,scene_id:sceneId}:{scene_id:selected.id},key:crypto.randomUUID()});
 }
 const scenePath=(!bank&&selected)?'/'+encodeURIComponent(selected.name):'';
 const title=selected?.name||(bank?'选择词书':'选择场景');
 const titles={word:'我有个词或短语',record:'记录表达',draft:'草稿',scope:bank?'切换词书':'切换场景',size:'每组练几项？',
  words:title+' · 选词',end:'结束本组？',empty:start.variables?.mode==='new'&&!selected?.pending?'当前范围暂无待首练用法':'当前范围暂无到期用法'};
 const work=/工作|商务|职场|会议|周会/.test(active?.scene||title);
 const error=info.error||start.error||end.error||save.error;
 return <div className="study-home">
  <header className="study-banner">
   <div className="study-top"><span><Art name="logo"/>有词</span>
    <button onClick={()=>setSheet('draft')}><Icon name="edit"/>草稿{drafts.length>0&&<b>{drafts.length}</b>}</button>
   </div>
   <h1>让每个词，<br/>都有你的故事。</h1>
   <button className="study-record" disabled={!data?.learning_enabled} onClick={()=>setSheet('record')}><Icon name="plus"/>记录表达</button>
   <Art name={work?'meeting':'walk'}/>
  </header>
  <section className="study-card" aria-label="分组练习">
    <div className="study-switch" role="group" aria-label="学习范围">
     <button aria-pressed={bank} disabled={busy} onClick={()=>switchTo('bank')}><Icon name="cards"/>词汇</button>
     <button aria-pressed={!bank} disabled={busy} onClick={()=>switchTo('scene')}><Icon name="pin"/>场景</button>
    </div>
   <div className="study-body">
    {info.isPending&&<p role="status">正在读取学习进度…</p>}
    {data?.learning_enabled&&<LearningCard data={data} bank={bank} selected={selected} busy={busy}
     size={save.isPending?save.variables:data.group_size} rememberBook={()=>{if(selected)select(selected.id)}} pick={()=>setSheet('scope')} resize={()=>setSheet('size')}
     endReview={()=>setSheet('end')} begin={begin}/>}
    {data&&!data.learning_enabled&&!info.error&&<p role="status">
     学习服务尚未就绪。<button className="text-link" disabled={info.isFetching} onClick={()=>void info.refetch()}>刷新进度</button>
    </p>}
    {start.isPending&&<small role="status">正在准备本组…</small>}
    <ErrorBox error={error}/>
    {error&&<button className="text-link" onClick={()=>{start.reset();end.reset();save.reset();void info.refetch()}}>刷新进度</button>}
   </div>
  </section>
  {sheet&&<HomeSheet key={sheet} title={titles[sheet]} close={()=>setSheet(null)}>
   {sheet==='record'&&<>
    <Option title="我有个场景" detail={scenePath?title:'说说自己在什么场合想表达什么'} art="scene" choose={()=>go('learn/scene'+scenePath)}/>
    <Option title="我有个词或短语" detail="把它用在自己的经历里" art="words" choose={()=>setSheet('word')}/>
    <Option title="贴一段自己的材料" detail="从已有内容中选出想练的说法" choose={()=>go('new/custom')}/>
   </>}
   {sheet==='word'&&<>
    <form className="study-word-form" onSubmit={e=>{e.preventDefault();if(word.trim())go('learn/word/'+encodeURIComponent(word.trim()))}}>
     <input type="text" aria-label="单词或短语" placeholder="输入一个想用的单词或短语" maxLength={80} value={word} onChange={e=>setWord(e.target.value)}/>
     <button className="primary full" disabled={!word.trim()}>为它添加场景和表达</button>
    </form>
    {bank&&selected&&<Option title="从词库选词" detail={title} art="words" choose={()=>setSheet('words')}/>}
    <Option title="让 AI 推荐语块" detail="先说场景，再挑一个想用的说法" art="scene" choose={()=>go('learn/scene')}/>
   </>}
   {sheet==='draft'&&(drafts.length?drafts.map(d=><Option key={d.route} title={d.title}
    choose={()=>{if(d.wordStart)remember('ownwords:word-start',d.wordStart);go(d.route)}}/>):<p>此设备上暂无未完成的草稿。</p>)}
   {sheet==='scope'&&data&&<ScopeList items={list} id={selected?.id} bank={bank} choose={select}/>}
   {sheet==='size'&&<><p>从下一组生效。新学按词数，首练和复习按用法数，剩余不足时按实际数量练习。</p>
    <div className="study-sizes">{Array.from({length:8},(_,i)=><button key={i} aria-pressed={data?.group_size===i+3}
      onClick={()=>{setSheet(null);save.mutate(i+3)}}>{i+3}</button>)}</div></>}
   {sheet==='words'&&selected&&<WordPicker bank={selected}/>}
   {sheet==='empty'&&<>
    <p>{selected?.next_due_on?'下次复习 · '+selected.next_due_on:'可以切换范围，或记录新的表达。'}</p>
    <Option title={titles.scope} choose={()=>setSheet('scope')}/>
    <Option title="记录表达" choose={()=>setSheet('record')}/>
   </>}
   {sheet==='end'&&active&&<><p>已练的 {active.processed} 项会保留，未做的 {active.total-active.processed} 项会回到原计划。</p>
    <button className="primary full" onClick={()=>{setSheet(null);end.mutate(active.id)}}>确认结束本组</button>
    <button className="text-link" onClick={()=>setSheet(null)}>取消</button></>}
  </HomeSheet>}
 </div>;
}
