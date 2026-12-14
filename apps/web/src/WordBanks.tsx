import {LinkMode,states} from './links/usage';
import {UsageList} from './links/UsageList';
import {useContext,useEffect,useRef,useState} from 'react';
import {keepPreviousData,useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {useWordPreferences,wordApi} from './word-api';
import type {BankLearningDetail,BankLearningSort,BankWordStatus,BankFilterStatus} from './word-api';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
import {BankSheet} from './wordbanks/BankSheet';
import {LinkedAnswers} from './wordbanks/LinkedAnswers';
import {WordBankForm} from './wordbanks/WordBankForm';
import {useWordBankOperations} from './wordbanks/useWordBankOperations';
import {entryId,exportBank} from './wordbanks/wordbank-files';
import {BASE_ROUTE,UNASSIGNED} from './wordbanks/shared';
import './WordBankLearning.css';
const PAGE_SIZE=20;
const ANSWER_PAGE_SIZE=10;
const statusLabels:Record<BankWordStatus|'all',string>={
 all:'全部',unlearned:'未学习',learning:'学习中',learned:'学习完成',mastered:'已标熟',
};
const bankFilters=['全部','我的词库','预设词库'] as const;
type BankFilter=(typeof bankFilters)[number];
const sortLabels:Record<BankLearningSort,string>={bank:'词库顺序',az:'首字母 A–Z',za:'首字母 Z–A',newest:'最近添加',oldest:'最早添加'};

export function WordBanks({id,initialWord}:{id?:string;initialWord?:string}){
 const cache=useQueryClient();
 const linkMode=useContext(LinkMode);
 const filters=linkMode?{all:'全部',unlinked:'未关联',...states}:statusLabels;
 const {remember}=useWordPreferences();
 const [query,setQuery]=useState(''),[needle,setNeedle]=useState(''),[searchOpen,setSearchOpen]=useState(false);
 const [bankFilter,setBankFilter]=useState<BankFilter>('全部'),[status,setStatus]=useState<BankFilterStatus>('all');
 const [sort,setSort]=useState<BankLearningSort>('az'),[page,setPage]=useState(0);
 const [bulk,setBulk]=useState(false),[selection,setSelection]=useState<string[]>([]);
 const [focusedWord,setFocusedWord]=useState(initialWord||'');
 const [focusedMeaning,setFocusedMeaning]=useState<string>();
 const input=useRef<HTMLInputElement>(null);
 const list=useQuery({queryKey:['wordbanks'],queryFn:wordApi.banks,enabled:!id});
 const learning=useQuery({
  queryKey:['bank-learning',id,status,sort,needle,page],queryFn:()=>wordApi.learning(id!,status,sort,needle,page*PAGE_SIZE),
  enabled:!!id,placeholderData:keepPreviousData,
 });
 const operations=useWordBankOperations({id,initialWord,metadata:learning.data,onSaved:()=>{setSelection([]);setBulk(false)}});
 const {sheet,error,busy,bank,metadata,show,close,openWord,openImport,openName,run,isForm,operationRequired,formTitle}=operations;
 const [answerPage,setAnswerPage]=useState(0);
 const detail=useQuery({
  queryKey:['bank-word-learning',id,focusedWord,answerPage,focusedMeaning],
  queryFn:()=>focusedMeaning===undefined?wordApi.learningDetail(id!,focusedWord,answerPage*ANSWER_PAGE_SIZE,ANSWER_PAGE_SIZE)
    :wordApi.learningDetail(id!,focusedWord,answerPage*ANSWER_PAGE_SIZE,ANSWER_PAGE_SIZE,focusedMeaning),
  enabled:!!id&&!!focusedWord&&sheet==='detail',
 });
 const rows=learning.data?.items||[];
 const linkStatus=status==='active'||status==='paused'||status==='archived'||status==='pending'?status:undefined;
 const pages=Math.max(1,Math.ceil((learning.data?.total||0)/PAGE_SIZE));
 const word=detail.data;
 const answerPages=Math.max(1,Math.ceil((word?.saved_count||0)/ANSWER_PAGE_SIZE));
 useEffect(()=>{
  if(word&&answerPage>=answerPages)setAnswerPage(answerPages-1);
 },[word,answerPage,answerPages]);
 const toggleMastered=useMutation({
  mutationFn:({bankId,text,marked}:{bankId:string;text:string;marked:boolean})=>wordApi.setMastered(bankId,text,marked),
  onSuccess:(next,{bankId,text})=>{
   cache.setQueriesData<BankLearningDetail>({queryKey:['bank-word-learning',bankId,text]},current=>current?{...current,...next}:current);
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
 function openDetail(word:string,meaning?:string){setFocusedMeaning(meaning);setAnswerPage(0);setFocusedWord(word);toggleMastered.reset();show('detail')}
 function createPractice(){
  if(!id||!word)return;
  if('sense_id' in word){
   window.location.hash='learn/word/'+encodeURIComponent(word.text)+'/'+encodeURIComponent(word.meaning);
   return;
  }
  if(id===UNASSIGNED)return;
  remember('ownwords:word-start',JSON.stringify({bankId:id,word:word.text,scene:''}));
  window.location.hash='new/word';
 }
 function togglePageSelection(checked:boolean){
  const visible=rows.map(entryId);
  setSelection(current=>checked?[...new Set([...current,...visible])]:current.filter(word=>!visible.includes(word)));
 }
 async function removeSelected(){
  if(!selection.length||!confirm('移除所选词汇？词汇关联的表达和练习记录会保留。'))return;
  await run(async()=>{
   const latest=await wordApi.bank(id!);
   return wordApi.update(latest,latest.name,latest.words.filter(word=>!selection.includes(entryId(word))));
  });
 }
 const actions=<>
  <button type="button" className="wordbank-icon" aria-label="搜索" aria-expanded={searchOpen} aria-controls="wordbank-search" onClick={toggleSearch}><Icon name="search"/></button>
  {id&&id!==UNASSIGNED?<button type="button" className="wordbank-icon" aria-haspopup="dialog" aria-label="词库操作" onClick={()=>show('manage')}><Icon name="more"/></button>:!id?<button type="button" className="wordbank-icon" aria-haspopup="dialog" aria-label="添加词库" onClick={()=>show('add-bank')}><Icon name="plus"/></button>:null}
 </>;
 const canManage=linkMode?!!metadata?.version:!!bank.data;
 async function download(){
  if(!id)return;
  if(bank.data&&!linkMode)return exportBank(bank.data);
  const result=await bank.refetch();
  if(result.data&&!result.error)exportBank(result.data);
 }
 const title=id?(metadata?.name||(id===UNASSIGNED?'我的词汇':'词库')):linkMode?'语块库':'词库管理';
 const shownBanks=(list.data?.items||[]).filter(bank=>(bankFilter==='全部'||(bankFilter==='预设词库')===bank.builtin)&&bank.name.includes(query.trim()));
 const showUnassigned=bankFilter!=='预设词库'&&(!query.trim()||'未归词库 我的词汇'.includes(query.trim()));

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
   <nav className="wordbank-filters" aria-label={linkMode?'按用法状态筛选':'按学习状态筛选'}>
    {Object.entries(filters).map(([value,label])=><button type="button" aria-pressed={status===value} key={value} onClick={()=>{setStatus(value as BankFilterStatus);setPage(0)}}>{label}</button>)}
   </nav>
   <div className="wordbank-tools"><span className="small muted" role="status">{learning.data?learning.data.total+' 个词':'正在读取…'}</span>
    <label><Icon name="sort"/><select aria-label="词汇排序" value={sort} onChange={event=>{setSort(event.target.value as BankLearningSort);setPage(0)}}>{Object.entries(sortLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
   </div>
   {bulk&&<div className="notice wordbank-bulk">
    <label><input type="checkbox" checked={!!rows.length&&rows.every(row=>selection.includes(entryId(row)))} onChange={event=>togglePageSelection(event.target.checked)}/>选择本页</label>
    <button type="button" className="text-link" disabled={!selection.length||busy} onClick={()=>void removeSelected()}>移除{selection.length?(' '+selection.length+' 项'):''}</button>
    <button type="button" className="text-link" disabled={busy} onClick={()=>{setBulk(false);setSelection([])}}>取消</button>
   </div>}
   <ul className="wordbank-list" aria-busy={learning.isFetching}>
    {rows.map(row=><li key={entryId(row)}>
     {bulk&&<input type="checkbox" className="wordbank-check" aria-label={'选择 '+row.text+(metadata?.sense_mode?' '+row.meaning:'')} checked={selection.includes(entryId(row))} onChange={event=>setSelection(current=>event.target.checked?[...current,entryId(row)]:current.filter(word=>word!==entryId(row)))}/>}
     <button type="button" className="wordbank-row" aria-haspopup="dialog" onClick={()=>openDetail(row.text,metadata?.sense_mode?row.meaning:undefined)}>
      <span className="wordbank-main"><strong lang="en">{row.text}</strong>{row.meaning&&<small>{row.meaning}</small>}</span>
      <span className="wordbank-row-state">{linkMode?<span className="wordbank-badge">{row.link_count?row.link_count+' 项用法':'添加用法'}</span>:
      row.status&&<span data-status={row.status} className="wordbank-badge">{statusLabels[row.status]}</span>}{row.saved_count>0&&<small>{row.saved_count} 条问答</small>}</span>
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
     {!linkMode&&word&&id&&<button type="button" className="wordbank-mark" aria-pressed={word.mastered} aria-label={word.mastered?'取消标熟':'标为已熟'} disabled={toggleMastered.isPending} onClick={()=>toggleMastered.mutate({bankId:id,text:word.text,marked:!word.mastered})}><Icon name="bookmark"/>{word.mastered?'已标熟':'标熟'}</button>}
    </div>
    <ErrorBox error={detail.error||toggleMastered.error}/>
    {detail.isPending&&<p className="small muted" role="status">正在读取关联问答…</p>}
    {word?.meaning_choices&&<div className="wordbank-menu"><p>要查看哪个词义？</p>
      {word.meaning_choices.map(m=><button key={m} onClick={()=>openDetail(focusedWord,m)}>{m}</button>)}</div>}
    {word&&!word.meaning_choices&&<>
     {linkMode&&word.id&&word.sense_id!==null&&<UsageList key={word.id+status+word.meaning} scope={{word_id:word.id,...(word.sense_id?{sense_id:word.sense_id}:{}),...(linkStatus?{status:linkStatus}:{})}}/>}
     {linkMode&&id===UNASSIGNED&&!metadata?.sense_mode&&<a className="text-link" href={'#manual/word/'+encodeURIComponent(word.text)}>添加用法</a>}
     <div className="wordbank-answer-count"><h2>场景问答</h2><small>{word.saved_count} 条</small></div>
     {id&&<LinkedAnswers data={word} bankId={id}/>}
     {answerPages>1&&word.expressions.length<word.saved_count&&<div className="bank-pagination" aria-label="场景问答分页">
      <button type="button" disabled={!answerPage} onClick={()=>setAnswerPage(answerPage-1)}>上一页</button>
      <span>{answerPage+1} / {answerPages}</span>
      <button type="button" disabled={answerPage>=answerPages-1} onClick={()=>setAnswerPage(answerPage+1)}>下一页</button>
     </div>}
     {(id!==UNASSIGNED||metadata?.sense_mode)&&<button type="button" className={word.expressions.length?'secondary wordbank-start':'primary wordbank-start'} onClick={createPractice}><Icon name="plus"/>{linkMode?(word.link_count?"再找一个场景":"添加用法"):"用这个词练习"}</button>}
     {metadata?.builtin===false&&id!==UNASSIGNED&&<button type="button" className="text-link wordbank-edit" onClick={()=>openWord(word)}><Icon name="edit"/>编辑词条</button>}
    </>}
   </>}
   {sheet==='add-bank'&&<div className="wordbank-menu">
    <button type="button" onClick={()=>openName('new')}><Icon name="plus"/>新建词库</button>
    <button type="button" onClick={openImport}><Icon name="book"/>导入词库</button>
   </div>}
   {sheet==='manage'&&<div className="wordbank-menu">
    {metadata?.builtin?<button type="button" disabled={!canManage} onClick={()=>openName('new')}><Icon name="edit"/>复制后编辑</button>:<>
     <button type="button" disabled={!canManage} onClick={()=>openWord()}><Icon name="plus"/>添加词汇</button>
     <button type="button" disabled={!canManage} onClick={openImport}><Icon name="book"/>导入词汇</button>
     <button type="button" disabled={!canManage} onClick={()=>openName('rename')}><Icon name="edit"/>重命名</button>
     <button type="button" disabled={!metadata?.word_count} onClick={()=>{setBulk(true);close()}}>批量移除</button>
    </>}
    <button type="button" disabled={!canManage||bank.isFetching} onClick={()=>void download()}>导出词库</button>
   </div>}
   {operationRequired&&bank.isLoading&&<p className="small muted" role="status">正在读取词库…</p>}
   {operationRequired&&<ErrorBox error={bank.error}/>}
   {isForm&&<WordBankForm id={id} operations={operations}/>}
  </BankSheet>}
 </div>;
}
