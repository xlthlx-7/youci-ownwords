import {apiFetch,ApiError,requireOk} from './api';
import type {AiInput,Proposal} from './creation-state';
export interface AnchorPreview {memory_anchor:string;sentences:{en:string;zh:string}[]}
export async function streamAnchor(input:AiInput,onPreview:(value:AnchorPreview)=>void,signal:AbortSignal):Promise<Proposal>{
 const path='/api/v1/anchors/stream';
 const response=await apiFetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input),signal});
 await requireOk(response,path,'AI_ERROR','生成失败，请重试。');
 if(!response.body)throw new Error('无法读取生成结果，请换个浏览器重试。');
 const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='',result:Proposal|null=null;
 try{while(true){const chunk=await reader.read();buffer+=decoder.decode(chunk.value,{stream:!chunk.done});let split;
  while((split=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,split);buffer=buffer.slice(split+2);for(const line of frame.split('\n')){if(!line.startsWith('data:'))continue;const event=JSON.parse(line.slice(5));
   if(event.type==='preview')onPreview(event.preview);
   else if(event.type==='done'){if(!event.result||!['ready','needs_input'].includes(event.result.status))throw new Error('生成结果格式不完整');result=event.result as Proposal}
   else if(event.type==='error')throw new ApiError(502,event.code||'TEXT_INVALID_RESULT',event.message||'整理失败，内容已保留。');
  }}
  if(buffer.length>256_000)throw new Error('生成结果过长');if(chunk.done)break;
 }
 if(!result)throw new Error('生成中断，预览未保存；请恢复或重新生成。');return result;
 }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
