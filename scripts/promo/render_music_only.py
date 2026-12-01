"""Text-led promo, with an original rhythmic music bed and no speech.
Run: /private/tmp/youci-video-env/bin/python scripts/promo/render_music_only.py
"""
from pathlib import Path
import subprocess, math, wave, struct, random, json
from PIL import Image, ImageDraw
from render import base, txt, para, box, pill, font, BLUE, DARK, MUTED, BG

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/promo-youci/music-only'
ASSETS=OUT/'assets'
ASSETS.mkdir(parents=True,exist_ok=True)
FPS=24; BPM=112; BEAT=60/BPM
BEATS=[8,8,8,8,12,8,8,8]
DURATIONS=[n*BEAT for n in BEATS]
LABELS=['看得懂，说不出','让单词和自己有关','聊一句自己的事','一点生活就够了','自己的英文和记忆锚点','自我参照效应','把记忆练成表达','有词']

def center(d,y,text,size=46,fill=DARK,en=False):
    w=d.textlength(text,font=font(size,en));txt(d,((720-w)/2,y),text,size,fill,en)

def render(i,t):
    im,d=base();beat=t/BEAT
    # Every title appears in a short upward motion; content stays still to read.
    dy=round(14*max(0,1-t/.25))
    if i==0:
        pill(d,46,151,'给高输入、低输出的你')
        txt(d,(46,280+dy),'看英文：懂了',56)
        if beat>=2:txt(d,(46,386),'自己说：卡了',56,BLUE)
        box(d,(46,602,674,875))
        txt(d,(80,652),'脑子里认识很多词',34)
        txt(d,(80,734),'却不知道怎么说自己。',34)
        txt(d,(48,1045),'有没有这种感觉？',31,MUTED)
    elif i==1:
        txt(d,(46,180+dy),'试试，让一个词',47)
        txt(d,(46,253),'和你的生活连起来。',47,BLUE)
        box(d,(46,438,674,890))
        txt(d,(80,496),'resilience',69,BLUE,True)
        txt(d,(82,601),'韧性',34)
        for x,s in [(80,'经历'),(248,'感受'),(416,'偏好')]:pill(d,x,710,s)
        txt(d,(80,807),'从「释义」到「和我有关」',25,MUTED)
    elif i==2:
        pill(d,46,151,'01 / 聊一句自己的事')
        txt(d,(46,252+dy),'不用先想英文',49)
        box(d,(46,393,674,953));txt(d,(80,440),'resilience',47,BLUE,True)
        txt(d,(80,546),'有词',24,MUTED)
        box(d,(78,601,642,817),'#EAF1FF')
        q='哪件小事让你觉得，自己还挺能扛的？'
        para(d,q[:min(len(q),int(t*25))],106,643,35,500)
        txt(d,(80,877),'说说自己的事就好。',25,MUTED)
    elif i==3:
        pill(d,46,151,'02 / 一点生活就够了')
        txt(d,(46,252+dy),'不一定是大风大浪',47)
        txt(d,(48,410),'我的回答',26,MUTED)
        box(d,(46,476,674,800),BLUE)
        para(d,'刚搬到新城市时很孤单，后来慢慢有了自己的生活。',80,529,38,555,fill='white')
        pill(d,47,860,'适应新生活');pill(d,266,860,'自己的感受')
    elif i==4:
        pill(d,46,151,'03 / 长出自己的英文')
        txt(d,(46,252+dy),'这次，例句里有你',48)
        box(d,(46,380,674,1050))
        en='Moving to a new city was lonely at first, but I slowly built a life of my own. That’s resilience to me.'
        para(d,en[:min(len(en),int(t*70))],80,423,34,552,en=True,gap=1.5)
        d.line((80,743,640,743),fill='#E3EAF5',width=2)
        txt(d,(80,780),'记忆锚点',24,BLUE)
        para(d,'在陌生城市，\n慢慢安顿下来的自己。',80,838,36,550)
        pill(d,80,973,'resilience')
    elif i==5:
        pill(d,46,151,'一点心理学')
        txt(d,(46,252+dy),'记单词，也可以',47)
        txt(d,(46,325),'从记得自己开始。',47,BLUE)
        box(d,(46,501,674,905))
        txt(d,(80,552),'自我参照效应',41,BLUE)
        para(d,'把信息和自己联系起来，\n有助于记忆。',80,652,33,550)
        txt(d,(48,981),'Rogers, Kuiper & Kirker · 1977',20,MUTED,True)
        txt(d,(48,1023),'研究支持设计思路，非本产品效果验证',20,MUTED)
    elif i==6:
        pill(d,46,151,'04 / 再开口说一次')
        txt(d,(46,252+dy),'把记忆，练成表达',48)
        pill(d,46,378,'看中文说英文');pill(d,296,378,'看问题自由回答',False)
        box(d,(46,477,674,999))
        para(d,'刚搬到新城市时很孤单，后来慢慢有了自己的生活。',80,525,31,550)
        txt(d,(80,684),'我的回答',23,MUTED)
        for j in range(42):
            h=10+25*abs(math.sin(j*1.7+t*6));x=84+j*13
            d.rounded_rectangle((x,786-h,x+6,786+h),3,fill=BLUE)
        para(d,'Moving to a new city was lonely at first…',80,859,28,550,en=True,fill=MUTED)
        txt(d,(80,953),'录音 · 字幕 · 回放 · 反馈',23,BLUE)
    else:
        d.ellipse((256,274,464,482),fill=BLUE)
        center(d,324,'有词',64,'white')
        center(d,553,'有词 · OwnWords',43)
        center(d,709,'把自己的故事，',46)
        center(d,788,'练成自己的英文。',46,BLUE)
        center(d,1011,'你的 resilience，是哪件小事？',27,MUTED)
    if i in (2,3,4,6):txt(d,(46,1140),'产品交互示意 · 示例内容',19,MUTED)
    # Music beat indicator, kept outside the reading area.
    for j in range(4):
        color=BLUE if int(beat)%4==j else '#DDE5F4'
        d.ellipse((46+j*17,1219,53+j*17,1226),fill=color)
    txt(d,(542,1208),f'{i+1:02d} / 08',19,MUTED,True)
    return im

