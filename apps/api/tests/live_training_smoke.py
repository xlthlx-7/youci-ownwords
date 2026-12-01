"""Explicit paid text feedback + local small.en verification with synthetic speech only."""
import json
import sys
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from ownwords.config import Settings, ROOT
from ownwords.main import create_app
from ownwords.providers.transcription import transcription_provider
from ownwords.worker import process_next
from ownwords.providers.text import CloudTextProvider
from test_ai import material


def main():
    configured=Settings()
    if configured.stt_provider!='local' or not configured.stt_configured or not configured.text_configured:
        raise SystemExit('Configure local STT and text AI first')
    report={'synthetic_audio_only':True,'stt':'local small.en','text_model':configured.text_model,'cases':[]}
    output=ROOT/'docs/validation/m3-live-results.json'
    selected=sys.argv[sys.argv.index('--case')+1] if '--case' in sys.argv else None
    if selected and output.exists():
        old=json.loads(output.read_text())
        if old.get('text_model')==configured.text_model:
            report['cases']=[x for x in old['cases'] if x['case']!=selected and x['mastery']==x['expected']]
    with tempfile.TemporaryDirectory(prefix='ownwords-training-') as location:
        root=Path(location)
        settings=configured.model_copy(update={'storage_root':root,'database_url':''})
        migration=Config(str(ROOT/'apps/api/alembic.ini'));migration.attributes['settings']=settings;command.upgrade(migration,'head')
        app=create_app(settings)
        class RecordingProvider(CloudTextProvider):
            last=None
            def complete(self,*args):
                self.last=super().complete(*args)
                return self.last
        judge=RecordingProvider(settings)
        with TestClient(app) as client:
            saved=client.post('/api/v1/expressions',json={**material()['material'],'source':'word','original_text':'用于工程验证的虚构素材，不是用户经历。','client_request_id':str(uuid4())}).json()
            training=client.get('/api/v1/expressions/'+saved['id']+'/training').json()
            for name,text,stage,focus,hint,expected in [
                ('target_variant','I took ownership of the handover.',1,'word',False,'independent'),
                ('hinted','I took ownership of the handover.',1,'word',True,'assisted'),
                ('scene_paraphrase','I handled the handover.',4,'scene',False,'independent'),
                ('word_missing','I handled the handover.',1,'word',False,'needs_practice'),
            ]:
                if selected and name!=selected: continue
                aiff,wav=root/(name+'.aiff'),root/(name+'.wav')
                subprocess.run(['/usr/bin/say','-v','Samantha','-o',str(aiff),text],check=True,capture_output=True)
                subprocess.run([settings.ffmpeg_path,'-nostdin','-loglevel','error','-i',str(aiff),str(wav)],check=True,capture_output=True)
                unit=next(u for u in training['units'] if u['kind']==('sentence' if stage==1 else 'paragraph'))
                start=client.post('/api/v1/training/attempts',json={'client_request_id':str(uuid4()),'unit_id':unit['id'],'stage':stage,'focus':focus,'target':'take ownership' if focus=='word' else ''})
                assert start.status_code==201,start.text
                attempt=start.json()
                if hint: assert client.post('/api/v1/training/attempts/'+attempt['id']+'/hint').status_code==200
                uploaded=client.post('/api/v1/transcriptions',data={'attempt_id':attempt['id'],'upload_key':str(uuid4())},files={'audio':(wav.name,wav.read_bytes(),'audio/wav')})
                assert uploaded.status_code==202,uploaded.text
                started=time.monotonic()
                process_next(app.state.session_factory,settings,transcription_provider(settings))
                speech_seconds=round(time.monotonic()-started,2)
                transcript=client.get('/api/v1/jobs/'+uploaded.json()['job_id']).json()
                assert transcript['status']=='succeeded',transcript
                submitted=client.post('/api/v1/training/attempts/'+attempt['id']+'/evaluate',json={'client_request_id':str(uuid4()),'transcription_job_id':transcript['id'],'answer':transcript['text']})
                assert submitted.status_code==202,submitted.text
                started=time.monotonic()
                process_next(app.state.session_factory,settings,transcription_provider(settings),judge)
                result=client.get('/api/v1/training/attempts/'+attempt['id']).json()
                item={'case':name,'spoken':text,'transcript':transcript['text'],'stt_seconds':speech_seconds,'feedback_seconds':round(time.monotonic()-started,2),'expected':expected,'mastery':result['mastery'],'status':result['status'],'feedback':result['feedback']}
                if result['status']=='failed':
                    item['invalid_feedback']=judge.last
                    item['error']=client.get('/api/v1/jobs/'+submitted.json()['job_id']).json()['error_message']
                report['cases'].append(item);output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
                print(json.dumps({k:v for k,v in item.items() if k!='feedback'},ensure_ascii=False),flush=True)
                assert result['mastery']==expected,'Live feedback differs; inspect report'
                if name=='word_missing':
                    weak=result['feedback']['weak_spots'][0]
                    drill=client.post('/api/v1/training/attempts/'+attempt['id']+'/drills/0',json={'answer':weak['quote']}).json()
                    assert drill['recalled'] and client.get('/api/v1/training/attempts/'+attempt['id']).json()['mastery']=='needs_practice'
            report['passed']=True
            output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print('Real local transcription and text feedback passed; temporary database only.',flush=True)

if __name__=='__main__': main()
