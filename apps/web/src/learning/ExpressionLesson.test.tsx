// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {ApiError} from '../api';
import {AccountContext} from '../account-context';
import {groupApi} from '../review/groups';
import {ExpressionLesson} from './ExpressionLesson';
import type {LearningGroup} from './api';
import * as state from './draft';
import {initialDraft,quotesFor,reviewDraft,saveMaterial} from './draft';

const context={scene:'工作',book:'职场英语',bankId:'book1',itemId:'word1',groupId:'group1',target:{text:'push back',meaning:'推迟'}};
const mockGroup={id:'group1',total:5,processed:0,invalid:0} as LearningGroup;
const button=(name:string|RegExp)=>screen.getByRole('button',{name});
const click=(name:string|RegExp)=>fireEvent.click(button(name));
const write=(name:string,value:string)=>fireEvent.change(screen.getByRole('textbox',{name}),{target:{value}});
function show({save=vi.fn(),ai=false,owner='userA',scene=false}={}){
 const client=new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
 client.setQueryData(['system'],{text_ai:{configured:ai},transcription:{configured:false}});
 client.setQueryData(['review','home'],{scenes:[{name:'工作 / 周会',id:'work'}]});
 const user={id:owner,username:'tester',is_admin:false,active:true,daily_limit:2};
 return render(<AccountContext.Provider value={{user,enabled:true,logout:vi.fn(),refresh:vi.fn()}}>
  <QueryClientProvider client={client}><ExpressionLesson group={scene?undefined:mockGroup}
   context={scene?{scene:'工作 / 周会'}:context} draftId="word1" save={save}/></QueryClientProvider>
 </AccountContext.Provider>);
}
beforeEach(()=>{
 localStorage.clear();vi.spyOn(window,'scrollTo').mockImplementation(()=>{});
 HTMLDialogElement.prototype.showModal=function(){this.open=true};
 HTMLDialogElement.prototype.close=function(){this.open=false};
 vi.spyOn(groupApi,'home').mockRejectedValue(new Error('Unexpected network request'));
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

it('keeps inflected extensions optional and quotes only the selected senses',()=>{
 const extra={text:'come over',meaning:'来访',sentence_index:0,quote:'coming over'};
 const primary={...context.target,sentence_index:1,quote:'pushed back'};
 const proposal={status:'ready' as const,missing_information:[],warnings:[],material:{
  title:'调整周会',task:'调整周会',scenes:['工作 / 周会'],words:['push back'],sentences:[
   {en:'A client is coming over.',zh:'客户要来访。'},{en:'We pushed back our meeting.',zh:'我们推迟了周会。'}]},
  focus_quotes:[primary],recommendations:[extra]};
 const word=reviewDraft(initialDraft(context),proposal);
 expect(word.focus).toEqual([context.target]);
 const saved=saveMaterial(word);
 expect(saved.optional_chunks).toEqual([extra]);
 expect(saved.confirmed_links).toMatchObject([{quote:'pushed back',sentence_index:1}]);
 const scene=reviewDraft(initialDraft({scene:'工作'}),{...proposal,focus_quotes:[],recommendations:[extra,primary]});
 expect(scene.focus.map(x=>x.text)).toEqual(['come over']);
 expect(saveMaterial(scene).confirmed_links).toMatchObject([{quote:'coming over',sentence_index:0}]);
 expect(saveMaterial({...scene,focus:scene.pool!}).confirmed_links).toHaveLength(2);
});

it('preserves the same confirmation on retry, restores only the active owner, and leaves the next word untouched',async()=>{
 const save=vi.fn().mockRejectedValueOnce(new ApiError(0,'offline','网络中断')).mockResolvedValueOnce(undefined);
 const mount=show({save});
 write('说说你的情况','把会议推迟半小时');
 click('工作');click('旅行');click('用这个场景');
 click('手动填写双语表达');
 write('英文','Could we push back our trip?');
 write('中文','可以推迟旅行吗？');
 expect(screen.getByText('push back',{selector:'mark'})).toBeTruthy();
 mount.unmount();
 const other=show({owner:'userB'});
 expect((screen.getByRole('textbox',{name:'说说你的情况'}) as HTMLTextAreaElement).value).toBe('');
 other.unmount();
 show({save});
 expect(screen.getByText('确认用法')).toBeTruthy();
 click('保存并学下一个词');
 await screen.findByText('网络中断');
 click('重试本次操作');
 await waitFor(()=>expect(save).toHaveBeenCalledTimes(2));
 const data=save.mock.calls[0][0];
 expect(save.mock.calls[1][0]).toEqual(data);
 expect(data.practice_now).toBe(false);
 expect(data.expression.confirmed_links[0]).toMatchObject({word:'push back',scene:'旅行',gloss_zh:'推迟',start_char:9,end_char:18});
 expect(context.scene).toBe('工作');
 expect(localStorage.getItem('ownwords:user:userA:'+state.draftPrefix+'word1')).toBeNull();
});

it('retains user text and a manual path after AI fails, and blocks missing evidence',async()=>{
 const save=vi.fn();
 vi.spyOn(state,'compose').mockRejectedValueOnce(new Error('生成失败'));
 show({ai:true,save});
 write('说说你的情况','我想推迟周会');
 click('整理成英文表达');
 await screen.findByText('生成失败');
 expect(screen.getByDisplayValue('我想推迟周会')).toBeTruthy();
 click('手动填写双语表达');write('英文','Can we reschedule?');
 click('保存并练习');
 await screen.findByText(/引用已变化/);
 expect(save).not.toHaveBeenCalled();
 write('英文','Can we push back the meeting?');click('保存并练习');
 await waitFor(()=>expect(save).toHaveBeenCalledOnce());
 expect(save.mock.calls[0][0].practice_now).toBe(true);
});

it('does not turn unselected suggestions into learning targets and supports saving the expression alone',async()=>{
 const save=vi.fn();
 const items=['push back','reschedule','delay'].map(text=>({text,meaning:'推迟'}));
 vi.spyOn(state,'suggestions').mockResolvedValue({items,next_offset:null});
 show({scene:true,save});write('用自己的话说','想推迟会议');
 click('看看可以怎么说');
 await screen.findByText('你想练哪个说法？');
 click(/push back/);
 click('手动填写双语表达');write('英文','I want to push back the meeting.');
 click('保存表达，暂不复习');
 await waitFor(()=>expect(save).toHaveBeenCalledOnce());
 const input=save.mock.calls[0][0].expression;
 expect(input.words).toEqual([]);expect(input.confirmed_links).toBeUndefined();
 expect(input.scenes).toEqual(['工作 / 周会']);
});

it('converts Unicode quote ranges after editing, including multiple occurrences and a changed word form',()=>{
 const d=reviewDraft({...initialDraft(context),idea:'推迟',en:'🎤 push back or push back?',zh:'推迟？'});
 d.quotes[0].occurrence=1;
 const link=saveMaterial(d).confirmed_links![0];
 expect(link.start_char).toBe(15);
 expect(Array.from(d.en).slice(link.start_char,link.end_char).join('')).toBe('push back');
 d.en='We pushed back the deadline.';
 d.quotes=quotesFor(d,true);
 expect(()=>saveMaterial(d)).toThrow(/引用已变化/);
 d.quotes[0].quote='pushed back';
 expect(saveMaterial(d).confirmed_links![0]).toMatchObject({quote:'pushed back',start_char:3,end_char:14});
});

it('keeps an accepted generated proposal editable and confirms only the selected two senses',async()=>{
 const save=vi.fn();
 vi.spyOn(state,'suggestions').mockResolvedValue({items:[{text:'push back',meaning:'推迟'},{text:'meeting',meaning:'会议'},{text:'plan',meaning:'计划'}],next_offset:null});
 const generate=vi.spyOn(state,'compose').mockResolvedValue({status:'ready',warnings:[],missing_information:[],material:{
  title:'更改会议时间',task:'推迟会议',scenes:['工作 / 周会'],words:['push back','meeting','plan'],sentences:[{en:'Can we push back the meeting?',zh:'我们能推迟会议吗？'}]}});
 show({scene:true,ai:true,save});
 write('用自己的话说','客户临时来电，推迟会议');
 click('看看可以怎么说');await screen.findByText('你想练哪个说法？');
 click(/push back/);click(/meeting/);click('用选中的说法整理表达');
 await screen.findByText('确认用法');
 expect(generate).toHaveBeenCalledOnce();
 expect(screen.getAllByText(/push back|meeting/,{selector:'mark'})).toHaveLength(2);
 click('保存，稍后练习');
 await waitFor(()=>expect(save).toHaveBeenCalledOnce());
 const input=save.mock.calls[0][0].expression;
 expect(input.words).toEqual(['push back','meeting']);
 expect(input.confirmed_links.map((l:{word:string})=>l.word)).toEqual(input.words);
});