def make_music(total):
    # Original 112 BPM synth track: rounded kick, clap, hats, bass and plucks.
    rate=48000;rng=random.Random(112)
    chords=[(261.63,329.63,392),(220,261.63,329.63),(174.61,220,261.63),(196,246.94,293.66)]
    path=ASSETS/'原创节奏配乐.wav'
    with wave.open(str(path),'wb') as w:
        w.setparams((2,2,rate,0,'NONE','not compressed'));buf=bytearray()
        for n in range(round(total*rate)):
            t=n/rate;b=t/BEAT;phase=t%BEAT;half=t%(BEAT/2);bar=int(b/4);chord=chords[(bar//2)%4]
            kick=.29*math.exp(-phase*28)*math.sin(2*math.pi*(48*phase+42*.025*(1-math.exp(-phase/.025))))
            noise=rng.uniform(-1,1)
            clap=.07*noise*math.exp(-phase*35) if int(b)%4 in (1,3) else 0
            hat=.023*noise*math.exp(-half*110)
            bass=.064*math.sin(2*math.pi*(chord[0]/2)*t)*(.65+.35*math.exp(-phase*7))
            note=chord[int(b*2)%3]*2
            pluck=.045*math.exp(-half*13)*math.sin(2*math.pi*note*t)
            fade=max(0,min(1,t/.4,(total-t)/1.2))
            v=math.tanh((kick+clap+hat+bass+pluck)*fade)
            left=int(v*28000);right=int((v*.97)*28000)
            buf.extend(struct.pack('<hh',left,right))
            if len(buf)>192000:w.writeframes(buf);buf.clear()
        w.writeframes(buf)
    return path

def main():
    timeline=[];offset=0
    for i,dur in enumerate(DURATIONS):
        count=round(dur*FPS);dur=count/FPS
        proc=subprocess.Popen(['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','720x1280','-r',str(FPS),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(ASSETS/f'part-{i}.mp4')],stdin=subprocess.PIPE)
        for n in range(count):
            img=render(i,n/FPS)
            if n==count//2:img.save(ASSETS/f'part-{i}.jpg',quality=95)
            proc.stdin.write(img.tobytes())
        proc.stdin.close()
        if proc.wait():raise RuntimeError('Video rendering failed')
        timeline.append({'start':offset,'duration':dur,'screen':LABELS[i]});offset+=dur
        print(f'{i+1}/8 screens rendered',flush=True)
    (ASSETS/'parts.txt').write_text('\n'.join(f"file 'part-{i}.mp4'" for i in range(8)))
    subprocess.run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(ASSETS/'parts.txt'),'-c','copy',str(ASSETS/'picture.mp4')],check=True)
    music=make_music(offset)
    final=OUT/'有词-文字节奏版-无口播.mp4'
    subprocess.run(['ffmpeg','-y','-v','error','-i',str(ASSETS/'picture.mp4'),'-i',str(music),'-map','0:v','-map','1:a','-vf','scale=1080:1920','-af','loudnorm=I=-18:TP=-1.5:LRA=8','-c:v','libx264','-preset','fast','-crf','19','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',str(final)],check=True)
    (OUT/'timeline.json').write_text(json.dumps(timeline,ensure_ascii=False,indent=2))
    sheet=Image.new('RGB',(1080,960),'white')
    for i in range(8):
        img=Image.open(ASSETS/f'part-{i}.jpg');img.thumbnail((270,480));sheet.paste(img,((i%4)*270,(i//4)*480))
    sheet.save(OUT/'分镜预览.jpg',quality=95)
    render(0,2).resize((1080,1920),Image.Resampling.LANCZOS).save(OUT/'封面.jpg',quality=95)
    print(f'Finished: {offset:.2f}s / {final}',flush=True)

if __name__=='__main__':main()
