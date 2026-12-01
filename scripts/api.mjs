import { spawnSync } from 'node:child_process';
import { root, env } from './env.mjs';
const args={test:['pytest','apps/api/tests'],backup:['python','-m','ownwords.backup'],migrate:['python','-m','ownwords.manage','migrate']}[process.argv[2]];
if(!args)process.exit(1);
const result=spawnSync('uv',['run','--project','apps/api','--locked',...args],{cwd:root,env,stdio:'inherit'});
process.exit(result.status??1);
