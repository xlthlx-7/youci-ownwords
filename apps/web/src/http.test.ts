// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {apiFetch,ApiError,request} from './http';

afterEach(()=>vi.unstubAllGlobals());

it('preserves multipart bodies and leaves browser credentials to the browser',async()=>{
 const body=new FormData();body.set('audio',new Blob(['clip']),'clip.m4a');
 const options={method:'POST',body};
 const fetch=vi.fn().mockResolvedValue(new Response('{}'));vi.stubGlobal('fetch',fetch);
 await apiFetch('/api/v1/transcriptions',options);
 expect(fetch).toHaveBeenCalledWith('/api/v1/transcriptions',options);
 expect(fetch.mock.calls[0][1].headers).toBeUndefined();
});

it('normalizes network errors but preserves intentional cancellation',async()=>{
 const abort=new DOMException('Cancelled','AbortError');
 vi.stubGlobal('fetch',vi.fn().mockRejectedValue(abort));
 await expect(apiFetch('/api/v1/system')).rejects.toMatchObject({status:0,code:'NETWORK_ERROR'});
 const controller=new AbortController();controller.abort();
 await expect(apiFetch('/api/v1/system',{signal:controller.signal})).rejects.toBe(abort);
});

it('reports expired sessions while avoiding a profile refresh loop',async()=>{
 const listener=vi.fn();window.addEventListener('ownwords:auth-required',listener);
 vi.stubGlobal('fetch',vi.fn().mockImplementation(async()=>Response.json({detail:{code:'AUTH_REQUIRED',message:'请登录'}},{status:401})));
 try{
  await expect(request('/api/v1/auth/me')).rejects.toBeInstanceOf(ApiError);
  expect(listener).not.toHaveBeenCalled();
  await expect(request('/api/v1/expressions')).rejects.toMatchObject({status:401,code:'AUTH_REQUIRED',message:'请登录'});
  expect(listener).toHaveBeenCalledTimes(1);
 }finally{window.removeEventListener('ownwords:auth-required',listener)}
});

it('accepts successful empty responses and provides a fallback for non-JSON failures',async()=>{
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(new Response(null,{status:204})).mockResolvedValueOnce(new Response('Bad gateway',{status:502})));
 await expect(request('/api/v1/expressions/item',{method:'DELETE'})).resolves.toBeNull();
 await expect(request('/api/v1/system')).rejects.toMatchObject({status:502,code:'REQUEST_FAILED'});
});
