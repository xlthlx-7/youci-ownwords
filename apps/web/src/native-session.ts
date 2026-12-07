/// <reference types="vite/client" />
import {Capacitor,registerPlugin} from '@capacitor/core';

interface CredentialScope {origin:string}

const credentials=registerPlugin<{
  read(options:CredentialScope):Promise<{token?:string}|undefined>;
  write(options:CredentialScope & {token:string}):Promise<void>;
  clear(options:CredentialScope):Promise<void>;
}>('OwnWordsCredentials');

export const isIOSApp=Capacitor.getPlatform()==='ios';

export function appServerOrigin():string {
  const configured=import.meta.env.VITE_OWNWORDS_API_URL;
  let url:URL;
  try{url=new URL(configured)}catch{throw new Error('此 App 未配置有词服务器地址。')}
  if(url.protocol!=='https:'||url.username||url.password||url.pathname!=='/'||url.search||url.hash){
    throw new Error('有词服务器需要使用有效的 HTTPS 地址。');
  }
  return url.origin;
}

let session:Promise<string|undefined>|undefined;

export function readAppSession(){
  if(!session){
    const restore=credentials.read({origin:appServerOrigin()}).then(value=>value?.token).catch(()=>{
      if(session===restore)session=undefined;
      throw new Error('暂时无法读取登录凭据，请解锁手机后重试。');
    });
    session=restore;
  }
  return session;
}

export async function saveAppSession(token:string|undefined){
  if(!isIOSApp)return;
  if(!token)throw new Error('服务器未返回 App 登录凭据，请检查服务配置。');
  await credentials.write({origin:appServerOrigin(),token}).catch(()=>{
    throw new Error('无法保存 App 登录凭据，请重试。');
  });
  session=Promise.resolve(token);
}

export async function clearAppSession(){
  if(!isIOSApp)return;
  session=Promise.resolve(undefined);
  // Logout already revoked the server session, so a stale Keychain entry is unusable.
  await credentials.clear({origin:appServerOrigin()}).catch(()=>{});
}
