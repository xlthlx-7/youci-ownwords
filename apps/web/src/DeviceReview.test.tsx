// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {api,request} from './api';
import {Training} from './Training';
import {trainingApi} from './training-api';
import type {Attempt} from './training-api';

const speech=vi.hoisted(()=>({start:vi.fn(),stop:vi.fn(),cancel:vi.fn(),addListener:vi.fn()}));
vi.mock('@capacitor/core',()=>({
  Capacitor:{getPlatform:()=> 'ios',isPluginAvailable:()=>true},
  registerPlugin:(name:string)=>name==='OwnWordsSpeech'?speech:{},
}));
vi.mock('./api',async original=>({...await original<typeof import('./api')>(),request:vi.fn()}));

const audio='sample bytes'.repeat(10);
const text='I handled the handover.';
const reference='I handled the project handover.';
const uncertainRanges=[{start:text.indexOf('handover'),length:'handover'.length}];
const clip={audioBase64:btoa(audio),mimeType:'audio/wav',filename:'practice.wav',transcript:text,needsServer:false,confidence:.61,uncertain:true,uncertainRanges};
let attempt:Attempt;
let uploaded:FormData[];
let events:Record<string,(event:{sessionId:string;text?:string})=>void>;

beforeEach(()=>{
  localStorage.clear();
  uploaded=[];
  events={};
  speech.start.mockResolvedValue({localRecognition:true});
  speech.stop.mockResolvedValue(clip);
  speech.cancel.mockResolvedValue(undefined);
  speech.addListener.mockImplementation(async(event,listener)=>{
    events[event]=listener;
    return {remove:async()=>{delete events[event]}};
  });
  vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:device-recording');
  vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
  vi.spyOn(api,'system').mockImplementation(async()=>({
    text_ai:{configured:true},
    transcription:{configured:true,worker_running:true,device_transcript_available:true},
  } as Awaited<ReturnType<typeof api.system>>));
  attempt={id:'a',unit_id:'s',stage:1,focus:'scene',target:'',status:'draft',hints_used:0,transcription_job_id:null,evaluation_job_id:null,raw_transcript:'',answer_text:'',feedback:null,mastery:null,drills:{}};
  vi.spyOn(trainingApi,'readPractice').mockResolvedValue({
    expression_id:'e',source:'custom',title:'交接',task:'',words:[],progress:[],attempts:[],
    units:[{id:'s',kind:'sentence',position:0,en:reference,zh:'我负责交接',targets:[],cues_ready:true,cues:{question_en:'What did you do?'}}],
  });
  vi.spyOn(trainingApi,'startPractice').mockResolvedValue(attempt);
  vi.spyOn(trainingApi,'attempt').mockImplementation(async()=>attempt);
  vi.spyOn(trainingApi,'evaluatePractice').mockResolvedValue({job_id:'evaluation'});
  vi.mocked(request).mockImplementation(async(path,options)=>{
    if(path==='/api/v1/transcriptions'){
      const form=options?.body as FormData;
      uploaded.push(form);
      attempt={...attempt,status:'awaiting_review',transcription_job_id:'record',raw_transcript:text};
      return {job_id:'record'} as never;
    }
    if(path==='/api/v1/jobs/record'){
      return {status:'succeeded',text,metadata:uploaded[0]?.has('device_transcript')?{provider:'ios_on_device',confirmation_required:true}:null} as never;
    }
    throw new Error(path);
  });
});

