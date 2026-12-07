// @vitest-environment jsdom
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {apiFetch,request} from './api';
import {AuthGate} from './Auth';
import {useAccount} from './account-context';
import {clearAppSession,saveAppSession} from './native-session';
import {streamQuestion} from './question-stream';
import {RecordingPlayback} from './RecordingPlayback';

const keychain=vi.hoisted(()=>({read:vi.fn(),write:vi.fn(),clear:vi.fn()}));
vi.mock('@capacitor/core',()=>({
  Capacitor:{getPlatform:()=> 'ios'},
  registerPlugin:()=>keychain,
}));

const origin='https://ownwords.example';
const token='app-session-test';

beforeEach(()=>{
  vi.stubEnv('VITE_OWNWORDS_API_URL',origin);
  keychain.read.mockResolvedValue(undefined);
  keychain.write.mockResolvedValue(undefined);
  keychain.clear.mockResolvedValue(undefined);
});

afterEach(async()=>{
  cleanup();
  await clearAppSession();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.clearAllMocks();
});

it('opens the login screen when the native Keychain returns no saved session',async()=>{
  const fetchMock=vi.fn((_url:string,_init?:RequestInit)=>Promise.resolve(Response.json({enabled:true,user:null})));
  vi.stubGlobal('fetch',fetchMock);
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><AuthGate><p>已登录</p></AuthGate></QueryClientProvider>);
  await screen.findByLabelText('用户名');
  expect(keychain.read).toHaveBeenCalledWith({origin});
  expect(new Headers(fetchMock.mock.calls[0][1]?.headers).has('Authorization')).toBe(false);
  client.clear();
});

it('uses the scoped Keychain session for API, stream and recording upload',async()=>{
  const stream='data: {"type":"done","question":"What did you do?"}\n\n';
  const fetchMock=vi.fn((_url:string,_init?:RequestInit)=>Promise.resolve(new Response('{}')));
  fetchMock.mockResolvedValueOnce(new Response(stream));
  vi.stubGlobal('fetch',fetchMock);
  await saveAppSession(token);
  expect(keychain.write).toHaveBeenCalledWith({origin,token});
  const result=await streamQuestion({client_request_id:'id',bank_id:'bank',target:'try',scene:'',previous_question:''},vi.fn(),new AbortController().signal);
  expect(result).toBe('What did you do?');
  await request('/api/v1/expressions');
  const form=new FormData();
  form.append('audio',new Blob(['clip']),'clip.m4a');
  await apiFetch('/api/v1/transcriptions',{method:'POST',body:form});
  const [question,expressions,upload]=fetchMock.mock.calls;
  expect(question[0]).toBe(origin+'/api/v1/questions/stream');
  expect(expressions[0]).toBe(origin+'/api/v1/expressions');
  expect(upload[0]).toBe(origin+'/api/v1/transcriptions');
  expect(upload[1]?.body).toBe(form);
  expect(new Headers(upload[1]?.headers).has('Content-Type')).toBe(false);
  for(const [,init] of [question,expressions,upload]){
    expect(init).toMatchObject({credentials:'omit',redirect:'error'});
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer '+token);
  }
  await clearAppSession();
  expect(keychain.clear).toHaveBeenCalledWith({origin});
  await request('/api/v1/auth/me');
  expect(new Headers(fetchMock.mock.calls[3][1]?.headers).has('Authorization')).toBe(false);
});

it('rejects an API destination outside the configured origin before making a request',async()=>{
  const fetchMock=vi.fn();
  vi.stubGlobal('fetch',fetchMock);
  await expect(apiFetch('//elsewhere.example/api/v1/expressions')).rejects.toThrow('无法访问');
  expect(fetchMock).not.toHaveBeenCalled();
});

it('plays a protected recording from an authenticated object URL and revokes it when leaving',async()=>{
  const fetchMock=vi.fn((_url:string,_init?:RequestInit)=>Promise.resolve(new Response(new Blob(['clip'],{type:'audio/mp4'}))));
  vi.stubGlobal('fetch',fetchMock);
  const create=vi.fn(()=> 'blob:ios-audio');
  const revoke=vi.fn();
  vi.stubGlobal('URL',class extends URL {static createObjectURL=create;static revokeObjectURL=revoke});
  await saveAppSession(token);
  const {unmount}=render(<RecordingPlayback label="录音回放" audioId="recording"/>);
  await waitFor(()=>expect(screen.getByLabelText('录音回放').getAttribute('src')).toBe('blob:ios-audio'));
  const [url,options]=fetchMock.mock.calls[0];
  expect(url).toBe(origin+'/api/v1/audio/recording');
  expect(new Headers(options?.headers).get('Authorization')).toBe('Bearer '+token);
  unmount();
  expect(revoke).toHaveBeenCalledWith('blob:ios-audio');
});

it('persists the session from App sign-in and clears it after server logout',async()=>{
  const user={id:'u1',username:'learner',is_admin:false,active:true,daily_limit:30};
  let revoked=false;
  const fetchMock=vi.fn(async(url:string,init?:RequestInit)=>{
    const auth=new Headers(init?.headers).get('Authorization');
    switch(new URL(url).pathname){
      case '/api/v1/auth/login':return Response.json({user,session_token:token});
      case '/api/v1/auth/logout':
        expect(auth).toBe('Bearer '+token);
        revoked=true;
        return Response.json({ok:true});
      case '/api/v1/auth/me':
        return Response.json({enabled:true,user:auth==='Bearer '+token&&!revoked?user:null});
      default:throw new Error('Unexpected endpoint');
    }
  });
  vi.stubGlobal('fetch',fetchMock);
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  function Content(){
    const account=useAccount();
    return <button onClick={()=>void account.logout()}>退出测试</button>;
  }
  render(<QueryClientProvider client={client}><AuthGate><Content/></AuthGate></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText('用户名'),{target:{value:user.username}});
  fireEvent.change(screen.getByLabelText('密码'),{target:{value:'test-password'}});
  fireEvent.click(screen.getAllByRole('button',{name:'登录'}).at(-1)!);
  fireEvent.click(await screen.findByRole('button',{name:'退出测试'}));
  await screen.findByLabelText('用户名');
  expect(keychain.write).toHaveBeenCalledWith({origin,token});
  expect(keychain.clear).toHaveBeenCalledWith({origin});
  expect(revoked).toBe(true);
  expect(JSON.stringify(localStorage)).not.toContain(token);
  client.clear();
});
