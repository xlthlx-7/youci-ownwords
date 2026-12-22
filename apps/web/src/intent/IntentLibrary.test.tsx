// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import type {ReactNode} from 'react';
import {ApiError,api} from '../api';
import {groupApi} from '../review/groups';
import {TrainingEnabled} from '../review/VisibleTarget';
import {reviewApi} from '../review/api';
import {ExpressionLesson} from '../learning/ExpressionLesson';
import {draftPrefix} from '../learning/draft';
import {IntentFeatures,libraryApi} from './api';
import type {Reference,Example,Usage} from './api';
import {IntentLibrary} from './IntentLibrary';

const scene={name:'工作 / 周会',display_name:'工作 / 周会',id:'s1',scene_version:'a'.repeat(64)};
const ref:Reference={mode:'reuse',scene_id:'s1',intent_id:'i1',scene_version:scene.scene_version,ref_version:'b'.repeat(64)};
const intent={label:'请求推迟会议',id:'i1',classification:ref};
const counts={intents:1,senses:1,expressions:2,links:1,due:0,pending:1,saved:0,next_due_on:null};
const day='2026-12-15';
const example:Example={expression_id:'e1',example_id:'ex1',link_id:'l1',unit_id:'u1',original_text:'周会改期',
 title:'个人表达',en:'🌇 push back or push back?',zh:'把会议推迟吗？',quote:'push back',start_char:15,end_char:24};
const usage:Usage={link_id:'l1',sense_id:'w',intent_id:'i1',text:'push back',gloss_zh:'推迟',status:'pending',
 revision:1,due_on:null,example,example_count:2};
const category={id:'s0',name:'工作',counts};
const button=(name:string|RegExp)=>screen.getByRole('button',{name});
const click=(name:string|RegExp)=>fireEvent.click(button(name));
const input=(name:string|RegExp,value:string)=>fireEvent.change(screen.getByRole('textbox',{name}),{target:{value}});
function mount(node:ReactNode){
 const client=new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
 client.setQueryData(['system'],{text_ai:{configured:false},transcription:{configured:false}});
 client.setQueryData(['review','home'],{scenes:[scene]});
 return render(<QueryClientProvider client={client}>
  <TrainingEnabled.Provider value><IntentFeatures.Provider value={{practice:true,confirm:true,assist:false}}>
   {node}
  </IntentFeatures.Provider></TrainingEnabled.Provider>
 </QueryClientProvider>);
}
beforeEach(()=>{
 localStorage.clear();location.hash='library/scenes';
 vi.spyOn(window,'scrollTo').mockImplementation(()=>{});
 HTMLDialogElement.prototype.showModal=function(){this.open=true};
 HTMLDialogElement.prototype.close=function(){this.open=false};
 vi.spyOn(groupApi,'home').mockRejectedValue(new Error('Unexpected home fetch'));
 vi.spyOn(api,'names').mockResolvedValue({items:[{...scene,expression_count:1}],version:'1'});
 vi.spyOn(libraryApi,'choices').mockResolvedValue({scene,items:[{...intent,aliases:[]}],next_cursor:null});
 vi.spyOn(libraryApi,'intent').mockResolvedValue({scene,counts,intent,study_day:day,active:null,items:[usage],next_cursor:null});
 vi.spyOn(reviewApi,'show').mockResolvedValue(undefined);
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals()});

it('uses the saved color on the category icon and keeps both layouts free of totals',async()=>{
 const custom={...category,name:'亲子时光',color:2};
 vi.spyOn(libraryApi,'overview').mockResolvedValue({selected:custom,scene_count:1,categories:[custom],
  unclassified:0,study_day:day,items:[],next_cursor:null});
 mount(<IntentLibrary section="scenes"/>);
 await screen.findByRole('link',{name:'亲子时光'});
 for(const layout of ['网格','目录']){
  if(layout==='目录')click('目录');
  const link=screen.getByRole('link',{name:'亲子时光'});
  expect(link.textContent).toBe('亲子时光');
  expect(link.querySelector<HTMLElement>('.nb-folder')?.style.color).toBe('rgb(242, 153, 40)');
  expect(link.querySelector('.nb-marker')).toBeNull();
 }
});

