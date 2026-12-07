// @vitest-environment jsdom
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Library} from './Library';
import {api} from './api';
afterEach(()=>{cleanup();vi.restoreAllMocks();localStorage.clear()});
function setup(){
 vi.spyOn(api,'names').mockResolvedValue({version:'v'.repeat(64),items:[{id:'root',name:'工作',expression_count:1,tags:[{id:'t',name:'主动担责'}]},{id:'leaf',name:'工作 / 项目讨论',expression_count:1,tags:[{id:'t',name:'主动担责'}]},{id:'life',name:'生活',expression_count:1,tags:[{id:'daily',name:'日常交流'}]}]});
 vi.spyOn(api,'tags').mockResolvedValue({items:[{id:'t',name:'主动担责',expression_count:1}]});vi.spyOn(api,'list').mockResolvedValue({items:[],total:0});
}
function mount(filterId?:string,direct=false){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><Library tab="scenes" filterId={filterId} direct={direct}/></QueryClientProvider>)}
it('shows first-level categories and second-level scene cards without parent tags',async()=>{setup();mount();await screen.findByRole('button',{name:'工作'});expect(screen.getByRole('link',{name:/项目讨论/}).getAttribute('href')).toBe('#library/scenes/leaf');expect(screen.queryByRole('button',{name:'主动担责'})).toBeNull();expect(screen.getByRole('link',{name:/未归入子场景/}).getAttribute('href')).toBe('#library/scenes/root/direct');expect(screen.queryByRole('button',{name:'展开全部'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'生活'}));await screen.findByRole('button',{name:'日常交流'});await waitFor(()=>expect(api.list).toHaveBeenCalledWith('','',undefined,0,'生活',''))});
it('shows leaf tags and combines the scene path and tag filter',async()=>{setup();mount('leaf');fireEvent.click(await screen.findByRole('button',{name:'主动担责'}));await waitFor(()=>expect(api.list).toHaveBeenCalledWith('','',undefined,0,'工作 / 项目讨论','t'));expect(screen.queryByRole('link',{name:'全部表达'})).toBeNull();expect(screen.getByRole('link',{name:'工作场景'})).toBeTruthy()});
it('keeps legacy parent expressions accessible without showing parent tags',async()=>{setup();mount('root',true);await waitFor(()=>expect(api.list).toHaveBeenCalledWith('','root',undefined,0,'',''));expect(screen.queryByRole('button',{name:'主动担责'})).toBeNull()});
it('searches leaf scenes by tag without expanding a tree',async()=>{setup();mount();await screen.findByRole('button',{name:'工作'});fireEvent.change(screen.getByRole('searchbox',{name:'搜索场景或标签'}),{target:{value:'主动担责'}});expect(screen.getByRole('link',{name:/项目讨论/})).toBeTruthy();expect(screen.queryByRole('navigation',{name:'一级场景'})).toBeNull()});

it('offers a direct review action for the selected scene',async()=>{
 setup();const transport=await import('./api');const call=vi.spyOn(transport,'request').mockResolvedValue({scene_path:'工作 / 项目讨论',items:[{expression_id:'e',unit_id:'u'}]});
 mount('leaf');fireEvent.click(await screen.findByRole('button',{name:'复习这个场景'}));
 await waitFor(()=>expect(call).toHaveBeenCalledWith('/api/v1/practice/queue?scene_path='+encodeURIComponent('工作 / 项目讨论')));
 expect(JSON.parse(localStorage.getItem('ownwords:sentence-queue')!)[0].scene_path).toBe('工作 / 项目讨论');window.location.hash='';
});
