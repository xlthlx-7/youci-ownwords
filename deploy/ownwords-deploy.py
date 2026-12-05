#!/usr/bin/python3
"""Root-owned orchestrator. Release code/dependency installation always runs as ownwords."""
import argparse,fcntl,hashlib,http.client,json,os,re,shlex,shutil,subprocess,tarfile,tempfile,time,urllib.request,urllib.error,urllib.parse
from pathlib import Path,PurePosixPath
REPO='xlthlx-7/youci-ownwords'
BASE=Path('/opt/ownwords');DATA=Path('/var/lib/ownwords');STATE=Path('/var/lib/ownwords-deploy')
CONFIG=Path('/etc/ownwords')
CURRENT=BASE/'current';ENV=CONFIG/'app.env';UV='/usr/local/bin/uv'

def run(*args,**kw):return subprocess.run(list(map(str,args)),check=True,text=True,**kw)

def environment(release):
 values={}
 for line in ENV.read_text().splitlines():
  if line.strip() and not line.lstrip().startswith('#'):
   key,value=line.split('=',1);values[key]=shlex.split(value)[0] if value.strip() else ''
 return {'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':str(DATA),'UV_CACHE_DIR':str(DATA/'.cache/uv'),'UV_PYTHON_INSTALL_DIR':str(BASE/'python'),'PYTHONPATH':str(release/'apps/api'),**values}

def app_run(release,*argv,capture=False):
 return run('/usr/sbin/runuser','-u','ownwords','--','/usr/bin/env','-i',*[f'{k}={v}' for k,v in environment(release).items()],*argv,cwd=release,capture_output=capture)

def py(release,*args,capture=False):return app_run(release,release/'apps/api/.venv/bin/python',*args,capture=capture)

def set_current(release):
 temp=BASE/'.current-new';temp.unlink(missing_ok=True);temp.symlink_to(release);temp.replace(CURRENT)

def system(action):run('systemctl',action,'ownwords-api.service','ownwords-worker.service')

def healthy(release):
 for _ in range(30):
  try:py(release,release/'deploy/check_health.py',capture=True);return True
  except subprocess.CalledProcessError:time.sleep(2)
 return False

def backup(release):
 result=py(release,'-m','ownwords.backup',capture=True);path=Path(result.stdout.strip())
 if not path.is_relative_to(DATA/'backups') or not (path/'ownwords.sqlite3').is_file():raise RuntimeError('Invalid backup result')
 # Preserve API configuration and access sessions separately from release code.
 for name in ['service-settings.json','server-access/access.json']:
  src=DATA/name
  if src.exists():
   target=path/'configuration'/name;run('/usr/sbin/runuser','-u','ownwords','--','mkdir','-p',target.parent)
   run('/usr/sbin/runuser','-u','ownwords','--','cp','--',src,target)
 return str(path)

def restore(release,snapshot):
 # Run file operations unprivileged; an app-owned symlink cannot trick root into copying secrets.
 code="""import shutil,sys
from pathlib import Path
root=Path('/var/lib/ownwords');source=Path(sys.argv[1])/'ownwords.sqlite3'
for name in ['ownwords.sqlite3-wal','ownwords.sqlite3-shm']:(root/name).unlink(missing_ok=True)
shutil.copyfile(source,root/'ownwords.sqlite3')
"""
 py(release,'-c',code,snapshot)

def allowed_member(member):
 p=PurePosixPath(member.name)
 if p.is_absolute() or '..' in p.parts or '\\' in member.name:return False
 if not member.isfile():return False
 name=str(p)
 if name in ['VERSION','apps/api/pyproject.toml','apps/api/uv.lock','apps/api/alembic.ini','deploy/check_health.py']:return True
 if name.startswith(('apps/api/ownwords/','apps/api/migrations/')):return p.suffix in ('.py','.json','.html')
 if name.startswith('apps/web/dist/'):return not any(part.startswith('.') for part in p.parts)
 return False