it('switches from folders to an expandable tree and keeps searches out of history',async()=>{
 vi.spyOn(libraryApi,'overview').mockResolvedValue({selected:category,scene_count:1,categories:[category],unclassified:2,
  study_day:day,items:[{...scene,counts,direct:false}],next_cursor:null});
 vi.spyOn(libraryApi,'search').mockResolvedValue({items:[{kind:'expression',scene_id:'s1',id:'e',display_name:scene.name,
  title:'客户改期',snippet:'客户改期',field:'title'}],next_cursor:null});
 mount(<IntentLibrary section="scenes"/>);
 expect((await screen.findByRole('link',{name:'工作'})).getAttribute('href')).toBe('#library/category/s0');
 expect(screen.queryByRole('link',{name:/周会/})).toBeNull();
 click('目录');
 click('展开工作');
 expect((await screen.findByRole('link',{name:/周会/})).getAttribute('href')).toBe('#library/scene/s1');
 expect(screen.queryByText('旅行')).toBeNull();
 expect(screen.getByRole('link',{name:/未归类/}).getAttribute('href')).toBe('#library/scenes/unclassified');
 expect(screen.queryByRole('link',{name:/管理/})).toBeNull();
 expect(screen.getByRole('link',{name:'记录表达'}).getAttribute('href')).toBe('#learn/scene');
 click('网格');
 expect(api.names).not.toHaveBeenCalled();
 fireEvent.change(screen.getByRole('searchbox'),{target:{value:'改期'}});
 expect((await screen.findByRole('link',{name:/客户/})).getAttribute('href')).toBe('#expression/e');
 expect(location.hash).toBe('#library/scenes');
});

it('renders pending originals inline without recording a hidden target',async()=>{
 vi.spyOn(libraryApi,'unfiled').mockResolvedValue({items:[{id:'original',title:'会议改期草案',state:'queued'}],configured:true,next_cursor:null});
 vi.spyOn(libraryApi,'scene').mockResolvedValue({scene,counts:{...counts,saved:1},study_day:day,active:null,
  items:[{...intent,counts,preview:[usage]}],next_cursor:null});
 mount(<IntentLibrary section="scene" id="s1"/>);
 expect((await screen.findByRole('link',{name:'整合练习 · 请求推迟会议'})).getAttribute('href')).toBe('#library/story/s1/i1');
 expect((await screen.findByRole('link',{name:/^请求推迟会议/})).getAttribute('href')).toBe('#library/intent/s1/i1');
 expect(screen.queryByRole('link',{name:/仅保存/})).toBeNull();
 expect((await screen.findByRole('link',{name:/会议改期草案/})).getAttribute('href')).toBe('#expression/original');
 expect(screen.queryByText('push back')).toBeNull();
 expect(reviewApi.show).not.toHaveBeenCalled();
 click('显示语块');
 expect(screen.getByText('push back')).toBeTruthy();
 click('隐藏语块');
 expect(screen.queryByText('push back')).toBeNull();
});

it('highlights the actual second occurrence after an emoji, fetches examples on demand and starts only that intent',async()=>{
 const more=vi.spyOn(libraryApi,'examples').mockResolvedValue({items:[example,{...example,example_id:'ex2',original_text:'另一个例子'}],next_cursor:null});
 const start=vi.spyOn(libraryApi,'start').mockResolvedValue({group:null});
 mount(<IntentLibrary section="intent" id="s1" arg="i1"/>);
 const mark=await screen.findByText('push back',{selector:'mark'});
 expect(mark.parentElement?.previousSibling?.textContent).toBe('🌇 push back or ');
 expect(more).not.toHaveBeenCalled();
 click('另有 1 条例句');
 await screen.findByText('另一个例子');
 expect(screen.getAllByText('周会改期')).toHaveLength(1);
 expect(screen.getByRole('link',{name:'添加表达'}).getAttribute('href')).toBe('#learn/intent/s1/i1');
 click('练这个情景');
 await waitFor(()=>expect(start).toHaveBeenCalledWith('s1','i1',false,expect.any(String)));
 expect(await screen.findByText('暂无可练用法')).toBeTruthy();
});

