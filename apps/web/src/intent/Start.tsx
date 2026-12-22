import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import {groupApi} from '../review/groups';
import {Glyph} from './NotebookIcons';
import {libraryApi} from './api';
import type {ActiveScope,Counts,SceneInfo} from './api';

export function Start({scene,iid,counts,active,folder=false,virtual=false}:{active:ActiveScope|null;scene:Pick<SceneInfo,'id'|'name'>;folder?:boolean;virtual?:boolean;iid?:string;counts:Counts}){
 const cache=useQueryClient();
 const [empty,setEmpty]=useState(false);
 const start=useMutation({
  mutationFn:async(key:string)=>{
   let sid=scene.id;
   if(virtual){
    const summary=await groupApi.summary();
    const root=summary.scenes.find(s=>s.name===scene.name);
    if(!root)throw new Error('文件夹已变化，请刷新后再试');
    sid=root.id;
   }
   return libraryApi.start(sid,iid,!iid&&!folder&&!scene.name.includes(' / '),key);
  },
  onSuccess:({group})=>{
   if(!group){setEmpty(true);return}
   cache.setQueryData(['review','group',group.id],group);
   location.hash='review/'+group.id;
  },onSettled:()=>{void cache.invalidateQueries({queryKey:['review']});void cache.invalidateQueries({queryKey:['scene-library']})},
 });
 const same=active&&active.scene_id===scene.id&&!active.bank_id&&(active.intent_id??undefined)===iid&&
  (iid||active.mode==='review'&&(folder?!active.direct_only:scene.name.includes(' / ')||active.direct_only));
 const count=counts.due+(iid?counts.pending:0);
 return <>
  {active?<a className={'il-button'+(same?'':' il-secondary')} href={'#review/'+active.id}>{same?'继续本组':'继续其他组'}</a>:
   count&&!empty?<button className="il-button" type="button" disabled={start.isPending} onClick={()=>start.mutate(crypto.randomUUID())}>
    <Glyph name="wave"/>{iid?'练这个情景':'复习 '+count+' 项'}
   </button>:<small className="il-next">{counts.next_due_on?'下次复习 '+counts.next_due_on:iid?'暂无可练用法':'暂无到期用法'}</small>}
  {start.error&&<div className="il-warning"><ErrorBox error={start.error}/><a href="#home">回首页查看进度</a></div>}
 </>;
}
