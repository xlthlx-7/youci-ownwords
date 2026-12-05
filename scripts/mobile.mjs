import {spawn,spawnSync} from 'node:child_process';
import net from 'node:net';
import {root,env} from './env.mjs';
if(Number(process.versions.node.split('.')[0])!==24){console.error('请先使用 Node 24：nvm use');process.exit(1)}
const raw=process.argv.slice(2),command=['pair','revoke','prepare'].includes(raw[0])?raw.shift():'start';
function python(args,stdio='inherit'){return spawnSync('uv',['run','--project','apps/api','--locked','python','-m','ownwords.mobile',...args],{cwd:root,env,stdio,encoding:'utf8'})}
if(command!=='start'){process.exit(python([command,...raw]).status??1)}
const portIndex=raw.indexOf('--port'),port=portIndex>=0?Number(raw[portIndex+1]):8443;
if(!Number.isInteger(port)||port<1024||port>65535){console.error('手机端口应在 1024～65535 之间。');process.exit(1)}
await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',()=>reject(new Error(`端口 ${port} 已占用，请先停止原手机服务。`)));server.listen(port,'0.0.0.0',()=>server.close(resolve));}).catch(e=>{console.error(e.message);process.exit(1)});
const prepared=python(['prepare',...raw,'--json'],'pipe');
if(prepared.status!==0){console.error(prepared.stderr||'手机 HTTPS 准备失败。');process.exit(prepared.status??1)}
const config=JSON.parse(prepared.stdout);
const build=spawnSync('npm',['run','build'],{cwd:root,env,stdio:'inherit'});if(build.status!==0)process.exit(build.status??1);
const migrate=spawnSync('uv',['run','--project','apps/api','--locked','python','-m','ownwords.manage','migrate'],{cwd:root,env,stdio:'inherit'});if(migrate.status!==0)process.exit(migrate.status??1);
const children=[];let stopping=false;
function stop(code=0){if(stopping)return;stopping=true;for(const child of children){try{process.kill(-child.pid,'SIGTERM')}catch{child.kill('SIGTERM')}}setTimeout(()=>process.exit(code),1800).unref()}
function launch(args){const child=spawn('uv',['run','--project','apps/api','--locked',...args],{cwd:root,env,stdio:'inherit',detached:true});children.push(child);child.on('error',()=>stop(1));child.on('exit',code=>{if(!stopping)stop(code||1)})}
const worker=python(['worker-status'],'pipe');
if(worker.status===3)launch(['python','-m','ownwords.worker']);
else if(worker.status!==0){console.error('无法确认后台执行器状态，未启动手机服务。');process.exit(1)}
launch(['uvicorn','ownwords.mobile_access:create_mobile_app','--factory','--host','0.0.0.0','--port',String(config.port),'--ssl-keyfile',config.key,'--ssl-certfile',config.cert,'--no-proxy-headers']);
console.log(`\n有词手机入口：${config.address}\n证书描述文件：${config.profile}\n根证书 SHA-256：${config.ca_sha256}\n\n首次使用：将描述文件 AirDrop 到自己的 iPhone，手动安装并信任后，再用 Safari 打开地址。\n在另一终端执行 npm run mobile:pair 获取一次性配对码。\n电脑需保持开机；Ctrl+C 仅停止本次启动的进程。\n`);
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