function lesson(save=vi.fn(),preset=true){
 return mount(<ExpressionLesson save={save} draftId="d1" context={{scene:scene.name,
  preset:preset?{scene:scene.name,label:intent.label,classification:ref}:undefined,target:{text:'push back',meaning:'推迟'}}}/>);
}
function manual(){
 input('说说你的情况','客户电话还没结束，推迟半小时。');
 click('手动填写双语表达');
 input('英文','Could we push back the meeting?');
 input('中文','能推迟会议吗？');
}

it('isolates a cancelled edit, drops a stale reference on a new path, and replays a frozen receipt on reload',async()=>{
 const save=vi.fn().mockRejectedValueOnce(new ApiError(0,'offline','连接中断')).mockResolvedValueOnce(undefined);
 const view=lesson(save);manual();
 click('调整归类');
 fireEvent.change(screen.getByLabelText('具体场景'),{target:{value:'工作 / 客户沟通'}});
 expect(screen.queryByText('沿用「请求推迟会议」')).toBeNull();
 click('取消');
 expect(screen.getByText('请求推迟会议')).toBeTruthy();
 click('调整归类');fireEvent.change(screen.getByLabelText('具体场景'),{target:{value:'工作 / 客户沟通'}});input(/新建情景/,'请求延长通话');
 await waitFor(()=>expect(button('确认归类').hasAttribute('disabled')).toBe(false));
 click('确认归类');
 expect(save).not.toHaveBeenCalled();
 click('保存，稍后练习');
 await screen.findByText('连接中断');
 expect(button('保存并练习').hasAttribute('disabled')).toBe(true);
 view.unmount();
 lesson(save);
 click('重试本次操作');
 await waitFor(()=>expect(save).toHaveBeenCalledTimes(2));
 const first=save.mock.calls[0][0];
 expect(first.expression.classification).toEqual({mode:'create'});
 expect(first.expression.confirmed_links[0]).toMatchObject({scene:'工作 / 客户沟通',intent_zh:'请求延长通话'});
 expect(first.expression.original_text).toBe('客户电话还没结束，推迟半小时。');
 expect(first.expression.task).toBe(first.expression.original_text);
 expect(save.mock.calls[1][0]).toEqual(first);
 expect(localStorage.getItem(draftPrefix+'d1')).toBeNull();
});

it('selects a local intent and only registers an alias with the explicit checkbox',async()=>{
 const save=vi.fn().mockResolvedValue(undefined);
 lesson(save,false);manual();
 click('选择归类');
 const sheet=within(screen.getByRole('dialog'));
 fireEvent.click(await sheet.findByRole('button',{name:'请求推迟会议'}));
 fireEvent.click(sheet.getByRole('checkbox'));
 input('情景别名','请求会议改晚');
 click('确认归类');
 click('保存，稍后练习');
 await waitFor(()=>expect(save).toHaveBeenCalledTimes(1));
 expect(save.mock.calls[0][0].expression.classification).toEqual({...ref,remember_alias:'请求会议改晚'});
});

