import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api,ApiError} from '../api';
import {colors,Folder} from './NotebookIcons';
import {Icon} from '../Icon';
import {ErrorBox} from '../UI';
import {scenePaths} from '../SceneManager';
import {refreshMaterialViews} from '../expression-cache';
import {HomeSheet} from '../home/HomeSheet';
import {categoryKey,isMode,normalizeScene,validScene} from '../learning/sceneCatalog';
import {learnHref,libraryApi} from './api';
import type {SceneInfo} from './api';

type Tree=Awaited<ReturnType<typeof api.names>>;
type Close=()=>void;
type Sheet={close:Close;back?:Close};
type Edit={source:string;rootOnly?:boolean;parent?:string};
type Props=Sheet&({initial:'create'|'manage';parent?:string}|{initial:'detail';scene:Pick<SceneInfo,'name'|'id'>});

export function EditScene({scene}:{scene:Pick<SceneInfo,"name"|"id">}){
 const [open,setOpen]=useState(false);
 return <>
  <button type="button" className="il-edit" aria-label="编辑场景" aria-haspopup="dialog" onClick={()=>setOpen(true)}><Icon name="more"/></button>
  {open&&<SceneManagement initial="detail" scene={scene} close={()=>setOpen(false)}/>}
 </>;
}

export function SceneManagement(props:Props){
 const {close,back}=props;
 const [edit,setEdit]=useState<Edit|undefined>(()=>props.initial==='manage'?undefined:
  props.initial==='detail'?{source:props.scene.name}:{source:'',rootOnly:!props.parent,parent:props.parent});
 const [created,setCreated]=useState('');
 const [search,setSearch]=useState('');
 const tree=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes'),retry:false});
 const items=tree.data?.items??[];
 const paths=scenePaths(items.map(s=>s.name||''));
 const failed=props.initial==='detail'&&tree.data&&!(props.scene.id?items.some(s=>s.id===props.scene.id&&s.name===props.scene.name):paths.includes(props.scene.name));
 const title=edit?.source?'编辑场景':edit?.rootOnly?'新增分类':edit?'新增场景':'管理场景';
 const manage=()=>{setSearch('');setCreated('');setEdit(undefined)};
 if(created)return <HomeSheet title={created.includes(' / ')?'已新增场景':'已新增分类'} close={close} back={manage}>
  <div className="il-created">
   <strong>{created}</strong>
   <p>已添加到场景库。可以在这个文件夹里记录表达。</p>
   <a className="il-button" href={learnHref(created)}><Icon name="plus"/>记录表达</a>
   <button type="button" className="il-quiet" onClick={manage}>管理场景</button>
  </div>
 </HomeSheet>;
 if(tree.isError||!tree.data||failed)return <HomeSheet title={title} close={close} back={back}>
  {tree.isPending?<p role="status">正在读取场景…</p>:failed?<p role="alert">场景已变化，请返回场景库重新选择。</p>:
   <><ErrorBox error={tree.error}/><button className="il-quiet" onClick={()=>void tree.refetch()}>重新读取</button></>}
 </HomeSheet>;
 if(edit)return <SceneForm edit={edit} tree={tree.data} close={close}
  back={props.initial!=='manage'?back:manage}
  saved={path=>{
   if(!edit.source)setCreated(path);
   else if(props.initial==='detail'){
    close();
    if(path.includes(' / ')!==edit.source.includes(' / '))location.replace('#library/scenes/'+props.scene.id);
   }else manage();
  }}/>;

 const rows=paths.filter(path=>categoryKey(path).includes(categoryKey(search)));
 const byName=new Map(items.map(item=>[item.name,item]));
 const childCounts=new Map<string,number>();
 for(const path of paths){
  const [root,child]=path.split(' / ');
  if(child)childCounts.set(root,(childCounts.get(root)??0)+1);
 }
 return <HomeSheet title="管理场景" close={close} back={back} footer={<div className="il-sheet-actions">
  <button type="button" onClick={()=>setEdit({source:''})}><Icon name="plus"/>新增场景</button>
 </div>}>
  {paths.length>5&&<input type="search" aria-label="搜索场景名称" placeholder="搜索场景名称" value={search} onChange={e=>setSearch(e.target.value)}/>}
  {!rows.length&&<p>{search?'没有匹配的场景':'还没有场景，可以从新增场景开始。'}</p>}
  {rows.map(path=>{
   const item=byName.get(path);
   const [root,child]=path.split(' / ');
   const children=!child&&childCounts.get(root);
   return <button type="button" key={path} aria-label={'编辑 '+path}
    className={'il-manager-row'+(child?' is-child':'')} onClick={()=>setEdit({source:path})}>
    <span>{child&&!search?'↳ '+child:child?path:root}</span>
    <small>{children?children+' 个子场景':(item?.expression_count||0)+' 份表达'}</small>
    <Icon name="edit"/>
   </button>;
  })}
 </HomeSheet>;
}

