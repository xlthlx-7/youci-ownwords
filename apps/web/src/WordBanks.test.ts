import {expect,it,vi} from 'vitest';
import {parseWords,wordBankCsv} from './wordbanks/wordbank-files';
import {wordApi} from './word-api';
it('previews quoted CSV, tabs and duplicates without altering existing words',()=>{
 const existing=[{text:'Clarify',meaning:'澄清'}];
 expect(parseWords('\ufeffclarify,说明\n"follow up","跟进,追踪"\nalign\t达成一致\nALIGN,一致',existing)).toEqual({duplicate:2,words:[{text:'follow up',meaning:'跟进,追踪'},{text:'align',meaning:'达成一致'}]});
 expect(existing).toHaveLength(1);
});
it('rejects incomplete rows and oversized imports before saving',()=>{
 expect(()=>parseWords('word',[])).toThrow('第 1 行');
 expect(()=>parseWords('word,',[])).toThrow();
 expect(()=>parseWords('extra,额外',Array.from({length:10000},(_,i)=>({text:String(i),meaning:'词'})))).toThrow('超出 1 条');
});

it('only sends editable word data when updating or copying a bank',async()=>{
 const words=[{text:'align',meaning:'达成一致',question:'Who do you align with?',saved_count:2}];
 const bank={id:'bank',name:'词库',word_count:1,builtin:false,words,next_word:null};
 const fetch=vi.spyOn(globalThis,'fetch').mockImplementation(async()=>new Response('{}'));
 try{
  await wordApi.update(bank,'重命名',words);
  await wordApi.add('副本',words,'request-id');
  for(const [,options] of fetch.mock.calls){
   expect(JSON.parse(String(options?.body)).words).toEqual([{text:'align',meaning:'达成一致',question:'Who do you align with?'}]);
  }
  expect(fetch).toHaveBeenCalledTimes(2);
 }finally{fetch.mockRestore()}
});


it('exports UTF-8 BOM CSV with escaped quotes that can be imported again',()=>{
 const words=[{text:'follow up',meaning:'跟进,追踪'},{text:'say "hello"',meaning:'说“你好”'}];
 const csv=wordBankCsv(words);
 expect(csv).toBe('\ufeff"follow up","跟进,追踪"\r\n"say ""hello""","说“你好”"');
 expect(parseWords(csv,[])).toEqual({words,duplicate:0});
});

it('imports ten thousand distinct words after duplicate removal and reports both counts on overflow',()=>{
 const raw=Array.from({length:10000},(_,i)=>'word'+i+',释义').join('\n')+'\n WORD1 ,重复';
 expect(parseWords(raw,[]).words).toHaveLength(10000);
 expect(()=>parseWords(raw+'\nlast,最后',[])).toThrow('超出 1 条，跳过 1 条重复记录');
});