it('requires explicit selection when a phrase occurs twice and counts Unicode characters',async()=>{
 const save=vi.fn().mockResolvedValue(undefined);
 lesson(save);manual();
 input('英文','🌇 push back or push back?');
 expect(screen.getByRole('combobox',{name:/引用位置/}).textContent).toContain('选择引用位置');
 click('保存，稍后练习');
 await screen.findAllByText(/同一个语块出现多次/);
 expect(save).not.toHaveBeenCalled();
 fireEvent.change(screen.getByRole('combobox',{name:/引用位置/}),{target:{value:'1'}});
 click('保存，稍后练习');
 await waitFor(()=>expect(save).toHaveBeenCalledTimes(1));
 expect(save.mock.calls[0][0].expression.confirmed_links[0]).toMatchObject({quote:'push back',start_char:15,end_char:24});
});

it('shows the active scope without requesting the mutating review dashboard',async()=>{
 vi.mocked(libraryApi.intent).mockResolvedValue({scene,counts,intent,study_day:day,
  active:{id:'g1',scene_id:'s1',intent_id:'i1',bank_id:null,mode:'mixed',direct_only:false},items:[usage],next_cursor:null});
 mount(<IntentLibrary section="intent" id="s1" arg="i1"/>);
 expect((await screen.findByRole('link',{name:'继续本组'})).getAttribute('href')).toBe('#review/g1');
 expect(groupApi.home).not.toHaveBeenCalled();
});

it('keeps both sentences after a stale scene and requires a new explicit assignment',async()=>{
 const save=vi.fn().mockRejectedValueOnce(new ApiError(409,'SCENE_CHANGED','场景已变化，请重新确认'));
 lesson(save);manual();
 click('保存，稍后练习');
 await screen.findByText('场景已变化，请重新确认');
 expect(screen.getByDisplayValue('Could we push back the meeting?')).toBeTruthy();
 expect(screen.getByDisplayValue('能推迟会议吗？')).toBeTruthy();
 click('选择归类');
 expect((screen.getByLabelText('具体场景') as HTMLInputElement).value).toBe('');
 click('取消');
 click('保存，稍后练习');
 await screen.findByText('请填写这句话的实际场景。');
 expect(save).toHaveBeenCalledTimes(1);
});

it('records only the visible quote of a shared sentence and both senses once speech starts',async()=>{
 const en='Please push back our trip.';
 const citations=[{link_id:'l1',start_char:7,end_char:16},{link_id:'l2',start_char:21,end_char:25}];
 const row={...usage,example:{...example,en,citations,start_char:7,end_char:16}};
 vi.mocked(libraryApi.intent).mockResolvedValue({scene,counts,intent,study_day:day,active:null,items:[row],next_cursor:null});
 const observers=new Map<Element,()=>void>();
 vi.spyOn(document,'visibilityState','get').mockReturnValue('visible');
 vi.stubGlobal('IntersectionObserver',class {
  constructor(private callback:(entries:{isIntersecting:boolean;intersectionRatio:number}[])=>void){}
  observe(el:Element){observers.set(el,()=>this.callback([{isIntersecting:true,intersectionRatio:1}]))}
  disconnect(){}
 });
 const speak=vi.fn();
 vi.stubGlobal('speechSynthesis',{speak,cancel:vi.fn(),getVoices:()=>[{lang:'en-US',localService:true}]});
 vi.stubGlobal('SpeechSynthesisUtterance',class {});
 mount(<IntentLibrary section="intent" id="s1" arg="i1"/>);
 const trip=await screen.findByText('trip',{selector:'span'});
 expect(reviewApi.show).not.toHaveBeenCalled();
 observers.get(trip)!();
 expect(reviewApi.show).toHaveBeenCalledWith(['l2'],'sentence',expect.any(String));
 click('听发音');
 expect(reviewApi.show).toHaveBeenCalledTimes(1);
 speak.mock.calls[0][0].onstart();
 expect(reviewApi.show).toHaveBeenLastCalledWith(['l1','l2'],'sentence',expect.any(String));
});

