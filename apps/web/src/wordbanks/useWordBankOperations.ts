import {useContext,useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {ApiError} from '../http';
import {wordApi} from '../word-api';
import type {Bank} from '../word-api';
import {LinkMode} from '../links/usage';
import {BANK_LIMIT,entryId,parseWords} from './wordbank-files';
import type {Entry} from './wordbank-files';
import {BASE_ROUTE,UNASSIGNED} from './shared';
import type {Sheet} from './shared';

interface Options {id?:string;initialWord?:string;metadata?:Bank;onSaved:()=>void}
export function useWordBankOperations({id,initialWord,metadata:learningMetadata,onSaved}:Options){
 const cache=useQueryClient();
 const links=useContext(LinkMode);
 const [sheet,setSheet]=useState<Sheet|null>(initialWord?'detail':null);
 const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const [name,setName]=useState(''),[text,setText]=useState(''),[meaning,setMeaning]=useState(''),[old,setOld]=useState('');
 const [raw,setRaw]=useState(''),[preview,setPreview]=useState<(ReturnType<typeof parseWords>&{added?:number})|null>(null);
 const [ticket,setTicket]=useState<{version:string;requestId:string;words:Entry[]}|null>(null);
 async function operationFailed(err:unknown){
  setError(err);
  if(sheet==='import'&&err instanceof ApiError&&err.code==='BANK_CHANGED'){
   setTicket(null);setPreview(null);
   await cache.invalidateQueries({queryKey:['bank-learning',id]});
  }
 }
 async function previewImport(){
  setPreview(null);setTicket(null);setError(null);
  try{
   const parsed=parseWords(raw,links?[]:bank.data?.words||[],links);
   if(links&&parsed.words.length){
    setBusy(true);
    const requestId=crypto.randomUUID(),version=metadata?.version||'';
    const check=id?await wordApi.importEntries(id,version,parsed.words,requestId,true):await wordApi.previewNewBank(parsed.words);
    setTicket({version,requestId,words:parsed.words});
    setPreview({words:check.sample||[],added:check.added,duplicate:parsed.duplicate+check.duplicate});
   }else setPreview(parsed);
  }catch(err){await operationFailed(err)}finally{setBusy(false)}
 }
 const needsFullBank=!!sheet&&sheet!=='detail'&&(!links||(sheet!=='manage'&&sheet!=='import'));
 const bank=useQuery({queryKey:['bank-management',id],queryFn:()=>wordApi.bank(id!),enabled:!!id&&id!==UNASSIGNED&&needsFullBank});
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
  setOld(entry?entryId(entry):'');setText(entry?.text||'');setMeaning(entry?.meaning||'');
  show('word');
 }
 function openImport(){
  setRaw('');setTicket(null);setPreview(null);setName('');show('import');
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
   await Promise.all(['wordbanks','bank-management','bank','bank-learning','bank-word-learning','review','learning','meanings'].map(key=>cache.invalidateQueries({queryKey:[key]})));
   close();onSaved();
  }catch(err){await operationFailed(err)}
  finally{setBusy(false)}
 }
 function update(words:Entry[],newName=bank.data!.name){
  return wordApi.update(bank.data!,newName,words);
 }
 async function saveForm(){
  if(sheet==='import'&&(!preview?.words.length||(links&&!ticket)))throw new Error('请先预览要导入的词汇。');
  if(sheet==='new'||(sheet==='import'&&!id)){
   const words=sheet==='import'?ticket?.words||preview?.words||[]:bank.data?.builtin?bank.data.words:[];
   const created=await wordApi.add(name,words,sheet==='import'&&ticket?ticket.requestId:crypto.randomUUID());
   window.location.hash=BASE_ROUTE+'/'+encodeURIComponent(created.id);
  }else if(sheet==='rename')await update(bank.data!.words,name);
  else if(sheet==='word'){
   const existing=bank.data!.words;
   if(old&&!existing.some(word=>entryId(word)===old))throw new Error('词条已在其他页面更新，请重新打开。');
   if(existing.some(word=>entryId(word)!==old&&word.text.toLowerCase()===text.trim().toLowerCase()&&
      (!metadata?.sense_mode||word.meaning.trim()===meaning.trim())))throw new Error(metadata?.sense_mode?'词书中已有这个词义':'词库中已有这个词汇');
   if(!old&&existing.length>=BANK_LIMIT)throw new Error('每个自建词库最多 10,000 条，超出 1 条。');
   const next={text:text.trim(),meaning:meaning.trim(),question:existing.find(word=>entryId(word)===old)?.question||''};
   await update(old?existing.map(word=>entryId(word)===old?next:word):[...existing,next]);
  }else if(preview?.words.length&&id&&ticket){
   await wordApi.importEntries(id,ticket.version,ticket.words,ticket.requestId,false);
  }else if(preview?.words.length)await update([...bank.data!.words,...preview.words]);
 }
 const isForm=sheet==='new'||sheet==='rename'||sheet==='word'||sheet==='import';
 const formBusy=busy||(!!id&&id!==UNASSIGNED&&(needsFullBank?!bank.data:!metadata?.version));
 const operationRequired=sheet==='manage'||isForm;
 const formTitle=sheet==='import'?'导入词汇':sheet==='word'?(old?'编辑词汇':'添加词汇'):sheet==='rename'?'重命名':metadata?.builtin?'复制词库':'新建词库';

 return {sheet,error,setError,busy,bank,metadata,isForm,formBusy,operationRequired,formTitle,
  name,setName,text,setText,meaning,setMeaning,raw,setRaw,preview,setPreview,
  previewImport,show,close,openWord,openImport,openName,run,saveForm};
}
export type WordBankOperations=ReturnType<typeof useWordBankOperations>;
