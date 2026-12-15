import {DisplayProvider} from './review/VisibleTarget';
import {useEffect,useState} from 'react';
import {QueryClient,QueryClientProvider,useQuery,useQueryClient} from '@tanstack/react-query';
import {request} from './api';
import {clearAppSession,isIOSApp,saveAppSession} from './native-session';
import {AccountContext,migrateLegacyDrafts,useAccount} from './account-context';
import type {Account,AuthState} from './account-context';
import {ErrorBox,PageTitle} from './UI';
interface Profile {enabled:boolean;user:Account|null;initialized?:boolean;usage?:AuthState['usage']}
interface SessionResponse {session_token?:string}
const json=(data:unknown)=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
function Workspace({profile,actions,children}:{profile:Profile;actions:Pick<AuthState,'logout'|'refresh'>;children:React.ReactNode}){
 const [client]=useState(()=>{if(profile.user)migrateLegacyDrafts(profile.user);return new QueryClient({defaultOptions:{queries:{retry:false,refetchOnWindowFocus:false}}})});
 useEffect(()=>()=>{void client.cancelQueries();client.clear()},[client]);
 return <AccountContext.Provider value={{...profile,...actions}}><QueryClientProvider client={client}><DisplayProvider>{children}</DisplayProvider></QueryClientProvider></AccountContext.Provider>;
}
export function AuthGate({children}:{children:React.ReactNode}){
 const cache=useQueryClient();const profile=useQuery({queryKey:['auth'],queryFn:()=>request<Profile>('/api/v1/auth/me'),retry:false,refetchOnWindowFocus:true});
 const [mode,setMode]=useState<'login'|'register'|'reset'>('login'),[username,setUsername]=useState(''),[password,setPassword]=useState(''),[code,setCode]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState<unknown>(null),[note,setNote]=useState('');
 useEffect(()=>{const expired=()=>void profile.refetch();window.addEventListener('ownwords:auth-required',expired);return()=>window.removeEventListener('ownwords:auth-required',expired)},[profile.refetch]);
 const refresh=()=>void profile.refetch();
 async function logout(){
  await request('/api/v1/auth/logout',{method:'POST'});
  await clearAppSession();
  cache.setQueryData(['auth'],{...profile.data,user:null});
  window.location.hash='home';setPassword('');setCode('');await profile.refetch();
 }
 async function submit(event:React.FormEvent){event.preventDefault();setBusy(true);setError(null);setNote('');try{
  const body=mode==='register'?{username,password,invite:code}:mode==='reset'?{username,password,token:code}:{username,password};
  const session=await request<SessionResponse>('/api/v1/auth/'+mode,json(body));
  if(mode!=='reset')await saveAppSession(session?.session_token);
  setPassword('');setCode('');
  if(mode==='reset'){setMode('login');setNote('密码已更新，请登录。')}else{window.location.hash='home';await profile.refetch()}
 }catch(exc){setError(exc)}finally{setBusy(false)}}
 if(profile.isPending)return <main className="auth-page"><p>正在连接有词…</p></main>;
 if(profile.error&&!profile.data)return <main className="auth-page"><ErrorBox error={profile.error}/><button className="secondary" onClick={()=>void profile.refetch()}>重试</button></main>;
 if(profile.data&&(profile.data.user||(!isIOSApp&&!profile.data.enabled)))return <Workspace key={profile.data.user?.id||'local'} profile={profile.data} actions={{logout,refresh}}>{children}</Workspace>;
 return <main className="auth-page"><div className="auth-shell"><a className="auth-brand" href="#home"><img src="/youci.svg" alt=""/>有词 <span>· OwnWords</span></a><p className="auth-slogan">把自己的故事，练成自己的英文</p><section className="auth-form"><h1>{mode==='register'?'创建你的账号':mode==='reset'?'重置密码':'继续说自己的故事'}</h1>{mode==='reset'?<p className="muted small">联系管理员获取一次性重置码。</p>:<nav className="tabs" aria-label="账号操作">{(['login','register'] as const).map(m=><button key={m} className={mode===m?'active':''} onClick={()=>{setMode(m);setError(null);setCode('');setPassword('');setNote('')}}>{m==='login'?'登录':'邀请码注册'}</button>)}</nav>}
 <form onSubmit={submit}>
 <label htmlFor="auth-username">用户名</label><input id="auth-username" autoComplete="username" autoCapitalize="none" autoCorrect="off" required minLength={3} maxLength={32} pattern="[A-Za-z0-9_]{3,32}" value={username} onChange={e=>setUsername(e.target.value)} placeholder="字母、数字或下划线"/>
 {mode!=='login'&&<><label htmlFor="auth-code">{mode==='register'?'邀请码':'重置码'}</label><input id="auth-code" autoComplete="off" required value={code} maxLength={100} onChange={e=>setCode(e.target.value)} placeholder={mode==='register'?'粘贴管理员给你的邀请码':'粘贴一次性重置码'}/></>}
 <label htmlFor="auth-password">{mode==='reset'?'新密码':'密码'}</label><input id="auth-password" type="password" required minLength={8} maxLength={128} autoComplete={mode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)} placeholder="至少 8 位，可使用密码管理器"/>
 <ErrorBox error={error}/>{note&&<p role="status">{note}</p>}<button className="primary full" disabled={busy}>{busy?'请稍等…':mode==='register'?'注册并开始':mode==='reset'?'更新密码':'登录'}</button>
 </form><button className="text-link auth-reset" onClick={()=>{setMode(mode==='reset'?'login':'reset');setPassword('');setCode('');setError(null)}}>{mode==='reset'?'返回登录':'忘记密码'}</button>
 </section><p className="auth-footnote">文字 AI 由公共额度提供，你的表达和录音只属于自己。</p></div></main>;
}
interface ManagedUser extends Account {usage:{used:number;remaining:number|null;limit:number}}
export function AccountManagement(){
 const account=useAccount(),cache=useQueryClient();const users=useQuery({queryKey:['managed-users'],queryFn:()=>request<{items:ManagedUser[];site:{tokens:number;limit:number}}>('/api/v1/admin/users'),enabled:!!account.user?.is_admin});
 const invites=useQuery({queryKey:['invites'],queryFn:()=>request<{items:{id:string;expires_at:number;used:boolean;revoked:boolean}[]}>('/api/v1/admin/invites'),enabled:!!account.user?.is_admin});
 const [secret,setSecret]=useState(''),[error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false);
 async function action(operation:()=>Promise<unknown>){if(busy)return;setBusy(true);setError(null);setSecret('');try{await operation();await cache.invalidateQueries({queryKey:['managed-users']});await cache.invalidateQueries({queryKey:['invites']})}catch(exc){setError(exc)}finally{setBusy(false)}}
 if(!account.user?.is_admin)return <p>此页面仅管理员可用。</p>;
 return <><PageTitle title="账号与邀请" backHref="#settings" backLabel="返回设置" description="管理邀请、账号和公共 AI 额度。"/><ErrorBox error={error||users.error||invites.error}/><section className="paper"><div className="row"><h2>邀请码</h2><button className="primary" disabled={busy} onClick={()=>void action(async()=>{const r=await request<{token:string}>('/api/v1/admin/invites',json({days:7}));setSecret('邀请码（7 天内有效，仅一次）：'+r.token)})}>生成邀请码</button></div>{secret&&<p className="auth-secret" role="status">{secret}</p>}
 {invites.data?.items.filter(i=>!i.used&&!i.revoked&&i.expires_at*1000>Date.now()).map(i=><div className="account-row" key={i.id}><span>待使用 · {new Date(i.expires_at*1000).toLocaleDateString()} 到期</span><button disabled={busy} className="text-link" onClick={()=>void action(()=>request('/api/v1/admin/invites/'+i.id,{method:'DELETE'}))}>撤销</button></div>)}<p className="footnote">邀请码只在生成时显示，请及时复制。</p></section>
 <section className="paper"><h2>账号</h2>{users.data?.items.map(u=><UserRow key={u.id} user={u} busy={busy} current={u.id===account.user?.id} update={(active,daily_limit)=>action(()=>request('/api/v1/admin/users/'+u.id,{...json({active,daily_limit}),method:'PUT'}))} reset={()=>action(async()=>{const r=await request<{token:string}>('/api/v1/admin/users/'+u.id+'/reset',{method:'POST'});setSecret(u.username+' 的重置码（10 分钟内有效）：'+r.token)})}/>)}{users.data&&<p className="footnote">今日全站 token 占用（含请求预留）：{users.data.site.tokens.toLocaleString()} / {users.data.site.limit.toLocaleString()}</p>}</section></>;
}
function UserRow({user,busy,current,update,reset}:{user:ManagedUser;busy:boolean;current:boolean;update:(active:boolean,limit:number)=>Promise<void>;reset:()=>Promise<void>}){
 const [limit,setLimit]=useState(user.daily_limit);
 return <div className="account-user"><div className="row"><strong>{user.username}{user.is_admin?' · 管理员':''}</strong><span className="small muted">{user.active?'正常':'已停用'}</span></div><p className="small muted">今日 AI 请求 {user.usage.used} 次</p><div className="account-user-actions"><label>{user.is_admin?'次数不限':'每日次数'}<input disabled={user.is_admin} aria-label={user.username+'每日次数'} type="number" min={1} max={10000} value={limit} onChange={e=>setLimit(Number(e.target.value))}/></label><button className="secondary" disabled={busy||!Number.isInteger(limit)||limit<1||limit>10000} onClick={()=>void update(user.active,limit)}>保存</button><button className="text-link" disabled={busy} onClick={()=>void reset()}>重置密码</button>{!current&&<button className="text-link" disabled={busy} onClick={()=>void update(!user.active,limit)}>{user.active?'停用':'启用'}</button>}</div></div>;
}

