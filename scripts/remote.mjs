import {spawn,spawnSync} from 'node:child_process';
import net from 'node:net';
import {root,env} from './env.mjs';
import {findTailscale,jsonCommand,hostnameFromStatus,assertUnusedServe} from './tailscale.mjs';

if(Number(process.versions.node.split('.')[0])!==24){console.error('请先使用 Node 24：nvm use');process.exit(1)}
const args=process.argv.slice(2),command=args[0]||'start',port=8765;
if(!['start','check','pair','revoke'].includes(command)){console.error('用法：npm run remote [-- start|check|pair|revoke]');process.exit(1)}
function python(args,stdio='inherit'){return spawnSync('uv',['run','--project','apps/api','--locked','python','-m','ownwords.mobile',...args],{cwd:root,env,stdio,encoding:'utf8'})}
if(command==='pair'||command==='revoke')process.exit(python([command,'--tailscale']).status??1);
let binary,host;
try{
  binary=findTailscale();host=hostnameFromStatus(jsonCommand(binary,['status','--json']));
  assertUnusedServe(jsonCommand(binary,['serve','status','--json']));
}catch(e){console.error(e.message);process.exit(1)}
console.log(`Tailscale 已连接；手机地址：https://${host}\n启动后由 Serve 提供 HTTPS；如提示启用 HTTPS，请打开它给出的官方授权链接。`);
if(command==='check')process.exit(0);
try{
  await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve))});
}catch{console.error(`本地端口 ${port} 已占用，未结束其他服务。请先停止之前的 remote 进程。`);process.exit(1)}
const prepared=python(['prepare','--tailscale','--host',host,'--port',String(port),'--json'],'pipe');
if(prepared.status!==0){console.error(prepared.stderr||'远程访问配置失败。');process.exit(1)}
for(const [cmd,argv] of [['npm',['run','build']],['uv',['run','--project','apps/api','--locked','python','-m','ownwords.manage','migrate']]]){
  const result=spawnSync(cmd,argv,{cwd:root,env,stdio:'inherit'});if(result.status!==0)process.exit(result.status??1);
}
const children=[];let stopping=false;
function stop(code=0){
  if(stopping)return;stopping=true;
  for(const child of children){try{process.kill(-child.pid,'SIGTERM')}catch{}}
  setTimeout(()=>{for(const child of children){try{process.kill(-child.pid,'SIGKILL')}catch{}}process.exit(code)},1800).unref();
}
function launch(cmd,argv,options={}){
  const child=spawn(cmd,argv,{cwd:root,env,stdio:'inherit',detached:true,...options});children.push(child);
  child.on('error',e=>{console.error(e.message);stop(1)});child.on('exit',code=>{if(!stopping){console.error('远程入口进程已退出，停止本次启动的服务。');stop(code||1)}});
  return child;
}
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
const worker=python(['worker-status'],'pipe');
if(worker.status===3)launch('uv',['run','--project','apps/api','--locked','python','-m','ownwords.worker']);
else if(worker.status!==0){console.error('无法确认任务执行器状态。');process.exit(1)}
launch('uv',['run','--project','apps/api','--locked','uvicorn','ownwords.mobile_access:create_tailscale_app','--factory','--host','127.0.0.1','--port',String(port),'--proxy-headers','--forwarded-allow-ips','127.0.0.1']);
// Wait for the protected backend; never expose the existing unprotected localhost API.
let ready=false;
for(let i=0;i<40&&!stopping;i++){
  try{const response=await fetch(`http://127.0.0.1:${port}/mobile/login`,{headers:{Host:host,'X-Forwarded-Proto':'https'},signal:AbortSignal.timeout(500)});if(response.status===200){ready=true;break}}catch{}
  await new Promise(resolve=>setTimeout(resolve,250));
}
if(!ready||stopping){console.error('受保护的后端未就绪，没有启动 Serve。');stop(1)}
else{
  // Foreground Serve removes this session's mapping when it exits; never enable Funnel.
  launch(binary,['serve','--https=443',`http://127.0.0.1:${port}`]);
  if(process.platform==='darwin')launch('/usr/bin/caffeinate',['-i']);
  console.log(`\n远程后端已就绪，正在启动私有 HTTPS。以 Tailscale 下方的成功输出为准。\n手机开启 Tailscale 后，用 Safari 打开 https://${host}\n另开终端执行 npm run remote:pair 获取一次性配对码。\n本次运行期间阻止电脑闲置休眠；Mac 请接电并保持开盖。Ctrl+C 停止本次远程服务和防休眠。\n`);
}