afterEach(()=>{
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

function mount(){
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  return render(<QueryClientProvider client={client}><Training id="e"/></QueryClientProvider>);
}

async function start(){
  await waitFor(()=>expect(screen.getByRole<HTMLButtonElement>('button',{name:'开始录音'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'开始录音'}));
  return screen.findByRole('button',{name:'结束录音'});
}

function expectFeedbackHidden(){
  expect(screen.queryByText('原文对照')).toBeNull();
  expect(screen.queryByRole('region',{name:'练习反馈'})).toBeNull();
}

it('shows device text and audio while uploading, and sends corrected text only after confirmation',async()=>{
  vi.spyOn(Math,'random').mockReturnValue(.1);
  const implementation=vi.mocked(request).getMockImplementation()!;
  let resume:()=>void=()=>{};
  const hold=new Promise<void>(resolve=>{resume=resolve});
  vi.mocked(request).mockImplementation(async(path,options)=>{
    if(path==='/api/v1/transcriptions')await hold;
    return implementation(path,options);
  });
  mount();
  await screen.findByRole('heading',{name:'看中文说英文'});
  const stop=await start();
  const {sessionId}=speech.start.mock.calls[0][0];
  act(()=>events.partialTranscript({sessionId,text:'I handled'}));
  expect(screen.getByText('I handled')).toBeTruthy();
  expectFeedbackHidden();
  fireEvent.click(stop);

  expect(await screen.findByText('handover',{selector:'mark'})).toBeTruthy();
  expect(screen.getByText('虚线处可能识别有误。')).toBeTruthy();
  expectFeedbackHidden();
  fireEvent.click(screen.getByRole('button',{name:'修改文字'}));
  const textarea=await screen.findByLabelText<HTMLTextAreaElement>('识别文字');
  expect(textarea.value).toBe(text);
  expect(document.activeElement).toBe(textarea);
  expect(screen.queryByText('handover',{selector:'mark'})).toBeNull();
  expect((await screen.findByLabelText('录音回放')).getAttribute('src')).toBe('blob:device-recording');
  expect(uploaded).toHaveLength(0);
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  fireEvent.change(textarea,{target:{value:'I handled the handoff.'}});
  expectFeedbackHidden();
  const confirm=screen.getByRole<HTMLButtonElement>('button',{name:'确认并获取反馈'});
  expect(confirm.disabled).toBe(true);
  act(()=>resume());
  await waitFor(()=>expect(confirm.disabled).toBe(false));
  expect(textarea.value).toBe('I handled the handoff.');
  expect(uploaded[0].get('device_transcript')).toBe(text);
  expect(uploaded[0].get('device_transcript_source')).toBe('ios_on_device');
  expect(uploaded[0].get('device_transcript_confidence')).toBe('0.61');
  expect(uploaded[0].get('device_transcript_uncertain')).toBe('true');
  expect(uploaded[0].get('device_transcript_uncertain_ranges')).toBe(JSON.stringify(uncertainRanges));
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  expectFeedbackHidden();
  fireEvent.click(confirm);
  await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalledWith('a','I handled the handoff.','record',expect.any(String),false,''));
});

it('requires confirmation for reliable English-question answers and lets the user correct a scored take',async()=>{
  vi.spyOn(Math,'random').mockReturnValue(.9);
  speech.stop.mockResolvedValueOnce({...clip,confidence:.91,uncertain:false});
  vi.mocked(api.system).mockResolvedValue({
    text_ai:{configured:false},
    transcription:{configured:false,worker_running:false,device_transcript_available:true},
  } as Awaited<ReturnType<typeof api.system>>);
  const implementation=vi.mocked(request).getMockImplementation()!;
  let confirmReliability:()=>void=()=>{};
  const hold=new Promise<void>(resolve=>{confirmReliability=resolve});
  let releaseFeedback:()=>void=()=>{};
  const holdFeedback=new Promise<void>(resolve=>{releaseFeedback=resolve});
  vi.mocked(request).mockImplementation(async(path,options)=>{
    if(path==='/api/v1/jobs/record'){
      await hold;
      return {status:'succeeded',text,metadata:{provider:'ios_on_device',confirmation_required:false,confidence:.91,uncertain:false,uncertain_ranges:[{start:2,length:7}]}} as never;
    }
    if(path==='/api/v1/jobs/evaluation')return {status:'succeeded',text:''} as never;
    return implementation(path,options);
  });
  vi.mocked(trainingApi.evaluatePractice).mockImplementation(async(_id,answer)=>{
    if(answer===text)await holdFeedback;
    const heard: string[]=answer.match(/[a-z]+/gi)??[];
    attempt={...attempt,status:'succeeded',evaluation_job_id:'evaluation',answer_text:answer,
      feedback:{content:'incomplete',summary_zh:'再试一次。',points:[],target:{status:'not_applicable',quote:'',explanation_zh:''},
        recognition_note_zh:'',weak_spots:[],reference_sentences:[{en:reference,zh:'我负责交接'}],keywords:[{text:'handover',spoken:true}],
        reference_words:['I','handled','the','project','handover'].map(word=>({text:word,spoken:heard.includes(word)})),
      }};
    return {job_id:'evaluation'};
  });
  mount();
  await screen.findByRole('heading',{name:'看问题自由回答'});
  fireEvent.click(await start());
  await screen.findByText('handover',{selector:'mark'});
  await waitFor(()=>expect(uploaded).toHaveLength(1));
  expect(uploaded[0].get('device_transcript_confidence')).toBe('0.91');
  expect(uploaded[0].get('device_transcript_uncertain')).toBe('false');
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  act(()=>confirmReliability());
  const confirm=await screen.findByRole<HTMLButtonElement>('button',{name:'确认并获取反馈'});
  await waitFor(()=>expect(confirm.disabled).toBe(false));
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  expectFeedbackHidden();
  fireEvent.click(confirm);
  await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalledExactlyOnceWith('a',text,'record',expect.any(String),false,''));
  expectFeedbackHidden();
  act(()=>releaseFeedback());
  await screen.findByRole('region',{name:'练习反馈'});
  const comparison=screen.getByText('原文对照').closest('details')!;
  expect(comparison.open).toBe(true);
  expect(comparison.querySelector('.comparison-missing')?.textContent).toBe('未说到 project');
  expect(screen.queryByRole('button',{name:'确认并获取反馈'})).toBeNull();
  expect(screen.getByText('handled',{selector:'mark'})).toBeTruthy();
  expect(screen.queryByText('handover',{selector:'mark'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'修改文字'}));
  expect(screen.queryByText('handled',{selector:'mark'})).toBeNull();
  expectFeedbackHidden();
  fireEvent.change(screen.getByLabelText('识别文字'),{target:{value:'I took over the handover.'}});
  fireEvent.click(screen.getByRole('button',{name:'更新反馈'}));
  await waitFor(()=>expect(trainingApi.evaluatePractice).toHaveBeenCalledWith('a','I took over the handover.','record',expect.any(String),false,'evaluation'));
  expect(await screen.findByText('I took over the handover.')).toBeTruthy();
  expect(screen.queryByText('虚线处可能识别有误。')).toBeNull();
  const updated=await screen.findByText('原文对照');
  expect(updated.closest('details')?.querySelector('.comparison-missing')?.textContent).toBe('未说到 handled');
});

it('restores persisted UTF-16 marks and still asks for whole-sentence confirmation when required',async()=>{
  const original='📝 '+text;
  attempt={...attempt,status:'awaiting_review',transcription_job_id:'record',raw_transcript:original};
  const saved=await trainingApi.readPractice('e');
  vi.mocked(trainingApi.readPractice).mockResolvedValue({...saved,attempts:[attempt]});
  localStorage.setItem('ownwords:review:v2:e',JSON.stringify({attemptId:'a',unitId:'s',stage:1,focus:'scene',target:''}));
  vi.mocked(request).mockResolvedValue({status:'succeeded',text:original,metadata:{provider:'ios_on_device',confirmation_required:true,uncertain_ranges:[{start:original.indexOf('handover'),length:8}]}});
  mount();
  expect(await screen.findByText('handover',{selector:'mark'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'确认并获取反馈'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'修改文字'})).toBeTruthy();
  expect(screen.queryByLabelText('识别文字')).toBeNull();
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  expectFeedbackHidden();
});

it('lets the user switch partial native text to server text before confirming any feedback',async()=>{
  speech.stop.mockResolvedValueOnce({...clip,needsServer:true});
  const serverRequest=vi.spyOn(trainingApi,'serverTranscription').mockImplementation(async()=>{
    attempt={...attempt,status:'transcribing',transcription_job_id:'server-record',evaluation_job_id:null};
    return {job_id:'server-record'};
  });
  const original=vi.mocked(request).getMockImplementation()!;
  const serverText='I handled the project.';
  let completeServer:()=>void=()=>{};
  const serverResult=new Promise<void>(resolve=>{completeServer=resolve});
  vi.mocked(request).mockImplementation(async(path,options)=>{
    if(path==='/api/v1/jobs/server-record'){
      await serverResult;
      attempt={...attempt,status:'awaiting_review',raw_transcript:serverText,answer_text:''};
      return {status:'succeeded',text:serverText,metadata:{provider:'local',confidence:null}} as never;
    }
    return original(path,options);
  });
  vi.mocked(trainingApi.evaluatePractice).mockImplementation(async(_id,answer,jobId)=>{
    attempt={...attempt,status:'succeeded',evaluation_job_id:`evaluation-${jobId}`,answer_text:answer,
      feedback:{content:'incomplete',summary_zh:'再试一次。',points:[],target:{status:'not_applicable',quote:'',explanation_zh:''},
        recognition_note_zh:'',weak_spots:[],reference_sentences:[{en:reference,zh:'我负责交接'}],keywords:[],
        reference_words:['I','handled','the','project','handover'].map(word=>({text:word,spoken:word!==(jobId==='record'?'project':'handover')})),
      }};
    return {job_id:`evaluation-${jobId}`};
  });
  mount();fireEvent.click(await start());
  await waitFor(()=>expect(uploaded).toHaveLength(1));
  expect(uploaded[0].get('device_transcript')).toBe(text);
  expect(uploaded[0].get('device_transcript_uncertain')).toBe('true');
  expect(serverRequest).not.toHaveBeenCalled();
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  expectFeedbackHidden();
  const fallback=await screen.findByRole<HTMLButtonElement>('button',{name:'用服务器转写'});
  await waitFor(()=>expect(fallback.disabled).toBe(false));
  fireEvent.click(fallback);
  await waitFor(()=>expect(serverRequest).toHaveBeenCalledExactlyOnceWith('a','record',expect.any(String)));
  expectFeedbackHidden();
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  act(()=>completeServer());
  await screen.findByText(serverText);
  const confirm=await screen.findByRole<HTMLButtonElement>('button',{name:'确认并获取反馈'});
  await waitFor(()=>expect(confirm.disabled).toBe(false));
  expect(trainingApi.evaluatePractice).not.toHaveBeenCalled();
  expectFeedbackHidden();
  fireEvent.click(confirm);
  await screen.findByRole('region',{name:'练习反馈'});
  const comparison=screen.getByText('原文对照').closest('details')!;
  expect(comparison.open).toBe(true);
  expect(comparison.querySelector('.comparison-missing')?.textContent).toBe('未说到 handover');
  expect(trainingApi.evaluatePractice).toHaveBeenCalledExactlyOnceWith('a',serverText,'server-record',expect.any(String),false,'');
  expect(uploaded).toHaveLength(1);
  expect(screen.queryByRole('button',{name:'用服务器转写'})).toBeNull();
});

it('keeps cumulative captions through a pause and preserves the take for explicit server fallback',async()=>{
  const implementation=vi.mocked(request).getMockImplementation()!;
  const uploads:FormData[]=[];
  vi.mocked(request).mockImplementation(async(path,options)=>{
    if(path==='/api/v1/transcriptions'){
      uploads.push(options?.body as FormData);
      if(uploads.length===1)throw new Error('连接中断');
    }
    return implementation(path,options);
  });
  speech.stop.mockResolvedValueOnce({...clip,transcript:'',needsServer:true});
  mount();
  const stop=await start();
  const {sessionId}=speech.start.mock.calls[0][0];
  act(()=>events.partialTranscript({sessionId,text:'I handled'}));
  expect(screen.getByText('I handled')).toBeTruthy();
  for(const text of ['', '  \n ']){
    act(()=>events.partialTranscript({sessionId,text}));
    expect(screen.getByText('I handled')).toBeTruthy();
  }
  const resumed='I handled the handover with my team.';
  act(()=>events.partialTranscript({sessionId,text:resumed}));
  expect(screen.getByText(resumed)).toBeTruthy();
  fireEvent.click(stop);
  const fallback=await screen.findByRole('button',{name:'用服务器转写'});
  expect(screen.getByText(resumed)).toBeTruthy();
  expect((await screen.findByLabelText('录音回放')).getAttribute('src')).toBe('blob:device-recording');
  expect(uploads).toHaveLength(0);
  fireEvent.click(fallback);
  const retry=await screen.findByRole('button',{name:'重试服务器转写'});
  expect(screen.getByText(resumed)).toBeTruthy();
  expect(screen.getByLabelText('录音回放')).toBeTruthy();
  fireEvent.click(retry);
  await waitFor(()=>expect(uploaded).toHaveLength(1));
  expect(uploads[0].get('upload_key')).toBe(uploads[1].get('upload_key'));
  expect(uploaded[0].has('device_transcript')).toBe(false);
  expect(uploaded[0].has('device_transcript_confidence')).toBe(false);
  expect(uploaded[0].has('device_transcript_uncertain')).toBe(false);
  expect(uploaded[0].has('device_transcript_uncertain_ranges')).toBe(false);
  const file=uploaded[0].get('audio') as File;
  expect(file.name).toBe('practice.wav');
  expect(file.size).toBe(audio.length);
});

it('cancels the native session when leaving and disregards a delayed result',async()=>{
  let resolveStart:(value:{localRecognition:boolean})=>void=()=>{};
  speech.start.mockReturnValueOnce(new Promise(resolve=>{resolveStart=resolve}));
  const view=mount();
  await waitFor(()=>expect(screen.getByRole<HTMLButtonElement>('button',{name:'开始录音'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'开始录音'}));
  await waitFor(()=>expect(speech.start).toHaveBeenCalledTimes(1));
  const session=speech.start.mock.calls[0][0];
  view.unmount();
  expect(speech.cancel).toHaveBeenCalledWith(session);
  await act(async()=>resolveStart({localRecognition:true}));
  expect(speech.stop).not.toHaveBeenCalled();
  expect(uploaded).toHaveLength(0);
});
