import {useStartReview} from './review-queue';
import {ChoiceSheet} from './ChoiceSheet';
import {LinkMode} from './links/usage';
import {useContext,useEffect,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from './api';
import {wordApi,useWordPreferences} from './word-api';
import {ErrorBox,PageTitle} from './UI';
import {Icon} from './Icon';
import {scenePaths} from './SceneManager';
import {StudyHome} from './home/StudyHome';
import {GroupsEnabled} from './review/groups';
import {NextReview} from './review/NextReview';
export function Home({reviewEnabled=false}:{reviewEnabled?:boolean}){
 return useContext(GroupsEnabled)?<StudyHome/>:<ClassicHome reviewEnabled={reviewEnabled}/>;
}
function ClassicHome({reviewEnabled}:{reviewEnabled:boolean}){
 const {preference,remember}=useWordPreferences();
 const review=useStartReview();
 const linkMode=useContext(LinkMode);
 const [reviewScene,setReviewScene]=useState(()=>preference('ownwords:review-scene')),[reviewSheet,setReviewSheet]=useState(false);

 const banks=useQuery({queryKey:['wordbanks'],queryFn:wordApi.banks});
 const [chosen,setChosen]=useState(()=>preference('ownwords:bank')),[scene,setScene]=useState(()=>preference('ownwords:word-scene')),[picked,setPicked]=useState('');
 const bankId=banks.data?.items.some(b=>b.id===chosen)?chosen:banks.data?.items[0]?.id||'';
 const [after,setAfter]=useState('');
 const bank=useQuery({queryKey:['bank',bankId,'compact',picked,after],queryFn:()=>wordApi.bank(bankId,after,picked),enabled:!!bankId});
 const scenes=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes')});
 const list=useQuery({queryKey:['expressions','home','preview'],queryFn:()=>api.previews('','',0,'','',2)});
 const [selecting,setSelecting]=useState(false),[search,setSearch]=useState(''),[limit,setLimit]=useState(20);
 const [needle,setNeedle]=useState('');
 useEffect(()=>{const timer=setTimeout(()=>setNeedle(search.trim()),180);return()=>clearTimeout(timer)},[search]);
 const picker=useQuery({queryKey:['bank-learning',bankId,'all','bank',needle,(limit/20)-1],
  queryFn:()=>wordApi.learning(bankId,'all','bank',needle,limit-20),enabled:selecting&&!!bankId});
 const matches=picker.data?.items||[];
 function swap(){if(next){setPicked('');setAfter(next.text)}}
 const [sheet,setSheet]=useState<'bank'|'scene'|null>(null);
 const paths=scenePaths(['工作 / 项目讨论','求职 / 行为面试','生活 / 日常交流',...(scenes.data?.items.map(s=>s.name||'')||[]),...(scene?[scene]:[])]);
 const next=bank.data?.words.find(w=>w.text===picked)||bank.data?.next_word;
 useEffect(()=>{if(bankId)remember('ownwords:bank',bankId)},[bankId]);
 function start(){if(!next)return;remember('ownwords:word-scene',scene);remember('ownwords:word-start',JSON.stringify({bankId,word:next.text,scene}));window.location.hash='new/word'}
 return <><PageTitle title="首页" mobileOnly/><div className="home-screen"><div className="home-greeting"><div><h2>从一个词，<br/>聊到自己的故事。</h2><p>把自己的故事，练成自己的英文</p></div><span className="home-greeting-symbol" aria-hidden="true"><svg viewBox="0 0 48 48" fill="none"><path d="M8 10h32v24H23L13 42v-8H8z" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round"/><path d="M16 19h16M16 26h10" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"/></svg></span></div>{reviewEnabled&&<NextReview/>}<section className="panel scene-review-entry"><div className="row"><h2>{linkMode?'原句练习':'复习'}</h2><button className="text-link" aria-label="选择复习场景" onClick={()=>setReviewSheet(true)}><Icon name="folder"/>{reviewScene||'全部场景'}⌄</button></div><ErrorBox error={review.error}/><button className="primary full" disabled={review.busy} onClick={()=>void review.start(reviewScene)}>{review.busy?'准备中…':linkMode?'按原句练习':'开始复习'}</button></section>{reviewSheet&&<ChoiceSheet title="选择复习场景" value={reviewScene} options={[{value:'',label:'全部场景'},...scenePaths((scenes.data?.items||[]).map(s=>s.name||'')).map(path=>({value:path,label:path,child:path.includes(' / '),description:path.includes(' / ')?undefined:'包含下级场景'}))]} onChoose={value=>{setReviewScene(value);remember('ownwords:review-scene',value)}} onClose={()=>setReviewSheet(false)}/>}<section className="word-home-panel"><h2 className="icon-label"><Icon name="words"/>词汇 / 词组练习</h2><div className="word-home-controls"><div><span className="home-choice-label">词库</span><button className="home-choice-trigger" aria-label="选择词库" aria-haspopup="dialog" onClick={()=>setSheet('bank')} disabled={!banks.data}><Icon name="book"/><span>{banks.data?.items.find(b=>b.id===bankId)?.name||'选择词库'}</span><span className="home-choice-chevron">⌄</span></button></div><div><span className="home-choice-label">场景 · 可不选</span><button className="home-choice-trigger" aria-label="选择场景" aria-haspopup="dialog" onClick={()=>setSheet('scene')}><Icon name="folder"/><span>{scene||'不限场景'}</span><span className="home-choice-chevron">⌄</span></button></div></div>{sheet&&<ChoiceSheet title={sheet==='bank'?'选择词库':'选择场景'} value={sheet==='bank'?bankId:scene} options={sheet==='bank'?(banks.data?.items.map(b=>({value:b.id,label:b.name,description:`${b.word_count} 词 · ${b.builtin?'预设词库':'我的词库'}`}))||[]):[{value:'',label:'不限场景'},...paths.map(p=>({value:p,label:p.includes(' / ')?p.split(' / ')[1]:p,description:p.includes(' / ')?p.split(' / ')[0]:undefined,child:p.includes(' / ')}))]} onChoose={v=>{if(sheet==='bank'){setChosen(v);setPicked('');setAfter('');setSelecting(false);setSearch('');setLimit(20)}else{setScene(v);remember('ownwords:word-scene',v)}}} onClose={()=>setSheet(null)}/>}<p className="small muted bank-description">{banks.data?.items.find(b=>b.id===bankId)?.description}</p><div className="home-word-preview"><div className="row"><span className="small muted">接下来</span><div className="home-word-actions"><button className="text-button" disabled={(bank.data?.word_count||0)<2} onClick={swap}><Icon name="refresh"/>换一个</button><button className="text-button" disabled={!bank.data?.words.length} aria-expanded={selecting} onClick={()=>{setSelecting(!selecting);setSearch('');setLimit(20)}}><Icon name="search"/>{selecting?'收起':'选词'}</button></div></div><strong className="home-word-text" aria-live="polite">{next?.text||(bank.data?'词库暂无词汇':'正在选词……')}</strong>{next&&<p className="home-word-meaning">{next.meaning}{next.saved_count>0&&<small className="tag">已有记忆</small>}</p>}</div>{selecting&&<section className="home-word-picker" aria-label="选择词汇"><input autoFocus aria-label="搜索单词或释义" placeholder="搜索单词或释义" value={search} onChange={e=>{setSearch(e.target.value);setLimit(20)}}/><div className="home-word-options">{matches.map(w=><button key={w.text} className={w.text===next?.text?'selected':''} onClick={()=>{setPicked(w.text);setSelecting(false)}}><span><strong>{w.text}</strong><small>{w.meaning}</small></span>{w.text===next?.text?<Icon name="check"/>:w.saved_count>0?<small>已有记忆</small>:null}</button>)}{!matches.length&&!picker.isPending&&!picker.error&&<p className="small muted">没有找到词汇</p>}<ErrorBox error={picker.error}/>{limit>20&&<button className="text-button" onClick={()=>setLimit(limit-20)}>上一页</button>}{(picker.data?.total||0)>limit&&<button className="text-button" onClick={()=>setLimit(limit+20)}>下一页</button>}</div></section>}<ErrorBox error={banks.error||bank.error}/><button className="primary full" disabled={!next} onClick={start}>聊聊这个词<Icon name="arrow"/></button><a className="text-link bank-manage-link" href="#wordbanks">管理 / 添加词库</a></section><div className="home-secondary"><a className="panel" href="#new/scene"><h2 className="icon-label"><Icon name="folder"/>场景练习</h2><p className="muted small">有要说的事？从场景聊起。</p></a><a className="panel" href="#new/custom"><h2 className="icon-label"><Icon name="plus"/>自定义材料</h2><p className="muted small">贴一段内容，整理后练习。</p></a></div><div className="section-heading"><h2>继续练自己的表达</h2><a href="#library/scenes">查看表达库</a></div><ErrorBox error={list.error}/><div className="home-recent">{list.data?.items.map(e=><a key={e.id} href={'#train/'+e.id}><strong>{e.title}</strong><small>{e.scenes.map(s=>s.name).join('、')||'未分类'}</small><span className="small muted">{e.sentences.length} 句</span></a>)}{list.data&&!list.data.items.length&&<p className="muted small">从一个词开始，保存第一份自己的表达。</p>}</div></div></>;
}
