// @vitest-environment jsdom
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {WordLibrary} from './WordLibrary';
import {api} from './api';
import {wordApi} from './word-api';
afterEach(()=>{cleanup();vi.restoreAllMocks();localStorage.clear()});
const word={id:'w',text:'clarify',meaning:'澄清',expression_count:1,collected_at:'2026-01-01',banks:[{id:'b',name:'商务英语'}],tags:[{id:'t',name:'解释原因'}]};
function setup(){vi.spyOn(wordApi,'banks').mockResolvedValue({items:[{id:'b',name:'商务英语',word_count:100,builtin:true}]});vi.spyOn(api,'words').mockResolvedValue({items:[word],total:1});vi.spyOn(api,'collectedWord').mockResolvedValue(word);vi.spyOn(api,'list').mockResolvedValue({items:[],total:0})}
function mount(id?:string){render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><WordLibrary filterId={id}/></QueryClientProvider>)}
it('filters collected words by bank and query and keeps a detail link',async()=>{setup();mount();fireEvent.click(await screen.findByRole('button',{name:'商务英语'}));await waitFor(()=>expect(api.words).toHaveBeenCalledWith('newest',0,'b',''));fireEvent.change(screen.getByRole('searchbox',{name:'搜索词汇或释义'}),{target:{value:'澄清'}});await waitFor(()=>expect(api.words).toHaveBeenCalledWith('newest',0,'b','澄清'));expect(screen.getByRole('link',{name:/clarify/}).getAttribute('href')).toBe('#library/words/w');fireEvent.click(screen.getByRole('button',{name:'未归词库'}));await waitFor(()=>expect(api.words).toHaveBeenCalledWith('newest',0,'unassigned',''))});
it('uses the selected word and its tag to filter all associated expressions',async()=>{setup();mount('w');fireEvent.click(await screen.findByRole('button',{name:'解释原因'}));await waitFor(()=>expect(api.list).toHaveBeenCalledWith('','','w',0,'','t'));expect(screen.getByRole('heading',{name:'clarify'})).toBeTruthy();expect(screen.getByRole('link',{name:'全部词汇'}).getAttribute('href')).toBe('#library/words')});
