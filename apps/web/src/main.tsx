import {ExpressionDetail} from './ExpressionDetail';
import {AuthGate,AccountManagement,PasswordSettings} from './Auth';
import {useAccount,useAccountStorage} from './account-context';
import {WordBanks} from './WordBanks';
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, request, sourceNames } from './api';
import type { Expression, Job, Source } from './api';
import { blankForm, formFromExpression, parseForm, supportForForm } from './editor';
import type { Form } from './editor';
import './styles.css';
import './theme-blue.css';
import './mobile-layout.css';
import { Creation } from './Creation';
import {BatchImport} from './BatchImport';
import {SceneManager,scenePaths} from './SceneManager';
import {TagManager} from './TagManager';
import {Icon} from './Icon';
import type {IconName} from './Icon';
import {ErrorBox,PageTitle,Empty,ExpressionCard} from './UI';
import {StudyHome} from './home/StudyHome';
const Library=React.lazy(()=>import('./Library').then(m=>({default:m.Library})));
import {IntentFeatures} from './intent/features';
const ContentManagement=React.lazy(()=>import('./ContentManagement').then(m=>({default:m.ContentManagement})));
const IntentLibrary=React.lazy(()=>import('./intent/IntentLibrary').then(m=>({default:m.IntentLibrary})));
const Settings=React.lazy(()=>import('./Settings').then(m=>({default:m.Settings})));
import {WordPractice} from './WordPractice';

import {TrainingEnabled} from './review/VisibleTarget';
import {GroupsEnabled} from './review/groups';
import {UsageList} from './links/UsageList';
import {LinkMode} from './links/usage';
import {LinkConfirm,withConfirmedLinks} from './links/LinkConfirm';
import type {Choice} from './links/LinkConfirm';

