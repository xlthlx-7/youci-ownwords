// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {BatchImport} from './BatchImport';
import {api,ApiError} from './api';
import type {Expression} from './api';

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

beforeEach(()=>localStorage.clear());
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
