// @vitest-environment jsdom
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Training} from './Training';
import {api,request} from './api';
import {trainingApi,chooseReview} from './training-api';
import type {Attempt,Feedback,TrainingData} from './training-api';
vi.mock('./api',async original=>({...await original<typeof import('./api')>(),request:vi.fn()}));
vi.mock('./Recorder',()=>({Recorder:({beforeStart,onStarted,onCaption,onAudio,onBusy,disabled}:{beforeStart:()=>Promise<string>;onStarted?:(id:string)=>void;onCaption?:(text:string,id:string)=>void;onAudio:(b:Blob,n:string,id:string)=>void;onBusy:(b:boolean,active?:boolean)=>void;disabled:boolean})=><button disabled={disabled} onClick={async()=>{onBusy(true);const id=await beforeStart();onStarted?.(id);onBusy(true,true);onCaption?.('Last preview words.',id);onBusy(false);onAudio(new Blob(['recording']),'a.webm',id)}}>模拟录音</button>}));
const originalSentence='I handled the project handover.';
const recognizedSentence='I handled the handover.';
const missingProject:Feedback={
 content:'incomplete',summary_zh:'还可以再试一次',points:[],target:{status:'not_applicable',quote:'',explanation_zh:''},recognition_note_zh:'',weak_spots:[],
 reference_sentences:[{en:originalSentence,zh:'我负责交接'}],
 keywords:[{text:'handled',spoken:true},{text:'project handover',spoken:false}],
 reference_words:[{text:'I',spoken:true},{text:'handled',spoken:true},{text:'the',spoken:true},{text:'project',spoken:false},{text:'handover',spoken:true}],
};
const data:TrainingData={expression_id:'e',title:'交接',source:'custom',task:'',words:[],units:[{id:'s',kind:'sentence',position:0,en:originalSentence,zh:'我负责交接',targets:[],practice_summary:{level:2,chinese_count:3,english_count:1},cues_ready:true,cues:{question_en:'What did you do?'}}],progress:[],attempts:[],practice_summary:{level:2,chinese_count:3,english_count:1}};
let attempt:Attempt;
beforeEach(()=>{vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:local-recording');vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});localStorage.clear();attempt={id:'a',unit_id:'s',stage:1,focus:'scene',target:'',status:'draft',hints_used:0,transcription_job_id:null,evaluation_job_id:null,raw_transcript:'',answer_text:'',feedback:null,mastery:null,drills:{}};
 vi.spyOn(api,'system').mockResolvedValue({text_ai:{configured:true},transcription:{configured:true,worker_running:true,preview_available:false}} as Awaited<ReturnType<typeof api.system>>);
 vi.spyOn(trainingApi,'readPractice').mockImplementation(async()=>({...data,attempts:attempt.transcription_job_id?[attempt]:[]}));
 vi.spyOn(trainingApi,'startPractice').mockImplementation(async choice=>{attempt={...attempt,unit_id:choice.unitId,stage:choice.stage};return attempt});
 vi.spyOn(trainingApi,'attempt').mockImplementation(async()=>attempt);
 vi.spyOn(trainingApi,'evaluatePractice').mockImplementation(async()=>{attempt={...attempt,status:'queued',evaluation_job_id:'eval'};return {job_id:'eval'}});
 vi.mocked(request).mockImplementation(async(path)=>{if(path==='/api/v1/transcriptions'){attempt={...attempt,status:'awaiting_review',transcription_job_id:'stt',raw_transcript:recognizedSentence};return {job_id:'stt'} as never}if(path==='/api/v1/jobs/stt')return {status:'succeeded',text:recognizedSentence} as never;if(path==='/api/v1/jobs/eval')return {status:'running'} as never;throw new Error(path)});
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.mocked(request).mockReset()});
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={client}><Training id="e"/></QueryClientProvider>);return client}
async function record(){
 const button=await screen.findByRole<HTMLButtonElement>('button',{name:'模拟录音'});
 await waitFor(()=>expect(button.disabled).toBe(false));
 fireEvent.click(button);
}
async function confirmation(){
 const button=await screen.findByRole<HTMLButtonElement>('button',{name:'确认并获取反馈'});
 await waitFor(()=>expect(button.disabled).toBe(false));
 return button;
}
function resolveFeedback(feedback=missingProject){
 vi.mocked(trainingApi.evaluatePractice).mockImplementation(async(_id,answer)=>{
  attempt={...attempt,status:'succeeded',evaluation_job_id:'eval',answer_text:answer,feedback};
  return {job_id:'eval'};
 });
}
function expectNoFeedback(){
 expect(screen.queryByText('原文对照')).toBeNull();
 expect(screen.queryByRole('region',{name:'练习反馈'})).toBeNull();
 expect(screen.queryByRole('button',{name:'下一句'})).toBeNull();
}
it('randomly selects only the two supported methods',()=>{expect(chooseReview(data,undefined,()=>.1).stage).toBe(1);expect(chooseReview(data,undefined,()=>.9).stage).toBe(4)});
it('shows compact status without old stages, history or self-rating',async()=>{mount();await screen.findByText('交接');expect(screen.queryByRole('navigation',{name:'练习阶段'})).toBeNull();expect(screen.queryByText('查看练习历史')).toBeNull();expect(screen.getByText('中-英 3 次 · 英-英 1 次')).toBeTruthy();expect(screen.getByRole('img',{name:'熟练度 2 档，共 3 档'})).toBeTruthy()});
it.each([
 {mode:'看中文说英文',random:.1},
 {mode:'看问题自由回答',random:.9},
])('allows editing and waits for confirmation in $mode',async({mode,random})=>{
 vi.spyOn(Math,'random').mockReturnValue(random);
 mount();await screen.findByRole('heading',{name:mode});
 expect(screen.queryByRole('button',{name:'看英文'})).toBeNull();
 await record();await confirmation();
 expectNoFeedback();expect(screen.queryByText(originalSentence)).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'修改文字'}));
 const editor=screen.getByRole<HTMLTextAreaElement>('textbox',{name:'识别文字'});
 expect(editor.value).toBe(recognizedSentence);
 fireEvent.change(editor,{target:{value:'I helped with the handover.'}});
 expectNoFeedback();expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
 fireEvent.click(await confirmation());
 await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalledWith('a','I helped with the handover.','stt',expect.any(String),false,''));
 expectNoFeedback();
});
it('keeps preview and immediate playback through a failed transcription',async()=>{
 const original=vi.mocked(request).getMockImplementation()!;
 vi.mocked(request).mockImplementation(async(path,options)=>path==='/api/v1/jobs/stt'?{status:'failed',text:'',error_message:'Speech service failed'} as never:original(path,options));
 mount();await record();
 await screen.findByText('Speech service failed');
 const panel=screen.getByRole('region',{name:'我的回答'});
 expect(within(panel).getByText('Last preview words.')).toBeTruthy();expect(within(panel).getByLabelText('录音回放').getAttribute('src')).toBe('blob:local-recording');expect(screen.getByRole('button',{name:'重试转写'})).toBeTruthy();expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
 expectNoFeedback();
 expect(within(panel).queryByText(originalSentence)).toBeNull();
});
it('retains the same answer panel and playback when feedback arrives',async()=>{
 const client=mount();await record();
 const confirm=await confirmation();
 const panel=screen.getByRole('region',{name:'我的回答'}),player=within(panel).getByLabelText('录音回放');
 expectNoFeedback();
 fireEvent.click(confirm);
 await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalled());
 expectNoFeedback();
 act(()=>{attempt={...attempt,status:'succeeded',answer_text:recognizedSentence,feedback:missingProject};client.setQueryData(['attempt','a'],attempt);client.setQueryData(['job','eval'],{status:'succeeded',text:''})});
 await screen.findByRole('region',{name:'练习反馈'});
 expect(screen.getByRole('region',{name:'我的回答'})).toBe(panel);expect(within(panel).getByLabelText('录音回放')).toBe(player);
 expect(within(panel).getByText((_text,element)=>element?.tagName==='P'&&element.textContent===recognizedSentence)).toBeTruthy();
 expect(screen.queryByRole('textbox',{name:'识别文字'})).toBeNull();
 const comparison=screen.getByText('原文对照').closest('details')!;
 expect(comparison.open).toBe(true);
 expect(comparison.querySelector('.comparison-missing')?.textContent).toBe('未说到 project');
 expect(comparison.querySelector('p')?.textContent?.endsWith('handover.')).toBe(true);
});