const LearningSession=React.lazy(async()=>({default:(await import('./learning/LearningSession')).LearningSession}));
const ServiceSettings=React.lazy(async()=>({default:(await import('./ServiceSettings')).ServiceSettings}));
const Training=React.lazy(async()=>({default:(await import('./Training')).Training}));
const GroupView=React.lazy(async()=>({default:(await import('./review/GroupView')).GroupView}));
const LinkPractice=React.lazy(async()=>({default:(await import('./review/LinkPractice')).LinkPractice}));
const client=new QueryClient({defaultOptions:{queries:{retry:1,refetchOnWindowFocus:false},mutations:{retry:false}}});
function go(path:string){window.location.hash=path}
function useRoute(){const [route,setRoute]=useState(location.hash.slice(1)||'home');useEffect(()=>{const update=()=>setRoute(location.hash.slice(1)||'home');window.addEventListener('hashchange',update);return()=>window.removeEventListener('hashchange',update)},[]);return route}
export function LegacyLibrary({tab,filterId}:{tab:string;filterId?:string}) {
  const [search,setSearch]=useState(''),[offset,setOffset]=useState(0);
  const [sort,setSort]=useState('newest'),[wordOffset,setWordOffset]=useState(0),[scenePath,setScenePath]=useState('');
  const [tagId,setTagId]=useState(''),[sceneFilter,setSceneFilter]=useState('');
  const tags=useQuery({queryKey:['tags'],queryFn:api.tags});
  const names=useQuery({queryKey:['names','scenes'],queryFn:()=>api.names('scenes'),enabled:true});
  const words=useQuery({queryKey:['words',sort,wordOffset],queryFn:()=>api.words(sort,wordOffset),enabled:tab==='words'&&!filterId});
  const list=useQuery({queryKey:['expressions',search,tab,filterId,offset,scenePath,tagId,sceneFilter],queryFn:()=>api.list(search,tab==='scenes'?filterId:undefined,tab==='words'?filterId:undefined,offset,scenePath||sceneFilter,tagId),enabled:tab==='expressions'||!!filterId||!!scenePath||!!tagId||!!sceneFilter});
  const showMaterials=tab==='expressions'||!!filterId||!!scenePath||!!tagId||!!sceneFilter;
  const sceneNames=names.data?.items??[];
  const children=[...new Set(sceneNames.flatMap(item=>{
    const path=item.name||'';
    if(scenePath&&!path.startsWith(scenePath+' / '))return [];
    const rest=scenePath?path.slice(scenePath.length+3):path;
    return rest?[rest.split(' / ')[0]]:[];
  }))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
  const choosePath=(path:string)=>{setScenePath(path);setSearch('');setOffset(0)};
  return <>
    <PageTitle title={tab==='expressions'?'我的表达':'学习总览'} description="按词组和场景，找到同一份个人表达。" action={<a className="primary button" href="#new/custom"><Icon name="plus"/>添加材料</a>}/>
    <nav className="tabs" aria-label="学习总览视图">{[['expressions','全部表达','book'],['words','词汇 / 词组','words'],['scenes','场景','folder'],['tags','表达标签','tag']].map(([key,label,icon])=><a key={key} href={`#library/${key}`} className={tab===key?'active':''}><Icon name={icon as IconName}/>{label}</a>)}</nav>
    <div className="library-combined-filters">
      {tab!=='scenes'&&<label><span className="icon-label"><Icon name="folder"/>场景分类</span><select aria-label="筛选场景分类" value={sceneFilter} onChange={e=>{setSceneFilter(e.target.value);setOffset(0)}}><option value="">全部场景</option>{scenePaths(sceneNames.map(n=>n.name||'')).map(path=><option key={path} value={path}>{path}</option>)}</select></label>}
      <label><span className="icon-label"><Icon name="tag"/>表达标签</span><select aria-label="筛选表达标签" value={tagId} onChange={e=>{setTagId(e.target.value);setOffset(0)}}><option value="">全部标签</option>{tags.data?.items.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
      {(tagId||sceneFilter)&&<button className="text-link" onClick={()=>{setTagId('');setSceneFilter('');setOffset(0)}}>清除筛选</button>}
    </div>
    <ErrorBox error={tags.error}/>
    {tab==='tags'&&<TagManager items={tags.data?.items||[]} onSelect={id=>{setTagId(id);setOffset(0)}}/>}
    {tab==='words'&&!filterId&&<>
      <div className="library-tools"><label><Icon name="sort"/>排序 <select aria-label="词汇排序" value={sort} onChange={e=>{setSort(e.target.value);setWordOffset(0)}}><option value="newest">时间 · 最新在前</option><option value="oldest">时间 · 最早在前</option><option value="az">首字母 · A–Z</option><option value="za">首字母 · Z–A</option></select></label><span className="small muted">每页 20 项</span></div>
      <ErrorBox error={words.error}/>
      {words.isPending?<p>正在读取……</p>:words.data?.items.length?<><div className="named-list">{words.data.items.map(n=><a key={n.id} href={`#library/words/${n.id}`}><strong>{n.text}</strong><span>{n.expression_count} 份表达</span></a>)}</div><div className="pagination"><button disabled={!wordOffset} onClick={()=>setWordOffset(Math.max(0,wordOffset-20))}>上一页</button><span>第 {wordOffset/20+1} / {Math.max(1,Math.ceil(words.data.total/20))} 页</span><button disabled={wordOffset+20>=words.data.total} onClick={()=>setWordOffset(wordOffset+20)}>下一页</button></div></>:!words.error?<Empty title="还没有关联词组"><p>给材料添加词组后，会自动出现在这里。</p></Empty>:null}
      <p className="footnote">时间按该词汇最早关联材料的创建时间排序。</p>
    </>}
    {tab==='scenes'&&!filterId&&<>
      <nav className="scene-breadcrumb" aria-label="场景层级"><button onClick={()=>choosePath('')}>全部场景</button>{scenePath.split(' / ').filter(Boolean).map((part,i,parts)=><React.Fragment key={i}><span>›</span><button onClick={()=>choosePath(parts.slice(0,i+1).join(' / '))}>{part}</button></React.Fragment>)}</nav>
      <SceneManager paths={scenePaths(sceneNames.map(s=>s.name||''))} version={names.data?.version} current={scenePath} onChanged={choosePath}/>
      <ErrorBox error={names.error}/>
      {!!children.length&&<div className="named-list scene-folders">{children.map(name=><button key={name} onClick={()=>choosePath(scenePath?scenePath+' / '+name:name)}><strong className="icon-label"><Icon name="folder"/>{name}</strong><span>进入 ›</span></button>)}</div>}
      {names.isPending?<p>正在读取……</p>:!sceneNames.length&&!names.error?<Empty title="还没有场景标签"><p>点击新增分类，从一级场景开始，再逐级添加下级分类。</p></Empty>:null}
      <p className="footnote">逐级查看场景；当前分类包含下级场景的表达。进入分类后可直接重命名或调整上级，最多两层。</p>
      {!!scenePath&&<h2 className="section-heading">此场景及下级的表达</h2>}
    </>}
    {showMaterials&&<>
      <div className="search-row icon-search"><Icon name="search"/><input type="search" aria-label="搜索材料" placeholder="搜索标题、正文、词组或场景" value={search} onChange={e=>{setSearch(e.target.value);setOffset(0)}}/></div>
      {filterId&&<div className="row filter-note"><strong>{tab==='scenes'?sceneNames.find(n=>n.id===filterId)?.name||'场景材料':'关联词组的材料'}</strong><a href={`#library/${tab}`}>返回全部</a></div>}
      <ErrorBox error={list.error}/>
      {list.isPending?<p className="muted">正在读取……</p>:list.data?.items.length?<div className="material-grid">{list.data.items.map(e=><ExpressionCard key={e.id} expression={e}/>)}</div>:!list.error?<Empty title="没有匹配的材料"><p>可以调整搜索，或添加一份新材料。</p></Empty>:null}
      {(list.data?.total??0)>100&&<div className="pagination"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-100))}>上一页</button><span>{offset+1}–{Math.min(offset+100,list.data!.total)}</span><button disabled={offset+100>=(list.data?.total??0)} onClick={()=>setOffset(offset+100)}>下一页</button></div>}
    </>}
  </>;
}

