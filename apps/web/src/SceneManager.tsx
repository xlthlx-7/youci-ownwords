import {Icon} from './Icon';
import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from './api';

export function scenePaths(names:string[]):string[] {
  return [...new Set(names.flatMap(name=>name.split(' / ').map((_,i,parts)=>parts.slice(0,i+1).join(' / '))))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
}
interface Edit {source:string;name:string;parent:string;version:string}
export function SceneManager({paths,version,current,onChanged}:{paths:string[];version?:string;current:string;onChanged:(path:string)=>void}) {
  const cache=useQueryClient();
  const [edit,setEdit]=useState<Edit|null>(null);
  const [notice,setNotice]=useState('');
  const mutation=useMutation({mutationFn:(value:Edit)=>api.changeScene({name:value.name.trim(),parent_path:value.parent,expected_version:value.version,...(value.source?{source_path:value.source}:{})}),onSuccess:async result=>{
    setNotice(edit?.source?'分类已更新，下级分类和材料关联已同步保留。':'分类已新增，可以继续添加下级分类。');
    setEdit(null);onChanged(result.path);await cache.invalidateQueries();
  }});
  const open=(source:string)=>{
    const parts=source.split(' / ');
    mutation.reset();setNotice('');setEdit({source,name:source?parts.at(-1)!:'',parent:source?parts.slice(0,-1).join(' / '):current,version:version!});
  };
  const target=edit?`${edit.parent?edit.parent+' / ':''}${edit.name.trim()}`:'';
  return <section className="scene-management" aria-label="管理场景分类">
    <div className="scene-actions"><button className="secondary" disabled={!version||mutation.isPending} onClick={()=>open('')}><Icon name="plus"/>新增分类</button>{current&&<button className="secondary" disabled={!version||mutation.isPending} onClick={()=>open(current)}><Icon name="edit"/>重命名 / 调整上级</button>}</div>
    {notice&&<p className="small muted" role="status">{notice}</p>}
    {edit&&<form className="panel scene-form" onSubmit={e=>{e.preventDefault();mutation.mutate(edit)}}>
      <h3>{edit.source?'编辑场景分类':'新增场景分类'}</h3>
      <fieldset disabled={mutation.isPending}>
        <label htmlFor="scene-category-name">分类名称</label>
        <input autoFocus id="scene-category-name" required maxLength={40} value={edit.name} placeholder="例如：项目出现问题" onChange={e=>setEdit({...edit,name:e.target.value})}/>
        <label htmlFor="scene-category-parent">上级分类</label>
        <select id="scene-category-parent" value={edit.parent} onChange={e=>setEdit({...edit,parent:e.target.value})}>
          <option value="">无上级 · 一级分类</option>
          {paths.filter(path=>!path.includes(' / ')).filter(path=>!edit.source||(path!==edit.source&&!path.startsWith(edit.source+' / '))).map(path=><option key={path} value={path}>{path}</option>)}
        </select>
        <p className="small muted">保存位置：{target||'请填写分类名称'}。最多两层，完整路径不超过40字符。{edit.source?'更改会应用到全部下级分类和关联材料。':''}</p>
        {mutation.error&&<p className="error" role="alert">{mutation.error.message}</p>}
        <div className="scene-actions"><button className="primary" type="submit">{mutation.isPending?'正在保存……':'保存分类'}</button><button type="button" className="secondary" onClick={()=>{setEdit(null);mutation.reset()}}>取消</button></div>
      </fieldset>
      {mutation.error&&<button type="button" className="text-link" onClick={async()=>{await cache.invalidateQueries({queryKey:['names','scenes']});setEdit(null);mutation.reset();setNotice('分类已重新载入，请重新选择分类进行编辑。')}}>重新载入分类</button>}
    </form>}
  </section>;
}
