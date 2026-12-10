import {ErrorBox} from '../UI';
import {parseWords} from './wordbank-files';
import type {WordBankOperations} from './useWordBankOperations';

export function WordBankForm({id,operations}:{id?:string;operations:WordBankOperations}){
 const {sheet,bank,name,setName,text,setText,meaning,setMeaning,raw,setRaw,preview,setPreview,
  error,setError,busy,formBusy,close,run,saveForm}=operations;
 return <form className="wordbank-form" onSubmit={event=>{event.preventDefault();void run(saveForm)}}>
    {sheet==='import'?<>
     {!id&&<label>词库名称<input required maxLength={40} value={name} disabled={formBusy} onChange={event=>setName(event.target.value)}/></label>}
     <p className="small muted">每行写一个词和中文释义，用逗号或制表符隔开。</p>
     <textarea aria-label="导入内容" rows={6} value={raw} disabled={formBusy} onChange={event=>{setRaw(event.target.value);setPreview(null)}} placeholder={'clarify,澄清；说明\nalign,达成一致'}/>
     <input aria-label="选择 CSV 或 TXT" type="file" accept=".csv,.txt" disabled={formBusy} onChange={async event=>{
      const file=event.target.files?.[0];
      if(!file)return;
      if(file.size>1024*1024){setError(new Error('请选择 1 MB 以内的文件'));return;}
      try{setRaw(await file.text());setPreview(null);setError(null)}catch(err){setError(err)}
     }}/>
     <button type="button" className="secondary" disabled={formBusy} onClick={()=>{
      try{setPreview(parseWords(raw,bank.data?.words||[]));setError(null)}catch(err){setError(err)}
     }}>预览</button>
     {preview&&<><p className="notice">新增 {preview.words.length} 词，跳过 {preview.duplicate} 个重复词</p><div className="bank-import-preview">
      {preview.words.map(word=><div key={word.text}><strong>{word.text}</strong>　{word.meaning}</div>)}
     </div></>}
    </>:sheet==='word'?<>
     <label>词汇 / 词组<input required maxLength={80} value={text} disabled={formBusy} onChange={event=>setText(event.target.value)}/></label>
     <label>中文释义<input required maxLength={100} value={meaning} disabled={formBusy} onChange={event=>setMeaning(event.target.value)}/></label>
    </>:<label>词库名称<input required maxLength={40} value={name} disabled={formBusy} onChange={event=>setName(event.target.value)}/></label>}
    <ErrorBox error={error}/>
    <div className="bank-dialog-actions"><button type="button" className="secondary" disabled={busy} onClick={close}>取消</button><button className="primary" disabled={formBusy||(sheet==='import'&&!preview?.words.length)}>{busy?'保存中…':sheet==='import'?'确认导入':'保存'}</button></div>
   </form>;
}
