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
