import {useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {wordApi} from '../word-api';
import type {Bank} from '../word-api';
import {parseWords} from './wordbank-files';
import type {Entry} from './wordbank-files';
import {BASE_ROUTE,UNASSIGNED} from './shared';
import type {Sheet} from './shared';

interface Options {id?:string;initialWord?:string;metadata?:Bank;onSaved:()=>void}
export function useWordBankOperations({id,initialWord,metadata:learningMetadata,onSaved}:Options){
 const cache=useQueryClient();
 const [sheet,setSheet]=useState<Sheet|null>(initialWord?'detail':null);
 const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const [name,setName]=useState(''),[text,setText]=useState(''),[meaning,setMeaning]=useState(''),[old,setOld]=useState('');
 const [raw,setRaw]=useState(''),[preview,setPreview]=useState<ReturnType<typeof parseWords>|null>(null);
 const bank=useQuery({queryKey:['bank-management',id],queryFn:()=>wordApi.bank(id!),enabled:!!id&&id!==UNASSIGNED&&!!sheet&&sheet!=='detail'});
 const metadata=learningMetadata||bank.data;
 function show(next:Sheet){
  setError(null);
  setSheet(next);
 }
 function close(){
  setError(null);
  setSheet(null);
 }
 function openWord(entry?:Entry){
  setOld(entry?.text||'');setText(entry?.text||'');setMeaning(entry?.meaning||'');
  show('word');
 }
 function openImport(){
  setRaw('');setPreview(null);setName('');show('import');
 }
 function openName(next:'new'|'rename'){
  setName(next==='rename'?metadata?.name||'':metadata?.builtin?metadata.name+' · 副本':'');
  show(next);
 }
 async function run(operation:()=>Promise<unknown>){
  if(busy)return;
  setBusy(true);setError(null);
  try{
   await operation();
   await Promise.all(['wordbanks','bank-management','bank','bank-learning','bank-word-learning'].map(key=>cache.invalidateQueries({queryKey:[key]})));
   close();onSaved();
  }catch(err){setError(err)}
  finally{setBusy(false)}
 }
 function update(words:Entry[],newName=bank.data!.name){
  return wordApi.update(bank.data!,newName,words);
 }
 async function saveForm(){
  if(sheet==='new'||(sheet==='import'&&!id)){
   const words=sheet==='import'?preview?.words||[]:bank.data?.builtin?bank.data.words:[];
   const created=await wordApi.add(name,words,crypto.randomUUID());
   window.location.hash=BASE_ROUTE+'/'+encodeURIComponent(created.id);
  }else if(sheet==='rename')await update(bank.data!.words,name);
  else if(sheet==='word'){
   const existing=bank.data!.words;
   if(existing.some(word=>word.text!==old&&word.text.toLowerCase()===text.trim().toLowerCase()))throw new Error('词库中已有这个词汇');
   const next={text:text.trim(),meaning:meaning.trim(),question:existing.find(word=>word.text===old)?.question||''};
   await update(old?existing.map(word=>word.text===old?next:word):[...existing,next]);
  }else if(preview?.words.length)await update([...bank.data!.words,...preview.words]);
 }
 const isForm=sheet==='new'||sheet==='rename'||sheet==='word'||sheet==='import';
 const formBusy=busy||(!!id&&id!==UNASSIGNED&&!bank.data);
 const operationRequired=sheet==='manage'||isForm;
 const formTitle=sheet==='import'?'导入词汇':sheet==='word'?(old?'编辑词汇':'添加词汇'):sheet==='rename'?'重命名':metadata?.builtin?'复制词库':'新建词库';

 return {sheet,error,setError,busy,bank,metadata,isForm,formBusy,operationRequired,formTitle,
  name,setName,text,setText,meaning,setMeaning,raw,setRaw,preview,setPreview,
  show,close,openWord,openImport,openName,run,saveForm};
}
export type WordBankOperations=ReturnType<typeof useWordBankOperations>;
