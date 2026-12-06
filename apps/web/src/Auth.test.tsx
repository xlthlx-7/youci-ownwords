// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider,useQuery,useQueryClient} from '@tanstack/react-query';
import {AuthGate} from './Auth';
import {useAccount,scopedStorage,migrateLegacyDrafts} from './account-context';
import {request} from './api';
afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();sessionStorage.clear()});
it('keeps drafts and late writes in the account that created them',()=>{
 const a=scopedStorage('alice'),b=scopedStorage('bob');a.setItem('ownwords:draft:custom','Alice private story');
 expect(b.getItem('ownwords:draft:custom')).toBeNull();b.setItem('ownwords:draft:custom','Bob private story');a.setItem('ownwords:draft:custom','Alice late response');
 expect(b.getItem('ownwords:draft:custom')).toBe('Bob private story');
 localStorage.setItem('ownwords:anchor-draft:v1','legacy administrator story');
 migrateLegacyDrafts({id:'bob',username:'bob',is_admin:false,active:true,daily_limit:30});expect(b.getItem('ownwords:anchor-draft:v1')).toBeNull();
 migrateLegacyDrafts({id:'admin',username:'admin',is_admin:true,active:true,daily_limit:30,legacy_data:true});expect(scopedStorage('admin').getItem('ownwords:anchor-draft:v1')).toBe('legacy administrator story');
});
it('switches private query clients on logout/login, including late old-account callbacks',async()=>{
 let session:string|null=null;const clients:Record<string,QueryClient>={};
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>{
  let body:unknown;
  if(path==='/api/v1/auth/me')body={enabled:true,initialized:true,user:session?{id:session,username:session,is_admin:session==='alice',active:true,daily_limit:30}:null};
  else if(path==='/api/v1/auth/login'){session=JSON.parse(String(options?.body)).username;body={ok:true}}
  else if(path==='/api/v1/auth/logout'){session=null;body={ok:true}}
  else body=session+' private story';
  return new Response(JSON.stringify(body),{status:200,headers:{'Content-Type':'application/json'}});
 }));
 function Private(){const auth=useAccount(),cache=useQueryClient();if(auth.user)clients[auth.user.id]=cache;const data=useQuery({queryKey:['private'],queryFn:()=>request<string>('/private')});return <><p>{data.data}</p><button onClick={()=>void auth.logout()}>退出测试</button></>}
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={cache}><AuthGate><Private/></AuthGate></QueryClientProvider>);
 async function login(name:string){fireEvent.change(await screen.findByLabelText('用户名'),{target:{value:name}});fireEvent.change(screen.getByLabelText('密码'),{target:{value:'a long secret password'}});fireEvent.click(screen.getAllByRole('button',{name:'登录'}).at(-1)!);await screen.findByText(name+' private story')}
 await login('alice');fireEvent.click(screen.getByRole('button',{name:'退出测试'}));await login('bob');
 expect(clients.alice).not.toBe(clients.bob);
 act(()=>clients.alice.setQueryData(['private'],'Alice late private data'));
 expect(screen.getByText('bob private story')).toBeTruthy();expect(screen.queryByText('Alice late private data')).toBeNull();
 expect(localStorage.getItem('token')).toBeNull();cache.clear();
});
it('requires an invite and keeps registration secrets out of browser storage',async()=>{
 const submitted:unknown[]=[];
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>{
  if(path==='/api/v1/auth/register'){submitted.push(JSON.parse(String(options?.body)));return new Response(JSON.stringify({detail:{code:'INVITE_INVALID',message:'邀请码无效或已使用，请联系管理员'}}),{status:400})}
  return new Response(JSON.stringify({enabled:true,user:null,initialized:true}),{status:200});
 }));
 const cache=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={cache}><AuthGate><p>private</p></AuthGate></QueryClientProvider>);
 fireEvent.click(await screen.findByRole('button',{name:'邀请码注册'}));fireEvent.change(screen.getByLabelText('用户名'),{target:{value:'learner'}});fireEvent.change(screen.getByLabelText('邀请码'),{target:{value:'one-time-invite-secret'}});fireEvent.change(screen.getByLabelText('密码'),{target:{value:'a long secret password'}});fireEvent.click(screen.getByRole('button',{name:'注册并开始'}));
 await screen.findByRole('alert');expect(submitted).toEqual([{username:'learner',password:'a long secret password',invite:'one-time-invite-secret'}]);expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0);cache.clear();
});