it('shows the matched and missing keywords and prepares another take of the same sentence',async()=>{
 vi.spyOn(Math,'random').mockReturnValue(.1);
 resolveFeedback({...missingProject,counts_toward_practice:false});
 mount();await record();fireEvent.click(await confirmation());
 const feedback=await screen.findByRole('region',{name:'练习反馈'});
 expect(within(feedback).getByText('已说到')).toBeTruthy();
 expect(within(feedback).getByText('待补练')).toBeTruthy();
 expect(within(feedback).getByText('project handover').tagName).toBe('LI');
 expect(within(feedback).getByText('本次未计次，重点词还没说齐。')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'再说一次'}));
 expect(screen.getByRole('button',{name:'模拟录音'})).toBeTruthy();
 expectNoFeedback();
 expect(screen.queryByText(originalSentence)).toBeNull();
 expect(trainingApi.startPractice).toHaveBeenCalledTimes(1);
 vi.mocked(trainingApi.startPractice).mockImplementationOnce(async choice=>{
  attempt={...attempt,id:'next-take',unit_id:choice.unitId,status:'draft',transcription_job_id:null,evaluation_job_id:null,raw_transcript:'',answer_text:'',feedback:null};
  return attempt;
 });
 await record();await confirmation();
 expectNoFeedback();
 expect(trainingApi.evaluatePractice).toHaveBeenCalledTimes(1);
 expect(vi.mocked(trainingApi.startPractice).mock.calls[1][0]).toMatchObject({unitId:'s',stage:1});
});

