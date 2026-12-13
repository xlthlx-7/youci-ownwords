import type {Feedback} from '../training-api';
import {Icon} from '../Icon';

export function KeywordFeedback({feedback}:{feedback:Feedback}){
 const spoken=feedback.keywords?.filter(word=>word.spoken)||[];
 const missing=feedback.keywords?.filter(word=>!word.spoken)||[];
 const counted=feedback.counts_toward_practice;
 return <>
  {counted!==undefined&&<p className="small muted">{counted?'已计 1 次':missing.length?'本次未计次，重点词还没说齐。':'本次未计次，录音转写缺少重点词。'}</p>}
  {spoken.length>0&&<div className="review-keywords"><strong><Icon name="check"/>已说到</strong><ul>{spoken.map(word=><li key={word.text}>{word.text}</li>)}</ul></div>}
  {missing.length>0&&<div className="review-keywords missing"><strong>待补练</strong><ul>{missing.map(word=><li key={word.text}>{word.text}</li>)}</ul></div>}
 </>;
}
