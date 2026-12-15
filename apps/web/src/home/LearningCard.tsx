import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Icon} from '../Icon';
import {ErrorBox} from '../UI';
import {groupApi} from '../review/groups';
import type {HomeData,HomeScope,StudyMode} from '../review/groups';
import {groupKey,learningApi,learningPath} from '../learning/api';
import {catalog,displayChoice} from '../learning/sceneCatalog';
import {StudyOptions,useStudyOptions} from '../learning/StudyOptions';
import {HomeSheet,Option} from './HomeSheet';

type Props={
 data:HomeData;bank:boolean;selected?:HomeScope;busy:boolean;size:number;
 rememberBook:()=>void;pick:()=>void;resize:()=>void;endReview:()=>void;
 begin:(mode:StudyMode,sceneId?:string)=>void;
};
export function LearningCard({data,bank,selected,busy,size,rememberBook,pick,resize,endReview,begin}:Props){
 const cache=useQueryClient();
 const options=useStudyOptions(data.scenes,data.learning||undefined);
 const [sheet,setSheet]=useState<'scene'|'empty'|'finish'|'done'|null>(null);
 const {learning:running,active}=data;
 const filterId=bank?options.sceneId:undefined;
 const subset=useQuery({queryKey:['review','home',filterId],queryFn:()=>groupApi.filteredHome(filterId!),enabled:!!filterId});
 // A preferred category may have no saved scenes yet. Its review pool is empty.
 const scope=bank&&options.scene?(filterId?subset.data?.banks.find(b=>b.id===selected?.id):undefined):selected;
 const pending=scope?.pending??0,due=scope?.due??0;
 const refresh=()=>cache.invalidateQueries({queryKey:['review']});
 const start=useMutation({
  mutationFn:(key:string)=>learningApi.start({bank_id:selected!.id,order:options.order,scene:options.scene},key),
  onSuccess:({group})=>{
   if(!group){setSheet('done');return}
   rememberBook();cache.setQueryData(groupKey(group.id),group);
   location.hash=learningPath(group.id);
  },onSettled:refresh,
 });
 const finish=useMutation({mutationFn:(key:string)=>learningApi.end(running!,key),onSuccess:g=>{
  cache.setQueryData(groupKey(g.id),g);setSheet(null);
 },onSettled:refresh});
 const locked=busy||start.isPending||finish.isPending;
 const checking=!!filterId&&subset.isPending;
 const title=(bank?selected?.name:displayChoice(selected?.name||'',data.scenes))||(bank?'选择词书':'选择场景');
 const scenePath='learn/scene'+(selected&&!bank?'/'+encodeURIComponent(selected.name):'');
 const error=start.error||finish.error||(filterId?subset.error:null);
 const close=()=>setSheet(null);
 function learn(){
  if(!bank){if(pending&&!active)setSheet('scene');else location.hash=scenePath;return}
  if(running){location.hash=learningPath(running.id);return}
  if(!selected){location.hash='wordbanks';return}
  if(!selected.unseen){setSheet('done');return}
  start.mutate(crypto.randomUUID());
 }
 function practice(mode:StudyMode){
  close();
  if(checking||!scope||!(mode==='new'?pending:due)){setSheet('empty');return}
  begin(mode,filterId);
 }
 const done=bank&&!!selected?.total&&!selected.unseen&&!selected.unresolved;
 const needsBook=bank&&!selected;
 const action=bank?needsBook?'添加词书':done?'换本词书':selected?.unseen?'新学':selected?.unresolved?'补充释义':'查看词书':'新学';
 return <>
  {running&&<div className="learn-resume">
   <a href={'#'+learningPath(running.id)}>
    <b>{running.step==='practice'?'继续首练':'继续新学'} · {running.book}</b>
    <span>已确认 {running.confirmed} / {running.total} 词 · {running.scene?displayChoice(running.scene,data.scenes):catalog.auto} · {running.order==='random'?'乱序':'顺序'}</span>
   </a>
   <button disabled={locked} onClick={()=>setSheet('finish')}>结束本组</button>
  </div>}
  {active&&<div className="learn-resume">
   <a href={'#review/'+active.id}><b>{active.mode==='new'?'继续首练':'继续复习'} · {active.scene}</b><span>已练 {active.processed} / {active.total} 项用法</span></a>
   <button disabled={locked} onClick={endReview}>结束本组</button>
  </div>}
  <div className="study-heading">
   <button className="study-title" aria-label={(bank?'切换词书':'切换场景')+'，当前'+title} disabled={locked} onClick={bank&&running?()=>setSheet('finish'):pick}>
    <span>{title}</span><Icon name="swap"/>
   </button>
   <button className="study-size" disabled={locked} onClick={resize}>每组 {size} {bank?'词':'项'} <Icon name="down"/></button>
  </div>
  {bank&&selected?<div className="study-progress book-coverage">
   <div><span>词书进度</span><span><b>{selected.covered}</b> / {selected.total} 词</span></div>
   <progress aria-label="词书进度" value={selected.covered??0} max={selected.total||1}/>
   {!!selected.unresolved&&<a href={'#wordbanks/'+selected.id}>另有 {selected.unresolved} 个词待补释义 ›</a>}
   {done&&<p>本书的词都有了用法</p>}
  </div>:<p className="study-empty">{bank?'添加一本词书，就能从第一个未学词开始。':selected?'从这个场景里想说的一句话开始。':'选一个场景，或直接写下想说的话。'}</p>}
  {bank&&running&&<small className="next-options">更改设置从下一组新词生效</small>}
  {bank&&selected&&<StudyOptions options={options} disabled={locked}/>}
  <div className="study-actions">
   {!(bank&&running)&&<button disabled={locked} onClick={done?pick:bank&&selected&&!selected.unseen?()=>{location.hash='wordbanks/'+selected.id}:learn}>
    {action} {bank&&!!selected?.unseen?<span>{selected.unseen} 词</span>:!bank?<span>记录</span>:<Icon name="arrow"/>}
   </button>}
   {!active&&selected&&<button disabled={locked||checking||!!(filterId&&subset.error)} onClick={()=>practice('review')}>复习 <span>{checking?'…':due+' 项'}</span></button>}
  </div>
  {!!pending&&!active&&<button className="learn-pending" disabled={locked} onClick={()=>practice('new')}>待首练 {pending} 项 <Icon name="arrow"/></button>}
  {start.isPending&&<small role="status">正在准备新词…</small>}
  {error&&<><ErrorBox error={error}/><button className="text-link" onClick={()=>{start.reset();finish.reset();void refresh()}}>同步进度</button></>}
  {sheet==='finish'&&running&&<HomeSheet title="还有一组新词没学完" close={close}>
   <p>已确认 {running.confirmed} 词。结束后保留已确认的用法和本机草稿，其他词仍属未学。</p>
   <Option title="继续原组" detail={running.book} choose={()=>{location.hash=learningPath(running.id)}}/>
   <button className="text-link" disabled={locked} onClick={()=>finish.mutate(crypto.randomUUID())}>确认结束本组</button>
   <ErrorBox error={finish.error}/>
  </HomeSheet>}
  {sheet==='scene'&&<HomeSheet title={title+' · 新学'} close={close}>
   <Option title="记录新表达" detail="说说这次想表达的事，再选合适的语块" art="scene" choose={()=>{location.hash=scenePath}}/>
   <Option title="练已选用法" detail={'待首练 '+pending+' 项，本组最多 '+Math.min(pending,size)+' 项'} art="words" choose={()=>practice('new')}/>
  </HomeSheet>}
  {(sheet==='empty'||sheet==='done')&&<HomeSheet title={sheet==='done'?'当前词书没有未学词':'当前范围暂无到期用法'} close={close}>
   <p>{scope?.next_due_on?'下次复习 · '+scope.next_due_on:'可以先记录新的表达，或换个范围。'}</p>
   <Option title={bank?'切换词书':'切换场景'} choose={()=>{close();if(bank&&running)setSheet('finish');else pick()}}/>
   {!!pending&&!active&&<Option title={'待首练 '+pending+' 项'} choose={()=>practice('new')}/>}
  </HomeSheet>}
 </>;
}
