// @vitest-environment jsdom
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Training} from './Training';
import {api,request} from './api';
import {trainingApi,chooseReview} from './training-api';
import type {Attempt,TrainingData} from './training-api';
vi.mock('./api',async original=>({...await original<typeof import('./api')>(),request:vi.fn()}));
vi.mock('./Recorder',()=>({Recorder:({beforeStart,onStarted,onCaption,onAudio,onBusy,disabled}:{beforeStart:()=>Promise<string>;onStarted?:(id:string)=>void;onCaption?:(text:string,id:string)=>void;onAudio:(b:Blob,n:string,id:string)=>void;onBusy:(b:boolean,active?:boolean)=>void;disabled:boolean})=><button disabled={disabled} onClick={async()=>{onBusy(true);const id=await beforeStart();onStarted?.(id);onBusy(true,true);onCaption?.('Last preview words.',id);onBusy(false);onAudio(new Blob(['recording']),'a.webm',id)}}>模拟录音</button>}));
const originalSentence='I handled the project handover.';
const data:TrainingData={expression_id:'e',title:'交接',source:'custom',task:'',words:[],units:[{id:'s',kind:'sentence',position:0,en:originalSentence,zh:'我负责交接',targets:[],practice_summary:{level:2,chinese_count:3,english_count:1},cues_ready:true,cues:{question_en:'What did you do?'}}],progress:[],attempts:[],practice_summary:{level:2,chinese_count:3,english_count:1}};
let attempt:Attempt;
beforeEach(()=>{vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:local-recording');vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});localStorage.clear();attempt={id:'a',unit_id:'s',stage:1,focus:'scene',target:'',status:'draft',hints_used:0,transcription_job_id:null,evaluation_job_id:null,raw_transcript:'',answer_text:'',feedback:null,mastery:null,drills:{}};
 vi.spyOn(api,'system').mockResolvedValue({text_ai:{configured:true},transcription:{configured:true,worker_running:true,preview_available:false}} as Awaited<ReturnType<typeof api.system>>);
 vi.spyOn(trainingApi,'readPractice').mockImplementation(async()=>({...data,attempts:attempt.transcription_job_id?[attempt]:[]}));
 vi.spyOn(trainingApi,'startPractice').mockImplementation(async choice=>{attempt={...attempt,unit_id:choice.unitId,stage:choice.stage};return attempt});
 vi.spyOn(trainingApi,'attempt').mockImplementation(async()=>attempt);
 vi.spyOn(trainingApi,'evaluatePractice').mockImplementation(async()=>{attempt={...attempt,status:'queued',evaluation_job_id:'eval'};return {job_id:'eval'}});
 vi.mocked(request).mockImplementation(async(path)=>{if(path==='/api/v1/transcriptions'){attempt={...attempt,status:'awaiting_review',transcription_job_id:'stt',raw_transcript:'I handled the handover.'};return {job_id:'stt'} as never}if(path==='/api/v1/jobs/stt')return {status:'succeeded',text:'I handled the handover.'} as never;if(path==='/api/v1/jobs/eval')return {status:'running'} as never;throw new Error(path)});
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.mocked(request).mockReset()});
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={client}><Training id="e"/></QueryClientProvider>);return client}
it('randomly selects only the two supported methods',()=>{expect(chooseReview(data,undefined,()=>.1).stage).toBe(1);expect(chooseReview(data,undefined,()=>.9).stage).toBe(4)});
it('shows compact status without old stages, history or self-rating',async()=>{mount();await screen.findByText('交接');expect(screen.queryByRole('navigation',{name:'练习阶段'})).toBeNull();expect(screen.queryByText('查看练习历史')).toBeNull();expect(screen.getByText('中-英 3 次 · 英-英 1 次')).toBeTruthy();expect(screen.getByRole('img',{name:'熟练度 2 档，共 3 档'})).toBeTruthy()});
it('automatically requests feedback after a completed transcription',async()=>{mount();const button=await screen.findByRole('button',{name:'模拟录音'});await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));fireEvent.click(button);await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalledWith('a','I handled the handover.','stt',expect.any(String),true,''));expect(screen.queryByRole('button',{name:'确认文字并检查回答'})).toBeNull()});
it('keeps preview and immediate playback through a failed transcription',async()=>{
 const hint=vi.spyOn(trainingApi,'hint');
 const original=vi.mocked(request).getMockImplementation()!;
 vi.mocked(request).mockImplementation(async(path,options)=>path==='/api/v1/jobs/stt'?{status:'failed',text:'',error_message:'Speech service failed'} as never:original(path,options));
 mount();const button=await screen.findByRole('button',{name:'模拟录音'});await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));fireEvent.click(button);
 await screen.findByText('Speech service failed');
 const panel=screen.getByRole('region',{name:'我的回答'});
 expect(within(panel).getByText('Last preview words.')).toBeTruthy();expect(within(panel).getByLabelText('录音回放').getAttribute('src')).toBe('blob:local-recording');expect(screen.getByRole('button',{name:'重试转写'})).toBeTruthy();expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
 const comparison=within(panel).getByText('原文对照').closest('details')!;
 expect(comparison.open).toBe(false);
 fireEvent.click(within(comparison).getByText('原文对照'));
 expect(comparison.open).toBe(true);
 expect(within(comparison).getByText(originalSentence)).toBeTruthy();
 expect(hint).not.toHaveBeenCalled();
});
it('retains the same answer panel and playback when feedback arrives',async()=>{
 const client=mount();const button=await screen.findByRole('button',{name:'模拟录音'});await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));fireEvent.click(button);
 await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalled());
 const panel=screen.getByRole('region',{name:'我的回答'}),player=within(panel).getByLabelText('录音回放');
 const comparison=within(panel).getByText('原文对照').closest('details')!;
 fireEvent.click(within(comparison).getByText('原文对照'));
 act(()=>{attempt={...attempt,status:'succeeded',feedback:{content:'complete',summary_zh:'The meaning is clear.',points:[],target:{status:'not_applicable',quote:'',explanation_zh:''},recognition_note_zh:'',weak_spots:[],reference_sentences:[{en:'I handled the handover on Monday.',zh:'我周一完成了交接。'}]}};client.setQueryData(['attempt','a'],attempt);client.setQueryData(['job','eval'],{status:'succeeded',text:''})});
 await screen.findByRole('region',{name:'练习反馈'});
 expect(screen.getByRole('region',{name:'我的回答'})).toBe(panel);expect(within(panel).getByLabelText('录音回放')).toBe(player);expect(within(panel).getByText('I handled the handover.')).toBeTruthy();expect(screen.queryByText('识别文字')).toBeNull();
 expect(within(panel).getByText('原文对照').closest('details')).toBe(comparison);
 expect(comparison.open).toBe(true);
 expect(within(comparison).getByText('I handled the handover on Monday.')).toBeTruthy();
});

