import type {ComponentProps} from 'react';
import {DeviceRecorder} from '../DeviceRecorder';
import {Recorder} from '../Recorder';
import {isIOSApp} from '../native-session';

type Props=ComponentProps<typeof DeviceRecorder>&{
 deviceSpeech:boolean;webPreview:boolean;onAudio:ComponentProps<typeof Recorder>['onAudio'];
};

// The iOS branch must not mount the browser microphone even if the native plugin is unavailable.
export function PracticeRecorder({deviceSpeech,webPreview,onAudio,onUnavailable,onRecording,...props}:Props){
 if(isIOSApp)return deviceSpeech
  ? <DeviceRecorder {...props} onRecording={onRecording} onUnavailable={onUnavailable}/>
  : <p className="notice">手机端识别暂不可用。请检查系统权限，或稍后再练。</p>;
 return <Recorder {...props} onAudio={onAudio} previewAvailable={webPreview}
  onPreviewUnavailable={onUnavailable} onCaptionViewed={()=>{}} compact hideCaption/>;
}