it('keeps empty categories manageable, rejects reserved or invalid names and prefills a new expression',async()=>{
 vi.spyOn(libraryApi,'overview').mockResolvedValue({selected:null,scene_count:0,categories:[],unclassified:0,
  study_day:day,items:[],next_cursor:null});
 const create=vi.spyOn(api,'changeScene').mockResolvedValue({path:'亲子生活'});
 mount(<IntentLibrary section="scenes"/>);
 await screen.findByText('还没有保存到场景的表达');
 click('新建场景');
 await screen.findByLabelText('分类名称');
 for(const name of ['默认','智能匹配','工作','亲子／阅读','好'.repeat(41)]){
  input('分类名称',name);
  expect((button('保存分类') as HTMLButtonElement).disabled).toBe(true);
 }
 input('分类名称','  亲子生活  ');
 click('保存分类');
 const dialog=await screen.findByRole('dialog',{name:'已新增分类'});
 expect(create).toHaveBeenCalledWith({name:'亲子生活',parent_path:'',expected_version:'1'});
 expect(within(dialog).getByRole('link',{name:'记录表达'}).getAttribute('href')).toBe('#learn/scene/'+encodeURIComponent('亲子生活'));
});

it('lists custom folders with stable IDs and supports searching only chunks',async()=>{
 const categories=['家庭','日常','社交','旅行','工作','学习','兴趣','健康','公共事务','小区志愿者'].map((name,i)=>({id:'c'+i,name,counts}));
 vi.spyOn(libraryApi,'overview').mockResolvedValue({selected:categories[9],scene_count:1,categories,unclassified:0,
  study_day:day,items:[],next_cursor:null});
 const search=vi.spyOn(libraryApi,'search').mockResolvedValue({items:[],next_cursor:null});
 mount(<IntentLibrary section="scenes"/>);
 const nav=await screen.findByRole('navigation',{name:'场景分类'});
 expect(within(nav).getAllByRole('link').map(a=>a.getAttribute('aria-label'))).toEqual(categories.map(c=>c.name));
 expect(within(nav).getByRole('link',{name:'小区志愿者'}).getAttribute('href')).toBe('#library/category/c9');
 fireEvent.change(screen.getByRole('searchbox'),{target:{value:'旅游'}});
 click('只搜语块');
 await waitFor(()=>expect(search).toHaveBeenCalledWith('旅游',undefined,{kind:'sense'}));
 click('取消');
 expect(screen.getByRole('navigation',{name:'场景分类'})).toBeTruthy();
});

it('pins, renames and moves the selected note with the matching destination version',async()=>{
 vi.mocked(api.names).mockResolvedValue({items:[{...scene,expression_count:1},{...scene,id:'s2',name:'工作 / 协作',expression_count:1}],version:'1'});
 const change=vi.spyOn(libraryApi,'changeNote').mockResolvedValue({id:intent.id,scene_id:'s1',pinned:true});
 mount(<IntentLibrary section="intent" id="s1" arg="i1"/>);
 fireEvent.click(await screen.findByRole('button',{name:'置顶情景'}));
 await waitFor(()=>expect(change).toHaveBeenCalledWith('s1',intent,{action:'pin',pinned:true}));
 await waitFor(()=>expect((button('情景选项') as HTMLButtonElement).disabled).toBe(false));
 click('情景选项');
 click('重命名情景');
 input('情景名称','请求改期');
 click('保存名称');
 await waitFor(()=>expect(change).toHaveBeenCalledWith('s1',intent,{action:'rename',label:'请求改期'}));
 await waitFor(()=>expect((button('情景选项') as HTMLButtonElement).disabled).toBe(false));
 click('情景选项');
 click('移动到…');
 fireEvent.click(await screen.findByRole('button',{name:/协作/}));
 await waitFor(()=>expect(change).toHaveBeenCalledWith('s1',intent,{action:'move',scene_id:'s2',scene_version:scene.scene_version}));
});

