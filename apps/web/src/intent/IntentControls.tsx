import {useState} from 'react';
import {createPortal} from 'react-dom';
import {useQuery} from '@tanstack/react-query';
import {api} from '../api';
import {Icon} from '../Icon';
import {ErrorBox} from '../UI';
import {HomeSheet} from '../home/HomeSheet';
import {SceneField} from '../learning/LessonParts';
import {displayScene,matchScene,normalizeScene,validScene} from '../learning/sceneCatalog';
import type {AssignmentDraft as Draft,Assistant} from './assignment';
import {libraryApi} from './api';
import type {Reference,Selection} from './api';
import {More,useDebouncedText,usePages} from './Pagination';
import './IntentControls.css';

const why:Record<string,string>={
 same_request:'想做的事相同，时间和原因留在个人表达里。',
 exact_match:'你的说法和已确认的标题或别名一致。',
 already_decided:'安排已经确定，这次是在通知对方。',
 different_action:'沟通目的不同，单独记录更容易找回。',
 different_scene:'这次的经历更贴近另一个场景。',
 new_intent:'这个场景里还没有合适的情景。',
};
const validLabel=(s:string)=>Array.from(s.trim()).length>=2&&Array.from(s.trim()).length<=24;
type Props={draft:Draft;patch:(change:Partial<Draft>)=>void;busy:boolean;assistant?:Assistant};

function Editor({draft,close,confirm}:{draft:Draft;close:()=>void;confirm:(value:Selection)=>void}){
 const current=draft.selection;
 const reference=current?.classification;
 const [scene,setScene]=useState(current?.scene||draft.reviewScene);
 const [label,setLabel]=useState(current?.label||draft.intent);
 const [selected,setSelected]=useState<Reference|undefined>(reference?.mode==='reuse'?reference:undefined);
 const [remember,setRemember]=useState(!!selected?.remember_alias);
 const [alias,setAlias]=useState(selected?.remember_alias||'');
 const [search,setSearch]=useState('');
 const query=useDebouncedText(search);
 const scenes=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes'),retry:false,refetchOnMount:'always'});
 const existing=matchScene(scenes.data?.items.flatMap(s=>s.name?[{...s,name:s.name}]:[]),{id:'',name:scene});
 const sid=existing?.id;
 const list=usePages(['choices',sid||'',query],cursor=>libraryApi.choices(sid!,query,cursor),!!sid);
 const same=selected&&selected.scene_id===sid;
 const path=existing?.name||normalizeScene(scene);
 const invalid=!validScene(path)||scenes.isFetching||!scenes.data||!!scenes.error||
  (selected?(!same||!!(remember&&!validLabel(alias))):!validLabel(label))||
  (!!existing&&!existing.scene_version);
 function changeScene(value:string){
  if(normalizeScene(scene)!==normalizeScene(value)){
   setSelected(undefined);setSearch('');setRemember(false);setAlias('');setLabel('');
  }
  setScene(value);
 }
 function apply(){
  if(invalid)return;
  if(selected){
   const {remember_alias:_,...ref}=selected;
   confirm({scene:path,label,classification:remember?{...ref,remember_alias:alias.trim()}:ref});
   return;
  }
  confirm({scene:path,label:label.trim(),classification:existing?
   {mode:'create',scene_id:existing.id,scene_version:existing.scene_version}:{mode:'create'}});
 }
 return <HomeSheet title="调整归类" close={close}>
  <div className="intent-editor">
   <SceneField value={scene} change={changeScene} disabled={false}/>
   <ErrorBox error={scenes.error}/>
   {scenes.error&&<button type="button" onClick={()=>void scenes.refetch()}>重新读取场景</button>}
   {sid&&<>
    <label>已有情景<input type="search" placeholder="搜索标题或别名" maxLength={80} value={search} onChange={e=>setSearch(e.target.value)}/></label>
    {query!==search.trim()||list.isPending?<p role="status">正在查找…</p>:<>
     {list.data?.pages.flatMap(p=>p.items).map(item=>
      <button type="button" className="intent-choice" key={item.id} aria-pressed={selected?.intent_id===item.id}
       onClick={()=>{setSelected(item.classification);setLabel(item.label);setRemember(false);setAlias('')}}>
       <span>{item.label}{!!item.aliases.length&&<small>别名 · {item.aliases.join('、')}</small>}</span>
       {selected?.intent_id===item.id&&<Icon name="check"/>}
      </button>)}
     {list.data&&!list.data.pages[0].items.length&&<small>{query?'没找到匹配的情景。':'还没有可沿用的情景。'}</small>}
     <More list={list}/>
    </>}
   </>}
   {selected?<div className="intent-picked">
    <b>沿用「{label}」</b>
    <label><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/>记住这个别名</label>
    {remember&&<input aria-label="情景别名" value={alias} placeholder="输入 2–24 字的另一种说法" onChange={e=>setAlias(e.target.value)}/>}
    <button type="button" onClick={()=>{setSelected(undefined);setRemember(false);setLabel('')}}>改为新建情景</button>
   </div>:<label>新建情景<input type="text" value={label} placeholder="例如 请求推迟会议" onChange={e=>setLabel(e.target.value)}/>
    <small>用 2–24 个字概括想做的事。具体人名和时间留在原意里。</small></label>}
   <div className="intent-apply">
    <button type="button" onClick={close}>取消</button>
    <button type="button" disabled={invalid} onClick={apply}>确认归类</button>
   </div>
  </div>
 </HomeSheet>;
}

