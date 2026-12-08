import {useEffect,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import {keepPreviousData,useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {useWordPreferences,wordApi} from './word-api';
import type {BankDetail,BankLearningDetail,BankLearningSort,BankWordStatus} from './word-api';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
import {HighlightedText} from './HighlightedText';
import './WordBankLearning.css';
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
const PAGE_SIZE=20;
const UNASSIGNED='unassigned';
const BASE_ROUTE='#wordbanks';
const statusLabels:Record<BankWordStatus|'all',string>={
 all:'全部',unlearned:'未学习',learning:'学习中',learned:'学习完成',mastered:'已标熟',
};
const bankFilters=['全部','我的词库','预设词库'] as const;
type BankFilter=(typeof bankFilters)[number];
type Sheet='detail'|'manage'|'add-bank'|'new'|'rename'|'word'|'import';
const sortLabels:Record<BankLearningSort,string>={bank:'词库顺序',az:'首字母 A–Z',za:'首字母 Z–A',newest:'最近添加',oldest:'最早添加'};

function exportBank(bank:BankDetail){
 const csv='\uFEFF'+bank.words.map(word=>[word.text,word.meaning].map(value=>'"'+value.replaceAll('"','""')+'"').join(',')).join('\r\n');
 const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
 const link=document.createElement('a');
 link.href=url;link.download=bank.name+'.csv';link.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
}

function BankSheet({title,children,onClose,busy}:{title:string;children:ReactNode;onClose:()=>void;busy:boolean}){
 const ref=useRef<HTMLDialogElement>(null);
 const closeControl=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  const dialog=ref.current!;
  const opener=document.activeElement as HTMLElement|null;
  const oldOverflow=document.body.style.overflow;
  dialog.showModal();
  closeControl.current?.focus();
  document.body.style.overflow='hidden';
  return ()=>{
   dialog.close();
   document.body.style.overflow=oldOverflow;
   if(opener?.isConnected)opener.focus({preventScroll:true});
   else document.querySelector<HTMLElement>('.wordbank-filters [aria-pressed="true"]')?.focus({preventScroll:true});
  };
 },[]);
 return <dialog ref={ref} className="wordbank-sheet" aria-label={title} onCancel={event=>{event.preventDefault();if(!busy)onClose()}} onClick={event=>{
  if(!busy&&event.target===event.currentTarget)onClose();
 }}>
  <div className="wordbank-sheet-panel">
   <div className="wordbank-sheet-heading"><h2>{title}</h2><button ref={closeControl} type="button" className="wordbank-icon" aria-label="关闭" disabled={busy} onClick={onClose}><Icon name="close"/></button></div>
   <div className="wordbank-sheet-body">{children}</div>
  </div>
 </dialog>;
}

