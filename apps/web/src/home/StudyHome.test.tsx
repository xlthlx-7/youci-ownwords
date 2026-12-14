// @vitest-environment jsdom
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Home} from '../Home';
import {groupApi,GroupsEnabled} from '../review/groups';
import type {HomeData} from '../review/groups';

const book={id:'vocab',name:'职场英语',practiced:2,pending:6,due:4,next_due_on:null};
const scene={...book,id:'meeting',name:'工作 / 周会',due:1};
const home:HomeData={active:null,group_size:5,study_day:'2026-12-14',banks:[book],scenes:[scene],recent:[]};

beforeEach(()=>{
 localStorage.clear();
 window.location.hash='home';
 HTMLDialogElement.prototype.showModal=function(){this.open=true};
 HTMLDialogElement.prototype.close=function(){this.open=false};
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

async function mount(data=home){
 vi.spyOn(groupApi,'home').mockResolvedValue(data);
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={cache}><GroupsEnabled.Provider value><Home/></GroupsEnabled.Provider></QueryClientProvider>);
 await screen.findByRole('progressbar');
}
const click=(name:string|RegExp)=>fireEvent.click(screen.getByRole('button',{name}));

it.each(['bank','scene'] as const)('starts separate new and due groups within the selected %s',async tab=>{
 const start=vi.spyOn(groupApi,'startHome').mockResolvedValue({group:null});
 await mount();
 expect(within(screen.getByRole('group',{name:'学习范围'})).getAllByRole('button').map(b=>b.textContent)).toEqual(['词汇','场景']);
 expect(screen.getByRole('progressbar').getAttribute('max')).toBe('12');
 if(tab==='scene')click('场景');
 const scope=tab==='bank'?{bank_id:book.id}:{scene_id:scene.id};
 click(/新学 6 项/);
 if(tab==='bank')click(/练习已选的用法/);
 await waitFor(()=>expect(start).toHaveBeenCalledWith(scope,'new',expect.any(String)));
 await screen.findByRole('dialog');
 click('关闭');
 await waitFor(()=>expect((screen.getByRole('button',{name:/复习 .*项/}) as HTMLButtonElement).disabled).toBe(false));
 click(/复习 .*项/);
 await waitFor(()=>expect(start).toHaveBeenCalledWith(scope,'review',expect.any(String)));
});

it('offers a new personal expression for an empty scene without borrowing vocabulary items',async()=>{
 const start=vi.spyOn(groupApi,'startHome');
 await mount({...home,scenes:[{...scene,practiced:0,pending:0,due:0}]});
 click('场景');
 click(/记录场景表达/);
 expect(decodeURIComponent(location.hash)).toBe('#new/scene/工作 / 周会');
 expect(start).not.toHaveBeenCalled();
});

it('resumes an existing vocabulary group instead of creating another one',async()=>{
 await mount({...home,active:{id:'g',bank_id:book.id,scene_id:null,scene:book.name,status:'active',mode:'new',
  study_day:home.study_day,group_size:5,total:4,processed:2,spoken:1,invalid:0}});
 expect(screen.getByText('新学中')).toBeTruthy();
 expect(screen.queryByRole('button',{name:'场景'})).toBeNull();
 expect(screen.getByText('继续本组').getAttribute('href')).toBe('#review/g');
 expect(screen.getByRole('progressbar').getAttribute('value')).toBe('2');
 click('结束本组');
 expect(screen.getByText('确认结束本组')).toBeTruthy();
 click('取消');
});

it('saves the next group size and restores a draft for its own scene',async()=>{
 const save=vi.spyOn(groupApi,'size').mockResolvedValue({group_size:7});
 localStorage.setItem('ownwords:creation:v1:scene:'+encodeURIComponent(scene.name),JSON.stringify({scene:scene.name,task:'开会'}));
 await mount();
 click(/每组 5 项/);
 expect(within(screen.getByRole('dialog')).getAllByRole('button').slice(1).map(b=>b.textContent)).toEqual(['3','4','5','6','7','8','9','10']);
 click('7');
 await waitFor(()=>expect(save).toHaveBeenCalledWith(7,expect.any(String)));
 click(/草稿/);click(/工作 \/ 周会/);
 expect(decodeURIComponent(location.hash)).toBe('#new/scene/工作 / 周会');
});

const guidedHome:HomeData={...home,learning_enabled:true,banks:[{...book,total:30,covered:24,unseen:6,pending:1,due:2}],
 scenes:[{...scene,name:'工作',id:'work'}]};

it('starts the chosen book directly from six unseen senses with an independent scene preference',async()=>{
 const {learningApi}=await import('../learning/api');
 const start=vi.spyOn(learningApi,'start').mockResolvedValue({group:null});
 await mount(guidedHome);
 click(/学习场景，当前默认/);click('旅游');click('乱序');
 expect(screen.getByRole('progressbar').getAttribute('value')).toBe('24');
 expect(screen.queryByText(/待首练/)).toBeNull();
 expect(screen.getByRole('button',{name:'复习 0 项'})).toBeTruthy();
 click('新学 6 词');
 await waitFor(()=>expect(start).toHaveBeenCalledWith({bank_id:'vocab',order:'random',scene:'旅游'},expect.any(String)));
 expect(screen.queryByRole('searchbox')).toBeNull();
});

it.each(['review','new'] as const)('filters only the %s queue without affecting book coverage',async mode=>{
 const filtered=vi.spyOn(groupApi,'filteredHome').mockResolvedValue({...guidedHome,banks:[{...guidedHome.banks[0],due:1}]});
 const start=vi.spyOn(groupApi,'startHome').mockResolvedValue({group:null});
 await mount(guidedHome);
 click(/学习场景，当前默认/);click('工作');
 await screen.findByRole('button',{name:'复习 1 项'});
 expect(filtered).toHaveBeenCalledWith('work');
 expect(screen.getByRole('button',{name:'新学 6 词'})).toBeTruthy();
 click(mode==='review'?'复习 1 项':'待首练 1 项');
 await waitFor(()=>expect(start).toHaveBeenCalledWith({bank_id:book.id,scene_id:'work'},mode,expect.any(String)));
});

it('keeps recording new material available while a scene still has pending practice',async()=>{
 await mount(guidedHome);click('场景');click('新学 记录');
 expect(await screen.findByText('练已选用法')).toBeTruthy();
 click(/记录新表达/);
 expect(decodeURIComponent(location.hash)).toBe('#learn/scene/工作');
});

it('hides recent material, finds a specific subscene and returns to the full book on default',async()=>{
 const filtered=vi.spyOn(groupApi,'filteredHome').mockResolvedValue({...guidedHome,banks:[{...guidedHome.banks[0],due:1}]});
 await mount({...guidedHome,scenes:[...guidedHome.scenes,scene],recent:[{id:'one',title:'一条私人表达',scene:null,day:home.study_day}]});
 expect(screen.queryByText('最近表达')).toBeNull();
 expect(screen.queryByText('一条私人表达')).toBeNull();
 expect(screen.queryByRole('button',{name:'工作'})).toBeNull();
 click(/学习场景，当前默认/);
 fireEvent.change(screen.getByRole('searchbox'),{target:{value:'周会'}});
 expect(screen.queryByRole('button',{name:'旅游'})).toBeNull();
 click(scene.name);
 expect(screen.queryByRole('dialog')).toBeNull();
 await screen.findByRole('button',{name:'复习 1 项'});
 expect(filtered).toHaveBeenCalledWith('meeting');
 click(/学习场景，当前工作/);click(/^默认/);
 expect(screen.getByRole('button',{name:'复习 2 项'})).toBeTruthy();
});

it('uses the current name for a renamed scene and keeps the id for review filtering',async()=>{
 localStorage.setItem('ownwords:learning-scene','工作 / 例会');
 localStorage.setItem('ownwords:learning-scene-id',scene.id);
 const filtered=vi.spyOn(groupApi,'filteredHome').mockResolvedValue(guidedHome);
 await mount({...guidedHome,scenes:[scene]});
 expect(screen.getByRole('button',{name:'学习场景，当前'+scene.name})).toBeTruthy();
 await waitFor(()=>expect(filtered).toHaveBeenCalledWith(scene.id));
});

it('accepts new scene names only as a learning preference and checks the path format',async()=>{
 const {learningApi}=await import('../learning/api');
 const start=vi.spyOn(learningApi,'start').mockResolvedValue({group:null});
 const filtered=vi.spyOn(groupApi,'filteredHome');
 await mount(guidedHome);
 click(/学习场景，当前/);
 const input=screen.getByRole('searchbox');
 fireEvent.change(input,{target:{value:'学校/社团/讨论'}});
 expect(screen.getByText(/场景最多两层/)).toBeTruthy();
 expect(screen.queryByText(/使用「/)).toBeNull();
 fireEvent.change(input,{target:{value:'学校／社团'}});
 click(/使用「学校 \/ 社团」/);
 expect(screen.getByRole('button',{name:'复习 0 项'})).toBeTruthy();
 expect(filtered).not.toHaveBeenCalled();
 click('新学 6 词');
 await waitFor(()=>expect(start).toHaveBeenCalledWith({bank_id:'vocab',order:'ordered',scene:'学校 / 社团'},expect.any(String)));
});