export function IntentControls({draft,patch,busy,assistant}:Props){
 const [open,setOpen]=useState(false);
 const {suggestion,selection}=draft;
 const reason=selection&&suggestion?.label===selection.label&&suggestion.scene===selection.scene?why[suggestion.why]:'';
 function apply(choice:Selection){
  patch({selection:choice,reviewScene:choice.scene,intent:choice.label,suggestion:undefined,assistNote:''});
  setOpen(false);
 }
 return <div className="intent-controls">
  <div className="intent-heading"><h3>表达情景</h3>
   <button type="button" disabled={busy} onClick={()=>setOpen(true)}>{selection?'调整归类':'选择归类'}<Icon name="edit"/></button>
  </div>
  {selection?<div className="intent-summary" aria-live="polite">
   <small>场景 · {displayScene(selection.scene)}</small>
   <div><strong>{selection.label}</strong>
    <span>{selection.classification.mode==='reuse'?'沿用已有':reason?'建议新建':'新建情景'}</span></div>
   {reason&&<p>{reason}</p>}
  </div>:<button type="button" className="intent-empty" disabled={busy} onClick={()=>setOpen(true)}>
   <span>{displayScene(draft.reviewScene)||'选择具体场景'}<small>{draft.intent?'待核对 · '+draft.intent:'选择已有情景，或用几个字概括这次想说的事'}</small></span><Icon name="arrow"/>
  </button>}
  {suggestion?.cross_category&&!selection&&<div className="intent-suggestion">
   <small>这次的经历可能更贴近「{displayScene(suggestion.scene)}」</small>
   <strong>{suggestion.label}</strong>
   <button type="button" disabled={busy} onClick={()=>apply(suggestion)}>采用这个建议</button>
  </div>}
  {assistant?.enabled&&<div className="intent-assist">
   <button type="button" disabled={busy||!assistant.canRun||assistant.pending} onClick={()=>void assistant.run()}>
    <Icon name="refresh"/>{assistant.pending?'正在归纳情景…':selection||suggestion?'AI 重新归纳':'AI 归纳情景'}
   </button>
   {!selection&&!suggestion&&!draft.assistNote&&!assistant.error&&<small>根据本次表达匹配已有情景，或建议新建。</small>}
  </div>}
  {!assistant?.pending&&(assistant?.error||draft.assistNote)&&
   <p className="intent-notice" role="status">{assistant?.error||draft.assistNote}</p>}
  {open&&createPortal(<Editor draft={draft} close={()=>setOpen(false)} confirm={apply}/>,document.body)}
 </div>;
}
