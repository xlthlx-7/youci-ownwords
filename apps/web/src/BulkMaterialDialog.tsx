import {useId,useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api,ApiError} from './api';
import type {BulkMaterialInput,BulkMaterialMode,BulkMaterialOperation,NamedItem,SelectedMaterial} from './api';
import {useAccountStorage} from './account-context';
import {forgetDeletedMaterials,refreshMaterialViews} from './expression-cache';
import {Icon} from './Icon';
import {LibraryDialog} from './LibraryDialog';
import {ErrorBox} from './UI';
import './BulkMaterialDialog.css';

interface BulkMaterialDialogProps {
 operation:BulkMaterialOperation;
 items:SelectedMaterial[];
 scenes:NamedItem[];
 tags:NamedItem[];
 onClose:()=>void;
 onSuccess:(count:number)=>void;
}
const modes:{id:BulkMaterialMode;label:string}[]=[
 {id:'add',label:'添加'},
 {id:'remove',label:'移除'},
 {id:'replace',label:'替换全部'},
];

export function BulkMaterialDialog({operation,items,scenes,tags,onClose,onSuccess}:BulkMaterialDialogProps){
 const [mode,setMode]=useState<BulkMaterialMode>('add');
 const [names,setNames]=useState<string[]>([]);
 const [search,setSearch]=useState('');
 const groupId=useId();
 const cache=useQueryClient();
 const storage=useAccountStorage();
 const deleting=operation==='delete';
 const editingScenes=operation==='scenes';
 const label=editingScenes?'场景':'标签';
 const existing=(editingScenes?scenes:tags).flatMap(option=>option.name?[option.name]:[]);
 const choices=[...new Set([...existing,...names])];
 const parts=editingScenes?search.split(/[/／]/).map(part=>part.trim()):[search.trim()];
 const custom=parts.join(' / ');
 const key=(name:string)=>name.toLowerCase();
 const selectedKeys=new Set(names.map(key));
 const needle=key(custom);
 const options=choices.filter(name=>key(name).includes(needle));
 const canCreate=mode!=='remove'&&parts.length<=2&&parts.every(Boolean)
  &&Array.from(custom).length<=(editingScenes?40:30)&&!choices.some(name=>key(name)===key(custom));
 const mutation=useMutation({
  mutationFn:(input:BulkMaterialInput)=>api.bulkMaterials(input),
  onSuccess:async({count},input)=>{
   if(input.operation==='delete')forgetDeletedMaterials(cache,storage,input.items.map(item=>item.id));
   await refreshMaterialViews(cache);
   onSuccess(count);
  },
  onError:error=>{
   if(error instanceof ApiError&&['REVISION_CONFLICT','NOT_FOUND'].includes(error.code))void refreshMaterialViews(cache);
  },
 });

 function choose(name:string){
  mutation.reset();
  setNames(current=>current.some(value=>key(value)===key(name))
   ?current.filter(value=>key(value)!==key(name))
   :current.length<10?[...current,name]:current);
 }
 function changeMode(next:BulkMaterialMode){
  mutation.reset();
  setMode(next);
  if(next==='remove'){
   const known=new Set(existing.map(key));
   setNames(current=>current.filter(name=>known.has(key(name))));
  }
 }
 function submit(){
  if(mutation.isPending||!items.length)return;
  if(deleting)mutation.mutate({items,operation});
  else if(names.length)mutation.mutate({items,operation,mode,names});
 }

 return <LibraryDialog title={deleting?'批量删除材料？':`批量调整${label}`} busy={mutation.isPending} onClose={onClose} className="bulk-material-dialog">
  <p className="muted small">已选择 {items.length} 份材料</p>
  {deleting?<p className="expression-delete-description">这些材料会从所有场景和复习队列移除，关联词条与学习状态会保留。</p>:<>
   <fieldset className="bulk-material-modes" disabled={mutation.isPending}>
    <legend className="sr-only">调整方式</legend>
    {modes.map(({id,label})=><label key={id}>
     <input type="radio" name={groupId} value={id} checked={mode===id} onChange={()=>changeMode(id)}/>
     <span>{label}</span>
    </label>)}
   </fieldset>
   {mode==='replace'&&<p className="bulk-replace-note">所选材料原有的全部{label}会替换为下面选中的{label}。</p>}
   <div className="search-row icon-search bulk-material-search"><Icon name="search"/>
    <input type="search" aria-label={`搜索${label}`} placeholder={mode==='remove'?`搜索${label}`:`搜索或输入新${label}`}
     disabled={mutation.isPending} maxLength={60} value={search} onChange={event=>setSearch(event.target.value)}/>
   </div>
   {canCreate&&<button type="button" className="text-link bulk-create-option" disabled={mutation.isPending||names.length>=10}
    onClick={()=>{choose(custom);setSearch('')}}><Icon name="plus"/>{`新建${label}「${custom}」`}</button>}
   <fieldset className="bulk-material-options" disabled={mutation.isPending}>
    <legend className="sr-only">{`选择${label}`}</legend>
    {options.map(name=><label key={name}><input type="checkbox" checked={selectedKeys.has(key(name))}
     disabled={!selectedKeys.has(key(name))&&names.length>=10} onChange={()=>choose(name)}/><span>{name}</span></label>)}
    {!options.length&&!canCreate&&<p className="small muted">没有匹配的{label}</p>}
   </fieldset>
   <p className="small muted" aria-live="polite">已选 {names.length} 个{label}{names.length===10?'，已达上限':''}</p>
  </>}
  <ErrorBox error={mutation.error}/>
  <div className="expression-delete-actions">
   <button type="button" className="secondary" disabled={mutation.isPending} onClick={onClose}>取消</button>
   <button type="button" className={deleting?'primary expression-delete-confirm':'primary'}
    disabled={mutation.isPending||!items.length||(!deleting&&!names.length)} onClick={submit}>
    {mutation.isPending?(deleting?'删除中…':'保存中…'):deleting?`删除 ${items.length} 份`:'保存调整'}
   </button>
  </div>
 </LibraryDialog>;
}
