import {accessSync,constants} from 'node:fs';
import {delimiter,join} from 'node:path';
import {spawnSync} from 'node:child_process';

export function findTailscale(){
  const candidates=[...(process.env.PATH||'').split(delimiter).map(p=>join(p,'tailscale')),'/Applications/Tailscale.app/Contents/MacOS/Tailscale'];
  for(const path of candidates){try{accessSync(path,constants.X_OK);return path}catch{}}
  throw new Error('尚未安装 Tailscale。请从 https://tailscale.com/download/mac 安装官方客户端，打开并登录；如有需要，在客户端设置中启用 CLI integration。');
}
export function jsonCommand(binary,args){
  const result=spawnSync(binary,args,{encoding:'utf8',timeout:15000,maxBuffer:2*1024*1024});
  if(result.error||result.status!==0)throw new Error(`无法执行 Tailscale ${args[0]} 检查，请确认客户端已启动、登录并连接。`);
  try{return JSON.parse(result.stdout)}catch{throw new Error('Tailscale 返回了无法识别的状态，请更新官方客户端。')}
}
export function hostnameFromStatus(status){
  if(status?.BackendState!=='Running'||status?.Self?.Online===false)throw new Error('Tailscale 尚未连接。请打开客户端，登录并开启连接。');
  const host=(status?.Self?.DNSName||'').toLowerCase().replace(/\.$/,'');
  const labels=host.split('.');
  if(host.length>253||labels.length<4||labels.slice(-2).join('.')!=='ts.net'||labels.some(label=>! /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label)))throw new Error('未找到本机 .ts.net 域名，请在 Tailscale 管理后台启用 MagicDNS。');
  return host;
}
export function assertUnusedServe(config){
  if(config!==null&&(typeof config!=='object'||Array.isArray(config)))throw new Error('无法识别 Serve 配置，未修改现有服务。');
  if(config&&Object.values(config).some(value=>value&&typeof value==='object'?Object.keys(value).length>0:!!value)){
    throw new Error('此电脑已有 Tailscale Serve/Funnel 配置，未覆盖。请先用 tailscale serve status 核对并停用相应入口，再重试；不要清除仍在使用的其他服务。');
  }
}
