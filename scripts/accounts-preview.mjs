import {spawnSync,spawn} from 'node:child_process';
import net from 'node:net';
import {root,env} from './env.mjs';
const port=8788;
await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve));});
const isolated={...env,STORAGE_ROOT:`${root}/outputs/accounts-preview`,DATABASE_URL:'',AUTH_ENABLED:'true',MOBILE_ACCESS_ENABLED:'false',APP_ALLOWED_ORIGINS:`http://127.0.0.1:${port}`,TEXT_BASE_URL:'',TEXT_MODEL:'',TEXT_API_KEY:'',STT_BASE_URL:'',STT_MODEL:'',STT_API_KEY:''};
function run(command,args){const result=spawnSync(command,args,{cwd:root,env:isolated,stdio:'inherit'});if(result.status!==0)process.exit(result.status||1);}
run('npm',['run','build']);
run('uv',['run','--project','apps/api','--locked','python','-m','ownwords.manage','migrate']);
run('uv',['run','--project','apps/api','--locked','python','-c',`
from sqlalchemy import select
from ownwords.config import get_settings
from ownwords.db import make_engine,sessions
from ownwords.models import Account
from ownwords.accounts import issue_invite
engine=make_engine(get_settings())
with sessions(engine)() as db:
 if not db.scalar(select(Account.id).limit(1)):
  print('管理员初始化邀请码（仅本地预览）：',issue_invite(db,bootstrap=True)['token'],flush=True)
engine.dispose()
`]);
console.log(`账号预览：http://127.0.0.1:${port}（独立数据，无 AI 调用）`);
const child=spawn('uv',['run','--project','apps/api','--locked','uvicorn','ownwords.main:app','--host','127.0.0.1','--port',String(port)],{cwd:root,env:isolated,stdio:'inherit'});
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>child.kill(signal));
child.on('error',error=>{console.error(error.message);process.exitCode=1;});
child.on('exit',code=>{process.exitCode=code||0;});
