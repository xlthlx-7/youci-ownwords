import {useAccountStorage} from './account-context';
import {request} from './api';
export interface Bank {version?:string;id:string;name:string;word_count:number;builtin:boolean;description?:string}
export interface BankWord {text:string;meaning:string;question:string;saved_count:number}
export interface BankDetail extends Bank {words:BankWord[];next_word:BankWord|null}
export const wordApi={
  update:(bank:BankDetail,name:string,words:{text:string;meaning:string;question?:string}[])=>request<Bank>(`/api/v1/wordbanks/${encodeURIComponent(bank.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,words,version:bank.version,client_request_id:crypto.randomUUID()})}),
  banks:()=>request<{items:Bank[]}>('/api/v1/wordbanks'),
  bank:(id:string,after='')=>request<BankDetail>(`/api/v1/wordbanks/${encodeURIComponent(id)}?${new URLSearchParams({after})}`),
  add:(name:string,words:{text:string;meaning:string}[],id:string)=>request<Bank>('/api/v1/wordbanks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,words,client_request_id:id})}),
};
export function preference(key:string,fallback=''){try{return localStorage.getItem(key)||fallback}catch{return fallback}}
export function remember(key:string,value:string){try{localStorage.setItem(key,value)}catch{/* Preferences are optional. */}}

export function useWordPreferences(){const storage=useAccountStorage();return {preference:(key:string,fallback='')=>{try{return storage.getItem(key)||fallback}catch{return fallback}},remember:(key:string,value:string)=>{try{storage.setItem(key,value)}catch{}}}}
