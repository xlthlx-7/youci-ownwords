import { spawn, spawnSync } from 'node:child_process';
import { root, env } from './env.mjs';
import net from 'node:net';
const production = process.argv.includes('--production');
if(Number(process.versions.node.split('.')[0])!==24){console.error('请先使用 Node 24：nvm use');process.exit(1)}
async function available(port){return new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',()=>reject(new Error(`端口 ${port} 已被占用；请先停止旧服务，不会强制结束其他进程。`)));server.listen(port,'127.0.0.1',()=>server.close(resolve));})}
try { for(const port of production?[8000]:[8000,5173])await available(port); }catch(e){console.error(e.message);process.exit(1)}
if(production){const build=spawnSync('npm',['run','build'],{cwd:root,env,stdio:'inherit'});if(build.status!==0)process.exit(build.status||1)}
const migration=spawnSync('uv',['run','--project','apps/api','--locked','python','-m','ownwords.manage','migrate'],{cwd:root,env,stdio:'inherit'});
if(migration.status!==0)process.exit(migration.status||1);
const children=[];let stopping=false;
function stop(code=0){if(stopping)return;stopping=true;for(const child of children){try{process.kill(-child.pid,'SIGTERM')}catch{child.kill('SIGTERM')}}setTimeout(()=>{for(const child of children){try{process.kill(-child.pid,'SIGKILL')}catch{}}process.exit(code)},1800).unref()}
function launch(cmd,args){const child=spawn(cmd,args,{cwd:root,env,stdio:'inherit',detached:process.platform!=='win32'});children.push(child);child.on('error',e=>{console.error(e.message);stop(1)});child.on('exit',code=>{if(!stopping){console.error(`${cmd} 已退出，停止本次启动的其他服务。`);stop(code||1)}})}
launch('uv',['run','--project','apps/api','--locked','uvicorn','ownwords.main:app','--host','127.0.0.1','--port','8000']);
launch('uv',['run','--project','apps/api','--locked','python','-m','ownwords.worker']);
if(!production)launch('npm',['run','dev','--workspace','apps/web']);
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
console.log(`\n有词正在启动：http://localhost:${production?8000:5173}\n按 Ctrl+C 停止本次服务。\n`);
