import {ApiError} from './api';
export interface QuestionRequest {client_request_id:string;bank_id:string;target:string;scene:string;previous_question:string}
export async function streamQuestion(input:QuestionRequest,onText:(text:string)=>void,signal:AbortSignal):Promise<string>{
 const response=await fetch('/api/v1/questions/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input),signal});
 if(!response.ok){const body=await response.json().catch(()=>null);if(response.status===401&&body?.detail?.code==='AUTH_REQUIRED')window.dispatchEvent(new Event('ownwords:auth-required'));throw new ApiError(response.status,body?.detail?.code||'QUESTION_ERROR',body?.detail?.message||'无法生成问题，请重试。')}
 if(!response.body)throw new Error('浏览器无法读取流式问题，请换个浏览器重试。');
 const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='',text='',finished=false;
 try{while(true){const chunk=await reader.read();buffer+=decoder.decode(chunk.value,{stream:!chunk.done});let split;
  while((split=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,split);buffer=buffer.slice(split+2);for(const line of frame.split('\n')){if(!line.startsWith('data:'))continue;const event=JSON.parse(line.slice(5));if(event.type==='delta'){text+=event.text;if(text.length>600)throw new Error('问题过长，请重新生成。');onText(text)}else if(event.type==='done'){if(typeof event.question!=='string'||!event.question.trim())throw new Error('问题为空');text=event.question;finished=true}else if(event.type==='error')throw new Error(event.message||'提问生成失败')}}
  if(buffer.length>8192)throw new Error('问题返回格式异常');if(chunk.done)break;
 }
 if(!finished)throw new Error('提问生成中断，请恢复或重新生成。');return text;
 }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
