// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {BatchImport} from './BatchImport';
import {api,ApiError} from './api';
import type {BatchEnrichmentResult,Expression} from './api';

const text=`**1. 自我介绍｜Tell me about yourself**

> I work in product development. I also speak with customers.

我从事产品开发。我也和客户沟通。

**2. 项目难点｜Tell me about a challenge**

> The project changed direction.`;

function material(id:string,title:string,sentenceIds:string[]){
 return {id,title,sentences:sentenceIds.map(id=>({id}))} as Expression;
}

function mount(){
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 return render(<QueryClientProvider client={client}><BatchImport/></QueryClientProvider>);
}

function preview(){
 fireEvent.change(screen.getByLabelText('粘贴中英对照材料'),{target:{value:text}});
 fireEvent.click(screen.getByRole('button',{name:'预览拆分'}));
}

function fixSecondSection(){
 fireEvent.click(screen.getByText('项目难点｜Tell me about a challenge',{selector:'strong'}));
 const second=within(screen.getByRole('group',{name:'第 2 份材料'}));
 fireEvent.change(second.getByLabelText('标题'),{target:{value:'项目转向'}});
 fireEvent.change(second.getByLabelText('中文'),{target:{value:'项目改变了方向。'}});
}

beforeEach(()=>{
 localStorage.clear();
 vi.spyOn(api,'system').mockResolvedValue({
  app:'有词',stage:'test',mode:'local',data_persistent:true,
  text_ai:{implemented:true,configured:true},
  transcription:{configured:false,provider:'cloud',preview_available:false,worker_running:false},
 });
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

it('previews both languages, accepts corrections and starts each saved section with its first sentence',async()=>{
 const save=vi.spyOn(api,'saveBatch').mockResolvedValue({items:[material('first','自我介绍｜Tell me about yourself',['opening','next']),material('second','项目转向',['challenge'])]});
 const view=mount();
 preview();
 expect(screen.getByText('I work in product development.',{selector:'span'})).toBeTruthy();
 expect(screen.getByText('我从事产品开发。',{selector:'span'})).toBeTruthy();
 expect(screen.getByRole<HTMLButtonElement>('button',{name:'保存 2 份材料'}).disabled).toBe(true);
 fixSecondSection();
 fireEvent.click(screen.getByRole('button',{name:'保存 2 份材料'}));
 await screen.findByRole('heading',{name:'已保存 2 份材料'});
 expect(save).toHaveBeenCalledWith([
  expect.objectContaining({source:'custom',title:'自我介绍｜Tell me about yourself',sentences:[{en:'I work in product development.',zh:'我从事产品开发。'},{en:'I also speak with customers.',zh:'我也和客户沟通。'}]}),
  expect.objectContaining({source:'custom',title:'项目转向',sentences:[{en:'The project changed direction.',zh:'项目改变了方向。'}]}),
 ],expect.any(String));
 const hrefs=()=>screen.getAllByRole('link',{name:/开始逐句练/}).map(link=>link.getAttribute('href'));
 expect(hrefs()).toEqual(['#train/first/opening/batch','#train/second/challenge/batch']);
 view.unmount();mount();
 expect(hrefs()).toEqual(['#train/first/opening/batch','#train/second/challenge/batch']);
});

it('retries the identical batch after a lost response and preserves all corrections',async()=>{
 let fail:()=>void=()=>{};
 const save=vi.spyOn(api,'saveBatch').mockImplementationOnce(()=>new Promise((_resolve,reject)=>{
  fail=()=>reject(new ApiError(0,'NETWORK_ERROR','连接中断'));
 })).mockResolvedValueOnce({items:[material('first','自我介绍',['opening','next']),material('second','项目转向',['challenge'])]});
 const view=mount();preview();fixSecondSection();
 const button=screen.getByRole('button',{name:'保存 2 份材料'});
 fireEvent.click(button);fireEvent.click(button);
 expect(save).toHaveBeenCalledTimes(1);
 act(()=>fail());
 await screen.findByRole('alert');
 expect(within(screen.getByRole('group',{name:'第 2 份材料'})).getByLabelText('中文')).toHaveProperty('value','项目改变了方向。');
 view.unmount();mount();
 expect(screen.getByText('项目转向',{selector:'strong'})).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'重试保存'}));
 await waitFor(()=>expect(save).toHaveBeenCalledTimes(2));
 expect(save.mock.calls[1]).toEqual(save.mock.calls[0]);
});

