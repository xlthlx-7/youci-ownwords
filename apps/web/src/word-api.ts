import type {LinkState} from './links/usage';
import {useAccountStorage} from './account-context';
import {request} from './api';
import type {Expression,Sentence} from './api';
export interface Bank {sense_mode?:boolean;version?:string;id:string;name:string;word_count:number;builtin:boolean;description?:string}
export interface BankWord {text:string;meaning:string;question:string;saved_count:number}
export interface BankDetail extends Bank {words:BankWord[];next_word:BankWord|null}
export type BankWordStatus='unlearned'|'learning'|'learned'|'mastered';
export type BankLearningSort='bank'|'az'|'za'|'newest'|'oldest';
export type BankFilterStatus=BankWordStatus|LinkState|'all'|'unlinked';
export interface BankLearningWord extends BankWord {sense_id?:string|null;id?:string|null;status?:BankWordStatus;learned?:boolean;mastered?:boolean;link_count?:number;link_counts?:Partial<Record<LinkState,number>>}
export interface BankLearning extends Bank {link_mode?:boolean;items:BankLearningWord[];total:number;offset:number;limit:number}
export interface BankLinkedExpression extends Expression {matched_sentence_ids:string[];sentences:(Sentence & {question_en?:string})[]}
export interface BankLearningDetail extends BankLearningWord {meaning_choices?:string[];expressions:BankLinkedExpression[]}
type EditableBankWord={text:string;meaning:string;question?:string};
const bankWordInputs=(words:EditableBankWord[])=>words.map(({text,meaning,question})=>({text,meaning,question}));
export const wordApi={
  update:(bank:BankDetail,name:string,words:EditableBankWord[])=>request<Bank>(`/api/v1/wordbanks/${encodeURIComponent(bank.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,words:bankWordInputs(words),version:bank.version,client_request_id:crypto.randomUUID()})}),
  banks:()=>request<{items:Bank[]}>('/api/v1/wordbanks'),
  bank:(id:string,after='',target?:string)=>request<BankDetail>(`/api/v1/wordbanks/${encodeURIComponent(id)}?${new URLSearchParams({after,...(target===undefined?{}:{compact:'true',target})})}`),
  previewNewBank:(words:EditableBankWord[])=>
    request<{added:number;duplicate:number;sample:EditableBankWord[]}>('/api/v1/wordbanks/import/preview',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({words:bankWordInputs(words)}),
    }),
  importEntries:(id:string,version:string,words:EditableBankWord[],client_request_id:string,preview:boolean)=>
    request<{added:number;duplicate:number;total:number;sample?:EditableBankWord[]}>(`/api/v1/wordbanks/${encodeURIComponent(id)}/import`,{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({version,words:bankWordInputs(words),client_request_id,preview}),
    }),
  add:(name:string,words:EditableBankWord[],id:string)=>request<Bank>('/api/v1/wordbanks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,words:bankWordInputs(words),client_request_id:id})}),
  learning:(id:string,status:BankFilterStatus,sort:BankLearningSort,q:string,offset:number)=>request<BankLearning>(`/api/v1/wordbanks/${encodeURIComponent(id)}/learning?${new URLSearchParams({status,sort,q,limit:'20',offset:String(offset)})}`),
  meanings:(word:string)=>request<{meanings:string[]}>('/api/v1/wordbanks/senses/lookup?'+new URLSearchParams({word})),
  learningDetail:(id:string,word:string,offset=0,limit=10,meaning?:string)=>request<BankLearningDetail>(`/api/v1/wordbanks/${encodeURIComponent(id)}/learning/detail?${new URLSearchParams({word,offset:String(offset),limit:String(limit),...(meaning===undefined?{}:{meaning})})}`),
  setMastered:(id:string,word:string,mastered:boolean)=>request<BankLearningWord>(`/api/v1/wordbanks/${encodeURIComponent(id)}/learning/mastery`,{
    method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({word,mastered}),
  }),
};
export function preference(key:string,fallback=''){try{return localStorage.getItem(key)||fallback}catch{return fallback}}
export function remember(key:string,value:string){try{localStorage.setItem(key,value)}catch{/* Preferences are optional. */}}

export function useWordPreferences(){const storage=useAccountStorage();return {preference:(key:string,fallback='')=>{try{return storage.getItem(key)||fallback}catch{return fallback}},remember:(key:string,value:string)=>{try{storage.setItem(key,value)}catch{}}}}