export function PasswordSettings(){
 const account=useAccount();const [oldPassword,setOldPassword]=useState(''),[newPassword,setNewPassword]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState<unknown>(null),[done,setDone]=useState(false);
 async function submit(event:React.FormEvent){
  event.preventDefault();setBusy(true);setError(null);setDone(false);
  try{
   const session=await request<SessionResponse>('/api/v1/auth/password',json({old_password:oldPassword,new_password:newPassword}));
   await saveAppSession(session?.session_token);
   setOldPassword('');setNewPassword('');setDone(true);account.refresh();
  }catch(exc){setError(exc)}finally{setBusy(false)}
 }
 return <><PageTitle title="修改密码" backHref="#settings" backLabel="返回设置" description="更新后，其他设备需要重新登录。"/><form className="paper" onSubmit={submit}><label htmlFor="old-password">当前密码</label><input id="old-password" type="password" autoComplete="current-password" required value={oldPassword} onChange={e=>setOldPassword(e.target.value)}/><label htmlFor="new-password">新密码</label><input id="new-password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} placeholder="至少 8 位" value={newPassword} onChange={e=>setNewPassword(e.target.value)}/><ErrorBox error={error}/>{done&&<p role="status">密码已更新。</p>}<button className="primary" disabled={busy}>{busy?'正在更新…':'更新密码'}</button></form></>;
}
