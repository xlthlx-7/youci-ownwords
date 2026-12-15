import type {QueryClient} from '@tanstack/react-query';
import type {QueueItem} from './review-queue';

export function forgetDeletedMaterials(cache:QueryClient,storage:Pick<Storage,'getItem'|'setItem'>,ids:string[]){
 const removed=new Set(ids);
 for(const key of ['ownwords:sentence-queue','ownwords:sentence-queue:v3'])try{
  const queue=JSON.parse(storage.getItem(key)||'[]') as QueueItem[];
  const remaining=queue.filter(item=>!removed.has(item.expression_id));
  if(remaining.length!==queue.length)storage.setItem(key,JSON.stringify(remaining));
 }catch{/* Local storage can be unavailable after the server has deleted the materials. */}
 for(const id of removed){
  cache.removeQueries({queryKey:['expression',id],exact:true});
  cache.removeQueries({queryKey:['training',id],exact:true});
 }
}

const materialViews=new Set(['scene-library','review','learning','meanings','links','expression','expressions','training','names','words','word','collected-word',
 'wordbanks','bank','bank-management','bank-learning','bank-word-learning','tags']);

export function refreshMaterialViews(cache:QueryClient,refetchType:'active'|'none'='active'){
 return cache.invalidateQueries({refetchType,predicate:query=>materialViews.has(String(query.queryKey[0]))});
}
