// @vitest-environment jsdom
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {WordPractice} from './WordPractice';
import {api,ApiError} from './api';
import {wordApi} from './word-api';
import {streamQuestion} from './question-stream';
vi.mock('./question-stream',()=>({streamQuestion:vi.fn()}));
import {streamAnchor} from './anchor-stream';
vi.mock('./anchor-stream',()=>({streamAnchor:vi.fn()}));
const word={text:'take ownership',meaning:'主动承担责任',question:'有没有一次你主动接下没人负责的事？',saved_count:0};
const bank={id:'builtin-work',name:'职场常用词组',word_count:2,builtin:true,words:[word,{...word,text:'follow up'}],next_word:word};
const proposal={status:'ready' as const,missing_information:[],warnings:[],material:{title:'交接',task:'',scenes:['工作 / 项目讨论'],tags:['主动担责'],memory_anchor:'那次没人负责的交接。',words:['take ownership'],sentences:[{en:'I took ownership.',zh:'我主动承担了责任。'}],learning_support:{outline_zh:['承担责任'],keywords_en:['ownership'],question_en:'What did you do?',paragraphs:[[0]],chunks:[{sentence_index:0,text:'took ownership',meaning_zh:'承担责任'}],target_usages:[{word:'take ownership',sentence_index:0,quote:'took ownership'}]}}};
beforeEach(()=>{vi.mocked(streamQuestion).mockImplementation(async(_input,onText)=>{onText(word.question);return word.question});localStorage.clear();localStorage.setItem('ownwords:word-start',JSON.stringify({bankId:'builtin-work',word:word.text,scene:''}));vi.spyOn(wordApi,'bank').mockResolvedValue(bank);vi.spyOn(api,'system').mockResolvedValue({text_ai:{configured:true}} as Awaited<ReturnType<typeof api.system>>)});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.mocked(streamAnchor).mockReset();vi.mocked(streamQuestion).mockReset()});
function mount(){render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><WordPractice/></QueryClientProvider>)}
it('one answer generates an editable personal memory without selecting a task',async()=>{vi.mocked(streamAnchor).mockResolvedValue(proposal);mount();await screen.findByText(word.question);expect(screen.queryByText('AI 推荐任务')).toBeNull();fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'没人交接，我主动整理清单。'}});fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));await screen.findByLabelText('属于你的英文');expect(streamAnchor).toHaveBeenCalledWith(expect.objectContaining({target:'take ownership'}),expect.any(Function),expect.any(AbortSignal));expect((screen.getByLabelText('记忆锚点') as HTMLTextAreaElement).value).toBe(proposal.material.memory_anchor);expect(screen.getByRole('button',{name:'下一个'})).toBeTruthy()});
it('keeps the same request ID for network recovery',async()=>{vi.mocked(streamAnchor).mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce(proposal);mount();await screen.findByText(word.question);fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'我负责交接。'}});fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));await screen.findByText('network');const first=vi.mocked(streamAnchor).mock.calls[0][0];fireEvent.click(screen.getByRole('button',{name:'恢复生成'}));await screen.findByLabelText('属于你的英文');expect(vi.mocked(streamAnchor).mock.calls[1][0]).toBe(first)});
it('saving and moving on associates the bank and advances to the next word',async()=>{vi.mocked(streamAnchor).mockResolvedValue(proposal);vi.spyOn(api,'save').mockResolvedValue({id:'saved'} as Awaited<ReturnType<typeof api.save>>);mount();await screen.findByText(word.question);fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'我负责交接。'}});fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));await screen.findByLabelText('属于你的英文');vi.mocked(wordApi.bank).mockResolvedValue({...bank,next_word:bank.words[1]});fireEvent.click(screen.getByRole('button',{name:'下一个'}));await waitFor(()=>expect(api.save).toHaveBeenCalledWith(expect.objectContaining({word_bank_id:'builtin-work',bank_word:'take ownership',memory_anchor:proposal.material.memory_anchor}),expect.any(String)));await screen.findByRole('heading',{name:'follow up'});expect(screen.queryByLabelText('属于你的英文')).toBeNull()});

