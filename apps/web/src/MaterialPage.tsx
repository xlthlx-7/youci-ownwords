import {useEffect,useRef,useState} from 'react';
import type {api,BulkMaterialOperation,NamedItem,SelectedMaterial} from './api';
import {EXPRESSION_PAGE_SIZE as PAGE_SIZE} from './application-api';
import {Icon} from './Icon';
import {BulkMaterialDialog} from './BulkMaterialDialog';
import {Empty,ErrorBox} from './UI';
import './SceneLibraryBulk.css';

interface Selection {scope:string;items:SelectedMaterial[]}
interface BulkRequest {operation:BulkMaterialOperation;items:SelectedMaterial[]}

interface PageProps {
 scope:string;
 materials:{data?:Awaited<ReturnType<typeof api.previews>>;isPending:boolean;error:unknown};
 search:string;
 unclassified:boolean;
 scenes:NamedItem[];
 tags:NamedItem[];
 offset:number;
 setOffset:(value:number)=>void;
 onStart?:()=>void;
 managing?:boolean;
}

// Keep the selected revisions tied to one page and filter, including in settings.
export function useMaterialPage({scope,materials,search,unclassified,scenes,tags,offset,setOffset,onStart,managing}:PageProps){
 const [selection,setSelection]=useState<Selection|null>(null);
 const [bulkRequest,setBulkRequest]=useState<BulkRequest|null>(null);
 const [bulkFeedback,setBulkFeedback]=useState('');
 const selectPage=useRef<HTMLInputElement>(null);
 const moreButton=useRef<HTMLButtonElement>(null);

 const selectionMode=selection?.scope===scope&&!!scope;
 const materialsOnPage=materials.data?.items||[];
 const visibleIds=new Set(materialsOnPage.map(item=>item.id));
 const selectedItems=selectionMode?selection.items.filter(item=>visibleIds.has(item.id)):[];
 const selectedIds=new Set(selectedItems.map(item=>item.id));
 const allSelected=!!materialsOnPage.length&&selectedItems.length===materialsOnPage.length;
 const total=materials.data?.total||0;
 useEffect(()=>{
  setSelection(current=>current?.scope===scope?current:null);
 },[scope]);
 useEffect(()=>{if(selectionMode)selectPage.current?.focus()},[selectionMode]);
 useEffect(()=>{
  if(selectPage.current)selectPage.current.indeterminate=selectedItems.length>0&&!allSelected;
 },[selectionMode,selectedItems.length,allSelected]);
 useEffect(()=>{
  const count=materials.data?.total;
  if(!bulkRequest&&offset>0&&count!==undefined&&offset>=count)setOffset(Math.max(0,Math.floor((count-1)/PAGE_SIZE)*PAGE_SIZE));
 },[materials.data?.total,offset,bulkRequest]);

 function startSelection(){
  if(!scope||!materialsOnPage.length)return;
  setBulkFeedback('');
  onStart?.();
  setSelection({scope,items:[]});
 }
 function toggleMaterial(item:SelectedMaterial,checked:boolean){
  setSelection(current=>{
   if(current?.scope!==scope)return current;
   const items=current.items.filter(item=>visibleIds.has(item.id));
   if(!checked)return {...current,items:items.filter(selected=>selected.id!==item.id)};
   if(items.length>=PAGE_SIZE||items.some(selected=>selected.id===item.id))return current;
   return {...current,items:[...items,{id:item.id,revision:item.revision}]};
  });
 }
 function togglePage(checked:boolean){
  const snapshots=new Map(selectedItems.map(item=>[item.id,item]));
  setSelection({scope,items:checked?materialsOnPage.slice(0,PAGE_SIZE).map(({id,revision})=>snapshots.get(id)||{id,revision}):[]});
 }
 function openBulk(operation:BulkMaterialOperation){
  if(!selectedItems.length)return;
  setBulkRequest({operation,items:selectedItems});
 }
 function finishBulk(operation:BulkMaterialOperation,count:number){
  setBulkRequest(null);
  setSelection(null);
  setBulkFeedback(operation==='delete'?`已删除 ${count} 份表达`:count===0?'所选材料已符合设置':`已调整 ${count} 份表达的${operation==='scenes'?'场景':'标签'}`);
  requestAnimationFrame(()=>moreButton.current?.focus({preventScroll:true}));
 }

 const materialList=<>
  {selectionMode&&<section className="scene-bulk-toolbar" aria-label="批量选择表达">
   <div className="scene-bulk-count-row">
    <label><input ref={selectPage} type="checkbox" checked={allSelected} disabled={!materialsOnPage.length} onChange={event=>togglePage(event.target.checked)}/>全选本页</label>
    <span className="small muted" role="status">已选 {selectedItems.length} 份</span>
    <button className="text-link" type="button" onClick={()=>{setSelection(null);moreButton.current?.focus({preventScroll:true})}}>取消</button>
   </div>
   <div className="scene-bulk-actions">
    <button className="secondary" type="button" disabled={!selectedItems.length} onClick={()=>openBulk('scenes')}>调整场景</button>
    <button className="secondary" type="button" disabled={!selectedItems.length} onClick={()=>openBulk('tags')}>调整标签</button>
    <button className="secondary scene-bulk-delete" type="button" disabled={!selectedItems.length} onClick={()=>openBulk('delete')}>删除</button>
   </div>
  </section>}
  <ErrorBox error={materials.error}/>
  {materials.isPending?<p className="small muted">正在读取表达…</p>:materialsOnPage.length?
   <div className="scene-expression-list">{materialsOnPage.map(expression=>{
    const preview=expression.sentences.map(sentence=>sentence.en).join(' ');
    return <article key={expression.id} className="scene-expression-row">
     {selectionMode?<label className="scene-bulk-entry">
      <input type="checkbox" checked={selectedIds.has(expression.id)} aria-label={'选择表达：'+expression.title} onChange={event=>toggleMaterial(expression,event.target.checked)}/>
      <span className="scene-bulk-entry-copy"><strong>{expression.title}</strong><span className="scene-expression-preview english">{preview}</span><small className="muted">{expression.sentences.length} 句</small></span>
     </label>:<>
      <h3><a href={'#expression/'+expression.id}>{expression.title}</a></h3>
      <a className="scene-expression-preview english" href={'#expression/'+expression.id}>{preview}</a>
      <div className="row scene-expression-footer"><span className="small muted">{expression.sentences.length} 句</span>
       {managing?<span className="small muted">{expression.scenes.map(s=>s.name).join('、')||'未归类'}</span>:
        <a className="text-link" href={'#train/'+expression.id} aria-label={'复习：'+expression.title}><Icon name="mic"/>复习</a>}
      </div>
     </>}
    </article>;
   })}</div>:!materials.error?<Empty title={unclassified&&!search?'没有未归类的表达':'还没有相关表达'}>{!unclassified&&!managing&&<a className="text-link" href="#new/scene">添加表达</a>}</Empty>:null}
  {total>PAGE_SIZE&&<div className="pagination">
   <button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-PAGE_SIZE))}>上一页</button>
   <span>{offset+1}–{Math.min(offset+PAGE_SIZE,total)}</span>
   <button disabled={offset+PAGE_SIZE>=total} onClick={()=>setOffset(offset+PAGE_SIZE)}>下一页</button>
  </div>}
 </>;
 const bulkDialog=bulkRequest&&<BulkMaterialDialog operation={bulkRequest.operation} items={bulkRequest.items}
   scenes={scenes} tags={tags} onClose={()=>setBulkRequest(null)} onSuccess={count=>finishBulk(bulkRequest.operation,count)}/>;
 return {selectionMode,canSelect:!!materialsOnPage.length&&!materials.error,startSelection,moreButton,bulkFeedback,total,materialList,bulkDialog};
}
