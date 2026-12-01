"""Explicit local-only preview/final validation with synthetic speech; no text AI call."""
import json
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from ownwords.config import ROOT, Settings
from ownwords.main import create_app
from ownwords.worker import process_next
from ownwords.providers.transcription import transcription_provider


def main():
    configured=Settings()
    if not configured.preview_available: raise SystemExit('Local preview is not configured')
    with tempfile.TemporaryDirectory(prefix='ownwords-live-preview-') as location:
        root=Path(location);settings=configured.model_copy(update={'storage_root':root,'database_url':''})
        config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['settings']=settings;command.upgrade(config,'head')
        aiff,wav=root/'sample.aiff',root/'sample.wav'
        subprocess.run(['/usr/bin/say','-v','Samantha','-o',str(aiff),'I took ownership of the handover.'],check=True,capture_output=True)
        subprocess.run([settings.ffmpeg_path,'-nostdin','-loglevel','error','-i',str(aiff),'-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)],check=True,capture_output=True)
        app=create_app(settings)
        with TestClient(app) as client:
            saved=client.post('/api/v1/expressions',json={'client_request_id':str(uuid4()),'title':'实时预览工程验证','source':'custom','sentences':[{'en':'I took ownership of the handover.','zh':'我主动承担交接工作。'}]}).json()
            unit=next(u for u in client.get('/api/v1/expressions/'+saved['id']+'/training').json()['units'] if u['kind']=='sentence')
            attempt=client.post('/api/v1/training/attempts',json={'client_request_id':str(uuid4()),'unit_id':unit['id'],'stage':1,'focus':'scene'}).json()
            endpoint='/api/v1/training/attempts/'+attempt['id']
            started=time.monotonic()
            response=client.post(endpoint+'/preview',files={'audio':('preview.wav',wav.read_bytes(),'audio/wav')})
            preview_seconds=round(time.monotonic()-started,2)
            assert response.status_code==200,response.text
            preview=response.json()
            assert not preview['skipped'] and 'ownership' in preview['text'].lower(),preview
            assert client.get(endpoint).json()['hints_used']==0
            assert client.post(endpoint+'/caption-viewed').json()['hints_used']==1
            assert client.post(endpoint+'/caption-viewed').json()['hints_used']==1
            uploaded=client.post('/api/v1/transcriptions',data={'attempt_id':attempt['id'],'upload_key':str(uuid4())},files={'audio':('final.wav',wav.read_bytes(),'audio/wav')})
            assert uploaded.status_code==202
            started=time.monotonic();process_next(app.state.session_factory,settings,transcription_provider(settings));final_seconds=round(time.monotonic()-started,2)
            final=client.get('/api/v1/jobs/'+uploaded.json()['job_id']).json()
            assert final['status']=='succeeded' and 'ownership' in final['text'].lower()
            report={'passed':True,'synthetic_audio_only':True,'cloud_calls':0,'preview':preview,'preview_processing_seconds':preview_seconds,'final_text':final['text'],'final_processing_seconds':final_seconds,'hint_events':client.get(endpoint).json()['hints_used']}
            (ROOT/'docs/validation/recording-preview-live.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