function filled(sentences:BatchEnrichmentResult['sentences'],words:string[]=[]):BatchEnrichmentResult{
 return {sentences,scenes:['工作 / 求职面试'],tags:['介绍经历'],words,learning_support:null,warnings:[]};
}

it('previews Markdown highlights before AI and saves them as editable vocabulary',async()=>{
 const en='Team members should take ownership, monitor progress, collect feedback, and support continuous improvement.';
 const zh='团队成员应主动担责、跟踪进度、收集反馈，并推动持续改进。';
 const words=['take ownership','monitor progress','feedback','continuous improvement'];
 const source=`## 团队协作\n\nTeam members should **take ownership**, **monitor progress**, collect **feedback**, and support **continuous improvement**.\n\n${zh}`;
 const plainSource=`团队协作\n\n${en}\n\n${zh}`;
 const enrich=vi.spyOn(api,'enrichBatchItem').mockResolvedValueOnce(filled([{en,zh}],['team members']));
 const save=vi.spyOn(api,'saveBatch').mockResolvedValue({items:[material('team','团队协作',['first-sentence'])]});
 mount();
 fireEvent.change(screen.getByLabelText('粘贴中英对照材料'),{target:{value:source}});
 fireEvent.click(screen.getByRole('button',{name:'预览拆分'}));
 expect(enrich).not.toHaveBeenCalled();
 for(const word of words)expect(screen.getAllByText(word,{selector:'mark'}).length).toBeGreaterThan(0);
 fireEvent.click(screen.getByRole('button',{name:'AI 补齐全部'}));
 await screen.findByText('已处理 1 / 1 份');
 expect(enrich).toHaveBeenCalledWith(expect.objectContaining({original_text:plainSource,sentences:[{en,zh}]}),expect.any(String),expect.any(AbortSignal));
 fireEvent.click(screen.getByText('团队协作',{selector:'strong'}));
 const item=within(screen.getByRole('group',{name:'第 1 份材料'}));
 expect(item.getByLabelText('重点词汇 / 词组')).toHaveProperty('value',words.join('\n'));
 fireEvent.change(item.getByLabelText('重点词汇 / 词组'),{target:{value:words.slice(1).join('\n')}});
 fireEvent.click(screen.getByRole('button',{name:'保存 1 份材料'}));
 await screen.findByRole('heading',{name:'已保存 1 份材料'});
 expect(save).toHaveBeenCalledWith([expect.objectContaining({
  title:'团队协作',original_text:plainSource,sentences:[{en,zh}],words:words.slice(1),
 })],expect.any(String));
});

it('cleans a restored preview and edits pasted after parsing before saving',async()=>{
 const source='## 协作\nWe **take ownership**.\n我们**主动担责**。';
 localStorage.setItem('ownwords:batch-import:v1',JSON.stringify({
  text:source,reviewing:true,preview:{items:[{key:'legacy',title:'协作',task:'协作',original_text:source,
   sentences:[{en:'We **take ownership**.',zh:'我们**主动担责**。'}]}]},
 }));
 const save=vi.spyOn(api,'saveBatch').mockResolvedValue({items:[material('team','团队协作',['first-sentence'])]});
 mount();
 expect(screen.getAllByText('take ownership',{selector:'mark'}).length).toBeGreaterThan(0);
 fireEvent.click(screen.getByText('协作',{selector:'strong'}));
 const item=within(screen.getByRole('group',{name:'第 1 份材料'}));
 fireEvent.change(item.getByLabelText('标题'),{target:{value:'**团队协作**'}});
 fireEvent.change(item.getByLabelText('英文'),{target:{value:'We take ownership and **monitor\nprogress**.'}});
 fireEvent.change(item.getByLabelText('中文'),{target:{value:'我们主动担责并**跟踪进度**。'}});
 fireEvent.click(screen.getByRole('button',{name:'保存 1 份材料'}));
 await screen.findByRole('heading',{name:'已保存 1 份材料'});
 expect(save).toHaveBeenCalledWith([expect.objectContaining({
  title:'团队协作',original_text:'协作\nWe take ownership.\n我们主动担责。',
  sentences:[{en:'We take ownership and monitor progress.',zh:'我们主动担责并跟踪进度。'}],
  words:['take ownership','monitor progress'],
 })],expect.any(String));
});

