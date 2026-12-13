// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,renderHook} from '@testing-library/react';
import {usePracticeRecording} from './usePracticeRecording';

const platform=vi.hoisted(()=>({ios:false}));
vi.mock('../native-session',()=>({get isIOSApp(){return platform.ios}}));
const createUrl=vi.fn(),revokeUrl=vi.fn();
beforeEach(()=>{
 platform.ios=false;createUrl.mockReset().mockReturnValue('blob:recording');revokeUrl.mockReset();
 const OriginalURL=URL;
 vi.stubGlobal('URL',class extends OriginalURL {static createObjectURL=createUrl;static revokeObjectURL=revokeUrl});
});
afterEach(()=>{cleanup();vi.unstubAllGlobals()});
function recording(){
 const current={id:'take-1'},onUpload=vi.fn(),onNewAudio=vi.fn(),onDeviceText=vi.fn();
 const hook=renderHook(()=>usePracticeRecording({currentAttemptId:()=>current.id,onUpload,onNewAudio,onDeviceText}));
 return {...hook,current,onUpload,onNewAudio,onDeviceText};
}

it('ignores late audio for a previous attempt and retains a stable upload key for retries',()=>{
 const state=recording(),audio=new Blob(['clip']);
 act(()=>state.result.current.selectAudio(audio,'clip.webm','old-take'));
 expect(state.onUpload).not.toHaveBeenCalled();expect(state.result.current.audio).toBeNull();
 act(()=>state.result.current.selectAudio(audio,'clip.webm','take-1'));
 expect(state.onUpload).toHaveBeenCalledTimes(1);
 const file=state.onUpload.mock.calls[0][0];expect(file.uploadKey).toBeTruthy();
 state.rerender();expect(state.result.current.fileRef.current).toBe(file);
 state.current.id='take-2';
 act(()=>state.result.current.acceptDeviceRecording({audio:new Blob(['late']),name:'late.m4a',attemptId:'take-1',transcript:{text:'Late words'}}));
 expect(state.onUpload).toHaveBeenCalledTimes(1);expect(state.onDeviceText).not.toHaveBeenCalled();
 expect(state.result.current.audio).toBe(audio);
});

it('revokes playback URLs when replacing a recording and leaving practice',()=>{
 createUrl.mockReturnValueOnce('blob:first').mockReturnValueOnce('blob:second');
 const state=recording();
 act(()=>state.result.current.selectAudio(new Blob(['first']),'a.webm','take-1'));
 expect(state.result.current.audioUrl).toBe('blob:first');
 act(()=>state.result.current.selectAudio(new Blob(['second']),'b.webm','take-1'));
 expect(revokeUrl).toHaveBeenCalledWith('blob:first');expect(state.result.current.audioUrl).toBe('blob:second');
 state.unmount();expect(revokeUrl).toHaveBeenCalledWith('blob:second');
});

it('retains a native recording without text for explicit server fallback',()=>{
 platform.ios=true;const state=recording(),audio=new Blob(['clip']);
 act(()=>state.result.current.acceptDeviceRecording({audio,name:'clip.m4a',attemptId:'take-1'}));
 expect(state.result.current.needsServer).toBe(true);expect(state.result.current.unsubmitted).toBe(true);
 expect(state.result.current.audio).toBe(audio);expect(state.onUpload).not.toHaveBeenCalled();
 expect(state.result.current.fileRef.current?.audio).toBe(audio);
});

it('preserves native transcript quality metadata and publishes text before uploading',()=>{
 platform.ios=true;const state=recording();
 const transcript={text:'I took ownership.',confidence:0.9,uncertain:false,uncertainRanges:[{start:2,length:4}]};
 act(()=>state.result.current.acceptDeviceRecording({audio:new Blob(['clip']),name:'clip.m4a',attemptId:'take-1',transcript}));
 expect(state.onDeviceText).toHaveBeenCalledWith(transcript.text);
 expect(state.onUpload.mock.calls[0][0].deviceTranscript).toBe(transcript);
 expect(state.onDeviceText.mock.invocationCallOrder[0]).toBeLessThan(state.onUpload.mock.invocationCallOrder[0]);
});
