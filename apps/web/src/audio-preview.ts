export interface PreviewResult {text:string;skipped:boolean}
export function waveBlob(chunks:Int16Array[],sampleRate:number):Blob {
  const length=chunks.reduce((n,c)=>n+c.length,0);
  const buffer=new ArrayBuffer(44+length*2),view=new DataView(buffer);
  const text=(offset:number,value:string)=>{for(let i=0;i<value.length;i++)view.setUint8(offset+i,value.charCodeAt(i))};
  text(0,'RIFF');view.setUint32(4,36+length*2,true);text(8,'WAVE');text(12,'fmt ');
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,sampleRate,true);view.setUint32(28,sampleRate*2,true);view.setUint16(32,2,true);view.setUint16(34,16,true);text(36,'data');view.setUint32(40,length*2,true);
  let position=44;for(const chunk of chunks)for(const value of chunk){view.setInt16(position,value,true);position+=2}
  return new Blob([buffer],{type:'audio/wav'});
}
interface CaptionCallbacks {
  request:(audio:Blob,signal:AbortSignal)=>Promise<PreviewResult>;
  acknowledge:()=>Promise<unknown>;
  display:(text:string)=>void;
  unavailable:()=>void;
}
export function previewScheduler(callbacks:CaptionCallbacks,now=()=>performance.now()){
  let closed=false,pending:AbortController|null=null,last=now(),acknowledged=false;
  return {
    async push(audio:()=>Blob){
      if(closed||pending||now()-last<2000)return;
      last=now();const controller=new AbortController();pending=controller;
      try{
        const result=await callbacks.request(audio(),controller.signal);
        if(closed||result.skipped||!result.text.trim())return;
        if(!acknowledged){await callbacks.acknowledge();acknowledged=true}
        if(!closed)callbacks.display(result.text);
      }catch{if(!closed&&!controller.signal.aborted)callbacks.unavailable()}
      finally{if(pending===controller)pending=null}
    },
    stop(){closed=true;pending?.abort()},
  };
}
export function startAudioPreview(context:AudioContext,stream:MediaStream,callbacks:CaptionCallbacks):()=>void {
  let closed=false,node:AudioWorkletNode|undefined,source:MediaStreamAudioSourceNode|undefined;
  const chunks:Int16Array[]=[],scheduler=previewScheduler(callbacks);
  function stop(){if(closed)return;closed=true;scheduler.stop();source?.disconnect();if(node){node.port.onmessage=null;node.port.close();node.disconnect()}void context.close().catch(()=>{})}
  void (async()=>{
    try{
      if(!context.audioWorklet)throw new Error('AudioWorklet unavailable');
      await context.audioWorklet.addModule('/audio-preview.js');
      if(closed)return;
      source=context.createMediaStreamSource(stream);node=new AudioWorkletNode(context,'ownwords-audio-preview',{numberOfOutputs:0});
      node.port.onmessage=({data}:{data:Int16Array})=>{if(closed)return;chunks.push(data);if(chunks.length>24)chunks.shift();void scheduler.push(()=>waveBlob(chunks,context.sampleRate))};
      source.connect(node);
    }catch{if(!closed){callbacks.unavailable();stop()}}
  })();
  return stop;
}
