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
