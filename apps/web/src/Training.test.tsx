// @vitest-environment jsdom
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {LegacyTraining as Training} from './LegacyTraining';
import type {Attempt,TrainingData} from './training-api';

class FakeRecorder {
  static isTypeSupported=()=>true;
  state='inactive';mimeType='audio/webm';
  ondataavailable:((event:{data:Blob})=>void)|null=null;onstop:(()=>void)|null=null;
  start(){this.state='recording'}
  stop(){if(this.state!=='recording')return;this.state='inactive';this.ondataavailable?.({data:new Blob(['controlled-test-audio'.repeat(10)],{type:this.mimeType})});this.onstop?.()}
}
const fixture:TrainingData={expression_id:'expression',title:'录音交互测试',source:'custom',task:'描述交接',words:[],progress:[],attempts:[],units:[{id:'sentence',kind:'sentence',position:0,zh:'我负责交接。',targets:[],cues_ready:false,cues:{}},{id:'paragraph',kind:'paragraph',position:0,zh:'',targets:[],cues_ready:true,cues:{outline_zh:['负责交接'],keywords_en:['handover'],question_en:'What did you do?'}}]};
let client:QueryClient,attempt:Attempt|null,startCalls:number,uploadKeys:string[],failUpload:boolean;
const stopTrack=vi.fn(),microphone=vi.fn();
function json(value:unknown,status=200){return new Response(JSON.stringify(value),{status,headers:{'content-type':'application/json'}})}
beforeEach(()=>{
  localStorage.clear();startCalls=0;uploadKeys=[];attempt=null;failUpload=false;stopTrack.mockReset();microphone.mockReset();
  microphone.mockResolvedValue({getTracks:()=>[{stop:stopTrack}]});
  Object.defineProperty(window,'isSecureContext',{value:true,configurable:true});
  Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:microphone},configurable:true});
  vi.stubGlobal('MediaRecorder',FakeRecorder);
  vi.stubGlobal('fetch',vi.fn(async(input:string,init?:RequestInit)=>{
    if(input==='/api/v1/system')return json({app:'言己',stage:'M3',mode:'local',data_persistent:true,text_ai:{implemented:true,configured:true},transcription:{configured:true,provider:'local',preview_available:false,worker_running:true}});
    if(input==='/api/v1/expressions/expression/training')return json({...fixture,attempts:attempt?[attempt]:[]});
    if(input==='/api/v1/training/attempts'&&init?.method==='POST'){
      startCalls++;
      const body=JSON.parse(init.body as string);
      attempt={id:'attempt',unit_id:body.unit_id,stage:body.stage,focus:body.focus,target:body.target,status:'draft',hints_used:0,transcription_job_id:null,evaluation_job_id:null,raw_transcript:'',answer_text:'',feedback:null,mastery:null,drills:{}};
      return json(attempt,201);
    }
    if(input==='/api/v1/training/attempts/attempt')return json(attempt);
    if(input==='/api/v1/transcriptions'){
      const form=init!.body as FormData;uploadKeys.push(String(form.get('upload_key')));
      expect(form.get('attempt_id')).toBe('attempt');
      if(failUpload){failUpload=false;throw new TypeError('controlled network failure')}
      attempt={...attempt!,status:'awaiting_review',transcription_job_id:'transcript',raw_transcript:'I handled the handover.'};
      return json({job_id:'transcript'},202);
    }
    if(input==='/api/v1/jobs/transcript')return json({id:'transcript',status:'succeeded',text:'I handled the handover.',audio_id:'audio',error_code:'',error_message:'',elapsed_ms:100});
    throw new Error('Unexpected test endpoint: '+input);
  }));
  vi.stubGlobal('URL',class extends URL {static createObjectURL=()=> 'blob:controlled';static revokeObjectURL=vi.fn()});
  client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});
});
afterEach(()=>{cleanup();client.clear();vi.unstubAllGlobals()});
function mount(){render(<QueryClientProvider client={client}><Training id="expression"/></QueryClientProvider>)}
async function recordButton(){const button=await screen.findByRole('button',{name:'开始录音'});await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));return button}
async function record(){const button=await recordButton();fireEvent.click(button);await screen.findByRole('button',{name:'说完了'})}

describe('two-action recording flow without a real microphone',()=>{
  it('starts an attempt on record and automatically uploads after stop',async()=>{
    mount();await screen.findByRole('heading',{name:'录音交互测试'});
    expect(screen.queryByRole('button',{name:'开始本轮练习'})).toBeNull();
    await record();expect(startCalls).toBe(1);expect(uploadKeys).toHaveLength(0);
    fireEvent.click(screen.getByRole('button',{name:'说完了'}));
    await waitFor(()=>expect((screen.getByLabelText('核对识别文字，可修正漏词和误识别') as HTMLTextAreaElement).value).toBe('I handled the handover.'));
    expect(uploadKeys).toHaveLength(1);expect(stopTrack).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button',{name:'上传并转写这段录音'})).toBeNull();
  });
  it('does not create duplicate attempts on rapid repeated clicks',async()=>{
    mount();const button=await recordButton();fireEvent.click(button);fireEvent.click(button);
    await screen.findByRole('button',{name:'说完了'});expect(microphone).toHaveBeenCalledTimes(1);expect(startCalls).toBe(1);
    expect((screen.getByRole('button',{name:/阶段 2\s*中文提纲说整段/}) as HTMLButtonElement).disabled).toBe(true);
  });
  it('keeps the audio and the same upload key for an explicit network retry',async()=>{
    failUpload=true;mount();await record();fireEvent.click(screen.getByRole('button',{name:'说完了'}));
    const retry=await screen.findByRole('button',{name:'重试上传并转写'});expect(uploadKeys).toHaveLength(1);fireEvent.click(retry);
    await screen.findByLabelText('核对识别文字，可修正漏词和误识别');expect(uploadKeys).toHaveLength(2);expect(uploadKeys[0]).toBe(uploadKeys[1]);expect(startCalls).toBe(1);
  });
  it('does not create a practice or upload when microphone permission fails',async()=>{
    microphone.mockRejectedValue(new DOMException('denied','NotAllowedError'));mount();const button=await recordButton();fireEvent.click(button);
    await screen.findByRole('alert');expect(startCalls).toBe(0);expect(uploadKeys).toHaveLength(0);
  });
  it('automatically starts a fresh attempt when recording again',async()=>{
    mount();await record();fireEvent.click(screen.getByRole('button',{name:'说完了'}));
    await screen.findByLabelText('核对识别文字，可修正漏词和误识别');
    const again=screen.getByRole('button',{name:'重新录音'});await waitFor(()=>expect((again as HTMLButtonElement).disabled).toBe(false));fireEvent.click(again);
    await screen.findByRole('button',{name:'说完了'});expect(startCalls).toBe(2);
  });
  it('shows the caption panel without a toggle before recording',async()=>{
    mount();await screen.findByText('开始录音后，字幕会自动显示。');expect(screen.queryByRole('checkbox',{name:/实时字幕/})).toBeNull();expect(startCalls).toBe(0);
  });
});