it('checks the exact removal plan, allows cancellation and retains stale edits for review',async()=>{
 vi.spyOn(libraryApi,'scene').mockResolvedValue({scene,counts,study_day:day,active:null,items:[],next_cursor:null});
 vi.spyOn(libraryApi,'removal').mockResolvedValue({name:scene.name,expressions:3,unclassified:1,version:'snapshot'});
 const remove=vi.spyOn(libraryApi,'removeScene').mockRejectedValue(new ApiError(409,'SCENE_TREE_CHANGED','关联已变化'));
 mount(<IntentLibrary section="scene" id="s1"/>);
 fireEvent.click(await screen.findByRole('button',{name:'编辑场景'}));
 await screen.findByDisplayValue('周会');
 input('场景名称','同步会议');
 click('删除场景');
 await screen.findByText(/保留全部 3 份表达，其中 1 份/);
 click('取消');
 expect(remove).not.toHaveBeenCalled();
 expect(screen.getByDisplayValue('同步会议')).toBeTruthy();
 click('删除场景');
 fireEvent.click(await screen.findByRole('button',{name:'确认删除'}));
 expect(await screen.findByText('关联已变化')).toBeTruthy();
 expect(remove).toHaveBeenCalledWith('s1','snapshot');
 expect((button('确认删除') as HTMLButtonElement).disabled).toBe(true);
});

it('keeps parent edits to rename only and protects children',async()=>{
 vi.spyOn(libraryApi,'overview').mockResolvedValue({selected:category,scene_count:1,categories:[category],unclassified:0,
  study_day:day,items:[],next_cursor:null});
 vi.mocked(api.names).mockResolvedValue({items:[{...scene,expression_count:1},{id:'s0',name:'工作',expression_count:1}],version:'v1'});
 const change=vi.spyOn(api,'changeScene').mockResolvedValue({path:'办公'});
 mount(<IntentLibrary section="category" id="s0"/>);
 fireEvent.click(await screen.findByRole('button',{name:'编辑场景'}));
 await screen.findByDisplayValue('工作');
 expect(screen.queryByRole('button',{name:'删除场景'})).toBeNull();
 expect(screen.queryByRole('combobox')).toBeNull();
 input('场景名称','办公');
 click('保存修改');
 await waitFor(()=>expect(change).toHaveBeenCalledWith({name:'办公',source_path:'工作',parent_path:'',expected_version:'v1'}));
});

it('opens old word links in the new detail, with the same scope and no global menu',async()=>{
 const load=vi.spyOn(libraryApi,'scene').mockResolvedValue({scene,counts,study_day:day,active:null,items:[],next_cursor:null});
 mount(<IntentLibrary section="scenes" id="s1"/>);
 expect(await screen.findByRole('button',{name:'编辑场景'})).toBeTruthy();
 expect(load).toHaveBeenCalledWith('s1',undefined);
 expect(screen.queryByRole('link',{name:/管理/})).toBeNull();
});

it('opens an unscheduled note without practice buttons and adds just one grounded phrase',async()=>{
 const item={id:'p1',eid:'e1',revision:2,text:'push back',gloss_zh:'推迟',en:'🌇 push back a meeting',
  zh:'推迟会议',quote:'push back',start_char:2,citations:[],link_id:null,status:null};
 vi.mocked(libraryApi.intent).mockResolvedValue({scene,counts:{...counts,links:0,pending:0},intent,
  has_phrases:true,study_day:day,active:null,items:[],next_cursor:null});
 vi.spyOn(libraryApi,'phrases').mockResolvedValue({items:[item],next_cursor:null});
 const add=vi.spyOn(libraryApi,'enroll').mockResolvedValue({created:1});
 mount(<IntentLibrary section="intent" id="s1" arg="i1"/>);
 await screen.findByText('未加入复习');
 expect(document.querySelector('mark')?.textContent).toBe('push back');
 expect(screen.queryByText('情景整合表达')).toBeNull();
 expect(add).not.toHaveBeenCalled();
 expect(reviewApi.show).not.toHaveBeenCalled();
 click(/加入复习/);
 await waitFor(()=>expect(add).toHaveBeenCalledWith(item,intent));
});