function SceneForm({tree,edit,close,back,saved}:Sheet&{
 tree:Tree;edit:Edit;saved:(path:string)=>void;
}){
 const cache=useQueryClient();
 // Freeze both names and version while editing. A background refresh must not
 // authorize a write to a different scene which has acquired the old name.
 const [original]=useState(tree);
 const {source,rootOnly}=edit;
 const parts=source.split(' / ');
 const [parent,setParent]=useState(edit.parent||(parts.length===2?parts[0]:''));
 const [color,setColor]=useState<number>();
 const [name,setName]=useState(parts.at(-1)??'');
 const [deleting,setDeleting]=useState(false);
 const paths=scenePaths(original.items.map(s=>s.name||''));
 const item=original.items.find(s=>s.name===source);
 const children=source?paths.filter(p=>p.startsWith(source+' / ')):[];
 const target=normalizeScene((parent?parent+' / ':'')+name);
 const title=source?'编辑场景':rootOnly?'新增分类':'新增场景';
 const hint=!name.trim()?'':/[／/]/.test(name)?'名称里不能包含斜杠，请用上级分类设置层级。':
  isMode(target)?'请选择具体名称，智能匹配和默认是学习选项。':
  !validScene(target)||children.some(p=>!validScene(target+p.slice(source.length)))?'完整场景路径不能超过 40 个字符。':
  paths.some(p=>p!==source&&categoryKey(p)===categoryKey(target))?'已存在同名场景。':'';
 const save=useMutation({
  mutationFn:()=>api.changeScene({name:normalizeScene(name),parent_path:parent,expected_version:original.version,
   ...(source?{source_path:source}:color!==undefined&&!parent?{folder_color:color}:{})}),
  onSuccess:async({path})=>{await refreshMaterialViews(cache);saved(path)},
  onError:error=>{if(error instanceof ApiError&&error.status===409)void refreshMaterialViews(cache)},
 });
 if(deleting&&item)return <ConfirmRemoval sid={item.id} name={source} close={close} back={()=>setDeleting(false)}/>;
 const cancel=()=>{if(!save.isPending)(back||close)()};
 return <HomeSheet title={title} close={()=>{if(!save.isPending)close()}} back={back&&cancel}>
  <form className="il-form" onSubmit={e=>{e.preventDefault();if(!hint&&name.trim()&&target!==source&&!save.isPending)save.mutate()}}>
   <label>{rootOnly?'分类名称':'场景名称'}
    <input required value={name} placeholder={rootOnly?'例如，亲子时光':'例如，和同事同步进度'} disabled={save.isPending}
     onChange={e=>{save.reset();setName(e.target.value)}}/>
   </label>
   {!rootOnly&&!children.length&&<label>上级分类
    <select value={parent} disabled={save.isPending} onChange={e=>{save.reset();setParent(e.target.value)}}>
     <option value="">无上级 · 一级分类</option>
     {paths.filter(p=>!p.includes(' / ')&&p!==source).map(p=><option key={p}>{p}</option>)}
    </select>
   </label>}
   {!!children.length&&<p>改名会同步更新下属的 {children.length} 个场景。请先移走或删除子场景，再删除这个分类。</p>}
   {rootOnly&&<div><small>图标颜色（可选）</small><div className="nb-colors" role="group" aria-label="图标颜色">{colors.map((c,i)=>
    <button key={c} type="button" aria-pressed={color===i} disabled={save.isPending}
     aria-label={['蓝色','绿色','橙色','紫色','粉色','青色'][i]} onClick={()=>setColor(color===i?undefined:i)}>
     <Folder name={normalizeScene(name)} color={i} cover/>
    </button>)}</div></div>}
   {hint&&<p role="alert">{hint}</p>}
   <ErrorBox error={save.error}/>
   <button className="il-button" disabled={save.isPending||!name.trim()||!!hint||target===source} type="submit">
    {save.isPending?'正在保存…':source?'保存修改':rootOnly?'保存分类':'保存场景'}
   </button>
   {item&&!children.length&&<button className="il-quiet il-danger" type="button" disabled={save.isPending}
    onClick={()=>setDeleting(true)}><Icon name="trash"/>删除场景</button>}
  </form>
 </HomeSheet>;
}

function ConfirmRemoval({sid,name,close,back}:Sheet&{sid:string;name:string}){
 const cache=useQueryClient();
 // Never refresh a confirmation under the user's finger. The server checks this snapshot again.
 const plan=useQuery({queryKey:['scene-removal',sid],queryFn:()=>libraryApi.removal(sid),
  gcTime:0,staleTime:Infinity,retry:false,refetchOnWindowFocus:false});
 const remove=useMutation({
  mutationFn:(version:string)=>libraryApi.removeScene(sid,version),
  onSuccess:()=>{
   // Invalidate before navigation. Refetching the outgoing detail would request a deleted ID.
   const staying=location.hash==='#library/scenes';
   void refreshMaterialViews(cache,staying?'active':'none');
   close();
   if(!staying)location.replace('#library/scenes');
  },
  onError:()=>void refreshMaterialViews(cache),
 });
 const data=plan.data;
 const cancel=()=>{if(!remove.isPending)back?.()};
 return <HomeSheet title="删除场景？" close={()=>{if(!remove.isPending)close()}} back={cancel}>
  <div className="il-confirm">
   <strong>{name}</strong>
   {plan.isPending&&<p role="status">正在核对关联表达…</p>}
   <ErrorBox error={plan.error||remove.error}/>
   {data&&(data.name!==name?<p role="alert">场景名称已变化，请重新选择。</p>:<>
    {data.expressions?<p>保留全部 {data.expressions} 份表达，其中 {data.unclassified} 份将变为「未归类」。失去例句的用法会暂停，历史成绩保留。</p>:
     <p>此场景没有关联表达。删除后仍会保留历史成绩。</p>}
    <div className="il-actions">
     <button type="button" className="il-button il-secondary" disabled={remove.isPending} onClick={cancel}>取消</button>
     <button type="button" className="il-button il-destructive" disabled={remove.isPending||remove.isError}
      onClick={()=>remove.mutate(data.version)}>{remove.isPending?'正在删除…':'确认删除'}</button>
    </div>
   </>)}
  </div>
 </HomeSheet>;
}
