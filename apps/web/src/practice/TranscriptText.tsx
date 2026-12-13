import type {ReactNode} from 'react';
import type {TranscriptRange} from '../DeviceRecorder';

export function TranscriptText({text,ranges}:{text:string;ranges?:TranscriptRange[]}){
 const parts:ReactNode[]=[];
 let cursor=0;
 for(const {start,length} of ranges||[]){
  const end=start+length;
  if(!Number.isInteger(start)||!Number.isInteger(length)||start<cursor||length<=0||end>text.length)continue;
  parts.push(text.slice(cursor,start),<mark className="transcript-uncertain" key={start}>{text.slice(start,end)}<span className="sr-only">（识别存疑）</span></mark>);
  cursor=end;
 }
 return <><p className="english">{parts}{text.slice(cursor)}</p>{cursor>0&&<small className="review-recognition-note muted">虚线处可能识别有误。</small>}</>;
}