function LearningCues({support}:{support:Expression['learning_support']}){if(!support)return null;return <section className="panel learning-cues"><h3>练习提示</h3><p className="english">{support.question_en}</p><h4>中文提纲</h4><ul>{support.outline_zh.map((x,i)=><li key={i}>{x}</li>)}</ul><h4>英文关键词</h4><p>{support.keywords_en.join(' · ')}</p><h4>表达分块</h4>{support.chunks.map((x,i)=><p key={i}><strong>{x.text}</strong><span className="muted"> · {x.meaning_zh}</span></p>)}{!!support.target_usages.length&&<><h4>目标词的实际用法</h4>{support.target_usages.map((x,i)=><p key={i}>{x.word}：<span className="english">{x.quote}</span></p>)}</>}</section>}
function DraftEditor({id,source}:{id?:string;source:Source}){const query=useQuery({queryKey:['expression',id],queryFn:()=>api.read(id!),enabled:!!id});if(id&&query.isPending)return <p>正在读取材料……</p>;if(id&&query.error)return <ErrorBox error={query.error}/>;return <EditorForm existing={query.data} source={source}/>}
function EditorForm({existing,source,initialForm,draftId,onBack,onSaved,notes}:{existing?:Expression;source:Source;initialForm?:Form;draftId?:string;onBack?:()=>void;onSaved?:()=>void;notes?:React.ReactNode}){const localStorage=useAccountStorage();const cache=useQueryClient();const draftKey=`ownwords:draft:${existing?.id||draftId||source}`;const initial=()=>{try{const saved=JSON.parse(localStorage.getItem(draftKey)||'null');if(saved&&saved.form&&saved.clientId&&(!existing||saved.revision===existing.revision))return saved}catch{/* A corrupt draft must not stop the app. */}return {form:existing?formFromExpression(existing):initialForm||blankForm(source),clientId:crypto.randomUUID()}};const [initialDraft]=useState(initial);const [form,setForm]=useState<Form>(initialDraft.form);
 const linkMode=React.useContext(LinkMode);
 const [choices,setChoices]=useState<Choice[]>(initialDraft.choices||[]);
 const [newScene,setNewScene]=useState('');const [error,setError]=useState<unknown>(null);const [draftNote,setDraftNote]=useState('');const savedRef=useRef(false),startAfterSave=useRef(false);useEffect(()=>{if(savedRef.current)return;try{localStorage.setItem(draftKey,JSON.stringify({form,choices,clientId:initialDraft.clientId,revision:existing?.revision}));setDraftNote('输入草稿已保留在此浏览器；点击保存后才写入数据库。')}catch{setDraftNote('浏览器无法保留草稿，请及时保存材料。')}},[form,choices,draftKey,initialDraft.clientId,existing?.revision]);const mutate=useMutation({mutationFn:(materialOnly:boolean)=>{
  if(choices.length&&!materialOnly&&!linkMode)throw new Error('暂时无法确认用法，请仅保存表达或稍后重试。');
  const input=materialOnly?parseForm(form):withConfirmedLinks(form,choices,existing);
  return api.save(input,initialDraft.clientId,existing);
 },onSuccess:async result=>{savedRef.current=true;try{localStorage.removeItem(draftKey)}catch{}onSaved?.();await cache.invalidateQueries();go(`${startAfterSave.current?'train':'expression'}/${result.id}`)},onError:setError});const update=<K extends keyof Form>(key:K,value:Form[K])=>setForm(f=>({...f,[key]:value}));const toggleScene=(name:string)=>update('scenes',form.scenes.includes(name)?form.scenes.filter(s=>s!==name):[...form.scenes,name]);const sceneChoices=[...new Set(['求职面试','工作会议','留学交流',...form.scenes])];return <><PageTitle onBack={onBack} backHref={existing?'#expression/'+existing.id:'#home'} backLabel={onBack?'返回补充内容':existing?'返回表达详情':'返回首页'} title={existing?'编辑我的表达':initialForm&&onBack?'确认表达':sourceNames[source]} description={existing?'正文、中文对照和标签会一起保存。':initialForm&&onBack?'检查 AI 整理的英文、中文对照和事实，标签可直接增删。':'手动录入自己的中英材料。'}/>{notes}<form onSubmit={e=>{
  e.preventDefault();
  const materialOnly=(e.nativeEvent as SubmitEvent).submitter?.dataset.action==='material';
  startAfterSave.current=!linkMode&&!materialOnly;
  setError(null);
  mutate.mutate(materialOnly);
 }}><div className="editor-columns"><div className="paper"><label htmlFor="title">材料标题</label><input id="title" required maxLength={120} value={form.title} onChange={e=>update('title',e.target.value)} placeholder="例如：介绍我的项目经历"/><label htmlFor="memory-anchor">记忆锚点（可选）</label><textarea id="memory-anchor" rows={2} maxLength={300} value={form.memory_anchor||''} onChange={e=>update('memory_anchor',e.target.value)}/><label htmlFor="task">表达任务（可选）</label><input id="task" maxLength={300} value={form.task} onChange={e=>update('task',e.target.value)} placeholder="例如：在面试中说明我的个人贡献"/><div className="row field-heading"><label htmlFor="original">原始材料</label><span className={Array.from(form.original_text).length>5000?'error-text small':'muted small'}>{Array.from(form.original_text).length} / 5000</span></div><textarea id="original" rows={4} value={form.original_text} onChange={e=>update('original_text',e.target.value)} placeholder="保留自己的经历、已有英文稿或中英混合内容。"/><div className="section-heading compact"><h2>中英文练习材料</h2><span className="small muted">一行对应一句，空行忽略</span></div><label htmlFor="english">英文表达</label><textarea id="english" className="english-input" rows={5} required value={form.en} onChange={e=>update('en',e.target.value)} placeholder={'I am a product manager.\nI focus on AI applications.'}/><label htmlFor="chinese">中文对照</label><textarea id="chinese" rows={4} required value={form.zh} onChange={e=>update('zh',e.target.value)} placeholder={'我是一名产品经理。\n我专注于 AI 应用。'}/><p className="muted small">按换行保存对照单位，一行对应一句。修改中英正文会清除原有练习提示，避免提示与句子错配。</p></div><aside className="detail-aside"><div className="panel"><h3>常用场景标签</h3><p className="muted small">AI 推荐的标签可以增删，保存时一起生效。用 / 分隔场景层级，最多两层。</p><div className="tags">{sceneChoices.map(name=><button type="button" key={name} className={'tag toggle '+(form.scenes.includes(name)?'selected':'')} aria-pressed={form.scenes.includes(name)} onClick={()=>toggleScene(name)}>{name}</button>)}</div><div className="input-action"><input aria-label="添加自定义场景" value={newScene} maxLength={40} onChange={e=>setNewScene(e.target.value)} placeholder="工作 / 项目讨论"/><button className="secondary" type="button" onClick={()=>{const tag=newScene.trim();if(tag){if(!form.scenes.includes(tag))update('scenes',[...form.scenes,tag]);setNewScene('')}}}>添加</button></div><label htmlFor="expression-tags">表达标签</label><textarea id="expression-tags" rows={2} value={form.tags||''} onChange={e=>update('tags',e.target.value)} placeholder="主动担责，解释原因，推进协作"/><p className="small muted">AI 推荐、可修改；逗号或换行分隔，最多10个，每个30字符。标签可跨场景使用。</p><label htmlFor="words">关联词汇 / 词组</label><textarea id="words" rows={3} value={form.words} onChange={e=>update('words',e.target.value)} placeholder="take ownership，work with"/><p className="small muted">逗号或换行分隔，短语内部保留空格。</p></div>{linkMode&&<div className="panel">
 <LinkConfirm form={form} choices={choices} meaning="" disabled={mutate.isPending} onChange={setChoices}/>
 </div>}<LearningCues support={supportForForm(form)}/><div className="notice"><strong>保存到本地数据库</strong><p>同一份表达可在不同场景和词组下找到。原文和中英对照一起保存。</p></div></aside></div><div className="save-bar"><div><ErrorBox error={error}/><p className="small muted">{draftNote}</p></div><div className="creation-actions"><button className="secondary" type={linkMode&&choices.length?'button':'submit'} data-action="material" disabled={mutate.isPending}
    onClick={e=>{
     if(e.currentTarget.type==='button'&&e.currentTarget.form?.reportValidity()){
      startAfterSave.current=false;
      setError(null);
      mutate.mutate(true);
     }
    }}>{linkMode?'仅保存表达':'只保存，稍后练习'}</button><button className="primary" type="submit" disabled={mutate.isPending||(linkMode&&!choices.length)}>{mutate.isPending?'正在保存……':linkMode?'确认用法并保存':'保存并复习'}</button></div></div></form></>}
