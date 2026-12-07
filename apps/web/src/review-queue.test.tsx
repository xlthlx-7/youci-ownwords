// @vitest-environment jsdom
import {it,expect,vi,afterEach} from 'vitest';
import {render,screen,fireEvent,waitFor,cleanup} from '@testing-library/react';
import {useStartReview} from './review-queue';
import {request} from './api';
vi.mock('./api',()=>({request:vi.fn()}));
afterEach(()=>{cleanup();vi.mocked(request).mockReset();localStorage.clear();window.location.hash=''});
function Start({scope='工作 / 项目讨论'}:{scope?:string}){const review=useStartReview();return <><button disabled={review.busy} onClick={()=>void review.start(scope)}>复习这个场景</button>{review.error instanceof Error&&<p role="alert">{review.error.message}</p>}</>}
it('sends scene scope and preserves it with the fixed queue',async()=>{
 vi.mocked(request).mockResolvedValue({scene_path:'工作 / 项目讨论',items:[{expression_id:'e',unit_id:'u'}]});
 render(<Start/>);fireEvent.click(screen.getByRole('button'));
 await waitFor(()=>expect(window.location.hash).toBe('#train/e/u/queue'));
 expect(request).toHaveBeenCalledWith('/api/v1/practice/queue?scene_path='+encodeURIComponent('工作 / 项目讨论'));
 expect(JSON.parse(localStorage.getItem('ownwords:sentence-queue')!)).toEqual([{expression_id:'e',unit_id:'u',scene_path:'工作 / 项目讨论'}]);
});
it('empty scoped queues do not navigate or replace the previous round',async()=>{
 localStorage.setItem('ownwords:sentence-queue','[]');vi.mocked(request).mockResolvedValue({scene_path:'空场景',items:[]});
 render(<Start scope="空场景"/>);fireEvent.click(screen.getByRole('button'));
 await screen.findByRole('alert');expect(window.location.hash).toBe('');expect(localStorage.getItem('ownwords:sentence-queue')).toBe('[]');
 expect(screen.getByText('这个场景还没有可复习的句子。')).toBeTruthy();
});
it('all scenes uses the unfiltered endpoint',async()=>{
 vi.mocked(request).mockResolvedValue({scene_path:'',items:[]});render(<Start scope=""/>);fireEvent.click(screen.getByRole('button'));
 await screen.findByRole('alert');expect(request).toHaveBeenCalledWith('/api/v1/practice/queue');
});
