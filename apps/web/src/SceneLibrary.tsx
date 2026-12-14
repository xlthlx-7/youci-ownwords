import {LinkMode} from './links/usage';
import {GroupEntry} from './review/GroupControls';
import {GroupsEnabled} from './review/groups';
import {UsageList} from './links/UsageList';
import {useContext,useEffect,useRef,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from './api';
import {EXPRESSION_PAGE_SIZE as PAGE_SIZE} from './application-api';
import type {BulkMaterialOperation,SelectedMaterial} from './api';
import {Icon} from './Icon';
import {BulkMaterialDialog} from './BulkMaterialDialog';
import {LibraryDialog} from './LibraryDialog';
import {useStartReview} from './review-queue';
import {SceneManager,scenePaths} from './SceneManager';
import {TagManager} from './TagManager';
import {ErrorBox,Empty,PageTitle} from './UI';
import {useWordPreferences} from './word-api';
import './SceneLibraryBulk.css';

export const UNCLASSIFIED_SCENE = 'unclassified';
const libraryHref = '#library/scenes';
const unclassifiedHref = libraryHref+'/'+UNCLASSIFIED_SCENE;
interface Selection {scope:string;items:SelectedMaterial[]}
interface BulkRequest {operation:BulkMaterialOperation;items:SelectedMaterial[]}

export function SceneLibrary({filterId,direct=false}:{filterId?:string;direct?:boolean}){
 const {preference,remember}=useWordPreferences();
 const review=useStartReview();
 const linkMode=useContext(LinkMode);
 const groups=useContext(GroupsEnabled);
 const names=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes')});
 const tags=useQuery({queryKey:['tags'],queryFn:api.tags});
 const [selectedRoot,setRoot]=useState(()=>preference('ownwords:scene-root'));
 const [override,setOverride]=useState('');
 const [selectedTag,setTag]=useState('');
 const [search,setSearch]=useState('');
 const [searchOpen,setSearchOpen]=useState(false);
 const [offset,setOffset]=useState(0);
 const [manager,setManager]=useState<'menu'|'scenes'|'tags'|null>(null);
 const [selection,setSelection]=useState<Selection|null>(null);
 const [bulkRequest,setBulkRequest]=useState<BulkRequest|null>(null);
 const [bulkFeedback,setBulkFeedback]=useState('');
 const input=useRef<HTMLInputElement>(null);
 const selectPage=useRef<HTMLInputElement>(null);
 const moreButton=useRef<HTMLButtonElement>(null);

 const scenes=names.data?.items||[];
 const paths=scenePaths(scenes.map(scene=>scene.name||''));
 const roots=paths.filter(path=>!path.includes(' / '));
 const unclassified=filterId===UNCLASSIFIED_SCENE && !override;
 const requested=override||(!unclassified && filterId?scenes.find(scene=>scene.id===filterId)?.name||'':'');
 const root=requested?requested.split(' / ')[0]:roots.includes(selectedRoot)?selectedRoot:roots[0]||'';
 const children=paths.filter(path=>path.startsWith(root+' / '));
 const leaf=requested&&!paths.some(path=>path.startsWith(requested+' / '))?requested:!requested&&root&&!children.length?root:'';
 const directView=direct&&!!requested&&!leaf;
 const showsResults=unclassified||directView||!!requested&&!!leaf;
 const leafTags=!unclassified&&leaf?scenes.find(scene=>scene.name===leaf)?.tags||[]:[];
 const tag=leafTags.some(item=>item.id===selectedTag)?selectedTag:'';
 const materials=useQuery({
  queryKey:['expressions','scene-library',unclassified,leaf,directView?filterId:'',tag,showsResults?search:'',offset],
  queryFn:()=>unclassified?api.unclassified(search,offset):api.previews(showsResults?search:'',directView?filterId||'':'',offset,directView?'':leaf,tag),
  enabled:unclassified||directView||!!leaf,
 });
 const needle=search.trim().toLocaleLowerCase();
 const rendersExpressions=showsResults||!!leaf&&!needle;
 const scope=rendersExpressions?JSON.stringify([unclassified,leaf,directView?filterId:'',tag,showsResults?search:'',offset]):'';
 const selectionMode=selection?.scope===scope&&!!scope;
 const materialsOnPage=materials.data?.items||[];
 const visibleIds=new Set(materialsOnPage.map(item=>item.id));
 const selectedItems=selectionMode?selection.items.filter(item=>visibleIds.has(item.id)):[];
 const selectedIds=new Set(selectedItems.map(item=>item.id));
 const allSelected=!!materialsOnPage.length&&selectedItems.length===materialsOnPage.length;
 const matchesUnclassified=!!needle&&('未归类'.includes(needle)||'未分类'.includes(needle));
 const matches=paths.filter(path=>!paths.some(child=>child.startsWith(path+' / '))
  && (path.toLocaleLowerCase().includes(needle)||scenes.find(scene=>scene.name===path)?.tags?.some(item=>item.name.toLocaleLowerCase().includes(needle))));
 const total=materials.data?.total||0;
 const unclassifiedCount=names.data?.unclassified_count;
 const unclassifiedDescription=unclassifiedCount===undefined?'尚未添加场景的表达':unclassifiedCount+' 份表达';
 const rootScene=scenes.find(scene=>scene.name===root);
 const title=unclassified?'未归类':requested?requested.split(' / ').at(-1)!:'表达库';

 useEffect(()=>{if(searchOpen)input.current?.focus()},[searchOpen]);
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
  setManager(null);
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

 function pickRoot(path:string){
  if(filterId)window.location.hash='library/scenes';
  setRoot(path);
  remember('ownwords:scene-root',path);
  setOverride('');
  setTag('');
  setSearch('');
  setOffset(0);
 }
 function toggleSearch(){
  if(searchOpen){setSearch('');setOffset(0)}
  setSearchOpen(!searchOpen);
 }
 function sceneCard(path:string) {
  const scene=scenes.find(item=>item.name===path);
  if(!scene)return null;
  return <a className="scene-category-card" key={path} href={libraryHref+'/'+scene.id}>
   <span className="scene-category-mark"><Icon name="folder"/></span>
   <span className="scene-category-text"><strong>{path.split(' / ').at(-1)}</strong><small>{scene.expression_count} 份表达</small>{needle&&<small>{path}</small>}</span>
   <Icon name="arrow"/>
  </a>;
 }
 const unclassifiedCard=<a className="scene-category-card" href={unclassifiedHref} aria-label={'未归类 '+unclassifiedDescription}>
  <span className="scene-category-mark"><Icon name="folder"/></span>
  <span className="scene-category-text"><strong>未归类</strong><small>{unclassifiedDescription}</small></span><Icon name="arrow"/>
 </a>;
 const result=<>
  {!!leafTags.length&&<div className="scene-leaf-tags" aria-label="表达标签">
   <button className={!tag?'active':''} aria-pressed={!tag} onClick={()=>{setTag('');setOffset(0)}}>全部</button>
   {leafTags.map(item=><button key={item.id} className={tag===item.id?'active':''} aria-pressed={tag===item.id} onClick={()=>{setTag(item.id);setOffset(0)}}>{item.name}</button>)}
  </div>}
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
       <a className="text-link" href={'#train/'+expression.id} aria-label={'复习：'+expression.title}><Icon name="mic"/>复习</a>
      </div>
     </>}
    </article>;
   })}</div>:!materials.error?<Empty title={unclassified&&!search?'没有未归类的表达':'还没有相关表达'}>{!unclassified&&<a className="text-link" href="#new/scene">添加表达</a>}</Empty>:null}
  {total>PAGE_SIZE&&<div className="pagination">
   <button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-PAGE_SIZE))}>上一页</button>
   <span>{offset+1}–{Math.min(offset+PAGE_SIZE,total)}</span>
   <button disabled={offset+PAGE_SIZE>=total} onClick={()=>setOffset(offset+PAGE_SIZE)}>下一页</button>
  </div>}
 </>;
 const searchLabel=showsResults?'搜索关联材料':'搜索场景或标签';
 const operations=<>
  <button className="toolbar-button" aria-label={searchLabel} aria-expanded={searchOpen} onClick={toggleSearch}><Icon name="search"/></button>
  <button ref={moreButton} className="toolbar-button toolbar-button-more" aria-label="管理场景与标签" aria-haspopup="dialog" onClick={()=>setManager('menu')}><Icon name="more"/></button>
 </>;
 return <>
  <PageTitle title={title} description={requested.includes(' / ')?requested:undefined}
   backHref={filterId?libraryHref:undefined} onBack={!filterId&&override?()=>pickRoot(root):undefined}
   backLabel={requested?root+'场景':'返回表达库'} mobileAction={operations}/>
  <ErrorBox error={names.error||tags.error||review.error}/>
  {bulkFeedback&&<p className="notice small" role="status">{bulkFeedback}</p>}
  {groups&&!selectionMode&&!unclassified&&(requested||root)&&<GroupEntry key={requested||root} scenePath={requested||root}/>}
  {!selectionMode&&!unclassified&&(requested||root)&&<button className="secondary" disabled={review.busy} onClick={()=>void review.start(requested||root)}><Icon name="refresh"/>{review.busy?'准备中…':linkMode?'按原句练习':'复习这个场景'}</button>}
  <div className={'search-row icon-search scene-category-search scene-scope-search'+(searchOpen?' search-open':'')}>
   <Icon name="search"/><input ref={input} type="search" aria-label={searchLabel} placeholder={showsResults?'搜索表达或记忆锚点':'搜索场景 / 标签'} value={search}
    onChange={event=>{setSearch(event.target.value);setOffset(0)}}/>
  </div>
  {linkMode&&!selectionMode&&!unclassified&&(requested||root)&&<>
    <UsageList key={(requested||root)+directView} scope={{scene_path:requested||root,...(directView?{direct:'true' as const}:{})}}/>
    <a className="text-link" href={'#manual/scene/'+encodeURIComponent(requested||root)}>在这个场景添加用法</a>
    {rendersExpressions&&<h3>我的表达 · {total}</h3>}
  </>}
  {showsResults?result:names.isPending?<p className="small muted">正在读取分类…</p>:needle?
   <section className="scene-category-search-results" aria-label="搜索场景结果">
    {matches.map(sceneCard)}{matchesUnclassified&&unclassifiedCard}
    {!matches.length&&!matchesUnclassified&&<Empty title="没有匹配的场景或标签"/>}
   </section>:
   <div className="scene-category-layout">
    <nav className="scene-category-rail" aria-label="一级场景">
     {roots.map(path=><button key={path} className={root===path?'active':''} aria-pressed={root===path} onClick={()=>pickRoot(path)}>{path==='未归类'?'未归类（场景）':path}</button>)}
     <a className={!root?'active':''} href={unclassifiedHref}>未归类</a>
    </nav>
    <section className="scene-category-content" aria-label="场景内容">
     {!root?unclassifiedCard:children.length?<>
      {children.map(sceneCard)}
      {!!rootScene?.expression_count&&<a className="scene-category-card" href={libraryHref+'/'+rootScene.id+'/direct'}>
       <span className="scene-category-text"><strong>未归入子场景</strong><small>{rootScene.expression_count} 份表达</small></span><Icon name="arrow"/>
      </a>}
     </>:leaf?result:null}
    </section>
   </div>}
  {filterId&&!unclassified&&names.data&&!requested&&<p className="small muted">原场景不存在，请重新选择。</p>}
  {manager&&<LibraryDialog title={manager==='menu'?'管理':manager==='scenes'?'管理场景':'管理标签'} onClose={()=>setManager(null)}>
   {manager==='menu'?<div className="scene-management-menu">
    {rendersExpressions&&!selectionMode&&<button disabled={!materialsOnPage.length||!!materials.error} onClick={startSelection}><Icon name="check"/>批量选择<Icon name="arrow"/></button>}
    <button onClick={()=>setManager('scenes')}><Icon name="folder"/>管理场景<Icon name="arrow"/></button>
    <button onClick={()=>setManager('tags')}><Icon name="tag"/>管理标签<Icon name="arrow"/></button>
   </div>:manager==='scenes'?<>
    <label className="small muted">当前场景<select aria-label="选择要管理的场景" value={requested||root} onChange={event=>{setOverride(event.target.value);setTag('')}}>
     {paths.map(path=><option key={path}>{path}</option>)}
    </select></label>
    <SceneManager paths={paths} version={names.data?.version} current={requested||root} onChanged={path=>{setOverride(path);setRoot(path.split(' / ')[0]);setTag('');setOffset(0)}}/>
   </>:<TagManager items={tags.data?.items||[]} onSelect={id=>{
    setManager(null);setOffset(0);
    if(leafTags.some(item=>item.id===id)){setTag(id);return}
    const target=scenes.find(scene=>scene.tags?.some(item=>item.id===id)&&!paths.some(path=>path.startsWith((scene.name||'')+' / ')));
    if(target?.name){setOverride(target.name);setRoot(target.name.split(' / ')[0]);setTag(id);setSearch('')}
    else {setSearch(tags.data?.items.find(item=>item.id===id)?.name||'');setSearchOpen(true)}
   }}/>}
  </LibraryDialog>}
  {bulkRequest&&<BulkMaterialDialog operation={bulkRequest.operation} items={bulkRequest.items}
   scenes={scenes} tags={tags.data?.items||[]} onClose={()=>setBulkRequest(null)} onSuccess={count=>finishBulk(bulkRequest.operation,count)}/>}
 </>;
}
