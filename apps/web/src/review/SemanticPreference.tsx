import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import {reviewApi} from './api';

export function SemanticPreference(){
 const cache=useQueryClient();
 const key=['review-preferences'];
 const pref=useQuery({queryKey:key,queryFn:reviewApi.preferences});
 const change=useMutation({
  mutationFn:()=>reviewApi.consent(!pref.data!.semantic_enabled,pref.data!.revision),
  onSuccess:data=>cache.setQueryData(key,data),onError:()=>void pref.refetch(),
 });
 const value=pref.data;
 return <section className="settings-group">
  <h2>用法练习</h2>
  <div className="settings-list"><div>
   <strong>语义核验</strong>
   <p>开启后，提交完整回答时会向文本 AI 发送本题问题、表达意图、目标语块及义项和本次转写，消耗 AI 额度。不会发送录音。</p>
   <p className="footnote">关闭后仍能自查，无法记为独立使用。已经发出的请求无法撤回。</p>
   {value&&!value.available&&<p>服务暂未开放或未配置。</p>}
   {value&&<button className="secondary" disabled={change.isPending||(!value.available&&!value.semantic_enabled)}
     onClick={()=>change.mutate()}>{value.semantic_enabled?'关闭语义核验':'开启语义核验'}</button>}
   <ErrorBox error={pref.error||change.error}/>
  </div></div>
 </section>;
}
