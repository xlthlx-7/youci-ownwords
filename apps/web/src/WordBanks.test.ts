import {expect,it} from 'vitest';
import {parseWords} from './WordBanks';
it('previews quoted CSV, tabs and duplicates without altering existing words',()=>{
 const existing=[{text:'Clarify',meaning:'澄清'}];
 expect(parseWords('\ufeffclarify,说明\n"follow up","跟进,追踪"\nalign\t达成一致\nALIGN,一致',existing)).toEqual({duplicate:2,words:[{text:'follow up',meaning:'跟进,追踪'},{text:'align',meaning:'达成一致'}]});
 expect(existing).toHaveLength(1);
});
it('rejects incomplete rows and oversized imports before saving',()=>{
 expect(()=>parseWords('word',[])).toThrow('第 1 行');
 expect(()=>parseWords('word,',[])).toThrow();
 expect(()=>parseWords('extra,额外',Array.from({length:500},(_,i)=>({text:String(i),meaning:'词'})))).toThrow('500');
});