function Diagnostics(){const sessionStorage=useAccountStorage('session');const system=useQuery({queryKey:['system'],queryFn:api.system,refetchInterval:5000});const [audio,setAudio]=useState<Blob|null>(null),[filename,setFilename]=useState('recording'),[url,setUrl]=useState(''),[recording,setRecording]=useState(false),[error,setError]=useState<unknown>(null),[format,setFormat]=useState(''),[seconds,setSeconds]=useState(0),[uploadMs,setUploadMs]=useState<number|null>(null);const [jobId,setJobId]=useState(()=>{try{return sessionStorage.getItem('ownwords:last-job')||''}catch{return ''}});const mediaRef=useRef<MediaRecorder|null>(null),streamRef=useRef<MediaStream|null>(null),mounted=useRef(true);const secure=window.isSecureContext;const canRecord=secure&&!!navigator.mediaDevices?.getUserMedia&&typeof MediaRecorder!=='undefined';useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;if(mediaRef.current?.state==='recording')mediaRef.current.stop();streamRef.current?.getTracks().forEach(t=>t.stop())}},[]);useEffect(()=>{if(!audio){setUrl('');return}const objectUrl=URL.createObjectURL(audio);setUrl(objectUrl);return()=>URL.revokeObjectURL(objectUrl)},[audio]);useEffect(()=>{if(!recording)return;const timer=setInterval(()=>setSeconds(x=>x+1),1000);return()=>clearInterval(timer)},[recording]);useEffect(()=>{const stop=()=>{if(mediaRef.current?.state==='recording')mediaRef.current.stop()};const hidden=()=>{if(document.visibilityState==='hidden')stop()};document.addEventListener('visibilitychange',hidden);window.addEventListener('pagehide',stop);return()=>{document.removeEventListener('visibilitychange',hidden);window.removeEventListener('pagehide',stop)}},[]);const job=useQuery({queryKey:['job',jobId],queryFn:()=>request<Job>(`/api/v1/jobs/${encodeURIComponent(jobId)}`),enabled:!!jobId,retry:false,refetchInterval:query=>{const data=query.state.data;return query.state.error||data?.status==='succeeded'||data?.status==='failed'?false:1000}});const upload=useMutation({mutationFn:async()=>{if(!audio)throw new Error('先录音或选择音频。');if(audio.size>24*1024*1024)throw new Error('音频不能超过 24 MB。');const started=performance.now();const form=new FormData();form.append('audio',audio,filename);const result=await request<{job_id:string}>('/api/v1/transcriptions',{method:'POST',body:form});setUploadMs(Math.round(performance.now()-started));return result},onSuccess:result=>{setJobId(result.job_id);try{sessionStorage.setItem('ownwords:last-job',result.job_id)}catch{}},onError:setError});async function startRecording(){setError(null);setSeconds(0);setAudio(null);let stream:MediaStream|null=null;try{stream=await navigator.mediaDevices.getUserMedia({audio:true});if(!mounted.current){stream.getTracks().forEach(t=>t.stop());return}streamRef.current=stream;const supported=['audio/webm;codecs=opus','audio/mp4','audio/webm','audio/ogg;codecs=opus'].find(type=>MediaRecorder.isTypeSupported(type));const recorder=new MediaRecorder(stream,supported?{mimeType:supported}:undefined);mediaRef.current=recorder;const chunks:Blob[]=[];recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};recorder.onstop=()=>{stream?.getTracks().forEach(t=>t.stop());if(!mounted.current)return;const blob=new Blob(chunks,{type:recorder.mimeType||supported||'application/octet-stream'});setAudio(blob);setFilename('recording.'+(blob.type.includes('mp4')?'m4a':blob.type.includes('ogg')?'ogg':'webm'));setFormat(blob.type);setRecording(false)};recorder.onerror=()=>{stream?.getTracks().forEach(t=>t.stop());if(mounted.current){setRecording(false);setError(new Error('录音出现错误，请重新录制。'))}};if(document.visibilityState==='hidden')throw new Error('请回到页面后开始录音。');stream.getTracks().forEach(track=>track.addEventListener('ended',()=>{if(recorder.state==='recording')recorder.stop()},{once:true}));recorder.start(1000);setFormat(recorder.mimeType);setRecording(true)}catch(exc){stream?.getTracks().forEach(t=>t.stop());setRecording(false);setError(new Error(exc instanceof DOMException&&exc.name==='NotAllowedError'?'麦克风权限未获准，请在浏览器设置中检查；也可以选择音频文件。':'无法启动录音，请检查麦克风和浏览器。'))}}return <><PageTitle title="录音与转写验证" backHref="#settings" backLabel="返回设置" description="M0 技术验证，不产生训练成绩，也不会自动发送音频。"/><div className="diagnostic-grid"><section className="paper"><h2>设备与服务</h2><dl className="status-list"><div><dt>访问环境</dt><dd>{secure?'安全上下文':'非安全上下文，录音不可用'}</dd></div><div><dt>浏览器录音</dt><dd>{canRecord?'接口可用，实际权限待录音时验证':'当前环境不支持'}</dd></div><div><dt>转写配置</dt><dd>{system.data?system.data.transcription.configured?'已配置':'待配置 API':'正在检查'}</dd></div><div><dt>任务执行器</dt><dd>{system.data?.transcription.worker_running?'运行中':'未检测到'}</dd></div></dl><ErrorBox error={system.error}/><p className="muted small">手机访问本地电脑需可信 HTTPS。电脑 localhost 可录音，不代表普通局域网 HTTP 能在手机上录音。</p><div className="notice"><strong>尚未配置 API 时</strong><p>可以录音和回放。可配置本地 whisper.cpp 或云端 API，重启后进行真实转写验证。</p></div></section><section className="paper"><h2>录音与回放</h2><p className="muted">建议先录 5～15 秒单句，再试 30～60 秒段落。</p><div className="record-area"><span className={'record-indicator '+(recording?'recording':'')}></span><strong>{recording?`录音中 · ${seconds} 秒`:audio?'录音已就绪':'尚未录音'}</strong>{recording?<button className="primary" onClick={()=>mediaRef.current?.stop()}>结束录音</button>:<button className="primary" disabled={!canRecord} onClick={startRecording}>开始录音</button>}</div><label className="file-picker">或选择已有音频<input type="file" accept="audio/*,.webm,.m4a,.mp4,.wav,.mp3,.ogg,.flac" disabled={recording||upload.isPending} onChange={e=>{const file=e.target.files?.[0];if(!file)return;setError(null);setAudio(file);setFilename(file.name);setFormat(file.type||'由服务端识别')}}/></label>{audio&&<><audio controls src={url} aria-label="音频回放"/><p className="small muted">{format} · {(audio.size/1024).toFixed(1)} KB</p></>}<ErrorBox error={error}/><button className="secondary full" disabled={!audio||recording||upload.isPending||!system.data?.transcription.configured||!system.data.transcription.worker_running} onClick={()=>{setError(null);upload.mutate()}}>{upload.isPending?'正在上传……':system.data?.transcription.provider==='local'?'提交本地转写':'上传并请求云端转写'}</button><p className="footnote">仅点击此按钮才会将音频发送至配置的服务。录音文件会保存在本地 data/audio 供验证。</p></section></div>{jobId&&<section className="paper result-panel"><div className="section-heading compact"><h2>转写任务</h2><span className="tag">{job.isError?'读取失败':job.data?.status==='succeeded'?'完成':job.data?.status==='failed'?'失败':job.data?.status==='running'?'转写中':'已排队'}</span></div><ErrorBox error={job.error}/>{job.data?.status==='succeeded'?<><p className="transcript english">{job.data.text}</p><div className="tags"><span className="tag quiet">上传请求 {uploadMs??'—'} ms</span><span className="tag quiet">服务处理 {job.data.elapsed_ms??'—'} ms</span></div><p className="footnote">这是真实服务返回，不是准确率或口语评分；请回听核对漏词与误补词。</p></>:job.data?.status==='failed'?<ErrorBox error={new Error(job.data.error_message)}/>:<p className="muted">任务状态保存在数据库。若执行器未运行，请重启应用后核对，不会自动重复发送失败请求。</p>}</section>}<div className="notice"><strong>M0 仍需真实验证</strong><p>本机录音、云端效果、手机 HTTPS 与真机权限需要逐项测试。当前没有任何模拟转写被计为通过。</p></div></>}
const navigation: {section:string;path:string;label:string;icon:IconName}[]=[
 {section:'home',path:'home',label:'首页',icon:'home'},
 {section:'wordbanks',path:'wordbanks',label:'词库',icon:'book'},
 {section:'library',path:'library/scenes',label:'表达库',icon:'talk'},
 {section:'settings',path:'settings',label:'设置',icon:'settings'},
];

