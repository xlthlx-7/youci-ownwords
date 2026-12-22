import {useState,useEffect,useLayoutEffect,useRef,useCallback} from 'react';
import {useInfiniteQuery,useQueryClient} from '@tanstack/react-query';
import {ErrorBox} from '../UI';
import type {Page} from './api';

export function usePages<T extends Page<unknown>>(keys:string[],load:(cursor?:string)=>Promise<T>,enabled=true){
 return useInfiniteQuery({queryKey:['scene-library',...keys],queryFn:({pageParam})=>load(pageParam),
  initialPageParam:undefined as string|undefined,getNextPageParam:page=>page.next_cursor??undefined,
  enabled,retry:false,staleTime:0,gcTime:keys[0]==='search'?120000:300000});
}
export function More({list}:{list:{hasNextPage:boolean;isFetching:boolean;fetchNextPage:()=>Promise<unknown>;error:unknown;refetch:()=>Promise<unknown>}}){
 if(list.error)return <div className="il-empty"><ErrorBox error={list.error}/><button type="button" onClick={()=>void list.refetch()}>重新读取</button></div>;
 if(!list.hasNextPage)return null;
 return <button type="button" className="il-more" disabled={list.isFetching} onClick={()=>void list.fetchNextPage()}>{list.isFetching?'正在读取…':'加载更多'}</button>;
}

export function useDebouncedText(value:string){
 const [text,setText]=useState(()=>value.trim());
 useEffect(()=>{
  const timer=setTimeout(()=>setText(value.trim()),220);
  return ()=>clearTimeout(timer);
 },[value]);
 return text;
}


type ReturnPoint={query:string;scroll:number;only:boolean};

// The history entry carries a random key only. Queries and positions live in the
// signed-in workspace's QueryClient and are discarded when that workspace closes.
export function useLibraryPosition(){
 const client=useQueryClient();
 const [id]=useState<string>(()=>history.state?.libraryView||crypto.randomUUID());
 const [point]=useState(()=>client.getQueryData<ReturnPoint>(['library-view',id]));
 const [input,setInput]=useState(point?.query||'');
 const [only,setOnly]=useState(point?.only??false);
 const last=useRef<ReturnPoint>({query:input,scroll:0,only});
 const waiting=useRef(!!point?.scroll);
 useLayoutEffect(()=>{
  history.replaceState({...history.state,libraryView:id},'');
  const moved=()=>{last.current.scroll=window.scrollY};
  window.addEventListener('scroll',moved,{passive:true});
  return ()=>{
   window.removeEventListener('scroll',moved);
   client.setQueryData(['library-view',id],{...last.current});
  };
 },[client,id]);
 useLayoutEffect(()=>{last.current.query=input;last.current.only=only},[input,only]);
 const restore=useCallback(()=>{
  if(point&&waiting.current){
   waiting.current=false;
   window.scrollTo(0,point.scroll);
  }
 },[point]);
 return {input,setInput,only,setOnly,restore};
}

export function RestorePosition({when,restore}:{when:boolean;restore:()=>void}){
 useEffect(()=>{if(when)restore()},[when,restore]);
 return null;
}
