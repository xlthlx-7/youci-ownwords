import importlib.util,io,json,secrets,tarfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from ownwords.mobile import prepare_server
from ownwords.mobile_access import create_server_app,issue_pairing,read_access
from ownwords.config import ROOT

def load_deployer():
 spec=importlib.util.spec_from_file_location('deployer_test',ROOT/'deploy/ownwords-deploy.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def test_public_ip_configuration_and_protected_api(app,monkeypatch):
 base=app.state.settings;remote=base.model_copy(update={'mobile_access_profile':'server'})
 prepare_server(base,'121.43.242.50');secret=read_access(remote)['secret'];prepare_server(base,'121.43.242.50');assert read_access(remote)['secret']==secret
 for host in ['127.0.0.1','192.168.1.2','https://121.43.242.50','121.43.242.50:8000']:
  with pytest.raises(ValueError):prepare_server(base,host)
 monkeypatch.setattr('ownwords.config.get_settings',lambda:base)
 application=create_server_app();proxy=ProxyHeadersMiddleware(application,trusted_hosts=['127.0.0.1'])
 with TestClient(proxy,base_url='https://121.43.242.50',client=('127.0.0.1',123)) as c:
  assert c.get('/api/v1/service-settings').status_code==401
  login=c.get('/mobile/login');assert 'ownwords-admin pair' in login.text and 'Tailscale' not in login.text and '同一 Wi-Fi' not in login.text
  code=issue_pairing(remote)
  assert c.post('/mobile/pair',json={'code':code},headers={'Origin':'https://121.43.242.50'}).status_code==200
  assert c.get('/api/v1/system').json()['mobile_network']=='server'
  assert c.get('/api/v1/service-settings').status_code==200
  assert c.post('/api/v1/expressions',json={},headers={'Origin':'https://evil.test'}).status_code==403

def test_archive_rejects_symlinks_traversal_and_credentials():
 d=load_deployer()
 for name in ['../etc/passwd','/etc/passwd','apps/api/.env','data/ownwords.sqlite3','apps/api/ownwords/../../.env','apps/web/dist/.env']:
  m=tarfile.TarInfo(name);m.size=1;assert not d.allowed_member(m)
 m=tarfile.TarInfo('apps/api/ownwords/link.py');m.type=tarfile.SYMTYPE;m.linkname='/etc/shadow';assert not d.allowed_member(m)
 for name in ['apps/api/ownwords/main.py','apps/web/dist/assets/app.js','VERSION']:
  assert d.allowed_member(tarfile.TarInfo(name))

def test_failed_health_restores_previous_code_and_database(tmp_path,monkeypatch):
 d=load_deployer();base=tmp_path/'opt';base.mkdir();state=tmp_path/'state';state.mkdir();config=tmp_path/'config';config.mkdir();(config/'public-ip').write_text('121.43.242.50');(config/'auto-update').touch()
 old=base/'old';old.mkdir();(old/'VERSION').write_text('a'*40);new=base/'new';new.mkdir();current=base/'current';current.symlink_to(old)
 for name,value in [('BASE',base),('STATE',state),('CONFIG',config),('CURRENT',current)]:monkeypatch.setattr(d,name,value)
 events=[];monkeypatch.setattr(d,'unpack',lambda *a:new);monkeypatch.setattr(d,'app_run',lambda *a,**kw:None);monkeypatch.setattr(d,'py',lambda *a,**kw:None)
 monkeypatch.setattr(d,'system',lambda action:events.append(action));monkeypatch.setattr(d,'backup',lambda old:'/snapshot');monkeypatch.setattr(d,'healthy',lambda release:False)
 restored=[];monkeypatch.setattr(d,'restore',lambda *a:restored.append(a))
 with pytest.raises(RuntimeError,match='health'):d.deploy(tmp_path/'artifact','b'*40)
 assert current.resolve()==old and restored==[(old,'/snapshot')]
 assert events==['stop','start','stop','start']
 assert not (config/'auto-update').exists()
 assert (state/'failed-version').read_text().strip()=='b'*40

@pytest.mark.parametrize('tamper',[False,True])
def test_update_uses_official_asset_api_and_both_digests(tmp_path,monkeypatch,tamper):
 import hashlib
 d=load_deployer();config=tmp_path/'config';config.mkdir();(config/'auto-update').touch();state=tmp_path/'state';state.mkdir()
 monkeypatch.setattr(d,'CONFIG',config);monkeypatch.setattr(d,'STATE',state);monkeypatch.setattr(d,'CURRENT',tmp_path/'current')
 version='c'*40;tag='server-'+version;content=b'tested application';digest=hashlib.sha256(content).hexdigest();prefix='https://api.github.com/repos/'+d.REPO
 assets=[]
 for i,name in enumerate(['ownwords.tar.gz','ownwords.tar.gz.sha256'],start=1):
  assets.append({'id':i,'name':name,'url':prefix+'/releases/assets/'+str(i),'browser_download_url':f'https://github.com/{d.REPO}/releases/download/{tag}/{name}','digest':'sha256:'+('0'*64 if tamper else digest)})
 calls=[]
 def download(url,path,limit,accept='application/vnd.github+json'):
  calls.append((url,accept))
  if url.endswith('/releases/latest'):path.write_text(json.dumps({'tag_name':tag,'assets':assets}))
  elif url.endswith('/1'):path.write_bytes(content)
  elif url.endswith('/2'):path.write_text(digest+'  ownwords.tar.gz\n')
  else:raise AssertionError('Unexpected URL')
 monkeypatch.setattr(d,'download',download);deployed=[];monkeypatch.setattr(d,'deploy',lambda archive,v:deployed.append(v))
 if tamper:
  with pytest.raises(ValueError,match='GitHub asset digest'):d.poll()
  assert not deployed
 else:
  d.poll();assert deployed==[version]
 assert calls[1:]==[(prefix+'/releases/assets/1','application/octet-stream'),(prefix+'/releases/assets/2','application/octet-stream')]

def test_download_retries_interruption_without_accepting_partial_content(tmp_path,monkeypatch):
 d=load_deployer();data=b'tested artifact';calls=[]
 class Response(io.BytesIO):
  def __init__(self,value,length):super().__init__(value);self.headers={'Content-Length':str(length)}
 class Opener:
  def open(self,*args,**kw):
   calls.append(1)
   return Response(data[:3] if len(calls)==1 else data,len(data))
 monkeypatch.setattr(d,'OPENER',Opener());monkeypatch.setattr(d.time,'sleep',lambda n:None)
 target=tmp_path/'asset'
 d.download('https://api.github.com/example',target,100)
 assert len(calls)==2 and target.read_bytes()==data