def unpack(archive,version):
 if not re.fullmatch('[0-9a-f]{40}',version):raise ValueError('Invalid commit SHA')
 target=BASE/'releases'/version
 if target.exists():raise RuntimeError('Release directory already exists; inspect it before retrying')
 stage=Path(tempfile.mkdtemp(prefix='.release-',dir=BASE/'releases'))
 try:
  total=0
  with tarfile.open(archive,'r:gz') as tar:
   members=tar.getmembers()
   if len(members)>3000:raise ValueError('Too many files')
   seen=set()
   for member in members:
    if not allowed_member(member) or member.name in seen:raise ValueError('Unsafe release member')
    seen.add(member.name);total+=member.size
    if total>200*1024*1024:raise ValueError('Release too large')
    path=stage/member.name;path.parent.mkdir(parents=True,exist_ok=True)
    with tar.extractfile(member) as source,path.open('wb') as dest:shutil.copyfileobj(source,dest)
    path.chmod(0o644)
  if (stage/'VERSION').read_text().strip()!=version:raise ValueError('Release version mismatch')
  for name in ['apps/web/dist/index.html','apps/api/ownwords/mobile_access.py','apps/api/uv.lock']:
   if not (stage/name).is_file():raise ValueError('Incomplete release')
  stage.chmod(0o755);stage.rename(target);run('chown','-R','ownwords:ownwords',target)
 except BaseException:
  shutil.rmtree(stage,ignore_errors=True);raise
 return target

def deploy(archive,version):
 old=CURRENT.resolve() if CURRENT.is_symlink() else None
 if old and (old/'VERSION').read_text().strip()==version:print('Already deployed',version);return
 release=unpack(archive,version)
 try:
  index_path=CONFIG/'package-index'
  index=index_path.read_text().strip() if index_path.exists() else 'https://mirrors.aliyun.com/pypi/simple'
  parsed=urllib.parse.urlsplit(index)
  if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:raise ValueError('Package index must be an unauthenticated HTTPS URL')
  # Export exact versions and hashes from the committed lock, then change only the download source.
  # This avoids silently rewriting uv.lock when switching from PyPI to a domestic mirror.
  requirements=release/'apps/api/runtime-requirements.txt'
  app_run(release,UV,'venv','--python','3.12','--no-python-downloads',release/'apps/api/.venv')
  app_run(release,UV,'export','--project',release/'apps/api','--locked','--no-dev','--no-emit-project','--format','requirements-txt','--output-file',requirements,capture=True)
  app_run(release,UV,'pip','sync','--python',release/'apps/api/.venv/bin/python','--index-url',index,'--require-hashes','--only-binary',':all:',requirements)
  app_run(release,UV,'pip','install','--python',release/'apps/api/.venv/bin/python','--index-url',index,'--no-deps','--editable',release/'apps/api')
 except BaseException:shutil.rmtree(release);raise
 system('stop');snapshot=None
 try:
  if old or (DATA/'ownwords.sqlite3').is_file():snapshot=backup(old or release)
  py(release,'-m','ownwords.manage','migrate')
  public_ip=(CONFIG/'public-ip').read_text().strip()
  py(release,'-m','ownwords.mobile','prepare','--server','--host',public_ip)
  set_current(release);system('start')
  if not healthy(release):raise RuntimeError('New release failed health checks')
 except BaseException:
  system('stop')
  if snapshot:restore(old or release,snapshot)
  if old:
   set_current(old);system('start')
  else:CURRENT.unlink(missing_ok=True)
  (CONFIG/'auto-update').unlink(missing_ok=True)
  # Failed versions remain available for diagnosis, never automatically retry them.
  (STATE/'failed-version').write_text(version+'\n')
  raise
 state={'version':version,'previous':str(old) if old else None,'snapshot':snapshot,'deployed_at':int(time.time())}
 (STATE/'state.json').write_text(json.dumps(state,indent=2)+'\n');print('Deployed',version)

class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if not newurl.startswith('https://'):raise ValueError('Non-HTTPS redirect rejected')
  return super().redirect_request(req,fp,code,msg,headers,newurl)
