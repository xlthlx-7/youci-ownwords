import { spawnSync } from 'node:child_process';
import { root, env } from './env.mjs';
if(Number(process.versions.node.split('.')[0])!==24){console.error('请先使用 Node 24：nvm use');process.exit(1)}
for (const [cmd,args] of [['npm',['ci']], ['uv',['sync','--project','apps/api','--locked']], ['uv',['run','--project','apps/api','--locked','python','-m','ownwords.manage','migrate']]]) {
  const result=spawnSync(cmd,args,{cwd:root,env,stdio:'inherit'});
  if(result.status!==0){console.error(result.error?.message || '初始化失败，请检查上方输出。');process.exit(result.status||1)}
}
console.log('准备完成。npm run dev 启动应用；API 尚未配置时不影响材料保存。');
