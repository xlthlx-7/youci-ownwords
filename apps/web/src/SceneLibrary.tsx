import {LinkMode} from './links/usage';
import {GroupEntry} from './review/GroupControls';
import {GroupsEnabled} from './review/groups';
import {UsageList} from './links/UsageList';
import {useContext,useEffect,useRef,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from './api';
import {useMaterialPage} from './MaterialPage';
import {Icon} from './Icon';
import {LibraryDialog} from './LibraryDialog';
import {useStartReview} from './review-queue';
import {SceneManager,scenePaths} from './SceneManager';
import {TagManager} from './TagManager';
import {ErrorBox,Empty,PageTitle} from './UI';
import {useWordPreferences} from './word-api';

export const UNCLASSIFIED_SCENE = 'unclassified';
const libraryHref = '#library/scenes';
const unclassifiedHref = libraryHref+'/'+UNCLASSIFIED_SCENE;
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
 const input=useRef<HTMLInputElement>(null);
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
 const {selectionMode,canSelect,startSelection,moreButton,bulkFeedback,total,materialList,bulkDialog}=useMaterialPage({
  scope,materials,search,unclassified,scenes,tags:tags.data?.items||[],offset,setOffset,onStart:()=>setManager(null),
 });
 const matchesUnclassified=!!needle&&('未归类'.includes(needle)||'未分类'.includes(needle));
 const matches=paths.filter(path=>!paths.some(child=>child.startsWith(path+' / '))
  && (path.toLocaleLowerCase().includes(needle)||scenes.find(scene=>scene.name===path)?.tags?.some(item=>item.name.toLocaleLowerCase().includes(needle))));
 const unclassifiedCount=names.data?.unclassified_count;
 const unclassifiedDescription=unclassifiedCount===undefined?'尚未添加场景的表达':unclassifiedCount+' 份表达';
 const rootScene=scenes.find(scene=>scene.name===root);
 const title=unclassified?'未归类':requested?requested.split(' / ').at(-1)!:'表达库';

 useEffect(()=>{if(searchOpen)input.current?.focus()},[searchOpen]);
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
  {materialList}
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
    {rendersExpressions&&!selectionMode&&<button disabled={!canSelect} onClick={startSelection}><Icon name="check"/>批量选择<Icon name="arrow"/></button>}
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
  {bulkDialog}
 </>;
}