function LinkedAnswers({data,bankId}:{data:BankLearningDetail;bankId:string}){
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

export function WordBanks({id,initialWord}:{id?:string;initialWord?:string}){
 const cache=useQueryClient();
 const {remember}=useWordPreferences();
 const [query,setQuery]=useState(''),[needle,setNeedle]=useState(''),[searchOpen,setSearchOpen]=useState(false);
 const [bankFilter,setBankFilter]=useState<BankFilter>('全部'),[status,setStatus]=useState<BankWordStatus|'all'>('all');
 const [sort,setSort]=useState<BankLearningSort>('az'),[page,setPage]=useState(0);
 const [bulk,setBulk]=useState(false),[selection,setSelection]=useState<string[]>([]);
 const [sheet,setSheet]=useState<Sheet|null>(initialWord?'detail':null),[focusedWord,setFocusedWord]=useState(initialWord||'');
 const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false);
 const [name,setName]=useState(''),[text,setText]=useState(''),[meaning,setMeaning]=useState(''),[old,setOld]=useState('');
 const [raw,setRaw]=useState(''),[preview,setPreview]=useState<ReturnType<typeof parseWords>|null>(null);
 const input=useRef<HTMLInputElement>(null);
 const list=useQuery({queryKey:['wordbanks'],queryFn:wordApi.banks,enabled:!id});
 const learning=useQuery({
  queryKey:['bank-learning',id,status,sort,needle,page],queryFn:()=>wordApi.learning(id!,status,sort,needle,page*PAGE_SIZE),
  enabled:!!id,placeholderData:keepPreviousData,
 });
 const bank=useQuery({queryKey:['bank-management',id],queryFn:()=>wordApi.bank(id!),enabled:!!id&&id!==UNASSIGNED&&!!sheet&&sheet!=='detail'});
 const detail=useQuery({
  queryKey:['bank-word-learning',id,focusedWord],queryFn:()=>wordApi.learningDetail(id!,focusedWord),
  enabled:!!id&&!!focusedWord&&sheet==='detail',
 });
 const rows=learning.data?.items||[];
 const pages=Math.max(1,Math.ceil((learning.data?.total||0)/PAGE_SIZE));
 const metadata=learning.data||bank.data;
 const word=detail.data;
 const toggleMastered=useMutation({
  mutationFn:({bankId,text,marked}:{bankId:string;text:string;marked:boolean})=>wordApi.setMastered(bankId,text,marked),
  onSuccess:(next,{bankId,text})=>{
   cache.setQueryData<BankLearningDetail>(['bank-word-learning',bankId,text],current=>current?{...current,...next}:current);
   return Promise.all(['bank-learning','bank-word-learning'].map(key=>cache.invalidateQueries({queryKey:[key]})));
  },
 });
 useEffect(()=>{
  const delay=setTimeout(()=>{setNeedle(query.trim());setPage(0)},180);
  return ()=>clearTimeout(delay);
 },[query]);
 useEffect(()=>{if(searchOpen)input.current?.focus()},[searchOpen]);
 useEffect(()=>{if(!learning.isPlaceholderData&&page>=pages)setPage(pages-1)},[learning.isPlaceholderData,page,pages]);

 function toggleSearch(){
  if(searchOpen)setQuery('');
  setSearchOpen(!searchOpen);
 }
 function show(next:Sheet){
  setError(null);
  setSheet(next);
 }
 function close(){
  setError(null);
  setSheet(null);
 }
 function openDetail(word:string){
  setFocusedWord(word);
  toggleMastered.reset();
  show('detail');
 }
 function openWord(entry?:Entry){
  setOld(entry?.text||'');setText(entry?.text||'');setMeaning(entry?.meaning||'');
  show('word');
 }
 function openImport(){
  setRaw('');setPreview(null);setName('');show('import');
 }
 function openName(next:'new'|'rename'){
  setName(next==='rename'?metadata?.name||'':metadata?.builtin?metadata.name+' · 副本':'');
  show(next);
 }
 async function run(operation:()=>Promise<unknown>){
  if(busy)return;
  setBusy(true);setError(null);
  try{
   await operation();
   await Promise.all(['wordbanks','bank-management','bank','bank-learning','bank-word-learning'].map(key=>cache.invalidateQueries({queryKey:[key]})));
   close();setSelection([]);setBulk(false);
  }catch(err){setError(err)}
  finally{setBusy(false)}
 }
 function update(words:Entry[],newName=bank.data!.name){
  return wordApi.update(bank.data!,newName,words);
 }
 async function saveForm(){
  if(sheet==='new'||(sheet==='import'&&!id)){
   const words=sheet==='import'?preview?.words||[]:bank.data?.builtin?bank.data.words:[];
   const created=await wordApi.add(name,words,crypto.randomUUID());
   window.location.hash=BASE_ROUTE+'/'+encodeURIComponent(created.id);
  }else if(sheet==='rename')await update(bank.data!.words,name);
  else if(sheet==='word'){
   const existing=bank.data!.words;
   if(existing.some(word=>word.text!==old&&word.text.toLowerCase()===text.trim().toLowerCase()))throw new Error('词库中已有这个词汇');
   const next={text:text.trim(),meaning:meaning.trim(),question:existing.find(word=>word.text===old)?.question||''};
   await update(old?existing.map(word=>word.text===old?next:word):[...existing,next]);
  }else if(preview?.words.length)await update([...bank.data!.words,...preview.words]);
 }
 function createPractice(){
  if(!id||!word||id===UNASSIGNED)return;
  remember('ownwords:word-start',JSON.stringify({bankId:id,word:word.text,scene:''}));
  window.location.hash='new/word';
 }
 function togglePageSelection(checked:boolean){
  const visible=rows.map(row=>row.text);
  setSelection(current=>checked?[...new Set([...current,...visible])]:current.filter(word=>!visible.includes(word)));
 }
 async function removeSelected(){
  if(!selection.length||!confirm('移除所选词汇？词汇关联的表达和练习记录会保留。'))return;
  await run(async()=>{
   const latest=await wordApi.bank(id!);
   return wordApi.update(latest,latest.name,latest.words.filter(word=>!selection.includes(word.text)));
  });
 }
 const actions=<>
  <button type="button" className="wordbank-icon" aria-label="搜索" aria-expanded={searchOpen} aria-controls="wordbank-search" onClick={toggleSearch}><Icon name="search"/></button>
  {id&&id!==UNASSIGNED?<button type="button" className="wordbank-icon" aria-haspopup="dialog" aria-label="词库操作" onClick={()=>show('manage')}><Icon name="more"/></button>:!id?<button type="button" className="wordbank-icon" aria-haspopup="dialog" aria-label="添加词库" onClick={()=>show('add-bank')}><Icon name="plus"/></button>:null}
 </>;
 const title=id?(metadata?.name||(id===UNASSIGNED?'我的词汇':'词库')):'词库管理';
 const shownBanks=(list.data?.items||[]).filter(bank=>(bankFilter==='全部'||(bankFilter==='预设词库')===bank.builtin)&&bank.name.includes(query.trim()));
 const showUnassigned=bankFilter!=='预设词库'&&(!query.trim()||'未归词库 我的词汇'.includes(query.trim()));
 const isForm=sheet==='new'||sheet==='rename'||sheet==='word'||sheet==='import';
 const formBusy=busy||(!!id&&id!==UNASSIGNED&&!bank.data);
 const operationRequired=sheet==='manage'||isForm;
 const formTitle=sheet==='import'?'导入词汇':sheet==='word'?(old?'编辑词汇':'添加词汇'):sheet==='rename'?'重命名':metadata?.builtin?'复制词库':'新建词库';

 return <div className="wordbank-learning">
  <PageTitle title={title} backHref={id?BASE_ROUTE:undefined} backLabel="返回词库管理" mobileAction={actions}/>
  {searchOpen&&<div className="wordbank-search"><Icon name="search"/><input ref={input} id="wordbank-search" aria-label={id?'搜索词汇或释义':'搜索词库'} type="search" placeholder={id?'搜索词汇 / 释义':'搜索词库'} maxLength={100} value={query} onChange={event=>setQuery(event.target.value)}/></div>}
  {!id?<><nav className="wordbank-filters wordbank-categories" aria-label="词库类型">
   {bankFilters.map(value=><button type="button" key={value} aria-pressed={bankFilter===value} onClick={()=>setBankFilter(value)}>{value}</button>)}
  </nav>
  {list.isPending?<p className="small muted" role="status">正在读取词库…</p>:<ul className="wordbank-list">
   {shownBanks.map(bank=><li key={bank.id}><a className="wordbank-row" href={BASE_ROUTE+'/'+encodeURIComponent(bank.id)}><span className="wordbank-square"><Icon name="book"/></span><span className="wordbank-main"><strong>{bank.name}</strong><small>{bank.builtin?'预设词库':'自建词库'} · {bank.word_count} 词</small></span><Icon name="arrow"/></a></li>)}
   {showUnassigned&&<li><a className="wordbank-row" href={BASE_ROUTE+'/'+UNASSIGNED}><span className="wordbank-square"><Icon name="book"/></span><span className="wordbank-main"><strong>我的词汇</strong><small>来自已有表达的词汇</small></span><Icon name="arrow"/></a></li>}
  </ul>}
  {!list.isPending&&!list.error&&!shownBanks.length&&!showUnassigned&&<p className="wordbank-empty">没有匹配的词库。</p>}</>:<>
   <nav className="wordbank-filters" aria-label="按学习状态筛选">
    {Object.entries(statusLabels).map(([value,label])=><button type="button" aria-pressed={status===value} key={value} onClick={()=>{setStatus(value as BankWordStatus|'all');setPage(0)}}>{label}</button>)}
   </nav>
   <div className="wordbank-tools"><span className="small muted" role="status">{learning.data?learning.data.total+' 个词':'正在读取…'}</span>
    <label><Icon name="sort"/><select aria-label="词汇排序" value={sort} onChange={event=>{setSort(event.target.value as BankLearningSort);setPage(0)}}>{Object.entries(sortLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
   </div>
   {bulk&&<div className="notice wordbank-bulk">
    <label><input type="checkbox" checked={!!rows.length&&rows.every(row=>selection.includes(row.text))} onChange={event=>togglePageSelection(event.target.checked)}/>选择本页</label>
    <button type="button" className="text-link" disabled={!selection.length||busy} onClick={()=>void removeSelected()}>移除{selection.length?(' '+selection.length+' 项'):''}</button>
    <button type="button" className="text-link" disabled={busy} onClick={()=>{setBulk(false);setSelection([])}}>取消</button>
   </div>}
   <ul className="wordbank-list" aria-busy={learning.isFetching}>
    {rows.map(row=><li key={row.text}>
     {bulk&&<input type="checkbox" className="wordbank-check" aria-label={'选择 '+row.text} checked={selection.includes(row.text)} onChange={event=>setSelection(current=>event.target.checked?[...current,row.text]:current.filter(word=>word!==row.text))}/>}
     <button type="button" className="wordbank-row" aria-haspopup="dialog" onClick={()=>openDetail(row.text)}>
      <span className="wordbank-main"><strong lang="en">{row.text}</strong>{row.meaning&&<small>{row.meaning}</small>}</span>
      <span className="wordbank-row-state"><span data-status={row.status} className="wordbank-badge">{statusLabels[row.status]}</span>{row.saved_count>0&&<small>{row.saved_count} 条问答</small>}</span>
      <Icon name="arrow"/>
     </button>
    </li>)}
   </ul>
   {!rows.length&&!learning.isPending&&!learning.error&&<div className="wordbank-empty"><strong>{query||status!=='all'?'没有匹配的词汇':'还没有词汇'}</strong><p>{query||status!=='all'?'试试其他状态或关键词。':id===UNASSIGNED?'关联表达的词汇会出现在这里。':'可以添加或导入词汇。'}</p></div>}
   {pages>1&&<div className="bank-pagination"><button type="button" disabled={!page||learning.isPlaceholderData} onClick={()=>setPage(page-1)}>上一页</button><span>{page+1} / {pages}</span><button type="button" disabled={page>=pages-1||learning.isPlaceholderData} onClick={()=>setPage(page+1)}>下一页</button></div>}
  </>}
  <ErrorBox error={list.error||learning.error||(!sheet&&error)}/>
  {sheet&&<BankSheet title={sheet==='detail'?'词条详情':sheet==='manage'?'词库操作':sheet==='add-bank'?'添加词库':formTitle} onClose={close} busy={busy}>
   {sheet==='detail'&&<>
    <div className="wordbank-detail-title"><div><h3 lang="en">{word?.text||focusedWord}</h3>{word?.meaning&&<p>{word.meaning}</p>}</div>
     {word&&id&&<button type="button" className="wordbank-mark" aria-pressed={word.mastered} aria-label={word.mastered?'取消标熟':'标为已熟'} disabled={toggleMastered.isPending} onClick={()=>toggleMastered.mutate({bankId:id,text:word.text,marked:!word.mastered})}><Icon name="bookmark"/>{word.mastered?'已标熟':'标熟'}</button>}
    </div>
    <ErrorBox error={detail.error||toggleMastered.error}/>
    {detail.isPending&&<p className="small muted" role="status">正在读取关联问答…</p>}
    {word&&<>
     <div className="wordbank-answer-count"><h2>场景问答</h2><small>{word.expressions.length} 条</small></div>
     {id&&<LinkedAnswers data={word} bankId={id}/>}
     {id!==UNASSIGNED&&<button type="button" className={word.expressions.length?'secondary wordbank-start':'primary wordbank-start'} onClick={createPractice}><Icon name="plus"/>用这个词练习</button>}
     {metadata?.builtin===false&&id!==UNASSIGNED&&<button type="button" className="text-link wordbank-edit" onClick={()=>openWord(word)}><Icon name="edit"/>编辑词条</button>}
    </>}
   </>}
   {sheet==='add-bank'&&<div className="wordbank-menu">
    <button type="button" onClick={()=>openName('new')}><Icon name="plus"/>新建词库</button>
    <button type="button" onClick={openImport}><Icon name="book"/>导入词库</button>
   </div>}
   {sheet==='manage'&&<div className="wordbank-menu">
    {metadata?.builtin?<button type="button" disabled={!bank.data} onClick={()=>openName('new')}><Icon name="edit"/>复制后编辑</button>:<>
     <button type="button" disabled={!bank.data} onClick={()=>openWord()}><Icon name="plus"/>添加词汇</button>
     <button type="button" disabled={!bank.data} onClick={openImport}><Icon name="book"/>导入词汇</button>
     <button type="button" disabled={!bank.data} onClick={()=>openName('rename')}><Icon name="edit"/>重命名</button>
     <button type="button" disabled={!metadata?.word_count} onClick={()=>{setBulk(true);close()}}>批量移除</button>
    </>}
    <button type="button" disabled={!bank.data} onClick={()=>exportBank(bank.data!)}>导出词库</button>
   </div>}
   {operationRequired&&bank.isLoading&&<p className="small muted" role="status">正在读取词库…</p>}
   {operationRequired&&<ErrorBox error={bank.error}/>}
   {isForm&&<form className="wordbank-form" onSubmit={event=>{event.preventDefault();void run(saveForm)}}>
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
   </form>}
  </BankSheet>}
 </div>;
}
