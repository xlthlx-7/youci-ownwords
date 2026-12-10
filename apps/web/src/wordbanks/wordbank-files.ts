import type {BankDetail} from '../word-api';

export type Entry={text:string;meaning:string;question?:string};
export function parseWords(text:string,existing:Entry[]){
 const seen=new Set(existing.map(w=>w.text.trim().toLowerCase()));let duplicate=0;const words:Entry[]=[];
 for(const [i,line] of text.replace(/^\uFEFF/,'').split(/\r?\n/).entries()){
  if(!line.trim())continue;
  const cells=line.includes('\t')?line.split('\t'):line.includes('|')?line.split('|'):line.match(/(?:"(?:[^"]|"")*"|[^,])+/g);
  if(!cells||cells.length<2)throw new Error(`第 ${i+1} 行请填写词汇和释义`);
  const clean=(v:string)=>v.trim().replace(/^"(.*)"$/,'$1').replace(/""/g,'"');
  const word={text:clean(cells[0]),meaning:cells.slice(1).map(clean).join(',')};
  if(!word.text||!word.meaning||word.text.length>80||word.meaning.length>100)throw new Error(`第 ${i+1} 行词汇或释义为空或过长`);
  if(seen.has(word.text.toLowerCase())){duplicate++;continue}seen.add(word.text.toLowerCase());words.push(word);
 }
 if(existing.length+words.length>500)throw new Error('每个词库最多 500 词');
 return {words,duplicate};
}
export function wordBankCsv(words:Entry[]){
 return '\uFEFF'+words.map(word=>[word.text,word.meaning].map(value=>'"'+value.replaceAll('"','""')+'"').join(',')).join('\r\n');
}
export function exportBank(bank:BankDetail){
 const csv=wordBankCsv(bank.words);
 const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
 const link=document.createElement('a');
 link.href=url;link.download=bank.name+'.csv';link.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
}

