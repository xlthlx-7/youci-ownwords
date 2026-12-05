import {spawnSync} from 'node:child_process';
import {root} from './env.mjs';
const command=process.argv[2]||'status';
if(!['pair','status','backup','revoke','update','rollback'].includes(command))throw new Error('Unsupported server command');
const result=spawnSync('ssh',['-i',`${root}/outputs/deploy/ownwords-admin`,'-o','IdentitiesOnly=yes','-o',`UserKnownHostsFile=${root}/outputs/deploy/known_hosts`,'-o','StrictHostKeyChecking=yes','root@121.43.242.50','ownwords-admin',command],{cwd:root,stdio:'inherit'});
process.exit(result.status??1);
