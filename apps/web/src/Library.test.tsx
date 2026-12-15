// @vitest-environment jsdom
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Library} from './Library';
import {ContentManagement} from './ContentManagement';
import {UsageList} from './links/UsageList';
import {linkApi} from './links/usage';
import {reviewApi} from './review/api';
import {api} from './api';
import type {Expression} from './api';

Object.defineProperties(HTMLDialogElement.prototype,{
 showModal:{configurable:true,value(this:HTMLDialogElement){this.setAttribute('open','')}},
 close:{configurable:true,value(this:HTMLDialogElement){this.removeAttribute('open')}},
});
afterEach(()=>{cleanup();vi.restoreAllMocks();localStorage.clear()});
function setup(){
 vi.spyOn(api,'names').mockResolvedValue({version:'v'.repeat(64),items:[{id:'root',name:'工作',expression_count:1,tags:[{id:'t',name:'主动担责'}]},{id:'leaf',name:'工作 / 项目讨论',expression_count:1,tags:[{id:'t',name:'主动担责'}]},{id:'life',name:'生活',expression_count:1,tags:[{id:'daily',name:'日常交流'}]}]});
 vi.spyOn(api,'tags').mockResolvedValue({items:[{id:'t',name:'主动担责',expression_count:1}]});vi.spyOn(api,'previews').mockResolvedValue({items:[],total:0});
}
function mount(filterId?:string,direct=false){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><Library tab="scenes" filterId={filterId} direct={direct}/></QueryClientProvider>)}
it('shows first-level categories and second-level scene cards without parent tags',async()=>{setup();mount();await screen.findByRole('button',{name:'工作'});expect(screen.getByRole('link',{name:/项目讨论/}).getAttribute('href')).toBe('#library/scenes/leaf');expect(screen.queryByRole('button',{name:'主动担责'})).toBeNull();expect(screen.getByRole('link',{name:/未归入子场景/}).getAttribute('href')).toBe('#library/scenes/root/direct');expect(screen.queryByRole('button',{name:'展开全部'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'生活'}));await screen.findByRole('button',{name:'日常交流'});await waitFor(()=>expect(api.previews).toHaveBeenCalledWith('','',0,'生活',''))});
it('shows leaf tags and combines the scene path and tag filter',async()=>{setup();mount('leaf');fireEvent.click(await screen.findByRole('button',{name:'主动担责'}));await waitFor(()=>expect(api.previews).toHaveBeenCalledWith('','',0,'工作 / 项目讨论','t'));expect(screen.queryByRole('link',{name:'全部表达'})).toBeNull();expect(screen.getByRole('link',{name:'工作场景'})).toBeTruthy()});
it('keeps legacy parent expressions accessible without showing parent tags',async()=>{setup();mount('root',true);await waitFor(()=>expect(api.previews).toHaveBeenCalledWith('','root',0,'',''));expect(screen.queryByRole('button',{name:'主动担责'})).toBeNull()});
it('searches leaf scenes by tag without expanding a tree',async()=>{setup();mount();await screen.findByRole('button',{name:'工作'});fireEvent.change(screen.getByRole('searchbox',{name:'搜索场景或标签'}),{target:{value:'主动担责'}});expect(screen.getByRole('link',{name:/项目讨论/})).toBeTruthy();expect(screen.queryByRole('navigation',{name:'一级场景'})).toBeNull()});

it('offers a direct review action for the selected scene',async()=>{
 setup();const transport=await import('./api');const call=vi.spyOn(transport,'request').mockResolvedValue({scene_path:'工作 / 项目讨论',items:[{expression_id:'e',unit_id:'u'}]});
 mount('leaf');fireEvent.click(await screen.findByRole('button',{name:'复习这个场景'}));
 await waitFor(()=>expect(call).toHaveBeenCalledWith('/api/v1/practice/queue?scene_path='+encodeURIComponent('工作 / 项目讨论')));
 expect(JSON.parse(localStorage.getItem('ownwords:sentence-queue')!)[0].scene_path).toBe('工作 / 项目讨论');window.location.hash='';
});

it('keeps the unclassified entry visible with no saved scene categories',async()=>{
 setup();
 vi.mocked(api.names).mockResolvedValue({version:'empty',items:[],unclassified_count:1});
 mount();
 const rail=await screen.findByRole('navigation',{name:'一级场景'});
 expect(rail.querySelector('a')?.getAttribute('href')).toBe('#library/scenes/unclassified');
 expect(screen.getByRole('link',{name:'未归类 1 份表达'})).toBeTruthy();
 expect(screen.queryByRole('link',{name:'词汇 / 词组'})).toBeNull();
});

