import type {BankDetail} from '../word-api';

export const BANK_LIMIT=10_000;
export const FILE_LIMIT=10*1024*1024;
export type Entry={text:string;meaning:string;question?:string};
export const entryId=(entry:Entry)=>JSON.stringify([entry.text,entry.meaning]);
export function parseWords(text:string,existing:Entry[],serverPreview=false){
 if(new TextEncoder().encode(text).length>FILE_LIMIT)throw new Error('导入内容不能超过 10 MiB');
 const seen=new Set(existing.map(w=>w.text.trim().toLowerCase()));let duplicate=0;const words:Entry[]=[];
 for(const [i,line] of text.replace(/^\uFEFF/,'').split(/\r?\n/).entries()){
  if(!line.trim())continue;
  const cells=line.includes('\t')?line.split('\t'):line.includes('|')?line.split('|'):line.match(/(?:"(?:[^"]|"")*"|[^,])+/g);
  if(!cells||cells.length<2)throw new Error(`第 ${i+1} 行请填写词汇和释义`);
  const clean=(v:string)=>v.trim().replace(/^"(.*)"$/,'$1').replace(/""/g,'"');
  const word={text:clean(cells[0]),meaning:cells.slice(1).map(clean).join(',')};
  if(!word.text||!word.meaning||Array.from(word.text).length>80||Array.from(word.meaning).length>100)throw new Error(`第 ${i+1} 行词汇或释义为空或过长`);
  // Server previews count every duplicate with Unicode casefold, including on overflow.
  if(!serverPreview&&seen.has(word.text.toLowerCase())){duplicate++;continue}seen.add(word.text.toLowerCase());words.push(word);
 }
 if(serverPreview&&words.length>20_000)throw new Error('单次预览最多 20,000 行，请分批导入');
 if(!serverPreview&&seen.size>BANK_LIMIT)throw new Error('每个自建词库最多 10,000 条，去重后超出 '+(seen.size-BANK_LIMIT)+' 条，跳过 '+duplicate+' 条重复记录。');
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

