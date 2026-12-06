#!/usr/bin/python3
import importlib.util,importlib.machinery,subprocess,sys
from pathlib import Path
spec=importlib.util.spec_from_loader('deployer',importlib.machinery.SourceFileLoader('deployer','/usr/local/sbin/ownwords-deploy'));d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)
release=Path('/opt/ownwords/current').resolve();command=sys.argv[1] if len(sys.argv)>1 else 'status'
if command in ('bootstrap-invite','invite','reset-token'):
 args=['--username',sys.argv[2]] if command=='reset-token' and len(sys.argv)>2 else []
 d.py(release,'-m','ownwords.accounts',command,*args)
elif command in ('pair','revoke'):
 if d.environment(release).get('AUTH_ENABLED','').lower() in ('true','1','yes'):
  if command=='pair':raise SystemExit('账号模式请使用 ownwords-admin bootstrap-invite 初始化，或在设置中生成普通邀请码。')
  d.py(release,'-m','ownwords.accounts','revoke-sessions')
 else:d.py(release,'-m','ownwords.mobile',command,'--server')
elif command=='backup':print(d.backup(release))
elif command=='status':
 print('Version:',(release/'VERSION').read_text().strip());print('Auto-update:',Path('/etc/ownwords/auto-update').exists());d.py(release,release/'deploy/check_health.py')
elif command=='update':subprocess.run(['/usr/local/sbin/ownwords-deploy'],check=True)
elif command=='rollback':subprocess.run(['/usr/local/sbin/ownwords-deploy','--rollback'],check=True)
else:raise SystemExit('Use: ownwords-admin pair|revoke|backup|status|update|rollback|bootstrap-invite|invite|reset-token username')
