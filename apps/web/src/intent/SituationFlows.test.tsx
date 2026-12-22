// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import type {ReactNode} from 'react';
import {api} from '../api';
import type {Expression} from '../api';
import {Creation} from '../Creation';
import {EditorForm} from '../ExpressionEditor';
import {ExpressionLesson} from '../learning/ExpressionLesson';
import {LinkMode} from '../links/usage';
import {IntentFeatures} from './features';
import type {Reference} from './api';

const scene='工作 / 会议沟通';
const label='请求推迟会议';
const classification:Reference={mode:'reuse',scene_id:'s',intent_id:'i',scene_version:'a'.repeat(64),ref_version:'b'.repeat(64)};
const suggestion={scene,label,classification,why:'same_request',cross_category:false};
const word={text:'push back',meaning:'推迟'};
const zh='能把今天的会推迟吗？';
const en='Could we push back the meeting?';
const material={title:'调整会议时间',task:'和同事商量',words:[word.text],scenes:[scene],sentences:[{en,zh}],tags:[]};
const ready={suggestion,status:'ready',material,missing_information:[],warnings:[]};
const existing:Expression={...material,id:'e',source:'custom',revision:3,original_text:zh,
 scenes:[{id:'s',name:scene}],words:[{id:'w',text:word.text}],
 sentences:[{en,zh,id:'sent',unit_id:'unit',position:0}],
 confirmed_links:[{example_id:'ex',link_id:'link',unit_id:'unit',word:word.text,quote:word.text,
  start_char:9,end_char:18,gloss_zh:word.meaning,sentence_index:0,scene,intent_zh:label,
  status:'active',due_on:null,classification}],
 created_at:'',updated_at:'',training_status:null,training_summary:[],learning_support:null};
const response=(value:unknown)=>new Response(JSON.stringify(value),{headers:{'Content-Type':'application/json'}});
const click=(name:string|RegExp)=>fireEvent.click(screen.getByRole('button',{name}));
const type=(name:string,value:string)=>fireEvent.change(screen.getByLabelText(name),{target:{value}});
const network=vi.fn();
const body=(n=0)=>JSON.parse(network.mock.calls[n][1].body);

function mount(child:ReactNode){
 const client=new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
 client.setQueryData(['system'],{text_ai:{configured:true},transcription:{configured:false}});
 client.setQueryData(['review','home'],{scenes:[{id:'s',name:scene}]});
 return render(<QueryClientProvider client={client}><LinkMode.Provider value>
  <IntentFeatures.Provider value={{confirm:true,practice:true,assist:true}}>{child}</IntentFeatures.Provider>
 </LinkMode.Provider></QueryClientProvider>);
}

beforeEach(()=>{
 localStorage.clear();
 network.mockReset();
 vi.stubGlobal('fetch',network);
 vi.spyOn(window,'scrollTo').mockImplementation(()=>{});
 vi.spyOn(api,'system').mockImplementation(async()=>({text_ai:{configured:true},transcription:{configured:false}} as Awaited<ReturnType<typeof api.system>>));
 vi.spyOn(api,'names').mockResolvedValue({items:[{id:'s',name:scene,expression_count:1}],version:'1'});
 vi.spyOn(api,'save').mockResolvedValue(existing);
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals()});

it.each(['word','scene'])('assigns a %s lesson in the English request and saves without another confirmation',async source=>{
 const save=vi.fn().mockResolvedValue(undefined);
 const fromWord=source==='word';
 if(!fromWord)network.mockResolvedValueOnce(response({items:[word],next_offset:null}));
 network.mockResolvedValueOnce(response(ready));
 mount(<ExpressionLesson context={fromWord?{target:word,scene:'工作'}:{scene}} draftId="lesson" save={save}/>);
 type(fromWord?'说说你的情况':'用自己的话说',zh);
 if(!fromWord){
  click('看看可以怎么说');
  fireEvent.click(await screen.findByRole('button',{name:/push back/}));
 }
 click(fromWord?'整理成英文表达':'用选中的说法整理表达');
 await screen.findByText('沿用已有');
 expect(network.mock.calls.at(-1)?.[0]).toBe('/api/v1/ai/generate');
 expect(body(fromWord?0:1)).toMatchObject({source,intent_context:{scope:fromWord?'category':'scene'},focus:[word]});
 click('保存，稍后练习');
 await waitFor(()=>expect(save).toHaveBeenCalledOnce());
 expect(save.mock.calls[0][0].expression).toMatchObject({classification,confirmed_links:[{intent_zh:label,scene}]});
 expect(network.mock.calls.length).toBe(fromWord?1:2);
});

