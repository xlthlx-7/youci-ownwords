import {appServerOrigin,isIOSApp,readAppSession} from './native-session';

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {super(message)}
}
export async function apiFetch(path:string, options?:RequestInit):Promise<Response>{
  let url=path;
  if(isIOSApp){
    const origin=appServerOrigin();
    const endpoint=new URL(path,origin);
    if(endpoint.origin!==origin||!endpoint.pathname.startsWith('/api/v1/')){
      throw new Error('无法访问该有词接口。');
    }
    const headers=new Headers(options?.headers);
    const token=await readAppSession();
    headers.delete('Authorization');
    if(token)headers.set('Authorization','Bearer '+token);
    options={...options,headers,credentials:'omit',redirect:'error'};
    url=endpoint.href;
  }
  try{return await fetch(url,options)}
  catch(error){
    if(options?.signal?.aborted)throw error;
    const message=isIOSApp?'无法连接有词服务器，请检查网络后重试。':'无法连接本地服务，请确认应用仍在运行。';
    throw new ApiError(0,'NETWORK_ERROR',message);
  }
}

export async function requireOk(response:Response,path:string,code='REQUEST_FAILED',message='请求失败，请稍后重试。'){
  if(response.ok)return;
  const data=await response.json().catch(()=>null);
  const detail=data?.detail;
  if(typeof window!=='undefined'&&path!=='/api/v1/auth/me'&&response.status===401&&detail?.code==='AUTH_REQUIRED'){
    window.dispatchEvent(new Event('ownwords:auth-required'));
  }
  throw new ApiError(response.status,detail?.code||code,detail?.message||message);
}

export async function request<T>(path:string,options?:RequestInit):Promise<T>{
  const response=await apiFetch(path,options);
  await requireOk(response,path);
  return await response.json().catch(()=>null) as T;
}