it('lists and searches unclassified expressions without sending a scene or tag filter',async()=>{
 setup();
 const expression={id:'e',title:'调整会议',source:'custom' as const,task:'',original_text:'',revision:1,
  scenes:[],words:[],sentences:[{id:'s',position:0,en:'I moved the meeting.',zh:'我调整了会议时间。'}],
  created_at:'2026-01-01',updated_at:'2026-01-01',training_status:'not_started' as const,training_summary:[],learning_support:null,
 };
 vi.spyOn(api,'unclassified').mockResolvedValue({items:[expression],total:1});
 mount('unclassified');
 await screen.findByRole('link',{name:'调整会议'});
 expect(api.unclassified).toHaveBeenCalledWith('',0);
 fireEvent.change(screen.getByRole('searchbox',{name:'搜索关联材料'}),{target:{value:'会议'}});
 await waitFor(()=>expect(api.unclassified).toHaveBeenCalledWith('会议',0));
 expect(api.previews).not.toHaveBeenCalled();
 expect(screen.queryByRole('navigation',{name:'表达标签'})).toBeNull();
});

function material(id:string,title:string,revision:number):Expression{
 return {id,title,revision,source:'custom',task:'',original_text:'',created_at:'2026-01-01',updated_at:'2026-01-01',
  learning_support:null,scenes:[],words:[],sentences:[{id:id+'-s',position:0,en:'I moved the meeting.',zh:'我调整了会议时间。'}],
  training_status:'not_started',training_summary:[]};
}

function enterSelection(){
 fireEvent.click(screen.getByRole('button',{name:'管理场景与标签'}));
 fireEvent.click(screen.getByRole('button',{name:'批量选择'}));
}

it('confirms batch deletion with explicit material revisions and clears those review queue entries',async()=>{
 setup();
 let items=[material('first','交接清单',2),material('second','风险跟进',4)];
 vi.mocked(api.previews).mockImplementation(async()=>({items,total:items.length}));
 const mutate=vi.spyOn(api,'bulkMaterials').mockImplementation(async()=>{
  items=[];
  return {count:2};
 });
 localStorage.setItem('ownwords:sentence-queue',JSON.stringify([
  {expression_id:'first',unit_id:'u1'},{expression_id:'second',unit_id:'u2'},{expression_id:'other',unit_id:'u3'},
 ]));
 mount('leaf');
 await screen.findByRole('link',{name:'交接清单'});
 enterSelection();
 fireEvent.click(screen.getByRole('checkbox',{name:'全选本页'}));
 expect(screen.getByText('已选 2 份')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'删除'}));
 const confirm=screen.getByRole('dialog',{name:'批量删除材料？'});
 expect(mutate).not.toHaveBeenCalled();
 fireEvent.click(within(confirm).getByRole('button',{name:'删除 2 份'}));
 await screen.findByText('已删除 2 份表达');
 expect(mutate).toHaveBeenCalledWith({operation:'delete',items:[{id:'first',revision:2},{id:'second',revision:4}]});
 expect(screen.queryByRole('link',{name:'交接清单'})).toBeNull();
 expect(JSON.parse(localStorage.getItem('ownwords:sentence-queue')!)).toEqual([{expression_id:'other',unit_id:'u3'}]);
});

it('resets selection on tag filtering and applies an explicit tag removal to the newly selected rows only',async()=>{
 setup();
 const first=material('first','交接清单',2),second=material('second','风险跟进',4);
 vi.mocked(api.previews).mockImplementation(async(...args)=>{
  const items=args[4]==='t'?[second]:[first,second];
  return {items,total:items.length};
 });
 const mutate=vi.spyOn(api,'bulkMaterials').mockResolvedValue({count:1});
 mount('leaf');
 await screen.findByRole('link',{name:'交接清单'});
 enterSelection();
 fireEvent.click(screen.getByRole('checkbox',{name:'选择表达：交接清单'}));
 fireEvent.click(screen.getByRole('button',{name:'主动担责'}));
 await screen.findByRole('link',{name:'风险跟进'});
 expect(screen.queryByRole('checkbox',{name:'选择表达：交接清单'})).toBeNull();
 enterSelection();
 fireEvent.click(screen.getByRole('checkbox',{name:'选择表达：风险跟进'}));
 fireEvent.click(screen.getByRole('button',{name:'调整标签'}));
 const dialog=within(screen.getByRole('dialog',{name:'批量调整标签'}));
 fireEvent.click(dialog.getByRole('radio',{name:'移除'}));
 fireEvent.click(dialog.getByRole('checkbox',{name:'主动担责'}));
 fireEvent.click(dialog.getByRole('button',{name:'保存调整'}));
 await screen.findByText('已调整 1 份表达的标签');
 expect(mutate).toHaveBeenCalledWith({operation:'tags',items:[{id:'second',revision:4}],mode:'remove',names:['主动担责']});
});

