"""Build an allowlisted, reproducible source + prebuilt-web release (never user data)."""
import argparse,gzip,hashlib,io,re,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def package(version,output):
 if not re.fullmatch('[0-9a-f]{40}',version):raise ValueError('version must be a full commit SHA')
 files={}
 for folder in ['apps/api/ownwords','apps/api/migrations']:
  for p in (ROOT/folder).rglob('*'):
   if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix in ('.py','.json','.html'):files[p.relative_to(ROOT).as_posix()]=p.read_bytes()
 for name in ['apps/api/pyproject.toml','apps/api/uv.lock','apps/api/alembic.ini','deploy/check_health.py']:
  files[name]=(ROOT/name).read_bytes()
 for p in (ROOT/'apps/web/dist').rglob('*'):
  if p.is_file() and not p.is_symlink() and not p.name.startswith('prototype-') and 'intro' not in p.relative_to(ROOT/'apps/web/dist').parts:
   files[p.relative_to(ROOT).as_posix()]=p.read_bytes()
 if 'apps/web/dist/index.html' not in files:raise ValueError('build the frontend first')
 files['VERSION']=(version+'\n').encode()
 output=Path(output);output.mkdir(parents=True,exist_ok=True);target=output/'ownwords.tar.gz'
 with target.open('wb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as zipped,tarfile.open(fileobj=zipped,mode='w') as tar:
  for name,data in sorted(files.items()):
   info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o644;info.mtime=0;tar.addfile(info,io.BytesIO(data))
 digest=hashlib.sha256(target.read_bytes()).hexdigest()
 (output/'ownwords.tar.gz.sha256').write_text(digest+'  ownwords.tar.gz\n')
 print(f'Packaged {len(files)} files, SHA-256 {digest}')
 return target
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--version',required=True);parser.add_argument('--output',default='outputs/server-release');args=parser.parse_args();package(args.version,args.output)