it('shows the matched and missing keywords and prepares another take of the same sentence',async()=>{
 vi.spyOn(Math,'random').mockReturnValue(.1);
 vi.mocked(trainingApi.evaluatePractice).mockImplementation(async(_id,answer)=>{
  attempt={...attempt,status:'succeeded',evaluation_job_id:'eval',answer_text:answer,feedback:{
   content:'incomplete',summary_zh:'还可以再试一次',points:[],target:{status:'not_applicable',quote:'',explanation_zh:''},recognition_note_zh:'',weak_spots:[],reference_sentences:[],
   keywords:[{text:'handled',spoken:true},{text:'project handover',spoken:false}],
   reference_words:[{text:'I',spoken:true},{text:'handled',spoken:true},{text:'the',spoken:true},{text:'project',spoken:false},{text:'handover',spoken:true}],
  }};
  return {job_id:'eval'};
 });
 const hint=vi.spyOn(trainingApi,'hint').mockResolvedValue({reference:'I handled the project handover.',hints_used:1});
 mount();
 const button=await screen.findByRole<HTMLButtonElement>('button',{name:'模拟录音'});
 await waitFor(()=>expect(button.disabled).toBe(false));fireEvent.click(button);
 const feedback=await screen.findByRole('region',{name:'练习反馈'});
 expect(within(feedback).getByText('已说到')).toBeTruthy();
 expect(within(feedback).getByText('待补练')).toBeTruthy();
 expect(within(feedback).getByText('project handover').tagName).toBe('LI');
 const comparison=screen.getByText('原文对照').closest('details')!;
 expect(comparison.open).toBe(false);
 fireEvent.click(within(comparison).getByText('原文对照'));
 expect(comparison.querySelector('.comparison-missing')?.textContent).toBe('未说到 project');
 expect(comparison.querySelector('p')?.textContent?.endsWith('handover.')).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'再说一次'}));
 expect(screen.getByRole('button',{name:'模拟录音'})).toBeTruthy();
 expect(screen.getByRole('button',{name:'下一句'})).toBeTruthy();
 expect(screen.getByRole('region',{name:'练习反馈'})).toBe(feedback);
 expect(screen.queryByText('I handled the project handover.')).toBeNull();
 expect(hint).not.toHaveBeenCalled();
 expect(trainingApi.startPractice).toHaveBeenCalledTimes(1);
 vi.mocked(trainingApi.startPractice).mockImplementationOnce(async choice=>({...attempt,id:'next-take',unit_id:choice.unitId,status:'draft',transcription_job_id:null,evaluation_job_id:null,feedback:null}));
 fireEvent.click(screen.getByRole('button',{name:'看英文'}));
 expect(await screen.findByText('I handled the project handover.')).toBeTruthy();
 expect(hint).toHaveBeenCalledWith('next-take');
 expect(vi.mocked(trainingApi.startPractice).mock.calls[1][0]).toMatchObject({unitId:'s',stage:1});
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

