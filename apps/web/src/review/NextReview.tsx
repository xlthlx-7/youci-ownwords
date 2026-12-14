import {useQuery} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import {practiceHref,reviewApi} from './api';

export function NextReview(){
 const next=useQuery({queryKey:['links','next'],queryFn:reviewApi.next,refetchOnMount:'always'});
 return <section className="panel scene-review-entry">
  <h2>用法复习</h2>
  <ErrorBox error={next.error}/>
  {next.isPending?<p>正在检查复习日期…</p>:next.data?.link_id?
   <><p>先看场景，试着自己想起合适的说法。</p>
    <a className="primary button full" href={practiceHref(next.data.link_id)}>练一项用法</a></>:
   !next.isError&&<p>暂时没有到期或待首练的用法。</p>}
 </section>;
}
