"""Explicit-run female narration for the MG promo; no user learning data."""
from pathlib import Path
import json,subprocess
import httpx
from ownwords.config import Settings,ROOT

OUT=ROOT/'outputs/promo-youci/mg-v3'
LINES=[
 ('认识很多词，开口却卡住','英文看得懂，轮到自己说，却突然没词了。',4.0),
 ('让单词与自己连接','也许，可以让单词先和自己发生点关系。',3.8),
 ('引出个人记忆','比如韧性。哪件小事，让你觉得自己还挺能扛的？',4.8),
 ('在城市中安顿下来','刚搬到新城市时很孤单。后来，慢慢有了自己的生活。',5.8),
 ('自己的英文与记忆锚点','那个慢慢安顿下来的自己，就是这个词的记忆锚点。',7.4),
 ('自我参照效应','心理学里，这叫自我参照效应。把信息和自己联系起来，有助于记忆。',6.0),
 ('开口练习','再试着说出来。看中文说英文，或者看问题自由回答。',5.2),
 ('有词','有词。把自己的故事，练成自己的英文。',3.8),
]
STYLE='请逐字朗读给定中文原文，不增删文字。这是一支设计精致的生活与学习类品牌短片。采用细腻、知性、有亲近感的成年女性旁白：普通话自然，声线清透温润，发音清晰，情绪克制而真诚。像一位有见解的女性向朋友解释自己的发现，不是客服，不是卖货，不是新闻联播。语句连贯，按意思分组，逗号处不要机械地每次停顿，不拖长尾音，不耳语，不刻意压低声音，不做夸张感叹。整段保持一致人物和音色。'

def main():
    OUT.mkdir(parents=True,exist_ok=True);assets=OUT/'assets';assets.mkdir(exist_ok=True)
    settings=Settings()
    if settings.text_base_url.rstrip('/')!='https://api.openai.com/v1':raise SystemExit('Unexpected provider; no data sent.')
    timeline=[];offset=0
    with httpx.Client(timeout=httpx.Timeout(90,connect=15)) as client:
        for i,(scene,line,minimum) in enumerate(LINES):
            raw=assets/f'voice-{i}.wav'
            direction=('开头略快，带一点共鸣与真实疑问，轻轻强调「自己说」。' if i==0 else '语气舒缓一点，讲一件普通生活小事，不煽情。' if i==3 else '结尾温暖、坚定，品牌名有词读成 you ci。' if i==7 else '中等语速，前后语气自然衔接。')
            if not raw.exists():
                response=client.post(settings.text_base_url.rstrip('/')+'/audio/speech',headers={'Authorization':'Bearer '+settings.text_api_key.get_secret_value()},json={'model':'gpt-4o-mini-tts','voice':'coral','input':line,'instructions':STYLE+direction,'response_format':'wav','speed':1.0})
                if response.status_code!=200:
                    try:code=response.json().get('error',{}).get('code','unknown')
                    except ValueError:code='non_json_error'
                    raise SystemExit(f'Voice {i}: HTTP {response.status_code}, code={code}. No automatic retry.')
                if not response.content.startswith(b'RIFF'):raise SystemExit('Unexpected audio format.')
                raw.write_bytes(response.content)
            spoken=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(raw)]))
            tempo=[1.18,1.15,1.18,1.06,1.12,1.18,1.20,1.10][i]
            spoken/=tempo
            duration=round(max(minimum,spoken+.18)*30)/30
            timeline.append({'scene':scene,'text':line,'start':offset,'duration':duration,'spoken_duration':spoken,'tempo':tempo,'voice':'coral','ai_generated':True})
            offset+=duration
            print(f'Voice {i+1}/8: {spoken:.2f}s / scene {duration:.2f}s',flush=True)
    (OUT/'timeline.json').write_text(json.dumps(timeline,ensure_ascii=False,indent=2))
    print(f'Total: {offset:.2f}s',flush=True)
if __name__=='__main__':main()
