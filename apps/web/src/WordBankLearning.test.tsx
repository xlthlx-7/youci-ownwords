// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {WordBanks} from './WordBanks';
import {wordApi} from './word-api';
import type {BankLearningWord,BankLinkedExpression} from './word-api';

Object.defineProperties(HTMLDialogElement.prototype,{
 showModal:{configurable:true,value(this:HTMLDialogElement){this.setAttribute('open','')}},
 close:{configurable:true,value(this:HTMLDialogElement){this.removeAttribute('open')}},
});

const bank={id:'bank',name:'商务英语',builtin:true,word_count:2};
const learned:BankLearningWord={text:'accommodate',meaning:'照顾；配合',question:'',status:'learned',learned:true,mastered:false,saved_count:1};
const other:BankLearningWord={text:'align',meaning:'达成一致',question:'',status:'unlearned',learned:false,mastered:false,saved_count:0};
const expression:BankLinkedExpression={
 id:'meeting',title:'调整会议时间',source:'word',task:'',original_text:'',revision:1,created_at:'',updated_at:'',training_status:'not_started',training_summary:[],learning_support:null,
 scenes:[{id:'work',name:'工作会议 / 讨论项目'}],words:[{id:'w',text:'accommodate'}],matched_sentence_ids:['answer'],
 sentences:[{id:'background',position:0,en:'We had a conflict.',zh:'我们的时间冲突了。'},{
  id:'answer',position:1,en:'I moved the meeting to accommodate my team.',zh:'我调整了会议时间来配合同事。',question_en:'How did you support your team?',
 }],
};
let marked=false;
const current=():BankLearningWord=>({...learned,mastered:marked,status:marked?'mastered':'learned'});

beforeEach(()=>{
 marked=false;
 vi.spyOn(wordApi,'learning').mockImplementation(async(_id,status,_sort,q,offset)=>{
  const items=[current(),other].filter(word=>(status==='all'||word.status===status)&&word.text.includes(q));
  return {...bank,items,total:items.length,limit:20,offset};
 });
 vi.spyOn(wordApi,'learningDetail').mockImplementation(async()=>({...current(),expressions:[expression]}));
 vi.spyOn(wordApi,'setMastered').mockImplementation(async(_id,_word,value)=>{marked=value;return current()});
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

function mount(initialWord?:string){
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});
 return render(<QueryClientProvider client={cache}><WordBanks id="bank" initialWord={initialWord}/></QueryClientProvider>);
}

it('filters the bank server side and only links matched sentences from a compact word sheet',async()=>{
 mount();
 const filter=await screen.findByRole('button',{name:'学习完成'});
 fireEvent.click(filter);
 await waitFor(()=>expect(wordApi.learning).toHaveBeenCalledWith('bank','learned','az','',0));
 const row=screen.getByRole('button',{name:/accommodate/});
 row.focus();fireEvent.click(row);
 const dialog=await screen.findByRole('dialog',{name:'词条详情'});
 const sheet=within(dialog);
 expect(await sheet.findByText('How did you support your team?')).toBeTruthy();
 expect(sheet.getByText('accommodate',{selector:'mark'})).toBeTruthy();
 expect(sheet.queryByText('We had a conflict.')).toBeNull();
 expect(sheet.getByRole('link',{name:/练这句/}).getAttribute('href')).toBe('#train/meeting/answer/wordbank/bank/accommodate');
 expect(sheet.getByRole('link',{name:/查看原材料/}).getAttribute('href')).toBe('#expression/meeting/wordbank/bank/accommodate');
 fireEvent.click(sheet.getByRole('button',{name:'关闭'}));
 expect(document.activeElement).toBe(row);
});

it('opens old word links directly and marks/unmarks without closing the sheet',async()=>{
 vi.mocked(wordApi.learningDetail).mockImplementation(async()=>({...current(),expressions:[{...expression,original_text:'Agent：你怎么照顾同事的安排？\n我：我调整了会议时间。'}]}));
 mount('accommodate');
 const dialog=await screen.findByRole('dialog',{name:'词条详情'});
 const sheet=within(dialog);
 expect(await sheet.findByText('你怎么照顾同事的安排？')).toBeTruthy();
 expect(sheet.queryByText('How did you support your team?')).toBeNull();
 fireEvent.click(await sheet.findByRole('button',{name:'标为已熟'}));
 await waitFor(()=>expect(wordApi.setMastered).toHaveBeenCalledWith('bank','accommodate',true));
 const undo=await sheet.findByRole('button',{name:'取消标熟'});
 await waitFor(()=>expect((undo as HTMLButtonElement).disabled).toBe(false));
 expect(undo.getAttribute('aria-pressed')).toBe('true');
 fireEvent.click(undo);
 await waitFor(()=>expect(wordApi.setMastered).toHaveBeenCalledWith('bank','accommodate',false));
 expect(screen.getByRole('dialog',{name:'词条详情'})).toBe(dialog);
 expect(await sheet.findByRole('button',{name:'标为已熟'})).toBeTruthy();
});

