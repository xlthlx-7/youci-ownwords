import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {request} from './api';
import {PageTitle,ErrorBox} from './UI';

interface ServiceView {base_url:string;model:string;has_api_key:boolean;timeout_seconds:number;configured:boolean}
export interface ServiceConfiguration {
 revision:string;source:'environment'|'settings';
 text:ServiceView & {json_mode:boolean};
 transcription:ServiceView & {provider:'local'|'cloud';local_available:boolean;preview_available:boolean};
}
interface ServiceDraft {base_url:string;model:string;api_key:string;clear_api_key:boolean;timeout_seconds:number}
export const servicesApi={
 read:()=>request<ServiceConfiguration>('/api/v1/service-settings'),
 save:(payload:unknown)=>request<ServiceConfiguration>('/api/v1/service-settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}),
 test:()=>request<{ok:boolean;message:string}>('/api/v1/service-settings/test-text',{method:'POST'}),
};
function initial(s:ServiceView):ServiceDraft{return {base_url:s.base_url,model:s.model,api_key:'',clear_api_key:false,timeout_seconds:s.timeout_seconds}}

function Credentials({kind,value,hasKey,onChange,disabled}:{kind:'text'|'stt';value:ServiceDraft;hasKey:boolean;onChange:(next:ServiceDraft)=>void;disabled:boolean}){
 const name=kind==='text'?'文本 AI':'云端转写';
 return <>
  <label className="field">API 根地址<input aria-label={`${name} API 根地址`} type="url" value={value.base_url} onChange={e=>onChange({...value,base_url:e.target.value})} placeholder="https://api.example.com/v1" disabled={disabled}/></label>
  <p className="service-field-note">填写 HTTPS 根地址，通常包含 /v1，不含具体接口后缀。更换地址时需重新填写密钥。</p>
  <label className="field">模型名称<input aria-label={`${name}模型名称`} value={value.model} onChange={e=>onChange({...value,model:e.target.value})} placeholder="填写服务商提供的模型 ID" disabled={disabled}/></label>
  <label className="field">API Key <span className="service-key-state">{hasKey?'已设置':'未设置'}</span><input aria-label={`${name} API Key`} type="password" autoComplete="new-password" spellCheck={false} value={value.api_key} onChange={e=>onChange({...value,api_key:e.target.value,clear_api_key:false})} placeholder={hasKey?'留空保留原密钥':'填写 API Key'} disabled={disabled||value.clear_api_key}/></label>
  {hasKey&&<label className="service-check"><input type="checkbox" checked={value.clear_api_key} disabled={disabled} onChange={e=>onChange({...value,clear_api_key:e.target.checked,api_key:''})}/>保存时清除{name}密钥</label>}
 </>;
}
function ServiceForm({config,onNotice}:{config:ServiceConfiguration;onNotice:(message:string)=>void}){
 const client=useQueryClient();
 const [text,setText]=useState(()=>initial(config.text));
 const [speech,setSpeech]=useState(()=>initial(config.transcription));
 const [provider,setProvider]=useState(config.transcription.provider);
 const [jsonMode,setJsonMode]=useState(config.text.json_mode);
 const [notice,setNotice]=useState('');
 const dirty=JSON.stringify([text,speech,provider,jsonMode])!==JSON.stringify([initial(config.text),initial(config.transcription),config.transcription.provider,config.text.json_mode]);
 const save=useMutation({mutationFn:()=>servicesApi.save({expected_revision:config.revision,
  text:{...text,api_key:text.api_key.trim()||null,json_mode:jsonMode},
  transcription:{...speech,api_key:speech.api_key.trim()||null,provider}}),
  onMutate:()=>{setNotice('');onNotice('');test.reset()},
  onSuccess:data=>{
   setText(initial(data.text));setSpeech(initial(data.transcription));setProvider(data.transcription.provider);setJsonMode(data.text.json_mode);
   client.setQueryData(['service-settings'],data);void client.invalidateQueries({queryKey:['system']});
   onNotice('配置已保存，新请求将使用最新设置。');
  },
 });
 const test=useMutation({mutationFn:servicesApi.test,onMutate:()=>{setNotice('');onNotice('')},onSuccess:data=>setNotice(data.message)});
 const busy=save.isPending||test.isPending;
 return <form className="service-form" onChange={()=>onNotice('')} onSubmit={e=>{e.preventDefault();save.mutate()}}>
  {config.source==='environment'&&<p className="notice">已沿用本机现有配置。保存后，可直接在这里管理服务。</p>}
  <section className="paper service-panel"><div className="row"><h2>文本 AI</h2><span className="tag quiet">{config.text.configured?'已配置':'未配置'}</span></div><p className="muted">用于推荐提问、生成表达和练习反馈。支持兼容 Chat Completions 的接口。</p>
   <Credentials kind="text" value={text} hasKey={config.text.has_api_key} onChange={setText} disabled={busy}/>
   <details className="service-advanced"><summary>高级选项</summary><label className="field">请求超时（秒）<input aria-label="文本 AI 请求超时" type="number" min="10" max="300" value={text.timeout_seconds} onChange={e=>setText({...text,timeout_seconds:Number(e.target.value)})} disabled={busy}/></label><label className="service-check"><input type="checkbox" checked={jsonMode} onChange={e=>setJsonMode(e.target.checked)} disabled={busy}/>使用 JSON 输出模式</label></details>
   <button className="secondary" type="button" disabled={busy||dirty||!config.text.configured} onClick={()=>test.mutate()}>{test.isPending?'测试中…':'测试已保存配置'}</button><p className="service-field-note">用固定示例发送一次请求，支持时同时测试情景复用。不会读取个人表达，可能产生少量 API 费用。修改后请先保存。</p>
  </section>
  <section className="paper service-panel"><div className="row"><h2>语音识别</h2><span className="tag quiet">{config.transcription.configured?'已配置':'未配置'}</span></div><label className="field">识别方式<select aria-label="识别方式" value={provider} onChange={e=>setProvider(e.target.value as 'local'|'cloud')} disabled={busy}><option value="local">本地识别</option><option value="cloud">云端 API</option></select></label>
   {provider==='local'?<div className="service-local"><strong>{config.transcription.local_available?'本地模型已就绪':'本地模型尚未配置'}</strong><p>复用本机 whisper.cpp 模型。{config.transcription.local_available?'无需填写 API 密钥。':'模型文件与运行路径需先在本机安装配置。'}</p><p className="footnote">实时字幕需要本地预览模型；云端模式目前在录音结束后转写。</p></div>:<><p className="muted">支持兼容 Audio Transcriptions 的接口，录音会发送到此服务。</p><Credentials kind="stt" value={speech} hasKey={config.transcription.has_api_key} onChange={setSpeech} disabled={busy}/><details className="service-advanced"><summary>高级选项</summary><label className="field">请求超时（秒）<input aria-label="云端转写请求超时" type="number" min="10" max="300" value={speech.timeout_seconds} onChange={e=>setSpeech({...speech,timeout_seconds:Number(e.target.value)})} disabled={busy}/></label></details></>}
   <a className="text-link" href="#diagnostics">录音与转写验证</a><p className="service-field-note">保存后可录一段音频，检查实际转写效果。</p>
  </section>
  <ErrorBox error={save.error||test.error}/>{notice&&<p role="status" className="notice">{notice}</p>}
  <div className="service-save"><button className="primary" type="submit" disabled={busy||!dirty}>{save.isPending?'保存中…':'保存配置'}</button><p className="footnote">新请求保存后生效，正在处理的任务沿用原配置。密钥保存在运行服务的电脑上，不回显明文，也不写入浏览器存储。</p></div>
 </form>;
}
export function ServiceSettings(){
 const [notice,setNotice]=useState('');
 const config=useQuery({queryKey:['service-settings'],queryFn:servicesApi.read,retry:false});
 return <><PageTitle title="AI 与语音服务" backHref="#settings" backLabel="返回设置" description="选择服务，填写你自己的 API 配置。"/>
  <ErrorBox error={config.error}/>{notice&&<p className="notice" role="status">{notice}</p>}{config.isPending?<p className="muted">正在读取配置…</p>:config.data&&<ServiceForm key={config.data.revision} config={config.data} onNotice={setNotice}/>}
 </>;
}
