import {useEffect,useState} from 'react';
import {apiFetch,requireOk} from './api';
import {isIOSApp} from './native-session';

interface PlaybackProps {
  label:string;
  localUrl?:string;
  audioId?:string;
}

export function RecordingPlayback({label,localUrl,audioId}:PlaybackProps){
  if(localUrl)return <audio aria-label={label} controls src={localUrl}/>;
  if(!audioId)return null;
  const path='/api/v1/audio/'+encodeURIComponent(audioId);
  if(isIOSApp)return <AppPlayback key={path} path={path} label={label}/>;
  return <audio aria-label={label} controls src={path}/>;
}

function AppPlayback({path,label}:{path:string;label:string}){
  const [playable,setPlayable]=useState('');
  const [failed,setFailed]=useState(false);
  const [retry,setRetry]=useState(0);

  useEffect(()=>{
    const controller=new AbortController();
    let url:string|undefined;
    async function prepare(){
      try{
        const response=await apiFetch(path,{signal:controller.signal});
        await requireOk(response,path);
        const audio=await response.blob();
        if(controller.signal.aborted)return;
        url=URL.createObjectURL(audio);
        setPlayable(url);
      }catch{
        if(!controller.signal.aborted)setFailed(true);
      }
    }
    void prepare();
    return ()=>{
      controller.abort();
      if(url)URL.revokeObjectURL(url);
    };
  },[path,retry]);
  if(playable)return <audio aria-label={label} controls src={playable}/>;
  if(failed)return <button className="text-link" onClick={()=>{setFailed(false);setRetry(n=>n+1)}}>重新加载录音</button>;
  return <p className="small muted" role="status">正在加载录音…</p>;
}
