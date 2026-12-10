import type {BankLearningDetail} from '../word-api';
import {Icon} from '../Icon';
import {HighlightedText} from '../HighlightedText';

export function LinkedAnswers({data,bankId}:{data:BankLearningDetail;bankId:string}){
 if(!data.expressions.length)return <div className="wordbank-empty"><strong>还没有关联问答</strong><p>用这个词聊一件自己的事。</p></div>;
 const context='/wordbank/'+encodeURIComponent(bankId)+'/'+encodeURIComponent(data.text);
 return <ul className="wordbank-answers">
  {data.expressions.map(expression=>{
   const linked=expression.sentences.filter(sentence=>expression.matched_sentence_ids.includes(sentence.id));
   const task=expression.task.trim();
   const firstLine=expression.original_text.split('\n',1)[0];
   const savedQuestion=/[?？][”"']?$|^(tell me|describe|walk me through|explain)\b/i.test(task)
    ?task:expression.source==='word'&&firstLine.startsWith('Agent：')?firstLine.slice('Agent：'.length).trim():'';
   const path=expression.scenes.map(scene=>scene.name).join(' · ')||'未归类';
   return <li key={expression.id}>
    <div className="wordbank-answer-heading"><span><Icon name="folder"/>{path}</span><a className="text-link" href={'#expression/'+expression.id+context}>查看原材料<span className="sr-only"> {expression.title}</span></a></div>
    <h3>{expression.title}</h3>
    {linked.length?linked.map(sentence=>{
     const question=savedQuestion||sentence.question_en||expression.learning_support?.question_en;
     return <div className="wordbank-answer" key={sentence.id}>
      {question&&<p className="wordbank-question">{question}</p>}
      <p className="english" lang="en"><HighlightedText text={sentence.en} terms={[data.text,...(sentence.highlights||[])]}/></p>
      <p className="wordbank-translation">{sentence.zh}</p>
      <a className="text-link" href={'#train/'+expression.id+'/'+sentence.id+context}><Icon name="mic"/>练这句<span className="sr-only"> {sentence.en}</span></a>
     </div>
    }):<p className="small muted">可在原材料中查看完整表达。</p>}
   </li>;
  })}
 </ul>;
}

