import {TrainingEnabled,VisibleTarget} from './review/VisibleTarget';
import {practiceHref} from './review/api';
import {LinkMode,states} from './links/usage';
import {useContext,useEffect,useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api,sourceNames} from './api';
import {HighlightedText} from './HighlightedText';
import {Icon} from './Icon';
import {PracticeStatus} from './PracticeStatus';
import {ErrorBox,PageTitle,StateTag} from './UI';
import {useAccountStorage} from './account-context';
import {UNCLASSIFIED_SCENE} from './SceneLibrary';
import {forgetDeletedMaterials,refreshMaterialViews} from './expression-cache';

const sceneLibrary = '#library/scenes';

function ExpressionActions({id,title,deleteExpression,pending,error,onClose,confirmOnOpen}:{
 id:string;
 title:string;
 deleteExpression:()=>void;
 pending:boolean;
 error:unknown;
 onClose:()=>void;
 confirmOnOpen:boolean;
}){
 const dialog=useRef<HTMLDialogElement>(null);
 const cancel=useRef<HTMLButtonElement>(null);
 const [confirming,setConfirming]=useState(confirmOnOpen);
 useEffect(()=>{
  const element=dialog.current;
  const previous=document.activeElement as HTMLElement|null;
  element?.showModal();
  return ()=>{element?.close();previous?.focus()};
 },[]);
 useEffect(()=>{if(confirming)cancel.current?.focus()},[confirming]);

 return <dialog ref={dialog} className="library-dialog" aria-labelledby="expression-actions-title"
  onCancel={event=>{event.preventDefault();if(!pending)onClose()}}>
  <div className="row">
   <h2 id="expression-actions-title">{confirming?'删除这份表达？':'表达操作'}</h2>
   <button className="library-dialog-close" type="button" aria-label="关闭" disabled={pending} onClick={onClose}><Icon name="close"/></button>
  </div>
  {confirming?<><p className="expression-delete-description">「{title}」将从表达库和关联问答中移除。词条和学习状态会保留。</p>
   <ErrorBox error={error}/>
   <div className="expression-delete-actions">
    <button ref={cancel} className="secondary" disabled={pending} onClick={onClose}>取消</button>
    <button className="primary expression-delete-confirm" disabled={pending} onClick={deleteExpression}>{pending?'删除中…':'删除表达'}</button>
   </div>
  </>:<div className="scene-management-menu expression-action-menu">
   <a href={`#edit/${id}`}><Icon name="edit"/>编辑表达</a>
   <button className="expression-delete" onClick={()=>setConfirming(true)}><Icon name="trash"/>删除表达</button>
  </div>}
 </dialog>;
}

