import {afterEach,it,expect,vi} from 'vitest';
import {streamQuestion} from './question-stream';
afterEach(()=>vi.unstubAllGlobals());
const request={client_request_id:'question-test',bank_id:'builtin-work',target:'take ownership',scene:'工作',previous_question:''};
it('decodes partial UTF-8 stream and requires an explicit completion event',async()=>{
 const encoder=new TextEncoder(),raw=encoder.encode('data: {"type":"delta","text":"项目"}\n\ndata: {"type":"delta","text":"中？"}\n\ndata: {"type":"done","question":"项目中？"}\n\n');
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(new ReadableStream({start(c){for(let i=0;i<raw.length;i+=3)c.enqueue(raw.slice(i,i+3));c.close()}}))));
 const onText=vi.fn();expect(await streamQuestion(request,onText,new AbortController().signal)).toBe('项目中？');expect(onText.mock.calls.map(c=>c[0])).toEqual(['项目','项目中？']);
});
it('rejects disconnected partial output',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('data: {"type":"delta","text":"半句"}\n\n')));await expect(streamQuestion(request,vi.fn(),new AbortController().signal)).rejects.toThrow('中断')});
