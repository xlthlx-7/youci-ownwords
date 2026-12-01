import {Icon} from './Icon';
import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from './api';
import type {NamedItem} from './api';

export function TagManager({items,onSelect}:{items:NamedItem[];onSelect:(id:string)=>void}) {
  const cache=useQueryClient();
  const [editing,setEditing]=useState<{item?:NamedItem;name:string}|null>(null);
  const [notice,setNotice]=useState('');
  const save=useMutation({mutationFn:(value:{item?:NamedItem;name:string})=>api.saveTag(value.name.trim(),value.item),onSuccess:async()=>{
    setEditing(null);setNotice('标签已保存，关联材料同步保留。');await cache.invalidateQueries();
  }});
  return <section className="tag-management" aria-label="管理表达标签">
    <div className="section-heading compact"><h2>表达标签</h2><button className="secondary" disabled={save.isPending} onClick={()=>{save.reset();setNotice('');setEditing({name:''})}}><Icon name="plus"/>新增标签</button></div>
    <p className="small muted">用于沟通意图或能力主题，可跨场景筛选材料。重命名会同步到关联材料。</p>
    {notice&&<p className="small muted" role="status">{notice}</p>}
    {editing&&<form className="panel tag-form" onSubmit={e=>{e.preventDefault();save.mutate(editing)}}>
      <label htmlFor="tag-name">{editing.item?'重命名标签':'新标签名称'}</label>
      <input autoFocus id="tag-name" required maxLength={30} disabled={save.isPending} value={editing.name} onChange={e=>setEditing({...editing,name:e.target.value})} placeholder="例如：主动担责"/>
      {save.error&&<p className="error" role="alert">{save.error.message}</p>}
      <div className="scene-actions"><button className="primary" disabled={save.isPending} type="submit">{save.isPending?'正在保存……':'保存标签'}</button><button className="secondary" disabled={save.isPending} type="button" onClick={()=>{setEditing(null);save.reset()}}>取消</button></div>
      {save.error&&<button type="button" className="text-link" onClick={async()=>{await cache.invalidateQueries({queryKey:['tags']});setEditing(null);save.reset()}}>重新载入标签</button>}
    </form>}
    <div className="tag-catalog">{items.map(t=><div className="tag-catalog-row" key={t.id}><button className="tag quiet" onClick={()=>onSelect(t.id)}>{t.name}</button><span className="small muted">{t.expression_count} 份表达</span><button className="text-link" disabled={save.isPending} onClick={()=>{save.reset();setNotice('');setEditing({item:{...t},name:t.name||''})}}><Icon name="edit"/>重命名<span className="sr-only">{t.name}</span></button></div>)}</div>
    {!items.length&&<p className="footnote">还没有表达标签，可以直接新增，或在生成材料后保存 AI 推荐的标签。</p>}
  </section>;
}
