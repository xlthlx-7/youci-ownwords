import {request} from '../api';
import type {RecordingFile} from './usePracticeRecording';

export async function uploadPracticeRecording(file:RecordingFile){
  const form=new FormData();
  form.append('audio',file.audio,file.name);form.append('attempt_id',file.attemptId);form.append('upload_key',file.uploadKey);
  const device=file.deviceTranscript;
  if(device){
    form.append('device_transcript',device.text);
    form.append('device_transcript_source','ios_on_device');
    if(device.confidence!==undefined)form.append('device_transcript_confidence',String(device.confidence));
    if(device.uncertain!==undefined)form.append('device_transcript_uncertain',String(device.uncertain));
    if(device.uncertainRanges?.length)form.append('device_transcript_uncertain_ranges',JSON.stringify(device.uncertainRanges));
  }
  return request<{job_id:string}>('/api/v1/transcriptions',{method:'POST',body:form});
}