it('pages previews by 20 and clears the offset for a new filter',async()=>{
 setup();
 vi.mocked(api.previews).mockImplementation(async(_q,_id,offset)=>({
  items:[material('first',offset?'末页材料':'首页材料',1)],total:21,
 }));
 mount('leaf');
 await screen.findByRole('link',{name:'首页材料'});
 fireEvent.click(screen.getByRole('button',{name:'下一页'}));
 await screen.findByRole('link',{name:'末页材料'});
 expect(api.previews).toHaveBeenCalledWith('','',20,'工作 / 项目讨论','');
 fireEvent.click(screen.getByRole('button',{name:'主动担责'}));
 await screen.findByRole('link',{name:'首页材料'});
 expect(api.previews).toHaveBeenCalledWith('','',0,'工作 / 项目讨论','t');
});

it('manages all expressions from settings and drops the selection on filter changes',async()=>{
 setup();
 const first=material('e','跨场景的一条表达',5);
 const other=material('missing','待分类',3);
 vi.mocked(api.previews).mockResolvedValue({total:1,items:[first]});
 vi.spyOn(api,'unclassified').mockResolvedValue({total:1,items:[other]});
 render(<QueryClientProvider client={new QueryClient()}><ContentManagement/></QueryClientProvider>);
 expect(await screen.findByRole('link',{name:first.title})).toBeTruthy();
 expect(api.previews).toHaveBeenCalledWith('','',0,'','');
 expect(screen.getByRole('link',{name:'管理标签'}).getAttribute('href')).toBe('#settings/content/tags');
 expect(screen.queryByRole('button',{name:'管理场景与标签'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'批量选择'}));
 fireEvent.click(screen.getByRole('checkbox',{name:'全选本页'}));
 expect(screen.getByText('已选 1 份')).toBeTruthy();
 fireEvent.change(screen.getByRole('combobox',{name:'筛选场景'}),{target:{value:'scene:工作 / 项目讨论'}});
 await waitFor(()=>expect(api.previews).toHaveBeenCalledWith('','',0,'工作 / 项目讨论',''));
 expect(screen.queryByRole('checkbox')).toBeNull();
 fireEvent.change(screen.getByRole('combobox',{name:'筛选标签'}),{target:{value:'t'}});
 await waitFor(()=>expect(api.previews).toHaveBeenCalledWith('','',0,'工作 / 项目讨论','t'));
 fireEvent.change(screen.getByRole('combobox',{name:'筛选场景'}),{target:{value:'unclassified'}});
 expect(await screen.findByRole('link',{name:other.title})).toBeTruthy();
 expect((screen.getByRole('combobox',{name:'筛选标签'}) as HTMLSelectElement).disabled).toBe(true);
 expect(api.unclassified).toHaveBeenCalledWith('',0);
});

it('retains practice history for a removed scene without offering an invalid path or resume action',async()=>{
 const removed={id:'l',revision:3,scene:'原场景',scene_id:'s',word_id:'w',word:'test',sense_id:'sense',gloss_zh:'测试',
  example_count:0,scene_removed:true,status:'paused' as const,intent_zh:'请求确认',due_on:null};
 vi.spyOn(linkApi,'list').mockResolvedValue({items:[removed],total:1});
 vi.spyOn(linkApi,'detail').mockResolvedValue({...removed,examples:[]});
 vi.spyOn(reviewApi,'history').mockResolvedValue({more:false,items:[{
  practice_id:'p',example_id:'ex',study_day:'2026-12-15',outcome:'forgot',mode:'guided',
 }]});
 render(<QueryClientProvider client={new QueryClient()}><UsageList scope={{word_id:'w'}}/></QueryClientProvider>);
 fireEvent.click(await screen.findByRole('button',{name:/场景已删除/}));
 fireEvent.click(screen.getByRole('button',{name:'练习记录'}));
 expect((await screen.findByText('2026-12-15 · 这次没想起来')).closest('a')).toBeNull();
 expect(screen.queryByRole('link',{name:/查看场景/})).toBeNull();
 expect(screen.queryByRole('button',{name:'恢复用法'})).toBeNull();
});
