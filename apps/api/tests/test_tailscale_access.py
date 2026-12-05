import secrets
import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from ownwords.mobile import prepare_tailscale
from ownwords.mobile_access import read_access,write_access,issue_pairing,create_tailscale_app,install_mobile_access

HOST='mac.tail123.ts.net'
ORIGIN='https://'+HOST

def test_remote_configuration_isolated_and_hostname_changes_revoke(app):
 base=app.state.settings
 write_access(base,{'secret':secrets.token_urlsafe(48),'hosts':['lan'],'origins':['https://lan']})
 lan=read_access(base)
 remote=base.model_copy(update={'mobile_access_profile':'tailscale'})
 prepare_tailscale(base,HOST,8765)
 first=read_access(remote)
 issue_pairing(remote)
 prepare_tailscale(base,HOST,8765)
 assert read_access(remote)['secret']==first['secret']
 prepare_tailscale(base,'other.tail123.ts.net',8765)
 assert read_access(remote)['secret']!=first['secret']
 assert read_access(remote)['pairing_hash']==''
 assert read_access(base)==lan
 assert not (base.storage_root/'mobile-tailscale/pki').exists()

@pytest.mark.parametrize('host',['https://mac.tail.ts.net','mac.ts.net','evil.test','mac.tail.ts.net:443','x..ts.net','bad_host.tail.ts.net','mac.tail.ts.net/path'])
def test_rejects_untrusted_hostnames(app,host):
 with pytest.raises(ValueError):prepare_tailscale(app.state.settings,host,8765)
 assert not (app.state.settings.storage_root/'mobile-tailscale/access.json').exists()

def test_serve_proxy_pairing_writes_and_public_funnel_rejection(app,monkeypatch):
 base=app.state.settings
 prepare_tailscale(base,HOST,8765)
 monkeypatch.setattr('ownwords.config.get_settings',lambda:base)
 remote_app=create_tailscale_app()
 proxy=ProxyHeadersMiddleware(remote_app,trusted_hosts=['127.0.0.1'])
 with TestClient(proxy,base_url='http://'+HOST,client=('127.0.0.1',12345)) as c:
  assert c.get('/mobile/login').status_code==400 # direct HTTP is never sufficient
  forwarded={'X-Forwarded-Proto':'https'}
  login=c.get('/mobile/login',headers=forwarded)
  assert login.status_code==200 and 'npm run remote:pair' in login.text
  assert '同一 Wi-Fi' not in login.text
  assert c.get('/api/v1/system',headers=forwarded).status_code==401
  remote=base.model_copy(update={'mobile_access_profile':'tailscale'})
  code=issue_pairing(remote)
  paired=c.post('/mobile/pair',json={'code':code},headers={**forwarded,'Origin':ORIGIN})
  assert paired.status_code==200 and 'Secure' in paired.headers['set-cookie']
  # Secure cookies require a HTTPS URL in the test client too (the backend sees proxy HTTPS).
  c.base_url=ORIGIN
  status=c.get('/api/v1/system',headers=forwarded)
  assert status.status_code==200 and status.json()['mobile_network']=='tailscale'
  assert c.post('/api/v1/expressions',json={},headers={**forwarded,'Origin':ORIGIN}).status_code==422
  assert c.post('/api/v1/expressions',json={},headers={**forwarded,'Origin':'https://evil.test'}).status_code==403
  assert c.get('/api/v1/system',headers={**forwarded,'Host':'evil.test'}).status_code==403
  assert c.get('/api/v1/system',headers={**forwarded,'Tailscale-Funnel-Request':'?1'}).status_code==403
  assert c.post('/mobile/logout',headers={**forwarded,'Origin':ORIGIN}).status_code==200
  assert c.get('/api/v1/system',headers=forwarded).status_code==401
 # Uvicorn accepts proxy headers only from its explicitly trusted loopback peer.
 with TestClient(proxy,base_url='http://'+HOST,client=('100.101.102.103',12345)) as c:
  assert c.get('/mobile/login',headers={'X-Forwarded-Proto':'https'}).status_code==400
