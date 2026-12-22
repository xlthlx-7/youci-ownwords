import {intentHref,libraryApi} from '../intent/api';
import type {Receipt} from '../intent/api';
import {useEffect,useLayoutEffect,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../api';
import type {Expression} from '../api';
import {useAccountStorage} from '../account-context';
import {refreshMaterialViews} from '../expression-cache';
import {useWordPreferences,wordApi} from '../word-api';
import {ErrorBox} from '../UI';
import {Icon} from '../Icon';
import {groupApi} from '../review/groups';
import {LinkPractice} from '../review/LinkPractice';
import {practiceHref} from '../review/api';
import {LessonFrame,Hero} from './LessonParts';
import {StudyOptions,useStudyOptions} from './StudyOptions';
import {ExpressionLesson} from './ExpressionLesson';
import {draftPrefix} from './draft';
import type {Context,Draft} from './draft';
import {groupKey,learningApi,learningPath} from './api';
import type {LearningGroup,Save} from './api';
import './LearningSession.css';

export function LearningSession({kind,id,arg}:{kind:string;id?:string;arg?:string}){
 const storage=useAccountStorage();
 const [restored]=useState<Draft|undefined>(()=>{
  if(kind!=='draft'||!id)return;
  try{return JSON.parse(storage.getItem(draftPrefix+id)||'null')||undefined}catch{return}
 });
 if(kind==='group'&&id)return <GroupSession id={id}/>;
 if(kind==='draft'&&id&&restored?.context){
  if(restored.context.groupId)return <RestoreDraft draft={restored} id={id}/>;
  return <Standalone context={restored.context} id={id}/>;
 }
 if(kind==='intent'&&id&&arg)return <FromIntent sid={id} iid={arg}/>;
 if(kind==='scene')return <Standalone context={{scene:id||''}} id={'scene:'+encodeURIComponent(id||'')}/>;
 if(kind==='word'&&id&&!arg)return <EnterMeaning term={id}/>;
 if(kind==='word'&&id&&arg)return <Standalone context={{scene:'',target:{text:id,meaning:arg}}} id={'word:'+JSON.stringify([id,arg])}/>;
 return <p>这份草稿已保存或不在本机。<a className="text-link" href="#home">返回首页</a></p>;
}

function FromIntent({sid,iid}:{sid:string;iid:string}){
 const info=useQuery({queryKey:['scene-library','prefill',sid,iid],queryFn:()=>libraryApi.intent(sid,iid),retry:false,refetchOnMount:'always'});
 if(info.error)return <><ErrorBox error={info.error}/><a href="#library/scenes">回到场景库</a></>;
 if(!info.data||!info.isFetchedAfterMount)return <p role="status">正在核对情景…</p>;
 const {scene,intent}=info.data;
 return <Standalone context={{scene:scene.name,preset:{scene:scene.name,label:intent.label,classification:intent.classification}}}
   id={'intent:'+sid+':'+iid}/>;
}

function EnterMeaning({term}:{term:string}){
 const [meaning,setMeaning]=useState('');
 const known=useQuery({queryKey:['meanings',term],queryFn:()=>wordApi.meanings(term),retry:false});
 return <LessonFrame title="记录词汇">
  <Hero label="我的词汇" heading={term} book/>
  <form className="lesson-box" onSubmit={e=>{
   e.preventDefault();
   if(meaning.trim())location.hash='learn/word/'+encodeURIComponent(term)+'/'+encodeURIComponent(meaning.trim());
  }}>
   <label>这里想用哪个意思？<input value={meaning} placeholder="输入这个词在这里的意思" maxLength={200} onChange={e=>setMeaning(e.target.value)}/></label>
   {!!known.data?.meanings.length&&<div className="lesson-tags" aria-label="沿用已有义项">
    {known.data.meanings.map(s=><button key={s} type="button" aria-pressed={meaning===s} onClick={()=>setMeaning(s)}>{s}</button>)}
   </div>}
   <p className="lesson-note">确认场景和用法后，才会计入学习进度。</p>
   <div className="lesson-footer"><button className="lesson-primary" type="submit" disabled={!meaning.trim()}>说说自己的情况</button></div>
  </form>
 </LessonFrame>;
}

function RestoreDraft({draft,id}:{draft:Draft;id:string}){
 const gid=draft.context.groupId!;
 const info=useQuery({queryKey:groupKey(gid),queryFn:()=>learningApi.get(gid),retry:false});
 const group=info.data;
 const current=group?.current?.id===id;
 useEffect(()=>{
  // Hand the URL back to the group. Later words must not be tied to this draft's id.
  if(!info.isFetching&&current)location.hash=learningPath(gid);
 },[gid,info.isFetching,current]);
 if(info.isError)return <ErrorBox error={info.error}/>;
 if(!group||info.isFetching||current)return <p role="status">正在核对草稿…</p>;
 if(group.draft_items.includes(id)&&group.status!=='active')return <Standalone context={draft.context} id={id}/>;
 return <LessonFrame title="词汇草稿">
  <p>{group.draft_items.includes(id)?'这个词已暂缓，轮到它时会带回你的草稿。':'这个词已确认或不在组内，保留了本机记录。'}</p>
  <div className="lesson-box">{draft.idea}<p>{draft.en}</p><p>{draft.zh}</p></div>
  <a href={'#'+learningPath(gid)} className="lesson-primary">{group.status==='active'?'继续本组':'查看本组结果'}</a>
 </LessonFrame>;
}

function Standalone({context,id}:{context:Context;id:string}){
 const cache=useQueryClient();
 const [saved,setSaved]=useState<Expression>();
 const [practice,setPractice]=useState(false);
 const latest=useQuery({queryKey:['expression',saved?.id],queryFn:()=>api.read(saved!.id),retry:false,
  enabled:!!saved?.confirmed_links?.length&&!practice,refetchOnMount:'always'});
 async function save(data:Save){
  const result=await api.save(data.expression,data.client_request_id);
  void refreshMaterialViews(cache);
  setPractice(data.practice_now);setSaved(result);window.scrollTo(0,0);
 }
 if(!saved)return <ExpressionLesson context={context} draftId={id} save={save}/>;
 const links=latest.data?.confirmed_links||saved.confirmed_links||[],pending=links.filter(t=>t.status==='pending');
 const first=pending[0]||links.find(t=>t.status==='active');
 if(practice&&first)return <LessonFrame title={first.status==='pending'?'首次练习':'练习用法'}>
  <LinkPractice linkId={first.link_id} exampleId={first.example_id}
   group={{learning:true,last:true,busy:()=>{},returnLabel:'回到保存结果',next:()=>setPractice(false),refresh:()=>void refreshMaterialViews(cache)}}/>
 </LessonFrame>;
 return <LessonFrame title="保存结果">
  <Hero label={saved.scenes[0]?.name||'我的表达'} heading="表达已保存" detail={saved.title} art="call"/>
  {latest.isError&&<button className="lesson-text" onClick={()=>void latest.refetch()}>暂时无法刷新练习状态，点击重试</button>}
  <div className="lesson-box">
   {saved.confirmation?.items.some(i=>!i.created)&&<p role="status">已添加例句，原复习进度保留。</p>}
   {links.length?<p>新增 {saved.link_summary?.created??0} 项用法，复用 {saved.link_summary?.reused??0} 项。其他用法的进度保持不变。</p>:<p>表达已保存，未加入复习。</p>}
   {links.map(l=> <p key={l.link_id}>{l.status==='pending'||l.status==='active'?
    <a className="lesson-text" href={practiceHref(l.link_id,l.example_id)}>{l.word} · {l.status==='pending'?'待首练':'补练'} ›</a>:
    <span>{l.word} · {l.status==='archived'?'已归档':'已暂停'}</span>}</p>)}
  </div>
  {saved.notebook_phrases?.[0]&&<a className="lesson-text" href={intentHref(saved.notebook_phrases[0].sid,saved.notebook_phrases[0].iid)}>查看情景笔记</a>}
  {saved.confirmation&&<a className="lesson-primary" href={intentHref(saved.confirmation.scene_id,saved.confirmation.intent_id)}>查看这个情景</a>}
  <a href={'#expression/'+saved.id} className={saved.confirmation?'lesson-text':'lesson-primary'}>查看表达</a>
  <a className="lesson-text" href="#home">返回首页</a>
 </LessonFrame>;
}

function GroupSession({id}:{id:string}){
 const cache=useQueryClient();
 const [busy,setBusy]=useState(false);
 const [feedback,setFeedback]=useState(false);
 const [receipt,setReceipt]=useState<Receipt>();
 const [released,setReleased]=useState(0);
 const query=useQuery({queryKey:groupKey(id),queryFn:()=>learningApi.get(id),refetchOnMount:'always',refetchOnWindowFocus:true,retry:false});
 // Never launch practice from an earlier visit's cached cursor. Background refetches preserve an active recording.
 const [synced,setSynced]=useState(false);
 useEffect(()=>{if(query.isFetchedAfterMount&&query.isSuccess)setSynced(true)},[query.isFetchedAfterMount,query.isSuccess]);
 const g=synced?query.data:undefined,item=g?.current;
 const update=(next:LearningGroup)=>{
  setReceipt(next.confirmation);setBusy(false);cache.setQueryData(groupKey(id),next);
  void refreshMaterialViews(cache);
 };
 const sync=()=>{void query.refetch()};
 const change=useMutation({
  mutationFn:({step,key}:{step:'next'|'skip'|'end';key:string})=>step==='end'?learningApi.end(g!,key):learningApi.step(g!,step,key),
  onSuccess:update,
 });
 const move=(step:'next'|'skip'|'end')=>{if(!change.isPending)change.mutate({step,key:crypto.randomUUID()})};
 async function save(data:Save){update(await learningApi.confirm(g!,data))}
 useLayoutEffect(()=>{window.scrollTo(0,0)},[item?.id,item?.step,g?.status]);
 useEffect(()=>{setBusy(false);setFeedback(false)},[item?.id]);
 return <>
  {receipt?.items.some(i=>!i.created)&&<p className="intent-receipt" role="status">已添加例句，原复习进度保留。
   {receipt.items[0]?.status==='active'&&'本次可以补练。'}
   {receipt.items[0]?.status==='paused'&&'此用法仍为暂停状态。'}
   {receipt.items[0]?.status==='archived'&&'此用法仍已归档。'}</p>}
  <ErrorBox error={query.error||change.error}/>
  {(query.error||change.error)&&<button className="lesson-text" onClick={()=>{change.reset();sync()}}>同步本组进度</button>}
  {!g&&!query.isError&&<p role="status">正在恢复本组…</p>}
  {g&&(!item?<Summary group={g}/>:item.step==='practice'?
   <LessonFrame title={receipt?.items[0]?.status==='active'?'补练':'首次练习'} group={g}>
    {!feedback&&<p className="lesson-note">已保存用法。这次先看词说一句。</p>}
    <LinkPractice key={item.id} linkId={item.link_id} exampleId={item.example_id} practiceId={item.practice_id||undefined}
     group={{learning:true,learningItemId:item.id,last:g.total===g.processed+1,busy:setBusy,onFeedback:setFeedback,refresh:()=>void cache.invalidateQueries({queryKey:['review']}),next:()=>move('next')}}/>
    {!feedback&&<button className="lesson-text" disabled={busy||change.isPending} onClick={()=>move('next')}>稍后练习，{g.total===g.processed+1?'查看本组结果':'先学下一词'}</button>}
   </LessonFrame>:g.all_skipped&&released<item.skips?
   <LessonFrame title="暂缓的词" group={g}>
    <Hero label={g.book} heading={'还有 '+(g.total-g.processed)+' 个词暂缓'} book detail="未确认的词仍在未学列表里，草稿保存在本机。"/>
    <button className="lesson-primary" disabled={change.isPending} onClick={()=>setReleased(item.skips)}>继续这几个词</button>
    <button className="lesson-text" disabled={change.isPending} onClick={()=>move('end')}>结束本组</button>
   </LessonFrame>:
   <ExpressionLesson key={item.id} draftId={item.id} group={g} locked={change.isPending} skip={()=>move('skip')} sync={sync}
    context={{scene:g.scene,book:g.book,bankId:g.bank_id,groupId:g.id,itemId:item.id,target:{text:item.text,meaning:item.meaning},question:g.scene?'':item.question}} save={save}/>)}
 </>;
}

function Summary({group:g}:{group:LearningGroup}){
 const cache=useQueryClient();
 const {remember}=useWordPreferences();
 const home=useQuery({queryKey:['review','home'],queryFn:groupApi.home});
 const options=useStudyOptions(home.data?.scenes,g);
 const book=home.data?.banks.find(b=>b.id===g.bank_id);
 const [sizeOpen,setSizeOpen]=useState(false);
 const [empty,setEmpty]=useState(false);
 const saveSize=useMutation({mutationFn:(size:number)=>groupApi.size(size,crypto.randomUUID()),onSuccess:()=>refreshMaterialViews(cache)});
 const next=useMutation({mutationFn:()=>learningApi.start({previous_group_id:g.id,order:options.order,scene:options.scene},crypto.randomUUID()),
  onSuccess:({group})=>{
   if(!group){setEmpty(true);void refreshMaterialViews(cache);return}
   cache.setQueryData(groupKey(group.id),group);void cache.invalidateQueries({queryKey:['review']});
   location.hash=learningPath(group.id);
  }});
 const practice=useMutation({mutationFn:(mode:'new'|'review')=>groupApi.startHome({bank_id:g.bank_id},mode,crypto.randomUUID()),
  onSuccess:({group})=>{void cache.invalidateQueries({queryKey:['review']});if(group)location.hash='review/'+group.id;else setEmpty(true)}});
 const ended=g.status==='ended',size=home.data?.group_size||g.next_size,remaining=g.remaining??0;
 const complete=!remaining&&!!book?.total&&!book.unresolved;
 const disabled=next.isPending||saveSize.isPending||practice.isPending;
 function switchBook(){remember('ownwords:study-tab','bank');location.hash='home/change-book'}
 return <LessonFrame title="本组结果">
  <Hero label={g.book} heading={ended?'本组已结束':g.confirmed?'这组练完了':'本组已更新'} book art="call"
   detail={complete?'本书的词都有了用法':remaining?'本书还有 '+remaining+' 个未学词':book?.unresolved?'还有词条需要补充释义':'本书暂无未学词'}/>
  <div className="lesson-box learn-counts">
   <span><b>{g.confirmed}</b>确认词数</span><span><b>{g.spoken}</b>实际开口</span><span><b>{g.pending_first}</b>待首练</span>
  </div>
  {!!g.invalid&&<p className="lesson-note">有 {g.invalid} 词已在别处确认或从词书移除。</p>}
  {g.successor_id?<a className="lesson-primary" href={'#'+learningPath(g.successor_id)}>查看下一组</a>:!ended&&remaining>0&&<>
   <div className="lesson-row"><h3>下一组 · {Math.min(remaining,size)} 词</h3>
    <button onClick={()=>setSizeOpen(!sizeOpen)} disabled={disabled}>每组 {size} 词 <Icon name="down"/></button>
   </div>
   {sizeOpen&&<div className="study-sizes">{Array.from({length:8},(_,i)=><button key={i} aria-pressed={size===i+3} disabled={disabled}
    onClick={()=>{saveSize.mutate(i+3);setSizeOpen(false)}}>{i+3}</button>)}</div>}
   <StudyOptions options={options} disabled={disabled}/>
   <button className="lesson-primary" disabled={disabled} onClick={()=>next.mutate()}>继续学 {Math.min(remaining,size)} 词 <Icon name="arrow"/></button>
  </>}
  {home.data?.active?<a className="lesson-secondary" href={'#review/'+home.data.active.id}>继续进行中的练习</a>:<>
   {!!book?.pending&&<button className="lesson-secondary" disabled={disabled} onClick={()=>practice.mutate('new')}>本书全部场景 · 待首练 {book.pending} 项</button>}
   {!!book?.due&&<button className="lesson-secondary" disabled={disabled} onClick={()=>practice.mutate('review')}>本书全部场景 · 复习 {book.due} 项</button>}
  </>}
  <div className="lesson-links"><button onClick={switchBook}>换本词书</button><a href="#home">返回首页</a></div>
  {empty&&<p role="status">当前范围暂无可练内容。</p>}
  <ErrorBox error={saveSize.error||next.error||practice.error||home.error}/>
 </LessonFrame>;
}
