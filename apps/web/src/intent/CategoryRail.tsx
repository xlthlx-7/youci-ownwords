import {useLayoutEffect,useRef,useState} from 'react';
import {Icon} from '../Icon';
import {HomeSheet} from '../home/HomeSheet';
import {catalog,categoryKey} from '../learning/sceneCatalog';
import {categoryHref} from './api';
import type {Category} from './api';
import {SceneManagement} from './SceneManagement';

const presets=new Set([...catalog.core,...catalog.extra].map(categoryKey));
type Choices={categories:Category[];selected?:string};

function CategoryPicker({categories,selected,close,open}:Choices&{
 close:()=>void;open:(page:'create'|'manage')=>void;
}){
 const [search,setSearch]=useState('');
 const filtered=categories.filter(c=>categoryKey(c.name).includes(categoryKey(search)));
 const standard=filtered.filter(c=>presets.has(categoryKey(c.name)));
 const custom=filtered.filter(c=>!presets.has(categoryKey(c.name)));
 function grid(rows:Category[]){
  return <div className="il-category-grid">{rows.map(c=>
   <a key={c.id} href={categoryHref(c.id)} onClick={close}
    aria-current={selected===c.id?'page':undefined} title={c.name}>
    {selected===c.id&&<Icon name="check"/>}<span>{c.name}</span>
   </a>)}</div>;
 }
 return <HomeSheet title="选择场景分类" close={close} footer={<div className="il-sheet-actions">
  <button type="button" onClick={()=>open('create')}><Icon name="plus"/>新增分类</button>
  <button type="button" onClick={()=>open('manage')}><Icon name="folder"/>管理场景</button>
 </div>}>
  {categories.length>9&&<input type="search" aria-label="搜索分类" placeholder="搜索分类" value={search} onChange={e=>setSearch(e.target.value)}/>}
  {!!standard.length&&grid(standard)}
  {!!custom.length&&<><h3 className="il-grid-label">我的自定义分类</h3>{grid(custom)}</>}
  {!filtered.length&&<p role="status">{search?'没有匹配的分类':'保存表达后，对应分类会出现在这里。'}</p>}
 </HomeSheet>;
}

export function CategoryRail({categories,selected}:Choices){
 const [page,setPage]=useState<'choose'|'create'|'manage'>();
 const rail=useRef<HTMLDivElement>(null);
 const close=()=>setPage(undefined);
 useLayoutEffect(()=>{
  const el=rail.current;
  if(!el)return;
  function updateEdges(){
   if(!el)return;
   el.toggleAttribute('data-left',el.scrollLeft>1);
   el.toggleAttribute('data-right',el.scrollWidth-el.clientWidth-el.scrollLeft>1);
  }
  function reveal(){
   if(!el)return;
   const active=el.querySelector<HTMLElement>('[aria-current]');
   if(active){
    const start=active.offsetLeft, end=start+active.offsetWidth;
    if(start<el.scrollLeft+16||end>el.scrollLeft+el.clientWidth-16){
     el.scrollLeft=(start+end-el.clientWidth)/2;
    }
   }
   updateEdges();
  }
  reveal();
  // Resize and selection should reveal the current pill. User scrolling must stay free.
  const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);
  observer?.observe(el);
  el.addEventListener('scroll',updateEdges,{passive:true});
  return ()=>{observer?.disconnect();el.removeEventListener('scroll',updateEdges)};
 },[categories,selected]);

 return <>
  <nav className="il-categories" aria-label="场景分类">
   {categories.length>0?<div className="il-category-scroll" ref={rail}>
    {categories.map(c=><a key={c.id} href={categoryHref(c.id)}
     aria-current={selected===c.id?'page':undefined} title={c.name}><span>{c.name}</span></a>)}
   </div>:<span className="il-category-empty">场景分类</span>}
   <button type="button" aria-haspopup="dialog" aria-expanded={!!page} aria-label="选择场景分类"
    title="选择场景分类" onClick={()=>setPage('choose')}><Icon name="down"/></button>
  </nav>
  {page==='choose'&&<CategoryPicker categories={categories} selected={selected} close={close} open={setPage}/>}
  {(page==='create'||page==='manage')&&<SceneManagement initial={page} close={close} back={()=>setPage('choose')}/>}
 </>;
}