it('replays the original request for a submitted legacy draft',async()=>{
 const source='## 协作\nWe **take ownership**.\n我们主动担责。';
 const sentences=[{en:'We **take ownership**.',zh:'我们主动担责。'}];
 localStorage.setItem('ownwords:batch-import:v1',JSON.stringify({
  text:source,reviewing:true,pendingId:'old-batch-id',preview:{items:[{key:'legacy',title:'协作',task:'协作',original_text:source,sentences}]},
 }));
 const save=vi.spyOn(api,'saveBatch').mockResolvedValue({items:[material('team','协作',['first-sentence'])]});
 mount();
 fireEvent.click(screen.getByRole('button',{name:'重试保存'}));
 await screen.findByRole('heading',{name:'已保存 1 份材料'});
 expect(save).toHaveBeenCalledWith([expect.objectContaining({original_text:source,sentences})],'old-batch-id');
});

it('enriches each item after the user taps AI, previews metadata, and saves the corrected batch in order',async()=>{
 const enrich=vi.spyOn(api,'enrichBatchItem')
  .mockResolvedValueOnce(filled([{en:'A rewritten answer.',zh:'改写后的中文。'},{en:'Another rewritten answer.',zh:'替代句。'}],['product development']))
  .mockResolvedValueOnce(filled([{en:'The project changed direction.',zh:'项目改变了方向。'}],['changed direction']));
 const save=vi.spyOn(api,'saveBatch').mockResolvedValue({items:[
  material('first','自我介绍',['opening','next']),material('second','项目难点',['challenge']),
 ]});
 mount();
 preview();
 expect(enrich).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'AI 补齐全部'}));
 await screen.findByText('已处理 2 / 2 份');
 expect(enrich.mock.calls.map(([item])=>item.title)).toEqual([
  '自我介绍｜Tell me about yourself','项目难点｜Tell me about a challenge',
 ]);
 expect(screen.getAllByText('product development',{selector:'mark'}).length).toBeGreaterThan(0);
 expect(screen.queryByText('待核对',{exact:true})).toBeNull();
 fireEvent.click(screen.getByText('自我介绍｜Tell me about yourself',{selector:'strong'}));
 const first=within(screen.getByRole('group',{name:'第 1 份材料'}));
 expect(first.getByLabelText('场景分类')).toHaveProperty('value','工作 / 求职面试');
 expect(first.getByLabelText('表达标签')).toHaveProperty('value','介绍经历');
 expect(first.getByLabelText('重点词汇 / 词组')).toHaveProperty('value','product development');
 fireEvent.change(first.getByLabelText('表达标签'),{target:{value:'个人简介\n工作背景'}});
 fireEvent.click(screen.getByRole('button',{name:'保存 2 份材料'}));
 await screen.findByRole('heading',{name:'已保存 2 份材料'});
 expect(save).toHaveBeenCalledWith([
  expect.objectContaining({tags:['个人简介','工作背景'],scenes:['工作 / 求职面试'],words:['product development'],sentences:[
   {en:'I work in product development.',zh:'我从事产品开发。'},{en:'I also speak with customers.',zh:'我也和客户沟通。'},
  ]}),
  expect.objectContaining({tags:['介绍经历'],words:['changed direction'],sentences:[
   {en:'The project changed direction.',zh:'项目改变了方向。'},
  ]}),
 ],expect.any(String));
});