it('shows the saved count while still marking a missing non-keyword in the reference',async()=>{
 resolveFeedback({...missingProject,content:'complete',counts_toward_practice:true,
  keywords:[{text:'handover',spoken:true}]});
 mount();await record();fireEvent.click(await confirmation());
 const feedback=await screen.findByRole('region',{name:'练习反馈'});
 expect(within(feedback).getByText('已计 1 次')).toBeTruthy();
 expect(within(feedback).queryByText('待补练')).toBeNull();
 const comparison=screen.getByText('原文对照').closest('details')!;
 expect(comparison.querySelector('.comparison-missing')?.textContent).toBe('未说到 project');
});

it('starts Chinese practice while questions prepare, and preparation failure does not disable recording',async()=>{
 const fresh={...data,revision:2,units:data.units.map(u=>u.kind==='sentence'?{...u,cues:{},cues_ready:false}:u)};
 vi.spyOn(trainingApi,'readPractice').mockResolvedValue(fresh);
 let fail:((error:Error)=>void)|undefined;
 vi.spyOn(trainingApi,'prepareQuestions').mockImplementation(async()=>new Promise((_resolve,reject)=>{fail=reject}));
 vi.spyOn(Math,'random').mockReturnValue(.9);
 mount();await screen.findByRole('heading',{name:'看中文说英文'});
 await waitFor(()=>expect(trainingApi.prepareQuestions).toHaveBeenCalledWith('e',2,expect.any(String)));
 const button=await screen.findByRole('button',{name:'模拟录音'});
 await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));
 act(()=>fail!(new Error('offline')));
 await screen.findByRole('button',{name:'重试问题'});
 expect((button as HTMLButtonElement).disabled).toBe(false);
});

it('retries question preparation with a new request and enables English review after it succeeds',async()=>{
 let prepared=false;
 vi.spyOn(trainingApi,'readPractice').mockImplementation(async()=>({...data,revision:1,units:data.units.map(u=>u.kind==='sentence'&&!prepared?{...u,cues:{},cues_ready:false}:u)}));
 vi.spyOn(trainingApi,'prepareQuestions').mockRejectedValueOnce(new Error('offline')).mockImplementationOnce(async()=>{prepared=true;return {}});
 mount();fireEvent.click(await screen.findByRole('button',{name:'重试问题'}));
 await waitFor(()=>expect(trainingApi.prepareQuestions).toHaveBeenCalledTimes(2));
 expect(vi.mocked(trainingApi.prepareQuestions).mock.calls[1][2]).not.toBe(vi.mocked(trainingApi.prepareQuestions).mock.calls[0][2]);
 const swap=screen.getByRole('button',{name:'换练法'});await waitFor(()=>expect((swap as HTMLButtonElement).disabled).toBe(false));
 fireEvent.click(swap);await screen.findByRole('heading',{name:'看问题自由回答'});expect(screen.getByText('What did you do?')).toBeTruthy();
});

it('switches modes on the same sentence and highlights the validated English phrase only after confirmation',async()=>{
 const sentence={...data.units[0],en:'I took ownership.',highlights:['took ownership']};
 vi.mocked(trainingApi.readPractice).mockResolvedValue({...data,units:[sentence]});
 vi.spyOn(Math,'random').mockReturnValue(.1);
 resolveFeedback({...missingProject,reference_sentences:[],reference_words:[]});
 mount();await screen.findByRole('heading',{name:'看中文说英文'});
 fireEvent.click(screen.getByRole('button',{name:'换练法'}));await screen.findByRole('heading',{name:'看问题自由回答'});
 await record();const confirm=await confirmation();
 expect(screen.queryByText('took ownership')).toBeNull();
 fireEvent.click(confirm);
 await screen.findByText('took ownership');
 expect(screen.getByText('took ownership').tagName).toBe('MARK');
 expect(vi.mocked(trainingApi.startPractice).mock.calls[0][0]).toMatchObject({unitId:sentence.id,stage:4});
});