function Redirect({to}:{to:string}){
 useEffect(()=>{window.location.replace('#'+to)},[to]);
 return null;
}

function LegacyWordLink({id}:{id:string}){
 const word=useQuery({queryKey:['word',id],queryFn:()=>api.collectedWord(id)});
 if(word.data){
  const bank=word.data.learning_bank_id||word.data.banks[0]?.id||'unassigned';
  return <Redirect to={'wordbanks/'+bank+'/'+encodeURIComponent(word.data.text)}/>;
 }
 if(word.error)return <Redirect to="wordbanks"/>;
 return <><PageTitle title="词条详情" backHref="#wordbanks" backLabel="返回词库"/><p className="muted">正在读取词汇…</p></>;
}

function decodedWord(value?:string){
 if(!value)return undefined;
 try{return decodeURIComponent(value)}catch{return value}
}

function App(){
 const account=useAccount();
 const route=useRoute(),[section,sub,id,arg,word]=route.split('/');
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const caps=system.data?.capabilities;
 const v32=!!caps?.scene_library_v32;
 const features={confirm:v32&&!!caps?.intent_confirmation,assist:v32&&!!caps?.intent_assist,practice:v32&&!!caps?.intent_practice};
 useLayoutEffect(()=>{window.scrollTo(0,0)},[route]);
 let screen:React.ReactNode;
 switch(section){
  case 'home':
   screen=system.isPending?<p role="status">正在读取学习进度…</p>:<StudyHome/>;
   break;
  case 'wordbanks':
   screen=<WordBanks key={route} id={sub} initialWord={decodedWord(id)}/>;
   break;
  case 'settings':
   if(sub==='wordbanks')screen=<Redirect to={id?'wordbanks/'+id:'wordbanks'}/>;
   else if(sub==='content')screen=system.isPending?<p role="status">正在读取设置…</p>:v32?
    <React.Suspense fallback={<p>正在读取内容…</p>}><ContentManagement view={id} tag={decodedWord(arg)}/></React.Suspense>:<Redirect to="settings"/>;
   else if(sub==='services')screen=!account.enabled||account.user?.is_admin?<React.Suspense fallback={<p>正在读取服务设置…</p>}><ServiceSettings/></React.Suspense>:<><PageTitle title="AI 与语音服务" backHref="#settings" backLabel="返回设置"/><Empty title="公共服务由管理员配置"/></>;
   else if((sub==='paused'||sub==='archived')&&system.data?.capabilities?.review_groups)
    screen=<><PageTitle title={sub==='paused'?'已暂停的用法':'已归档的用法'} backHref="#settings" backLabel="返回设置"/>
     <UsageList key={sub} scope={{status:sub}}/></>;
   else if(sub==='accounts')screen=<AccountManagement/>;
   else if(sub==='password')screen=<PasswordSettings/>;
   else screen=<React.Suspense fallback={<p>正在读取设置…</p>}><Settings/></React.Suspense>;
   break;
  case 'library':
   if(sub==='words')screen=id?<LegacyWordLink key={id} id={id}/>:<Redirect to="wordbanks"/>;
   else if(system.isPending)screen=<p role="status">正在读取场景库…</p>;
   else if(v32&&sub==='scenes'&&id==='unclassified')
    screen=<React.Suspense fallback={<p>正在读取表达…</p>}><ContentManagement library/></React.Suspense>;
   else if(v32&&['scenes','category','scene','intent','saved'].includes(sub))
    screen=<React.Suspense fallback={<p>正在读取场景库…</p>}><IntentLibrary section={sub} id={decodedWord(id)} arg={arg}/></React.Suspense>;
   else if(v32&&['manage','expressions','tags'].includes(sub))screen=<Redirect to={sub==='tags'?'settings/content/tags':'settings/content'}/>;
   else if(['manage','expressions','tags'].includes(sub))screen=<React.Suspense fallback={<p>正在读取表达…</p>}><Library key={route} tab="scenes"/></React.Suspense>;
   else if(sub==='scenes')screen=<React.Suspense fallback={<p>正在读取表达…</p>}><Library key={route} tab="scenes" filterId={id} direct={arg==='direct'}/></React.Suspense>;
   else screen=<Redirect to="library/scenes"/>;
   break;
  case 'expression':
   if(sub)screen=<ExpressionDetail key={sub} id={sub} wordBankHref={id==='wordbank'&&arg&&word?'#wordbanks/'+arg+'/'+word:undefined}/>;
   break;
  case 'edit':
   if(sub)screen=<DraftEditor key={route} id={sub} source="custom"/>;
   break;
  case 'learn':
   screen=system.isPending?<p>正在读取学习进度…</p>:system.data?.capabilities?.learning_groups?
    <React.Suspense fallback={<p>正在准备学习…</p>}><LearningSession key={route} kind={sub} id={decodedWord(id)} arg={decodedWord(arg)}/></React.Suspense>:
    <p>新词学习暂未开放。<a href="#home">返回首页</a></p>;
   break;
  case 'review':
   screen=system.isPending?<p>正在读取本组…</p>:sub&&system.data?.capabilities?.review_groups?
    <React.Suspense fallback={<p>正在读取本组…</p>}><GroupView key={sub} id={sub} modern={!!system.data?.capabilities?.learning_groups}/></React.Suspense>:<p>分组复习暂未开放。</p>;
   break;
  case 'usage':
   screen=system.isPending?<p>正在读取练习…</p>:sub&&system.data?.capabilities?.link_training
    ?<React.Suspense fallback={<p>正在读取练习…</p>}><LinkPractice key={route} linkId={sub} exampleId={id} practiceId={arg}/></React.Suspense>:<p>用法练习暂未开放。</p>;
   break;
  case 'train':
   if(sub)screen=<React.Suspense fallback={<p>正在读取原句练习…</p>}><Training key={route} id={sub}/></React.Suspense>;
   break;
  case 'manual':
   screen={word:'word',scene:'scene'}[sub]&&id?
    <EditorForm key={route} source={sub==='scene'?'scene':'word'} draftId={route}
     initialForm={{...blankForm(sub==='scene'?'scene':'word'),...(sub==='scene'?{scenes:[decodedWord(id)||'']}:{words:decodedWord(id)||''})}}/>:
    <DraftEditor key={route} source={sub==='word'||sub==='scene'?sub:'custom'}/>;
   break;
  case 'legacy':
   if(sub==='word')screen=<Creation source="word" renderReview={(form,key,onBack,onSaved,notes)=><EditorForm source="word" initialForm={form} draftId={key} onBack={onBack} onSaved={onSaved} notes={notes}/>}/>;
   break;
  case 'new':
   if(sub==='word')screen=<WordPractice/>;
   else if(sub==='custom'&&id==='batch')screen=<BatchImport/>;
   else screen=<Creation key={route} initialScene={sub==='scene'?decodedWord(id):undefined} source={sub==='scene'?'scene':'custom'} renderReview={(form,key,onBack,onSaved,notes)=><EditorForm key={JSON.stringify(form)} source={form.source} initialForm={form} draftId={key} onBack={onBack} onSaved={onSaved} notes={notes}/>}/>;
   break;
  case 'diagnostics':
   screen=<Diagnostics/>;
   break;
 }
 const active=section==='learn'||section==='review'?'home':section==='diagnostics'?'settings':
  section==='expression'||section==='edit'?'library':
  section==='settings'&&sub==='wordbanks'||section==='library'&&sub==='words'?'wordbanks':section;
 const linkMode=!!system.data?.capabilities?.link_confirmation;
 const links=navigation.map(({section,path,label,icon})=><a key={path} href={'#'+path} className={active===section?'active':undefined}
  aria-current={active===section?'page':undefined}><span className="nav-icon"><Icon name={icon}/></span>{linkMode&&section==='wordbanks'?'语块库':v32&&section==='library'?'场景库':label}</a>);
 const fallback=<><PageTitle title="页面不存在" backHref="#home" backLabel="返回首页"/><Empty title="找不到这个页面"><a href="#home">返回首页</a></Empty></>;
 return <>
  <header className="app-header"><a href="#home" className="brand">有词 <span>· OwnWords</span></a>
   <span className="local-badge">{system.data?.mobile_network==='server'?'个人服务':system.data?.mobile_access?'连接电脑':'本地运行'}</span>
  </header>
  <div className="layout">
   <aside className="sidebar">{section!=='home'&&<p className="slogan">把自己的故事，<br/>练成自己的英文</p>}<nav aria-label="主导航">{links}</nav>
    <div className="sidebar-status"><span className="status-dot"/>{system.isError?'后端连接失败':system.data?(system.data.mobile_network==='server'?'服务器已连接':'本地数据服务已连接'):'正在连接服务'}</div>
   </aside>
   <main className="main-content" key={route}><LinkMode.Provider value={linkMode}><TrainingEnabled.Provider value={!!system.data?.capabilities?.link_training}><GroupsEnabled.Provider value={!!system.data?.capabilities?.review_groups}><IntentFeatures.Provider value={features}>{screen||fallback}</IntentFeatures.Provider></GroupsEnabled.Provider></TrainingEnabled.Provider></LinkMode.Provider></main>
  </div>
  <nav className="mobile-nav" aria-label="底部导航">{links}</nav>
 </>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><QueryClientProvider client={client}><AuthGate><App/></AuthGate></QueryClientProvider></React.StrictMode>);