OPENER=urllib.request.build_opener(HTTPSRedirect(),urllib.request.ProxyHandler({}))
def download(url,path,limit,accept='application/vnd.github+json'):
 for attempt in range(3):
  try:
   with OPENER.open(urllib.request.Request(url,headers={'User-Agent':'OwnWords-deploy','Accept':accept,'X-GitHub-Api-Version':'2022-11-28'}),timeout=30) as source,path.open('wb') as target:
    size=0
    while block:=source.read(16*1024):
     size+=len(block)
     if size>limit:raise ValueError('Download too large')
     target.write(block)
    expected=source.headers.get('Content-Length')
    if expected is not None and size!=int(expected):raise http.client.IncompleteRead(b'',int(expected)-size)
   return
  except (urllib.error.URLError,OSError,http.client.HTTPException) as exc:
   path.unlink(missing_ok=True)
   if isinstance(exc,urllib.error.HTTPError) and exc.code<500 and exc.code!=429:raise
   if attempt==2:raise
   print(f'Transient download failure; retry {attempt+2}/3',flush=True);time.sleep(2*(attempt+1))

def poll():
 if not (CONFIG/'auto-update').exists():print('Automatic deployment paused');return
 with tempfile.TemporaryDirectory(prefix='ownwords-update-') as folder:
  folder=Path(folder);metadata=folder/'release.json'
  try:download(f'https://api.github.com/repos/{REPO}/releases/latest',metadata,1024*1024)
  except urllib.error.HTTPError as e:
   if e.code==404:print('No published release yet');return
   raise
  info=json.loads(metadata.read_text());tag=info.get('tag_name','')
  if info.get('draft') or info.get('prerelease') or not re.fullmatch('server-[0-9a-f]{40}',tag):raise ValueError('Latest release is not an approved server release')
  version=tag[7:]
  if CURRENT.is_symlink() and (CURRENT/'VERSION').read_text().strip()==version:print('Already current');return
  if (STATE/'failed-version').exists() and (STATE/'failed-version').read_text().strip()==version:raise RuntimeError('This version previously failed; deploy a new commit or inspect manually')
  assets={a['name']:a for a in info['assets']}
  for name,limit in [('ownwords.tar.gz',50*1024*1024),('ownwords.tar.gz.sha256',200)]:
   asset=assets[name];asset_id=asset['id']
   if not isinstance(asset_id,int) or isinstance(asset_id,bool) or asset_id<=0:raise ValueError('Invalid artifact ID')
   url=f'https://api.github.com/repos/{REPO}/releases/assets/{asset_id}'
   if asset['url']!=url or asset['browser_download_url']!=f'https://github.com/{REPO}/releases/download/{tag}/{name}':raise ValueError('Unexpected artifact URL')
   # The official asset API avoids the slow github.com release-page connection.
   download(url,folder/name,limit,accept='application/octet-stream')
  digest=(folder/'ownwords.tar.gz.sha256').read_text().split()[0]
  if not re.fullmatch('[0-9a-f]{64}',digest) or hashlib.sha256((folder/'ownwords.tar.gz').read_bytes()).hexdigest()!=digest:raise ValueError('Artifact checksum mismatch')
  if assets['ownwords.tar.gz'].get('digest')!='sha256:'+digest:raise ValueError('GitHub asset digest mismatch')
  deploy(folder/'ownwords.tar.gz',version)

def rollback():
 state=json.loads((STATE/'state.json').read_text());old=Path(state['previous']) if state.get('previous') else None
 if not old or old.parent!=BASE/'releases' or not old.is_dir() or not state.get('snapshot'):raise RuntimeError('No previous release with matching database snapshot')
 (CONFIG/'auto-update').unlink(missing_ok=True)
 system('stop');restore(old,state['snapshot']);set_current(old);system('start')
 if not healthy(old):raise RuntimeError('Rollback health check failed')
 print('Rolled back; automatic deployment paused. Practice data created after the snapshot is not in the restored database.')

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--archive',type=Path);parser.add_argument('--version');parser.add_argument('--rollback',action='store_true');args=parser.parse_args()
 STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
 with (STATE/'lock').open('w') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if args.rollback:rollback()
  elif args.archive:
   if not args.version:parser.error('--archive requires --version')
   deploy(args.archive,args.version)
  else:poll()
