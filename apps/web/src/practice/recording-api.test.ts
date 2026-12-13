import {afterEach,expect,it,vi} from 'vitest';
import {request} from '../api';
import {uploadPracticeRecording} from './recording-api';
vi.mock('../api',()=>({request:vi.fn().mockResolvedValue({job_id:'job'})}));
afterEach(()=>vi.clearAllMocks());

it('keeps native quality fields and the original upload key in the multipart request',async()=>{
 const audio=new Blob(['clip']);
 await uploadPracticeRecording({audio,name:'clip.m4a',attemptId:'attempt',uploadKey:'stable-key',deviceTranscript:{text:'My words',confidence:0,uncertain:false,uncertainRanges:[{start:0,length:2}]}});
 const [path,options]=vi.mocked(request).mock.calls[0];
 expect(path).toBe('/api/v1/transcriptions');expect(options?.method).toBe('POST');expect(options?.headers).toBeUndefined();
 const form=options?.body as FormData;
 expect(form.get('attempt_id')).toBe('attempt');expect(form.get('upload_key')).toBe('stable-key');
 expect(form.get('device_transcript_source')).toBe('ios_on_device');expect(form.get('device_transcript')).toBe('My words');
 expect(form.get('device_transcript_confidence')).toBe('0');expect(form.get('device_transcript_uncertain')).toBe('false');
 expect(JSON.parse(String(form.get('device_transcript_uncertain_ranges')))).toEqual([{start:0,length:2}]);
});

it('does not attach native transcript fields to browser recordings',async()=>{
 await uploadPracticeRecording({audio:new Blob(['clip']),name:'clip.webm',attemptId:'attempt',uploadKey:'stable-key'});
 const form=vi.mocked(request).mock.calls[0][1]?.body as FormData;
 expect([...form.keys()].sort()).toEqual(['attempt_id','audio','upload_key']);
});