it('switches modes on the same sentence and highlights the validated English phrase',async()=>{
 const sentence={...data.units[0],en:'I took ownership.',highlights:['took ownership']};
 vi.mocked(trainingApi.readPractice).mockResolvedValue({...data,units:[sentence]});
 vi.spyOn(Math,'random').mockReturnValue(.1);
 vi.spyOn(trainingApi,'hint').mockResolvedValue({reference:'I took ownership.',hints_used:1});
 mount();await screen.findByRole('heading',{name:'看中文说英文'});
 fireEvent.click(screen.getByRole('button',{name:'换练法'}));await screen.findByRole('heading',{name:'看问题自由回答'});
 fireEvent.click(screen.getByRole('button',{name:'看英文'}));await screen.findByText('took ownership');
 expect(screen.getByText('took ownership').tagName).toBe('MARK');
 expect(vi.mocked(trainingApi.startPractice).mock.calls[0][0].unitId).toBe(sentence.id);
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

it('continues in the same scene after the stored list is exhausted without showing rounds',async()=>{
 vi.spyOn(api,'system').mockResolvedValue({text_ai:{configured:false},transcription:{configured:true,worker_running:true,preview_available:false}} as Awaited<ReturnType<typeof api.system>>);
 vi.spyOn(Math,'random').mockReturnValue(.1);
 window.location.hash='train/e/s/queue';localStorage.setItem('ownwords:sentence-queue',JSON.stringify([{expression_id:'e',unit_id:'s',scene_path:'工作 / 项目讨论'}]));
 const original=vi.mocked(request).getMockImplementation()!;
 vi.mocked(request).mockImplementation(async(path,options)=>path.startsWith('/api/v1/practice/queue')?{scene_path:'工作 / 项目讨论',items:[{expression_id:'e',unit_id:'s'}]} as never:original(path,options));
 mount();const button=await screen.findByRole('button',{name:'模拟录音'});await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));fireEvent.click(button);
 fireEvent.click(await screen.findByRole('button',{name:'下一句'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/api/v1/practice/queue?scene_path='+encodeURIComponent('工作 / 项目讨论')));
 expect(screen.queryByRole('heading',{name:'已结束'})).toBeNull();expect(screen.queryByText(/本轮/)).toBeNull();
 expect(screen.getByText('工作 / 项目讨论')).toBeTruthy();window.location.hash='';
});