it('regenerates with scene and previous question while retaining typed answers',async()=>{localStorage.setItem('ownwords:word-start',JSON.stringify({bankId:'builtin-work',word:word.text,scene:'工作 / 项目讨论'}));mount();await screen.findByText(word.question);expect(streamQuestion).toHaveBeenCalledWith(expect.objectContaining({scene:'工作 / 项目讨论',target:'take ownership'}),expect.any(Function),expect.any(AbortSignal));fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'我写到一半的回答'}});vi.mocked(streamQuestion).mockResolvedValueOnce('会议中，你主动接下过什么任务？');fireEvent.click(screen.getByRole('button',{name:'换个问题'}));await screen.findByText('会议中，你主动接下过什么任务？');expect(vi.mocked(streamQuestion).mock.calls[1][0].previous_question).toBe(word.question);expect((screen.getByLabelText('说说你的想法或经历') as HTMLTextAreaElement).value).toBe('我写到一半的回答')});

it('shows partial output read-only and only allows editing after completion',async()=>{let complete:((value:typeof proposal)=>void)|undefined;vi.mocked(streamAnchor).mockImplementation(async(_input,onPreview)=>{onPreview({memory_anchor:'那次交接',sentences:[{en:'I took',zh:''}]});return await new Promise(resolve=>{complete=resolve})});mount();await screen.findByText(word.question);fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'我整理了交接清单'}});fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));await screen.findByText('I took');expect(screen.queryByRole('button',{name:'下一个'})).toBeNull();expect(screen.queryByLabelText('属于你的英文')).toBeNull();complete!(proposal);await screen.findByLabelText('属于你的英文');expect(screen.queryByLabelText('正在生成的记忆')).toBeNull()});


it('confirmed failure regenerates with a new ID and preserves answer and preview during retry',async()=>{
 let finish:((value:typeof proposal)=>void)|undefined;
 vi.mocked(streamAnchor).mockImplementationOnce(async(_input,onPreview)=>{onPreview({memory_anchor:'交接清单',sentences:[{en:'I took responsibility.',zh:'我负责交接。'}]});throw new ApiError(502,'TEXT_INVALID_RESULT','invalid')}).mockImplementationOnce(async()=>new Promise(resolve=>{finish=resolve}));
 mount();await screen.findByText(word.question);
 fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'我整理了交接清单。'}});
 fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));
 await screen.findByText('整理失败，内容已保留。');
 const first=vi.mocked(streamAnchor).mock.calls[0][0];
 expect(screen.getByText('I took responsibility.')).toBeTruthy();
 expect((screen.getByLabelText('说说你的想法或经历') as HTMLTextAreaElement).value).toBe('我整理了交接清单。');
 fireEvent.click(screen.getByRole('button',{name:'重新生成'}));
 await waitFor(()=>expect(streamAnchor).toHaveBeenCalledTimes(2));
 const second=vi.mocked(streamAnchor).mock.calls[1][0];
 expect(second.client_request_id).not.toBe(first.client_request_id);expect(second.messages).toEqual(first.messages);
 expect(screen.getByText('I took responsibility.')).toBeTruthy();
 finish!(proposal);await screen.findByLabelText('属于你的英文');
});

it('editing after failure retains preview across reload and sends edited answer once',async()=>{
 vi.mocked(streamAnchor).mockImplementationOnce(async(_input,onPreview)=>{onPreview({memory_anchor:'交接清单',sentences:[{en:'Partial preview.',zh:''}]});throw new ApiError(502,'TEXT_INVALID_RESULT','invalid')}).mockResolvedValueOnce(proposal);
 mount();await screen.findByText(word.question);
 fireEvent.change(screen.getByLabelText('说说你的想法或经历'),{target:{value:'原回答'}});
 fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));await screen.findByRole('button',{name:'重新生成'});
 cleanup();mount();await screen.findByRole('button',{name:'重新生成'});expect(screen.getByText('Partial preview.')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'修改回答'}));
 const input=screen.getByLabelText('说说你的想法或经历') as HTMLTextAreaElement;
 expect(input.disabled).toBe(false);expect(input.value).toBe('原回答');expect(screen.getByText('Partial preview.')).toBeTruthy();
 fireEvent.change(input,{target:{value:'修改后的回答'}});fireEvent.click(screen.getByRole('button',{name:'发送，生成我的记忆'}));await screen.findByLabelText('属于你的英文');
 const messages=vi.mocked(streamAnchor).mock.calls[1][0].messages;expect(messages.filter(m=>m.role==='user')).toEqual([{role:'user',content:'修改后的回答'}]);
});