it('pages linked answers without changing the total, and resets the page on reopen',async()=>{
 vi.mocked(wordApi.learningDetail).mockImplementation(async(_bank,_word,offset=0)=>({
  ...current(),saved_count:11,expressions:[{...expression,title:offset?'末页材料':'首页材料'}],
 }));
 mount();
 fireEvent.click(await screen.findByRole('button',{name:/accommodate/}));
 const sheet=within(await screen.findByRole('dialog',{name:'词条详情'}));
 await sheet.findByRole('heading',{name:'首页材料'});
 fireEvent.click(sheet.getByRole('button',{name:'下一页'}));
 await sheet.findByRole('heading',{name:'末页材料'});
 expect(sheet.getByText('11 条')).toBeTruthy();
 expect(wordApi.learningDetail).toHaveBeenCalledWith('bank','accommodate',10,10);
 fireEvent.click(sheet.getByRole('button',{name:'关闭'}));
 fireEvent.click(screen.getByRole('button',{name:/accommodate/}));
 await screen.findByRole('heading',{name:'首页材料'});
});

it('shows only usage state and retrieves the same link by word ID',async()=>{
 const {LinkMode,linkApi}=await import('./links/usage');
 const entry={text:'accommodate',id:'w',meaning:'照顾',question:'',saved_count:1,link_count:1,link_counts:{pending:1}};
 vi.mocked(wordApi.learning).mockResolvedValue({...bank,items:[entry],total:1,offset:0,limit:20});
 vi.mocked(wordApi.learningDetail).mockResolvedValue({...entry,expressions:[expression]});
 const list=vi.spyOn(linkApi,'list').mockResolvedValue({items:[],total:0});
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={cache}><LinkMode.Provider value={true}><WordBanks id="bank"/></LinkMode.Provider></QueryClientProvider>);
 fireEvent.click(await screen.findByRole('button',{name:/accommodate/}));
 await waitFor(()=>expect(list).toHaveBeenCalledWith({word_id:'w'},0));
 expect(screen.queryByText('已标熟')).toBeNull();
 expect(screen.queryByText('学习完成')).toBeNull();
 expect(screen.queryByRole('button',{name:'标为已熟'})).toBeNull();
});

it('keeps same spelling with two meanings distinct in the sheet and in bulk removal',async()=>{
 const {LinkMode,linkApi}=await import('./links/usage');
 const words=['银行','河岸'].map((meaning,i)=>({text:'bank',meaning,question:'',id:'word',sense_id:'s'+i,saved_count:0}));
 const info={...bank,builtin:false,version:'version',sense_mode:true};
 vi.mocked(wordApi.learning).mockResolvedValue({...info,items:words,total:2,offset:0,limit:20});
 vi.mocked(wordApi.learningDetail).mockImplementation(async(_,__,___,____,m)=>({...words.find(w=>w.meaning===m)!,expressions:[]}));
 const list=vi.spyOn(linkApi,'list').mockResolvedValue({items:[],total:0});
 vi.spyOn(wordApi,'bank').mockResolvedValue({...info,words,next_word:null});
 const save=vi.spyOn(wordApi,'update').mockResolvedValue(info);
 vi.spyOn(window,'confirm').mockReturnValue(true);
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={cache}><LinkMode.Provider value={true}><WordBanks id="bank"/></LinkMode.Provider></QueryClientProvider>);
 fireEvent.click(await screen.findByRole('button',{name:/河岸/}));
 await waitFor(()=>expect(list).toHaveBeenCalledWith({word_id:'word',sense_id:'s1'},0));
 fireEvent.click(screen.getByRole('button',{name:'关闭'}));
 fireEvent.click(screen.getByRole('button',{name:'词库操作'}));
 fireEvent.click(await screen.findByText('批量移除'));
 fireEvent.click(screen.getByLabelText('选择 bank 河岸'));
 fireEvent.click(screen.getByText('移除 1 项'));
 await waitFor(()=>expect(save).toHaveBeenCalledWith(expect.anything(),info.name,[words[0]]));
});
