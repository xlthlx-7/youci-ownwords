import {ErrorBox} from '../UI';
import {useQuery} from '@tanstack/react-query';
import {wordApi} from '../word-api';
import {entryId,FILE_LIMIT} from './wordbank-files';
import type {WordBankOperations} from './useWordBankOperations';

export function WordBankForm({id,operations}:{id?:string;operations:WordBankOperations}){
 const {sheet,name,setName,text,setText,meaning,setMeaning,raw,setRaw,preview,setPreview,previewImport,
  error,setError,busy,formBusy,close,run,saveForm}=operations;
 const suggestions=useQuery({queryKey:['meanings',text.trim()],queryFn:()=>wordApi.meanings(text.trim()),
   enabled:sheet==='word'&&!!operations.metadata?.sense_mode&&!!text.trim(),staleTime:30000,retry:false});
 return <form className="wordbank-form" onSubmit={event=>{event.preventDefault();void run(saveForm)}}>
    {sheet==='import'?<>
     {!id&&<label>词库名称<input required maxLength={40} value={name} disabled={formBusy} onChange={event=>setName(event.target.value)}/></label>}
     <p className="small muted">每行写一个词和中文释义，用逗号或制表符隔开。每库最多 10,000 条，文件不超过 10 MiB。</p>
     <textarea aria-label="导入内容" rows={6} value={raw} disabled={formBusy} onChange={event=>{setRaw(event.target.value);setPreview(null)}} placeholder={'clarify,澄清；说明\nalign,达成一致'}/>
     <input aria-label="选择 CSV 或 TXT" type="file" accept=".csv,.txt" disabled={formBusy} onChange={async event=>{
      const file=event.target.files?.[0];
      if(!file)return;
      setPreview(null);setRaw('');
      if(file.size>FILE_LIMIT){setError(new Error('请选择 10 MiB 以内的文件'));return;}
      try{setRaw(await file.text());setError(null)}catch(err){setError(err)}
     }}/>
     <button type="button" className="secondary" disabled={formBusy} onClick={()=>void previewImport()}>预览</button>
     {preview&&<><p className="notice">新增 {preview.added??preview.words.length} 词，跳过 {preview.duplicate} 个重复词</p><div className="bank-import-preview">
      {(preview.added??preview.words.length)>20&&<p>预览前 20 条，确认后将导入全部新增词条。</p>}
      {preview.words.slice(0,20).map(word=><div key={entryId(word)}><strong>{word.text}</strong>　{word.meaning}</div>)}
     </div></>}
    </>:sheet==='word'?<>
     <label>词汇 / 词组<input required maxLength={80} value={text} disabled={formBusy} onChange={event=>setText(event.target.value)}/></label>
     <label>中文释义<input required maxLength={100} value={meaning} disabled={formBusy} onChange={event=>setMeaning(event.target.value)}/></label>
     {operations.metadata?.sense_mode&&<p className="small muted">同一个词可以有不同义项。选用已有释义可共享该义项的用法。</p>}
     {suggestions.data?.meanings.filter(m=>m.length<=100).map(m=><button type="button" className="tag toggle" key={m} disabled={formBusy} onClick={()=>setMeaning(m)}>沿用「{m}」</button>)}
    </>:<label>词库名称<input required maxLength={40} value={name} disabled={formBusy} onChange={event=>setName(event.target.value)}/></label>}
    <ErrorBox error={error}/>
    <div className="bank-dialog-actions"><button type="button" className="secondary" disabled={busy} onClick={close}>取消</button><button className="primary" disabled={formBusy||(sheet==='import'&&!preview?.words.length)}>{busy?'保存中…':sheet==='import'?'确认导入':'保存'}</button></div>
   </form>;
}