it('an explicitly selected sentence takes precedence over an unfinished different sentence',async()=>{
 const second={...data.units[0],id:'s2',position:1,zh:'第二句',sentence_ids:['sentence-two']};
 vi.mocked(trainingApi.readPractice).mockResolvedValue({...data,units:[data.units[0],second],attempts:[attempt]});
 localStorage.setItem('ownwords:review:v2:e',JSON.stringify({attemptId:'a',unitId:'s',stage:1,focus:'scene',target:''}));
 window.location.hash='train/e/sentence-two';
 mount();await screen.findByText('第 2 / 2 句');
 window.location.hash='';
});

it('keeps the selected sentence when free-answer practice has no question',async()=>{
 const second={...data.units[0],id:'s2',position:1,zh:'导入的第一句',cues:{},cues_ready:false,sentence_ids:['sentence-two']};
 vi.mocked(trainingApi.readPractice).mockResolvedValue({...data,units:[data.units[0],second]});
 vi.spyOn(api,'system').mockResolvedValue({text_ai:{configured:false},transcription:{configured:true,worker_running:true,preview_available:false}} as Awaited<ReturnType<typeof api.system>>);
 vi.spyOn(Math,'random').mockReturnValue(.9);
 window.location.hash='train/e/sentence-two/batch';
 mount();
 await screen.findByRole('heading',{name:'看中文说英文'});
 expect(screen.getByText('导入的第一句')).toBeTruthy();
 expect(screen.getByText('第 2 / 2 句')).toBeTruthy();
 expect(screen.getByRole('link',{name:'返回导入列表'}).getAttribute('href')).toBe('#new/custom/batch');
 window.location.hash='';
});

it('allows ending review before recording or completing any fixed number',async()=>{
 mount();fireEvent.click(await screen.findByRole('button',{name:'结束练习'}));
 await screen.findByRole('heading',{name:'已结束'});expect(trainingApi.startPractice).not.toHaveBeenCalled();
});

it('hides the previous result and the new original when advancing to another sentence',async()=>{
 const second={...data.units[0],id:'s2',position:1,en:'I closed out the backlog.',zh:'我处理完积压事项。'};
 vi.mocked(trainingApi.readPractice).mockImplementation(async()=>({...data,units:[data.units[0],second],attempts:attempt.transcription_job_id?[attempt]:[]}));
 vi.spyOn(Math,'random').mockReturnValue(.1);
 resolveFeedback();mount();await record();fireEvent.click(await confirmation());
 await screen.findByRole('region',{name:'练习反馈'});
 expect(screen.getByText('原文对照')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'下一句'}));
 await screen.findByText('第 2 / 2 句');
 expectNoFeedback();
 expect(screen.queryByText(originalSentence)).toBeNull();
 expect(screen.queryByText(second.en)).toBeNull();
});

it('continues in the same scene after the stored list is exhausted without showing rounds',async()=>{
 vi.spyOn(api,'system').mockResolvedValue({text_ai:{configured:false},transcription:{configured:true,worker_running:true,preview_available:false}} as Awaited<ReturnType<typeof api.system>>);
 vi.spyOn(Math,'random').mockReturnValue(.1);
 window.location.hash='train/e/s/queue';localStorage.setItem('ownwords:sentence-queue',JSON.stringify([{expression_id:'e',unit_id:'s',scene_path:'工作 / 项目讨论'}]));
 const original=vi.mocked(request).getMockImplementation()!;
 vi.mocked(request).mockImplementation(async(path,options)=>path.startsWith('/api/v1/practice/queue')?{scene_path:'工作 / 项目讨论',items:[{expression_id:'e',unit_id:'s'}]} as never:original(path,options));
 resolveFeedback();mount();await record();fireEvent.click(await confirmation());
 fireEvent.click(await screen.findByRole('button',{name:'下一句'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/api/v1/practice/queue?scene_path='+encodeURIComponent('工作 / 项目讨论')));
 await waitFor(expectNoFeedback);
 expect(screen.queryByRole('heading',{name:'已结束'})).toBeNull();expect(screen.queryByText(/本轮/)).toBeNull();
 expect(screen.getByText('工作 / 项目讨论')).toBeTruthy();window.location.hash='';
});
