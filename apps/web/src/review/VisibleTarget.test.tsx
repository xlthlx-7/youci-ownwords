// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render} from '@testing-library/react';
import {reviewApi} from './api';
import {TrainingEnabled,VisibleTarget,flushDisplays} from './VisibleTarget';

afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals()});

it('only records visible English in an active tab and waits for the event before the next practice',async()=>{
 let intersect:(visible:boolean)=>void=()=>{};
 vi.stubGlobal('IntersectionObserver',class {
  constructor(callback:(entries:{isIntersecting:boolean;intersectionRatio:number}[])=>void){
   intersect=visible=>callback([{isIntersecting:visible,intersectionRatio:visible?1:0}]);
  }
  observe(){} disconnect(){}
 });
 const visibility=vi.spyOn(document,'visibilityState','get').mockReturnValue('hidden');
 let done=()=>{};
 const show=vi.spyOn(reviewApi,'show').mockImplementation(()=>new Promise<void>(resolve=>{done=resolve}));
 const view=render(<TrainingEnabled.Provider value><VisibleTarget ids={['a','a']} source="detail">unwind</VisibleTarget></TrainingEnabled.Provider>);
 intersect(true);
 expect(show).not.toHaveBeenCalled();
 intersect(false);
 visibility.mockReturnValue('visible');
 document.dispatchEvent(new Event('visibilitychange'));
 expect(show).not.toHaveBeenCalled();
 intersect(true);intersect(false);intersect(true);
 expect(show).toHaveBeenCalledExactlyOnceWith(['a'],'detail',expect.any(String));
 const flushed=vi.fn();
 const waiting=flushDisplays().then(flushed);
 await Promise.resolve();
 expect(flushed).not.toHaveBeenCalled();
 done();await waiting;
 expect(flushed).toHaveBeenCalledTimes(1);
 view.unmount();
});

it('never treats a failed display as unseen and reuses the original key after a reload',async()=>{
 const {DisplayQueue}=await import('./VisibleTarget');
 const {scopedStorage}=await import('../account-context');
 const show=vi.spyOn(reviewApi,'show').mockRejectedValue(new Error('offline'));
 const store=scopedStorage('retry','session');
 const queue=new DisplayQueue(store);
 queue.show(['l1'],'detail');
 await expect(queue.flush()).rejects.toMatchObject({code:'EXPOSURE_UNSYNCED'});
 const key=show.mock.calls[0][2];
 queue.stop();
 const other=new DisplayQueue(scopedStorage('another','session'));
 await other.flush();
 expect(show).toHaveBeenCalledTimes(1);
 show.mockResolvedValue(undefined);
 const restored=new DisplayQueue(store);
 await restored.flush();
 expect(show.mock.calls[1].slice(0,3)).toEqual([['l1'],'detail',key]);
 expect(store.getItem('ownwords:display-receipts')).toBeNull();
});

it('observes a still visible answer again on the next Beijing day',async()=>{
 vi.useFakeTimers();
 try{
  vi.setSystemTime(new Date('2026-12-14T15:59:59Z'));
  let intersect=()=>{};
  vi.stubGlobal('IntersectionObserver',class {
   constructor(cb:(entries:{isIntersecting:boolean;intersectionRatio:number}[])=>void){
    intersect=()=>cb([{isIntersecting:true,intersectionRatio:1}]);
   }
   observe(){} disconnect(){}
  });
  const show=vi.spyOn(reviewApi,'show').mockResolvedValue(undefined);
  render(<TrainingEnabled.Provider value><VisibleTarget ids={['one']} source="detail">example</VisibleTarget></TrainingEnabled.Provider>);
  intersect();
  await vi.advanceTimersByTimeAsync(1300);
  expect(show).toHaveBeenCalledTimes(2);
  expect(show.mock.calls[0][2]).not.toEqual(show.mock.calls[1][2]);
 }finally{vi.useRealTimers()}
});
