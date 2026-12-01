"""Generate two short AI voice auditions using existing OpenAI settings.
Explicit run only; no production learning data or secrets written to output.
PYTHONPATH=apps/api apps/api/.venv/bin/python scripts/promo/voice_samples.py
"""
from pathlib import Path
import json
import subprocess
import httpx
from ownwords.config import Settings, ROOT

TEXT='英文看得懂不少，一开口，却没词了？试试把一个单词，连到自己的生活里。'
VARIANTS=[
    ('A-温柔女声','marin','用自然标准的普通话朗读输入原文，不添加任何内容。温柔、亲近的年轻成年女声，像向朋友分享自己的小发现。开头带轻微好奇，不要播音腔、广告腔或夸张表演。中等偏快但清晰的语速，按语义自然停顿，不逐字断开。问号有轻微起伏，最后一句温暖放松。'),
    ('B-清爽中性声','cedar','用自然标准的普通话朗读输入原文，不添加任何内容。清爽、放松的成年中性声线，声音轻一点，像朋友聊天。明亮有精神但不亢奋，不要压低声音，不要播音腔、广告腔或煽情。中等偏快但清晰的语速，停顿简洁自然，问句真实地带一点好奇，结尾轻松。'),
]

def main():
    settings=Settings()
    if settings.text_base_url.rstrip('/')!='https://api.openai.com/v1':
        raise SystemExit('Expected the configured official OpenAI endpoint; no request sent.')
    out=ROOT/'outputs/promo-youci/voice-auditions';out.mkdir(parents=True,exist_ok=True)
    meta=[]
    with httpx.Client(timeout=httpx.Timeout(90,connect=15)) as client:
        for label,voice,instructions in VARIANTS:
            raw=out/f'{label}-raw.wav';final=out/f'{label}.mp3'
            if not raw.exists():
                response=client.post(settings.text_base_url.rstrip('/')+'/audio/speech',headers={'Authorization':'Bearer '+settings.text_api_key.get_secret_value()},json={'model':'gpt-4o-mini-tts','voice':voice,'input':TEXT,'instructions':instructions,'response_format':'wav','speed':1.0})
                if response.status_code!=200:
                    try:code=response.json().get('error',{}).get('code','unknown')
                    except ValueError:code='non_json_error'
                    raise SystemExit(f'{label}: HTTP {response.status_code}; code={code}. No automatic retry.')
                if not response.content.startswith(b'RIFF'):raise SystemExit('Unexpected audio format.')
                raw.write_bytes(response.content)
            subprocess.run(['ffmpeg','-y','-v','error','-i',str(raw),'-af','loudnorm=I=-16:TP=-1.5:LRA=9','-c:a','libmp3lame','-b:a','192k',str(final)],check=True)
            duration=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(final)]))
            meta.append({'label':label,'voice':voice,'model':'gpt-4o-mini-tts','text':TEXT,'instructions':instructions,'duration_seconds':duration,'ai_generated':True})
            print(f'{label}: {duration:.2f}s; {final.name}',flush=True)
    (out/'auditions.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
