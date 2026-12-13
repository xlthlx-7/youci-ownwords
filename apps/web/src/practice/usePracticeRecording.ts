import {useEffect,useRef,useState} from 'react';
import type {Attempt} from '../training-api';
import type {Job} from '../api';
import type {DeviceRecording} from '../DeviceRecorder';
import {isIOSApp} from '../native-session';

export interface RecordingFile {audio:Blob;name:string;attemptId:string;uploadKey:string;deviceTranscript?:DeviceRecording['transcript']}
interface Options {currentAttemptId:()=>string;onUpload:(file:RecordingFile)=>void;onNewAudio:()=>void;onDeviceText:(text:string)=>void}

export function usePracticeRecording({currentAttemptId,onUpload,onNewAudio,onDeviceText}:Options){
 const [recording,setRecording]=useState(false),[started,setStarted]=useState(false),[audio,setAudio]=useState<Blob|null>(null),[audioUrl,setAudioUrl]=useState(''),[unsubmitted,setUnsubmitted]=useState(false);
 const [caption,setCaption]=useState(''),[previewUnavailable,setPreviewUnavailable]=useState(false),[held,setHeld]=useState<{attempt?:Attempt;transcript?:Job}|null>(null);
 const [deviceTranscript,setDeviceTranscript]=useState<DeviceRecording['transcript']>();
 const [needsServer,setNeedsServer]=useState(false),[finishing,setFinishing]=useState(false);
 const heldRef=useRef<{attempt?:Attempt;transcript?:Job}|null>(null),fileRef=useRef<RecordingFile|null>(null);
 useEffect(()=>{if(!audio){setAudioUrl('');return}const url=URL.createObjectURL(audio);setAudioUrl(url);return()=>URL.revokeObjectURL(url)},[audio]);
 function takeAudio(audioFile:{audio:Blob;name:string;attemptId:string},deviceTranscript?:DeviceRecording['transcript']){
  if(audioFile.attemptId!==currentAttemptId())return;
  const file={...audioFile,uploadKey:crypto.randomUUID(),deviceTranscript};
  fileRef.current=file;
  setAudio(file.audio);setUnsubmitted(true);onNewAudio();
  return file;
 }
 function selectAudio(audio:Blob,name:string,attemptId:string){
  const file=takeAudio({audio,name,attemptId});
  if(!file)return;
  if(isIOSApp)setNeedsServer(true);
  else onUpload(file);
 }
 function acceptDeviceRecording({transcript,...recording}:DeviceRecording){
  const file=takeAudio(recording,transcript);
  if(!file)return;
  if(!transcript){setNeedsServer(true);return;}
  setDeviceTranscript(transcript);onDeviceText(transcript.text);
  onUpload(file);
 }
 return {
 recording,setRecording,started,setStarted,audio,setAudio,audioUrl,unsubmitted,setUnsubmitted,
 caption,setCaption,previewUnavailable,setPreviewUnavailable,held,setHeld,deviceTranscript,setDeviceTranscript,
 needsServer,setNeedsServer,finishing,setFinishing,heldRef,fileRef,selectAudio,acceptDeviceRecording
 };
}
