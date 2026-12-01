import {useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {wordApi} from './word-api';
import type {BankDetail} from './word-api';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
type Entry={text:string;meaning:string;question?:string};
export function parseWords(text:string,existing:Entry[]){
 const seen=new Set(existing.map(w=>w.text.trim().toLowerCase()));let duplicate=0;const words:Entry[]=[];
 for(const [i,line] of text.replace(/^\uFEFF/,'').split(/\r?\n/).entries()){
  if(!line.trim())continue;
  const cells=line.includes('\t')?line.split('\t'):line.includes('|')?line.split('|'):line.match(/(?:"(?:[^"]|"")*"|[^,])+/g);
  if(!cells||cells.length<2)throw new Error(`第 ${i+1} 行请填写词汇和释义`);
  const clean=(v:string)=>v.trim().replace(/^"(.*)"$/,'$1').replace(/""/g,'"');
  const word={text:clean(cells[0]),meaning:cells.slice(1).map(clean).join(',')};
  if(!word.text||!word.meaning||word.text.length>80||word.meaning.length>100)throw new Error(`第 ${i+1} 行词汇或释义为空或过长`);
  if(seen.has(word.text.toLowerCase())){duplicate++;continue}seen.add(word.text.toLowerCase());words.push(word);
 }
 if(existing.length+words.length>500)throw new Error('每个词库最多 500 词');
 return {words,duplicate};
}
export function WordBanks({id}:{id?:string}){
 const cache=useQueryClient(),banks=useQuery({queryKey:['wordbanks'],queryFn:wordApi.banks});
 const detail=useQuery({queryKey:['bank-management',id],queryFn:()=>wordApi.bank(id!),enabled:!!id});
 const [q,setQ]=useState(''),[filter,setFilter]=useState('全部'),[sort,setSort]=useState('az'),[page,setPage]=useState(1),[selection,setSelection]=useState<string[]>([]);
 const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false),[dialog,setDialog]=useState<'new'|'rename'|'word'|'import'|null>(null),[name,setName]=useState(''),[text,setText]=useState(''),[meaning,setMeaning]=useState(''),[old,setOld]=useState(''),[raw,setRaw]=useState(''),[preview,setPreview]=useState<ReturnType<typeof parseWords>|null>(null);
 const bank=detail.data;
 async function run(fn:()=>Promise<unknown>){if(busy)return;setBusy(true);setError(null);try{await fn();await Promise.all([cache.invalidateQueries({queryKey:['wordbanks']}),cache.invalidateQueries({queryKey:['bank-management']}),cache.invalidateQueries({queryKey:['bank']})]);setDialog(null);setSelection([])}catch(e){setError(e)}finally{setBusy(false)}}
 async function update(words:Entry[],newName=bank!.name){await wordApi.update(bank!,newName,words)}
 function openWord(w?:Entry){setOld(w?.text||'');setText(w?.text||'');setMeaning(w?.meaning||'');setError(null);setDialog('word')}
 function exportBank(b:BankDetail){const csv='\uFEFF'+b.words.map(w=>[w.text,w.meaning].map(v=>'"'+v.replaceAll('"','""')+'"').join(',')).join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=b.name+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
 const rows=(bank?.words||[]).map((w,i)=>({...w,index:i})).filter(w=>(w.text+' '+w.meaning).toLowerCase().includes(q.toLowerCase())).sort((a,b)=>sort==='az'?a.text.localeCompare(b.text):b.index-a.index);
 const pages=Math.max(1,Math.ceil(rows.length/20)),current=Math.min(page,pages);
 return <><a className="text-link" href={id?'#settings/wordbanks':'#settings'}><Icon name="back"/>{id?'词库管理':'设置'}</a><PageTitle title={id?bank?.name||'词库内容':'词库管理'} description={id?`${bank?.builtin?'预设词库':'我的词库'} · ${bank?.word_count||0} 词`:''}/>
 {!id?<><div className="row"><div className="bank-tabs">{['全部','我的词库','预设词库'].map(x=><button key={x} className={filter===x?'primary':'secondary'} onClick={()=>setFilter(x)}>{x}</button>)}</div><button className="primary" onClick={()=>{setName('');setDialog('new')}}><Icon name="plus"/>新建</button></div><input className="bank-search" aria-label="搜索词库" placeholder="搜索词库" value={q} onChange={e=>setQ(e.target.value)}/>{banks.data?.items.filter(b=>(filter==='全部'||(filter==='预设词库')===b.builtin)&&b.name.includes(q)).map(b=><a className="bank-list-item" key={b.id} href={'#settings/wordbanks/'+b.id}><div className="row"><strong>{b.name}<small className="tag">{b.builtin?'预设':'自建'}</small></strong><Icon name="arrow"/></div><small>{b.word_count} 词 · {b.description}</small></a>)}</>:bank&&<>
 <div className="bank-tabs">{bank.builtin?<button className="primary" disabled={busy} onClick={()=>{setName(bank.name+' · 副本');setDialog('new')}}>复制后编辑</button>:<><button className="primary" onClick={()=>openWord()}><Icon name="plus"/>添加词汇</button><button className="secondary" onClick={()=>{setRaw('');setPreview(null);setDialog('import')}}>导入</button><button className="secondary" onClick={()=>{setName(bank.name);setDialog('rename')}}><Icon name="edit"/>重命名</button></>}<button className="secondary" onClick={()=>exportBank(bank)}>导出</button></div>
 {bank.builtin&&<p className="small muted">复制为自己的词库后可编辑。</p>}
 <div className="bank-tools"><input aria-label="搜索词汇或释义" placeholder="搜索词汇或释义" value={q} onChange={e=>{setQ(e.target.value);setPage(1)}}/><select aria-label="词汇排序" value={sort} onChange={e=>{setSort(e.target.value);setPage(1)}}><option value="az">首字母 A–Z</option><option value="new">最近添加</option></select></div>
 {!!selection.length&&<div className="row notice"><span>已选 {selection.length} 项</span><button disabled={busy} onClick={()=>{if(confirm('移除所选词汇？已保存的表达和练习记录会保留。'))void run(()=>update(bank.words.filter(w=>!selection.includes(w.text))))}}>移除</button></div>}
 <div className="bank-table"><table><thead><tr>{!bank.builtin&&<th><input type="checkbox" aria-label="选择本页" checked={!!rows.length&&rows.slice((current-1)*20,current*20).every(w=>selection.includes(w.text))} onChange={e=>setSelection(e.target.checked?Array.from(new Set([...selection,...rows.slice((current-1)*20,current*20).map(w=>w.text)])):selection.filter(x=>!rows.slice((current-1)*20,current*20).some(w=>w.text===x)))}/></th>}<th>词汇 / 词组</th><th>释义</th>{!bank.builtin&&<th/>}</tr></thead><tbody>{rows.slice((current-1)*20,current*20).map(w=><tr key={w.text}>{!bank.builtin&&<td><input type="checkbox" aria-label={'选择 '+w.text} checked={selection.includes(w.text)} onChange={e=>setSelection(e.target.checked?[...selection,w.text]:selection.filter(x=>x!==w.text))}/></td>}<td className="bank-en">{w.text}</td><td>{w.meaning}</td>{!bank.builtin&&<td><button className="text-button" aria-label={'编辑 '+w.text} onClick={()=>openWord(w)}><Icon name="edit"/></button></td>}</tr>)}</tbody></table></div>{!rows.length&&<p className="muted">{q?'没有找到词汇':'还没有词汇，添加或导入后即可练习。'}</p>}<div className="bank-pagination"><button disabled={current===1} onClick={()=>setPage(current-1)}>上一页</button><span>{current} / {pages}</span><button disabled={current===pages} onClick={()=>setPage(current+1)}>下一页</button></div>
 </>}
 <ErrorBox error={error||banks.error||detail.error}/>
 {dialog&&<div className="bank-overlay"><section className="paper bank-modal" role="dialog" aria-modal="true" aria-label={dialog==='import'?'导入词汇':dialog==='word'?'编辑词汇':'词库名称'}><div className="row"><h2>{dialog==='import'?'导入词汇':dialog==='word'?(old?'编辑词汇':'添加词汇'):dialog==='rename'?'重命名':'新建词库'}</h2><button aria-label="关闭" disabled={busy} onClick={()=>setDialog(null)}>×</button></div>
 <form onSubmit={e=>{e.preventDefault();void run(async()=>{
 if(dialog==='new'){const b=await wordApi.add(name,bank?.builtin?bank.words:[],crypto.randomUUID());window.location.hash='settings/wordbanks/'+b.id}
 else if(dialog==='rename')await update(bank!.words,name);
 else if(dialog==='word'){if(bank!.words.some(w=>w.text!==old&&w.text.toLowerCase()===text.trim().toLowerCase()))throw new Error('词库中已有这个词汇');const w={text:text.trim(),meaning:meaning.trim(),question:''};await update(old?bank!.words.map(x=>x.text===old?w:x):[...bank!.words,w])}
 else if(preview?.words.length)await update([...bank!.words,...preview.words]);
 })}}>
 {dialog==='import'?<><p className="small muted">每行：词汇、逗号或制表符、中文释义。</p><textarea aria-label="导入内容" rows={6} value={raw} disabled={busy} onChange={e=>{setRaw(e.target.value);setPreview(null)}} placeholder={'clarify,澄清；说明\nalign,达成一致'}/><input aria-label="选择 CSV 或 TXT" type="file" accept=".csv,.txt" disabled={busy} onChange={async e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>1024*1024){setError(new Error('请选择 1 MB 以内的文件'));return}setRaw(await file.text());setPreview(null)}}/><button type="button" className="secondary" onClick={()=>{try{setPreview(parseWords(raw,bank!.words));setError(null)}catch(e){setError(e)}}}>预览</button>{preview&&<><p className="notice">新增 {preview.words.length} 词，跳过 {preview.duplicate} 个重复词</p><div className="bank-import-preview">{preview.words.map(w=><div key={w.text}><strong>{w.text}</strong>　{w.meaning}</div>)}</div></>}</>:dialog==='word'?<><label>词汇 / 词组<input required maxLength={80} value={text} disabled={busy} onChange={e=>setText(e.target.value)}/></label><label>中文释义<input required maxLength={100} value={meaning} disabled={busy} onChange={e=>setMeaning(e.target.value)}/></label></>:<label>词库名称<input required maxLength={40} value={name} disabled={busy} onChange={e=>setName(e.target.value)}/></label>}
 <ErrorBox error={error}/><div className="bank-dialog-actions"><button type="button" className="secondary" disabled={busy} onClick={()=>setDialog(null)}>取消</button><button className="primary" disabled={busy||(dialog==='import'&&!preview?.words.length)}>{busy?'保存中…':dialog==='import'?'确认导入':'保存'}</button></div></form></section></div>}
 </>;
}