it('uses the imported recommendation while entering a new gloss character by character',async()=>{
 network.mockResolvedValueOnce(response(ready));
 mount(<Creation source="custom" renderReview={(form,key)=><EditorForm source="custom" initialForm={form} draftId={key}/>}/>);
 type('你的原始材料',zh);
 click('整理并补齐材料');
 await screen.findByText('沿用已有');
 expect(network.mock.calls[0][0]).toBe('/api/v1/ai/complete');
 expect(body()).toMatchObject({scene:'',intent_context:{scope:'auto'}});
 click(/＋ push back/);
 type('这个语块的意思','推');
 type('这个语块的意思','推迟');
 click('确认用法并保存');
 await waitFor(()=>expect(api.save).toHaveBeenCalledOnce());
 expect(vi.mocked(api.save).mock.calls[0][0]).toMatchObject({classification,confirmed_links:[{intent_zh:label}]});
 expect(network).toHaveBeenCalledOnce();
});

it('restores a confirmed example locally and reclassifies only its selected evidence on request',async()=>{
 const change={...suggestion,label:'商量会议改期',why:'new_intent',classification:{mode:'create'}};
 network.mockResolvedValueOnce(response({suggestion:change}));
 const extra={id:'extra',position:1,unit_id:'another',en:'An unrelated sentence.',zh:'无关的另一句。'};
 mount(<EditorForm source="custom" existing={{...existing,sentences:[...existing.sentences,extra]}}/>);
 expect(screen.getByText(label)).toBeTruthy();
 expect(network).not.toHaveBeenCalled();
 click('AI 重新归纳');
 await screen.findByText('建议新建');
 expect(network.mock.calls[0][0]).toBe('/api/v1/ai/classify');
 expect(body()).toMatchObject({original_text:zh,focus:[word],scene,intent_context:{scope:'scene'}});
 expect(screen.getByLabelText('英文表达')).toHaveProperty('value',en+'\n'+extra.en);
 click('确认用法并保存');
 await waitFor(()=>expect(api.save).toHaveBeenCalledOnce());
 expect(vi.mocked(api.save).mock.calls[0][0]).toMatchObject({classification:{mode:'create'},replace_example_ids:['ex'],
  confirmed_links:[{intent_zh:change.label,start_char:9,unit_id:'unit'}]});
});

it('uses only the matching sentence on first selection, including a noninitial sentence',async()=>{
 network.mockResolvedValueOnce(response({suggestion}));
 const first={id:'first',position:0,unit_id:'other',en:'Another topic.',zh:'另一件事。'};
 mount(<EditorForm source="custom" existing={{...existing,confirmed_links:[],sentences:[first,...existing.sentences]}}/>);
 click(/＋ push back/);
 await screen.findByText('沿用已有');
 expect(body().original_text).toBe(zh);
 expect(network).toHaveBeenCalledOnce();
});

it('classifies on the first selected chunk and reuses the request key after a disconnection',async()=>{
 network.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(response({suggestion}));
 mount(<EditorForm source="custom" existing={{...existing,confirmed_links:[]}}/>);
 expect(network).not.toHaveBeenCalled();
 click(/＋ push back/);
 await screen.findByText(/无法连接/);
 click('AI 归纳情景');
 await screen.findByText(label);
 expect(body(0).client_request_id).toBe(body(1).client_request_id);
 expect(network).toHaveBeenCalledTimes(2);
 type('中文对照','周会已经推迟了。');
 expect(screen.queryByText(label)).toBeNull();
 click('保存表达，暂不复习');
 await waitFor(()=>expect(api.save).toHaveBeenCalledOnce());
 const input=vi.mocked(api.save).mock.calls[0][0];
 expect(input.classification).toBeUndefined();
 expect(input.confirmed_links).toBeUndefined();
 expect(input.replace_example_ids).toBeUndefined();
});

it('requires an explicit choice before adopting a cross-category suggestion',async()=>{
 network.mockResolvedValueOnce(response({suggestion:{...suggestion,cross_category:true,scene:'旅行 / 行程安排',
  label:'请求推迟行程',classification:{mode:'create'}}}));
 mount(<EditorForm source="custom" existing={{...existing,confirmed_links:[]}}/>);
 click(/＋ push back/);
 const accept=await screen.findByRole('button',{name:'采用这个建议'});
 expect(api.save).not.toHaveBeenCalled();
 expect(screen.queryByText('沿用已有')).toBeNull();
 fireEvent.click(accept);
 expect(screen.getByText('新建情景')).toBeTruthy();
 expect(api.save).not.toHaveBeenCalled();
});
