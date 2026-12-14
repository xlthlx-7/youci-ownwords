// @vitest-environment jsdom
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import type {ReactNode} from 'react';
import {GroupEntry,GroupSize,StartControls} from './GroupControls';
import {ArchiveChoice} from './ArchiveChoice';
import {groupApi} from './groups';
import type {Group,Summary} from './groups';
import type {Feedback} from './api';

const summary:Summary={remaining:2,due:1,pending:1,early:0,next_due_on:null,active:null,group_size:5,
 scenes:[{id:'work',name:'工作'}]};
const done:Group={...summary,scene_id:'work',scene:'工作',next_size:8,independent:2,current:null,status:'completed',
 id:'group',study_day:'2026-12-13',total:5,processed:5,spoken:3,invalid:0,successor_id:null,items:[],early:3};
function mount(child:ReactNode){
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={cache}>{child}</QueryClientProvider>);
}
afterEach(()=>{cleanup();vi.restoreAllMocks()});
it('offers integer sizes 3 through 10 and saves a change immediately',async()=>{
 const save=vi.spyOn(groupApi,'size').mockResolvedValue({group_size:8});
 mount(<GroupSize size={5}/>);
 const select=screen.getByRole('combobox',{name:'每组用法数'}) as HTMLSelectElement;
 expect([...select.options].map(o=>o.value)).toEqual(['3','4','5','6','7','8','9','10']);
 expect(select.value).toBe('5');
 for(const invalid of ['2','11','5.2'])fireEvent.change(select,{target:{value:invalid}});
 expect(save).not.toHaveBeenCalled();
 fireEvent.change(select,{target:{value:'8'}});
 await screen.findByText('已保存，下组生效');
 expect(save).toHaveBeenCalledWith(8,expect.any(String));
});
it('waits for the user at group end and keeps early practice opt-in',async()=>{
 const start=vi.spyOn(groupApi,'start').mockResolvedValue({group:null});
 mount(<StartControls previous={done.id} info={done} sceneId="work" label="下一组"/>);
 const early=screen.getByRole('checkbox') as HTMLInputElement;
 expect(early.checked).toBe(false);
 expect(start).not.toHaveBeenCalled();
 fireEvent.click(early);
 fireEvent.click(screen.getByText('下一组'));
 await waitFor(()=>expect(start).toHaveBeenCalledWith('work','group',true,expect.any(String)));
});
it('does not fall back to all scenes when the selected scene is empty',async()=>{
 vi.spyOn(groupApi,'summary').mockImplementation(async id=>id?{...summary,remaining:0,due:0,pending:0,next_due_on:'2027-01-30'}:summary);
 mount(<GroupEntry scenePath="工作"/>);
 await screen.findByText(/2027-01-30/);
 expect(screen.queryByText('开始集中练习')).toBeNull();
});
it('resumes a server-side group without creating another, and asks before ending it',async()=>{
 vi.spyOn(groupApi,'summary').mockResolvedValue({...summary,active:{...done,status:'active',processed:2}});
 const end=vi.spyOn(groupApi,'end').mockResolvedValue({...done,status:'ended'});
 mount(<GroupEntry/>);
 const resume=await screen.findByText('继续本组');
 expect(resume.getAttribute('href')).toBe('#review/group');
 fireEvent.click(screen.getByText('结束本组'));
 expect(end).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText('确认结束本组'));
 await waitFor(()=>expect(end).toHaveBeenCalledWith('group',expect.any(String)));
});
const feedback:Feedback={outcome:'independent',source:'web',meaning_result:'covered',chunk_result:'used',settled:true,
 revision:6,version:2,study_day:'2026-12-31',due_on:'2027-01-30',can_archive:true};
it('requires a second confirmation and keeps the original basis',async()=>{
 const update=vi.fn();
 const send=vi.spyOn(groupApi,'archive').mockResolvedValue({});
 mount(<ArchiveChoice linkId="link" practiceId="practice" result={feedback} update={update}/>);
 fireEvent.click(screen.getByText('归档此用法'));
 expect(send).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText('取消'));
 expect(send).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText('归档此用法'));
 fireEvent.click(screen.getByText('确认归档'));
 await waitFor(()=>expect(update).toHaveBeenCalledWith(expect.objectContaining({archived:true,due_on:null})));
 expect(send).toHaveBeenCalledWith('link','practice',feedback,expect.any(String));
});
it('continues the existing schedule without an archive mutation',()=>{
 const send=vi.spyOn(groupApi,'archive');
 mount(<ArchiveChoice linkId="link" practiceId="practice" result={feedback} update={()=>{}}/>);
 fireEvent.click(screen.getByText('继续复习'));
 expect(screen.getByText(/2027-01-30/)).toBeTruthy();
 expect(send).not.toHaveBeenCalled();
});
