// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {WordBanks} from './WordBanks';
import {wordApi} from './word-api';

Object.defineProperties(HTMLDialogElement.prototype,{
 showModal:{configurable:true,value(this:HTMLDialogElement){this.setAttribute('open','')}},
 close:{configurable:true,value(this:HTMLDialogElement){this.removeAttribute('open')}},
});
const entry={text:'clarify',meaning:'澄清',question:'What would you clarify?',saved_count:1};
const bank={id:'bank',name:'我的词库',builtin:false,word_count:1,version:'original-version',words:[entry],next_word:entry};
beforeEach(()=>{
 vi.spyOn(wordApi,'bank').mockResolvedValue(bank);
 vi.spyOn(wordApi,'learning').mockResolvedValue({...bank,items:[],total:0,offset:0,limit:20});
 vi.spyOn(wordApi,'update').mockResolvedValue(bank);
 vi.spyOn(wordApi,'add').mockResolvedValue({...bank,id:'copy'});
});
afterEach(()=>{cleanup();vi.restoreAllMocks();window.location.hash=''});
function mount(initialWord?:string){
 return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><WordBanks id="bank" initialWord={initialWord}/></QueryClientProvider>);
}
async function manage(action:string){
 fireEvent.click(screen.getByRole('button',{name:'词库操作'}));
 const button=await screen.findByRole('button',{name:action});
 await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));
 fireEvent.click(button);
}

it('imports only new words, retains existing metadata and refreshes the browsing list',async()=>{
 mount();await manage('导入词汇');
 const dialog=within(screen.getByRole('dialog',{name:'导入词汇'}));
 fireEvent.change(dialog.getByLabelText('导入内容'),{target:{value:'CLARIFY,说明\nalign,达成一致'}});
 fireEvent.click(dialog.getByRole('button',{name:'预览'}));
 expect(dialog.getByText('新增 1 词，跳过 1 个重复词')).toBeTruthy();
 fireEvent.click(dialog.getByRole('button',{name:'确认导入'}));
 await waitFor(()=>expect(wordApi.update).toHaveBeenCalledWith(bank,bank.name,[entry,{text:'align',meaning:'达成一致'}]));
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
 expect(vi.mocked(wordApi.learning).mock.calls.length).toBeGreaterThan(1);
});

it('copies preset words into a new editable bank instead of updating the preset',async()=>{
 vi.mocked(wordApi.bank).mockResolvedValue({...bank,builtin:true});
 vi.mocked(wordApi.learning).mockResolvedValue({...bank,builtin:true,items:[],total:0,offset:0,limit:20});
 mount();await manage('复制后编辑');
 const dialog=within(screen.getByRole('dialog',{name:'复制词库'}));
 const input=dialog.getByLabelText('词库名称') as HTMLInputElement;
 expect(input.value).toBe('我的词库 · 副本');
 fireEvent.change(input,{target:{value:'我的副本'}});
 fireEvent.click(dialog.getByRole('button',{name:'保存'}));
 await waitFor(()=>expect(wordApi.add).toHaveBeenCalledWith('我的副本',[entry],expect.any(String)));
 await waitFor(()=>expect(window.location.hash).toBe('#wordbanks/copy'));
 expect(wordApi.update).not.toHaveBeenCalled();
});

it('keeps the rename form open with entered text on failure and allows retry',async()=>{
 vi.mocked(wordApi.update).mockRejectedValueOnce(new Error('版本冲突')).mockResolvedValueOnce(bank);
 mount();await manage('重命名');
 const dialog=within(screen.getByRole('dialog',{name:'重命名'}));
 fireEvent.change(dialog.getByLabelText('词库名称'),{target:{value:'新名字'}});
 fireEvent.click(dialog.getByRole('button',{name:'保存'}));
 await dialog.findByText('版本冲突');
 expect((dialog.getByLabelText('词库名称') as HTMLInputElement).value).toBe('新名字');
 fireEvent.click(dialog.getByRole('button',{name:'保存'}));
 await waitFor(()=>expect(wordApi.update).toHaveBeenCalledTimes(2));
 expect(wordApi.update).toHaveBeenLastCalledWith(bank,'新名字',[entry]);
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
});

it('editing a linked entry retains its original question and other bank words',async()=>{
 vi.spyOn(wordApi,'learningDetail').mockResolvedValue({...entry,status:'learning',learned:false,mastered:false,expressions:[]});
 mount(entry.text);
 fireEvent.click(await screen.findByRole('button',{name:'编辑词条'}));
 const dialog=within(screen.getByRole('dialog',{name:'编辑词汇'}));
 const input=dialog.getByLabelText('中文释义');
 await waitFor(()=>expect((input as HTMLInputElement).disabled).toBe(false));
 fireEvent.change(input,{target:{value:'澄清；说明'}});
 fireEvent.click(dialog.getByRole('button',{name:'保存'}));
 await waitFor(()=>expect(wordApi.update).toHaveBeenCalledWith(bank,bank.name,[{text:'clarify',meaning:'澄清；说明',question:entry.question}]));
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
});
