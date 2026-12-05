// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {Recorder} from './Recorder';
import {startAudioPreview} from './audio-preview';
vi.mock('./audio-preview',()=>({startAudioPreview:vi.fn(()=>vi.fn())}));
const stopTrack=vi.fn(),mic=vi.fn();
class FakeRecorder {
 static isTypeSupported(){return true}
 state='inactive';mimeType='audio/webm';ondataavailable:((e:{data:Blob})=>void)|null=null;onstop:(()=>void)|null=null;onerror:(()=>void)|null=null;
 start(){this.state='recording'}
 stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['audio'.repeat(30)])});this.onstop?.()}
}
beforeEach(()=>{vi.stubGlobal('isSecureContext',true);Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{getUserMedia:mic}});mic.mockResolvedValue({getTracks:()=>[{stop:stopTrack}]});vi.stubGlobal('MediaRecorder',FakeRecorder);vi.stubGlobal('AudioWorkletNode',class{});vi.stubGlobal('AudioContext',class{resume=()=>Promise.resolve();close=()=>Promise.resolve()});});
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.clearAllMocks()});
it('retains the last preview after stop and after a denied re-recording permission',async()=>{
 const started=vi.fn(),audio=vi.fn(),busy=vi.fn(),prepare=vi.fn(async()=> 'a');
 render(<Recorder disabled={false} beforeStart={prepare} onStarted={started} onAudio={audio} onBusy={busy} previewAvailable onCaptionViewed={()=>{}} again compact/>);
 fireEvent.click(screen.getByRole('button',{name:'重练'}));await screen.findByRole('button',{name:'结束录音'});
 const display=vi.mocked(startAudioPreview).mock.calls.at(-1)![2].display;
 act(()=>display('My last spoken words.'));
 fireEvent.click(screen.getByRole('button',{name:'结束录音'}));
 expect(screen.getByText('My last spoken words.')).toBeTruthy();expect(audio).toHaveBeenCalledOnce();expect(started).toHaveBeenCalledOnce();expect(stopTrack).toHaveBeenCalled();
 mic.mockRejectedValueOnce(new DOMException('Permission denied','NotAllowedError'));
 fireEvent.click(screen.getByRole('button',{name:'重练'}));await screen.findByRole('alert');
 expect(screen.getByText('My last spoken words.')).toBeTruthy();expect(started).toHaveBeenCalledOnce();expect(prepare).toHaveBeenCalledOnce();
});
it('ends and retains one take when the page is hidden, without duplicate uploads',async()=>{
 const audio=vi.fn();
 render(<Recorder disabled={false} beforeStart={async()=> 'a'} onAudio={audio} onBusy={()=>{}} previewAvailable={false} onCaptionViewed={()=>{}} compact/>);
 fireEvent.click(screen.getByRole('button',{name:'开始录音'}));await screen.findByRole('button',{name:'结束录音'});
 Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
 fireEvent(document,new Event('visibilitychange'));
 fireEvent(window,new Event('pagehide'));
 expect(audio).toHaveBeenCalledOnce();expect(audio.mock.calls[0][0].size).toBeGreaterThan(32);
 expect(screen.getByRole('alert').textContent).toContain('已录内容会保留');
 Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});
});
it('keeps the take when the microphone track ends',async()=>{
 const track=new EventTarget();Object.assign(track,{stop:stopTrack});mic.mockResolvedValueOnce({getTracks:()=>[track]});const audio=vi.fn();
 render(<Recorder disabled={false} beforeStart={async()=> 'a'} onAudio={audio} onBusy={()=>{}} previewAvailable={false} onCaptionViewed={()=>{}} compact/>);
 fireEvent.click(screen.getByRole('button',{name:'开始录音'}));await screen.findByRole('button',{name:'结束录音'});
 act(()=>track.dispatchEvent(new Event('ended')));
 expect(audio).toHaveBeenCalledOnce();expect(screen.getByRole('alert').textContent).toContain('麦克风已中断');
});
