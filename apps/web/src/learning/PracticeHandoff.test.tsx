// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {LinkPractice} from '../review/LinkPractice';
import {reviewApi} from '../review/api';
import type {Feedback,Resumed} from '../review/api';
import {LearningSession} from './LearningSession';
import {Listen} from './LessonParts';
import {groupKey,learningApi} from './api';
import type {LearningGroup} from './api';

const guided:Resumed={practice_id:'practice',scene:'工作 / 周会',mode:'guided',intent:'推迟例会',target:'push back',gloss:'推迟'};
const result:Feedback={outcome:'recall_only',settled:true,study_day:'2026-12-14',due_on:'2026-12-15',
 version:1,revision:2,source:'web',chunk_result:'used',meaning_result:'unknown',target:'push back'};
function makeClient(){
 const cache=new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
 cache.setQueryData(['system'],{transcription:{configured:false}});
 return cache;
}
beforeEach(()=>{vi.spyOn(window,'scrollTo').mockImplementation(()=>{})});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals()});

const item={step:'practice' as const,id:'word-123',link_id:'link',example_id:'example',practice_id:null,position:1,skips:0};
const current={id:'g',total:5,processed:0,invalid:0,step:'practice',current:item} as LearningGroup;
function mountGroup(){
 const cache=makeClient();
 cache.setQueryData(groupKey('g'),current);
 return render(<QueryClientProvider client={cache}><LearningSession kind="group" id="g"/></QueryClientProvider>);
}

it('resumes the server cursor before acting on a cached first-practice screen',async()=>{
 const start=vi.spyOn(reviewApi,'start').mockResolvedValue(guided);
 const resume=vi.spyOn(reviewApi,'resume').mockResolvedValue(guided);
 vi.spyOn(learningApi,'get').mockResolvedValue({...current,current:{...item,practice_id:'practice'}});
 mountGroup();
 await screen.findByText('push back');
 expect(resume).toHaveBeenCalledWith('practice');
 expect(start).not.toHaveBeenCalled();
});

it('uses one stable start request across concurrent visits without creating review group items',async()=>{
 const start=vi.spyOn(reviewApi,'start').mockResolvedValue(guided);
 vi.spyOn(learningApi,'get').mockResolvedValue(current);
 mountGroup();mountGroup();
 await waitFor(()=>expect(start).toHaveBeenCalledTimes(2));
 expect(start.mock.calls[0]).toEqual(['link','example','guided','learn:word-123',undefined,undefined]);
 expect(start.mock.calls[1]).toEqual(start.mock.calls[0]);
});

it('offers a single continuation once first-practice feedback has arrived',async()=>{
 vi.spyOn(learningApi,'get').mockResolvedValue({...current,current:{...item,practice_id:'practice'}});
 vi.spyOn(reviewApi,'resume').mockResolvedValue({...guided,assessment:{...result,outcome:'assisted'}});
 mountGroup();
 await screen.findByText('下一个词');
 await waitFor(()=>expect(screen.queryByText(/稍后练习/)).toBeNull());
});

it('never reads personal text with a remote or unknown voice even while the voice list is loading',()=>{
 const speak=vi.fn(),voices:{lang:string;localService:boolean}[]=[];
 vi.stubGlobal('speechSynthesis',{speak,cancel:vi.fn(),getVoices:()=>voices});
 vi.stubGlobal('SpeechSynthesisUtterance',class {constructor(public text:string){}});
 render(<Listen text="Private sentence."/>);
 const say=()=>fireEvent.click(screen.getByRole('button',{name:'听发音'}));
 say();
 voices.push({lang:'en-US',localService:false},{lang:'zh-CN',localService:true});
 say();
 expect(speak).not.toHaveBeenCalled();
 voices.push({lang:'en-GB',localService:true});
 say();
 expect(speak).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({voice:voices[2],text:'Private sentence.'}));
});

it('keeps the original review item and due date when the learner expands the recalled phrase',async()=>{
 const next=vi.fn();
 const group={itemId:'review-item',modern:true,busy:vi.fn(),next,refresh:vi.fn(),last:false};
 vi.spyOn(reviewApi,'resume').mockResolvedValue({practice_id:'first',scene:'工作',mode:'recall',intent:'推迟',assessment:result});
 const start=vi.spyOn(reviewApi,'start').mockResolvedValue(guided);
 render(<QueryClientProvider client={makeClient()}><LinkPractice linkId="link" practiceId="first" group={group}/></QueryClientProvider>);
 fireEvent.click(await screen.findByText('用它扩成一句话'));
 await screen.findByText('试着说一遍');
 expect(start).toHaveBeenCalledWith('link',undefined,'guided',expect.any(String),undefined,undefined);
 fireEvent.click(screen.getByText('返回首答反馈'));
 expect(await screen.findByText(/2026-12-15/)).toBeTruthy();
 expect(next).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText('下一项'));
 expect(next).toHaveBeenCalledTimes(1);
});