export function ExpressionDetail({id,wordBankHref}:{id:string;wordBankHref?:string}){
 const cache=useQueryClient();
 const storage=useAccountStorage();
 const [actions,setActions]=useState<'menu'|'delete'|null>(null);
 const query=useQuery({queryKey:['expression',id],queryFn:()=>api.read(id)});
 const expression=query.data;
 const backHref=wordBankHref||sceneLibrary+'/'+(expression?.scenes[0]?.id||UNCLASSIFIED_SCENE);
 const backLabel=wordBankHref?'返回词条':'返回表达库';
 const remove=useMutation({
  mutationFn:()=>api.deleteExpression(id),
  onSuccess:async()=>{
   forgetDeletedMaterials(cache,storage,[id]);
   window.location.replace(backHref);
   await refreshMaterialViews(cache);
  },
 });

 function closeActions(){
  if(remove.isPending)return;
  setActions(null);
  remove.reset();
 }

 const links=useContext(LinkMode),training=useContext(TrainingEnabled);
 const reviewLabel=links?'练原句':'开始复习';
 if(!expression)return <>
  <PageTitle title="表达详情" backHref={wordBankHref||sceneLibrary} backLabel={backLabel}/>
  {query.isPending?<p className="muted">正在读取材料……</p>:<ErrorBox error={query.error}/>}
 </>;
 const reviewHref='#train/'+id;
 const practiceOrigin=wordBankHref?'/wordbank/'+wordBankHref.slice('#wordbanks/'.length):'';
 const editHref='#edit/'+id;
 const mobileAction=<>
  <a className="toolbar-button" href={reviewHref} aria-label={reviewLabel}><Icon name="mic"/></a>
  <button className="toolbar-button toolbar-button-more" aria-label="表达操作" aria-haspopup="dialog" onClick={()=>setActions('menu')}><Icon name="more"/></button>
 </>;
 const desktopAction=<div className="creation-actions">
  <a className="primary button" href={reviewHref}><Icon name="refresh"/>{reviewLabel}</a>
  <a className="secondary button" href={editHref}><Icon name="edit"/>编辑</a>
  <button className="secondary expression-delete" onClick={()=>setActions('delete')}><Icon name="trash"/>删除表达</button>
 </div>;
 const highlights=expression.words.map(word=>word.text);
 return <>
  <PageTitle title={expression.title} description={expression.task||undefined} backHref={backHref} backLabel={backLabel} action={desktopAction} mobileAction={mobileAction}/>
  <div className="detail-columns">
   <article className="paper">
    <div className="row"><span className="tag">{sourceNames[expression.source]}</span><StateTag expression={expression}/></div>
    {expression.sentences.map((sentence,index)=><section className="sentence" key={sentence.id}>
     <span className="sentence-number">{String(index+1).padStart(2,'0')}</span>
     <div><p className="english"><VisibleTarget source="sentence" ids={(expression.confirmed_links||[]).filter(l=>l.sentence_index===index).map(l=>l.link_id)}><HighlightedText text={sentence.en} terms={[...(sentence.highlights||[]),...highlights]}/></VisibleTarget></p>
      <p className="translation">{sentence.zh}</p><PracticeStatus summary={sentence.practice_summary} compact/>
      <a className="text-link" href={reviewHref+'/'+sentence.id+practiceOrigin}>练这一句</a>
     </div>
    </section>)}
   </article>
   <aside className="detail-aside">
    <div className="panel">
     <h3>记忆锚点</h3><p className="original">{expression.memory_anchor||'尚未填写'}</p>
     <h3>常用场景</h3><div className="tags">{expression.scenes.length?expression.scenes.map(scene=>
      <a key={scene.id} className="tag" href={sceneLibrary+'/'+scene.id}>{scene.name}</a>):<a className="tag quiet" href={sceneLibrary+'/'+UNCLASSIFIED_SCENE}>未归类</a>}</div>
     <h3>表达标签</h3><div className="tags">{expression.tags?.length?expression.tags.map(tag=><span key={tag.id} className="tag">{tag.name}</span>):<span className="muted">暂无标签</span>}</div>
     <h3>关联词汇 / 词组</h3><div className="tags">{expression.words.length?expression.words.map(word=>
      <a key={word.id} className="tag quiet" href={`#library/words/${word.id}`}>{word.text}</a>):<span className="muted">暂无关联词组</span>}</div>
    </div>
    {!!expression.notebook_phrases?.length&&<div className="panel"><h3>情景笔记</h3>
     {expression.notebook_phrases.map((n,i)=><p key={i}>
      <a className="text-link" href={'#library/intent/'+n.sid+'/'+n.iid}>{n.label_zh} ›</a><br/>
      <strong>{n.text}</strong> · {n.gloss_zh}
     </p>)}
    </div>}
    {(links||!!expression.confirmed_links?.length)&&<div className="panel"><h3>已确认的用法</h3>
     {!expression.confirmed_links?.length&&<p className="muted small">这份表达还没有加入复习的用法。</p>}
     {expression.confirmed_links?.map(link=><div key={[link.link_id,link.unit_id,link.start_char].join(':')}>
      <p><VisibleTarget ids={[link.link_id]} source="detail"><strong>{link.word}</strong></VisibleTarget> · {link.gloss_zh}</p>
      <p>{link.scene} · {link.intent_zh}</p>
      <p className="muted small">第 {link.sentence_index+1} 句 · {link.quote} · {states[link.status]}</p>
      {training&&['pending','active'].includes(link.status)&&<a href={practiceHref(link.link_id,link.example_id)} className="text-link">练用法</a>}
     </div>)}
     {links&&<a className="text-link" href={editHref}>补充用法</a>}
    </div>}
    <div className="panel"><h3>原始材料</h3><p className="original">{expression.original_text||'未填写原始材料'}</p></div>
   </aside>
  </div>
  {actions&&<ExpressionActions id={id} title={expression.title} deleteExpression={()=>remove.mutate()} pending={remove.isPending} error={remove.error} onClose={closeActions} confirmOnOpen={actions==='delete'}/>}
 </>;
}