it('retries only the failed item and recovers an uncertain response with the same request ID',async()=>{
 const first=filled([{en:'I work in product development.',zh:'我从事产品开发。'},{en:'I also speak with customers.',zh:'我也和客户沟通。'}]);
 const second=filled([{en:'The project changed direction.',zh:'项目改变了方向。'}]);
 const enrich=vi.spyOn(api,'enrichBatchItem')
  .mockRejectedValueOnce(new ApiError(0,'NETWORK_ERROR','连接中断'))
  .mockResolvedValueOnce(second)
  .mockResolvedValueOnce(first);
 const view=mount();
 preview();
 fireEvent.click(screen.getByRole('button',{name:'AI 补齐全部'}));
 await screen.findByText('已处理 2 / 2 份');
 expect(screen.getByText('连接中断')).toBeTruthy();
 expect(screen.getByText('项目改变了方向。',{selector:'span'})).toBeTruthy();
 view.unmount();
 mount();
 const row=screen.getByText('自我介绍｜Tell me about yourself',{selector:'strong'}).closest('li')!;
 fireEvent.click(within(row).getByRole('button',{name:/重试 AI 补齐/}));
 await screen.findByText('已处理 1 / 1 份');
 expect(enrich).toHaveBeenCalledTimes(3);
 expect(enrich.mock.calls[2][0].title).toBe(enrich.mock.calls[0][0].title);
 expect(enrich.mock.calls[2][0].sentences).toEqual(enrich.mock.calls[0][0].sentences);
 expect(enrich.mock.calls[2][1]).toBe(enrich.mock.calls[0][1]);
 expect(screen.queryByText('连接中断')).toBeNull();
 expect(screen.getByText('项目改变了方向。',{selector:'span'})).toBeTruthy();
});

it('keeps enrichment for unchanged items when part of the original paste is edited',async()=>{
 const enrich=vi.spyOn(api,'enrichBatchItem')
  .mockResolvedValueOnce(filled([{en:'I work in product development.',zh:'我从事产品开发。'},{en:'I also speak with customers.',zh:'我也和客户沟通。'}],['product development']))
  .mockResolvedValueOnce(filled([{en:'The project changed direction.',zh:'项目改变了方向。'}]))
  .mockResolvedValueOnce(filled([{en:'I flagged a risk.',zh:'我指出了一个风险。'}],['flagged a risk']));
 mount();
 preview();
 fireEvent.click(screen.getByRole('button',{name:'AI 补齐全部'}));
 await screen.findByText('已处理 2 / 2 份');
 fireEvent.click(screen.getByRole('button',{name:'修改原文'}));
 fireEvent.change(screen.getByLabelText('粘贴中英对照材料'),{target:{value:text.replace('The project changed direction.','I flagged a risk.')}});
 fireEvent.click(screen.getByRole('button',{name:'预览拆分'}));
 expect(screen.getAllByText('product development',{selector:'mark'}).length).toBeGreaterThan(0);
 fireEvent.click(screen.getByRole('button',{name:'AI 补齐全部'}));
 await screen.findByText('已处理 1 / 1 份');
 expect(enrich).toHaveBeenCalledTimes(3);
 expect(enrich.mock.calls[2][0].sentences).toEqual([{en:'I flagged a risk.',zh:''}]);
});

it('only attaches the selected usage to its own batch item and preserves the original draft',async()=>{
 vi.mocked(api.system).mockResolvedValue({...await api.system(),capabilities:{link_confirmation:true,link_training:false,review_groups:false}});
 const save=vi.spyOn(api,'saveBatch').mockResolvedValue({items:[material('first','自我介绍',['a','b']),material('second','项目转向',['c'])]});
 mount();preview();fixSecondSection();
 const second=within(screen.getByRole('group',{name:'第 2 份材料'}));
 fireEvent.change(second.getByLabelText('场景分类'),{target:{value:'工作 / 项目讨论'}});
 fireEvent.change(second.getByLabelText('重点词汇 / 词组'),{target:{value:'changed direction'}});
 fireEvent.click(await second.findByRole('button',{name:/＋ changed direction/}));
 fireEvent.change(second.getByLabelText('我想说什么'),{target:{value:'说明方向调整'}});
 fireEvent.change(second.getByLabelText('这个语块的意思'),{target:{value:'改变方向'}});
 fireEvent.click(screen.getByRole('button',{name:'保存 2 份材料'}));
 await waitFor(()=>expect(save).toHaveBeenCalledTimes(1));
 const [first,last]=save.mock.calls[0][0];
 expect(first.confirmed_links).toBeUndefined();
 expect(first.original_text).toContain('> I work');
 expect(last.confirmed_links).toEqual([{scene:'工作 / 项目讨论',word:'changed direction',intent_zh:'说明方向调整',
  gloss_zh:'改变方向',sentence_index:0,quote:'changed direction',start_char:12,end_char:29}]);
});
