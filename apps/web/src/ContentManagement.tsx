import {useQuery} from '@tanstack/react-query';
import {useState} from 'react';
import {api} from './api';
import type {NamedItem} from './api';
import {useMaterialPage} from './MaterialPage';
import {scenePaths} from './SceneManager';
import {TagManager} from './TagManager';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
import './ContentManagement.css';

const content='#settings/content';
const none='unclassified';

export function ContentManagement({view,tag,library=false}:{view?:string;tag?:string;library?:boolean}){
 const tags=useQuery({queryKey:['tags'],queryFn:api.tags,enabled:!library});
 if(library)return <>
  <PageTitle title="未归类的表达" backHref="#library/scenes" backLabel="返回场景库"/>
  <Expressions tags={[]} unclassified library/>
 </>;
 return <>
  <PageTitle title="内容管理" backHref="#settings" backLabel="返回设置"/>
  <nav className="content-tabs" aria-label="内容管理">
   <a href={content} aria-current={view!=='tags'?'page':undefined}><Icon name="cards"/>批量管理表达</a>
   <a href={content+'/tags'} aria-current={view==='tags'?'page':undefined}><Icon name="tag"/>管理标签</a>
  </nav>
  <ErrorBox error={tags.error}/>
  {view==='tags'?tags.isPending?<p role="status">正在读取标签…</p>:
   <TagManager items={tags.data?.items||[]} onSelect={id=>{location.hash=content+'/tag/'+encodeURIComponent(id)}}/>:
   <Expressions tags={tags.data?.items||[]} unclassified={view===none} initialTag={view==='tag'?tag:undefined}/>}
 </>;
}

function Expressions({tags,initialTag,unclassified=false,library=false}:{
 tags:NamedItem[];initialTag?:string;unclassified?:boolean;library?:boolean;
}){
 const names=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes'),enabled:!library});
 const [search,setSearch]=useState('');
 const [offset,setOffset]=useState(0);
 const [tag,setTag]=useState(initialTag||'');
 const [scene,setScene]=useState(unclassified?none:'');
 const scenes=names.data?.items||[];
 const paths=scenePaths(scenes.map(s=>s.name||''));
 const path=scene.startsWith('scene:')?scene.slice('scene:'.length):'';
 const query=[search,scene,tag,offset];
 const materials=useQuery({
  queryKey:['expressions','content',...query],
  queryFn:()=>scene===none?api.unclassified(search,offset):api.previews(search,'',offset,path,tag),
 });
 const page=useMaterialPage({scope:JSON.stringify(query),materials,search,unclassified:scene===none,
  scenes,tags,offset,setOffset,managing:true});
 return <section className="content-materials" aria-label="表达列表">
  <div className="content-filters">
   <label><Icon name="search"/><input type="search" value={search} maxLength={100} aria-label="搜索表达" placeholder="搜索表达或记忆锚点"
    onChange={e=>{setSearch(e.target.value);setOffset(0)}}/></label>
   {!library&&<>
    <select aria-label="筛选场景" value={scene} onChange={e=>{
     setScene(e.target.value);setOffset(0);if(e.target.value===none)setTag('');
    }}>
     <option value="">全部场景</option><option value={none}>未归类</option>
     {path&&!paths.includes(path)&&<option value={scene}>{path}（已变更）</option>}
     {paths.map(p=><option key={p} value={'scene:'+p}>{p}</option>)}
    </select>
    <select aria-label="筛选标签" value={tag} disabled={scene===none} onChange={e=>{setTag(e.target.value);setOffset(0)}}>
     <option value="">全部标签</option>
     {tags.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}
    </select>
   </>}
  </div>
  <ErrorBox error={names.error}/>
  {page.bulkFeedback&&<p className="notice small" role="status">{page.bulkFeedback}</p>}
  {!page.selectionMode&&<div className="content-summary">
   <span className="muted small">{materials.isPending?'正在读取…':'共 '+page.total+' 份表达'}</span>
   {library?<a className="text-link" href={content+'/'+none}>批量整理<Icon name="arrow"/></a>:
    <button className="text-link" type="button" ref={page.moreButton} disabled={!page.canSelect} onClick={page.startSelection}>
     <Icon name="check"/>批量选择
    </button>}
  </div>}
  {page.materialList}
  {page.bulkDialog}
 </section>;
}
