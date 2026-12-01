import {afterEach,it,expect,vi} from 'vitest';
import {streamAnchor} from './anchor-stream';
import type {AiInput} from './creation-state';
afterEach(()=>vi.unstubAllGlobals());
const input={client_request_id:'stream-test'} as AiInput;
it('delivers previews before the complete editable result',async()=>{const preview={memory_anchor:'交接',sentences:[{en:'I took',zh:''}]};const result={status:'ready',material:{title:'交接'},warnings:[],missing_information:[]};const raw=[{type:'preview',preview},{type:'done',result}].map(e=>'data: '+JSON.stringify(e)+'\n\n').join('');vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(raw)));const callback=vi.fn();expect(await streamAnchor(input,callback,new AbortController().signal)).toEqual(result);expect(callback).toHaveBeenCalledWith(preview)});
it('rejects a partial preview without a validated completion',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('data: {"type":"preview","preview":{"memory_anchor":"半句","sentences":[]}}\n\n')));await expect(streamAnchor(input,vi.fn(),new AbortController().signal)).rejects.toThrow('中断')});
