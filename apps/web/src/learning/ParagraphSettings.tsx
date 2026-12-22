import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {request} from '../api';
import {ErrorBox} from '../UI';
import {send} from './api';
import './ParagraphSettings.css';

type Preference={max_sentences:number;difficulty:number;revision:number};
const key=['paragraph-preferences'];
const url='/api/v1/paragraph-preferences';
const levels=['简单','适中','进阶'];
const examples=[
 'Can we postpone the meeting to Friday?',
 'Can we postpone our meeting until Friday?',
 'Would it be possible to postpone our meeting until Friday?',
];

export function ParagraphSettings(){
 const pref=useQuery({queryKey:key,queryFn:()=>request<Preference>(url),retry:false});
 return <section className="settings-group">
  <h2>短段落生成</h2>
  {pref.data?<Editor key={pref.data.revision} initial={pref.data}/>:pref.isPending?<p>正在读取…</p>:
   <><ErrorBox error={pref.error}/><button className="text-link" onClick={()=>void pref.refetch()}>重新读取</button></>}
 </section>;
}
function Editor({initial}: {initial:Preference}){
 const cache=useQueryClient();
 const [limit,setLimit]=useState(initial.max_sentences);
 const [level,setLevel]=useState(initial.difficulty);
 const changed=limit!==initial.max_sentences||level!==initial.difficulty;
 const save=useMutation({
  mutationFn:()=>send<Preference>(url,{max_sentences:limit,difficulty:level,expected_revision:initial.revision,client_request_id:crypto.randomUUID()}),
  onSuccess:data=>{cache.setQueryData(key,data)},
 });
 return <div className="story-settings">
  <fieldset disabled={save.isPending}><legend>每段最多几句</legend>
   <div>{[1,2,3,4,5].map(n=><button type="button" key={n} aria-pressed={n===limit} onClick={()=>setLimit(n)}>{n} 句</button>)}</div>
  </fieldset>
  <fieldset disabled={save.isPending}><legend>难度系数</legend>
   <div>{levels.map((name,i)=><button type="button" key={name} aria-pressed={level===i+1} onClick={()=>setLevel(i+1)}>{i+1} · {name}</button>)}</div>
  </fieldset>
  <p lang="en" aria-live="polite">{examples[level-1]}</p>
  <small role="status">{changed?'保存后用于下一次生成。':('已设置为最多 '+limit+' 句，难度'+levels[level-1]+'。')}内容简短时可少于上限，已有表达不变。</small>
  {changed&&<button className="primary full" disabled={save.isPending} onClick={()=>save.mutate()}>{save.isPending?'正在保存…':'保存生成偏好'}</button>}
  {save.error&&<><ErrorBox error={save.error}/><button className="text-link" onClick={()=>void cache.invalidateQueries({queryKey:key})}>重新读取</button></>}
 </div>;
}
