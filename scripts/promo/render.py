"""Render an original, editable Youci promotional film. No production data/API.
Run with Pillow installed: python scripts/promo/render.py
Uses macOS say and FFmpeg. Output is in outputs/promo-youci.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import subprocess, math, json, wave, struct

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/promo-youci'; ASSETS=OUT/'assets'
ASSETS.mkdir(parents=True,exist_ok=True)
FONT='/System/Library/Fonts/Hiragino Sans GB.ttc'
EN='/System/Library/Fonts/Avenir Next.ttc'
BLUE='#3567DF'; DARK='#202A3E'; MUTED='#71809A'; BG='#F4F7FC'
FPS=24; W=720; H=1280
SCENES=[
 (5.0,'英文看得懂不少，一开口，却没词了？'),
 (4.0,'试试，把一个单词连到自己身上。'),
 (5.5,'什么事让你觉得，自己其实挺能撑过来的？'),
 (5.0,'刚搬到新城市时很孤单，后来，慢慢有了自己的生活。'),
 (7.0,'韧性，也可以是那个，在陌生城市慢慢安顿下来的自己。'),
 (6.0,'心理学中的自我参照效应发现，信息和自己联系起来，有助于记忆。'),
 (5.5,'再试着说出来。从自己的经历出发，练习自己的英文。'),
 (4.0,'有词。把自己的故事，练成自己的英文。'),
]

def font(size,en=False):return ImageFont.truetype(EN if en else FONT,size)
def txt(d,xy,s,size=30,fill=DARK,en=False):d.text(xy,s,font=font(size,en),fill=fill,stroke_width=0)
def box(d,b,fill='white',radius=25,outline=None):d.rounded_rectangle(b,radius,fill=fill,outline=outline,width=2)
def wrap(d,text,size,width,en=False):
    lines=[]; line=''
    tokens=text.split(' ') if en else list(text)
    for token in tokens:
        if token=='\n':
            lines.append(line);line='';continue
        candidate=(line+' '+token if line and en else line+token)
        if d.textlength(candidate,font=font(size,en))>width and line:lines.append(line);line=token
        else:line=candidate
    if line:lines.append(line)
    return lines
def para(d,text,x,y,size=30,width=600,fill=DARK,en=False,gap=1.55):
    for line in wrap(d,text,size,width,en):txt(d,(x,y),line,size,fill,en);y+=size*gap
    return y
def pill(d,x,y,text,active=True):
    wid=d.textlength(text,font=font(22))+34
    box(d,(x,y,x+wid,y+43),'#E7EFFF' if active else '#EEF1F7',13)
    txt(d,(x+17,y+8),text,22,BLUE if active else MUTED)
def base():
    im=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(im)
    d.ellipse((360,-220,1000,420),fill='#E8EFFF')
    txt(d,(46,44),'有词',29,BLUE);txt(d,(118,48),'OwnWords',23,MUTED,True)
    return im,d
def title(d,kicker,main):
    txt(d,(46,143),kicker,23,BLUE)
    para(d,main,46,195,49,625,gap=1.35)
def subtitle(d,text):
    lines=wrap(d,text,27,606)
    y=1170-len(lines)*41
    for line in lines:
        width=d.textlength(line,font=font(27));txt(d,((720-width)/2,y),line,27,DARK);y+=41
def frame(index,t,duration):
    im,d=base(); p=min(1,t/duration)
    if index==0:
        title(d,'给「高输入 · 低输出」的你','看得懂，\n却说不出来？')
        for j,(a,b) in enumerate([('英文文章','看懂了'),('美剧字幕','跟上了'),('轮到自己','……')]):
            y=435+j*126;box(d,(46,y,674,y+100));txt(d,(75,y+28),a,31)
            txt(d,(492,y+32),b,26,BLUE if j<2 else MUTED)
        txt(d,(50,875),'那些背过的词，怎么用来表达自己？',27,MUTED)
    elif index==1:
        title(d,'换一种开始','让单词，\n和你有关。')
        box(d,(46,440,674,805))
        txt(d,(79,490),'resilience',69,BLUE,True);txt(d,(82,590),'韧性 · 从困难中恢复的能力',29,MUTED)
        for x,label in [(82,'经历'),(238,'感受'),(394,'偏好')]:pill(d,x,695,label)
    elif index==2:
        title(d,'01 / 聊一句自己的事','从一个问题开始')
        box(d,(46,345,674,950));txt(d,(79,390),'resilience',53,DARK,True)
        txt(d,(81,471),'韧性',26,MUTED);txt(d,(80,555),'有词',23,BLUE)
        box(d,(78,608,642,818),'#ECF2FF',25)
        q='什么事让你觉得，自己其实挺能撑过来的？'; count=min(len(q),int(t*16))
        para(d,q[:count],105,642,34,500)
        txt(d,(81,876),'中文、英文，都可以。',24,MUTED)
        txt(d,(526,350),'交互示意',18,MUTED)
    elif index==3:
        title(d,'02 / 不需要什么大故事','一点生活，就够了')
        txt(d,(48,373),'我的回答',24,MUTED)
        box(d,(46,425,674,708),BLUE)
        para(d,'刚搬到新城市时很孤单，后来慢慢有了自己的生活。',79,473,37,560,fill='white')
        pill(d,48,757,'生活里的适应');pill(d,277,757,'自己的感受')
        txt(d,(48,851),'演示回答 · 非真实用户记录',21,MUTED)
    elif index==4:
        title(d,'03 / 长出自己的英文','这个词，有了画面')
        box(d,(46,340,674,1020))
        en='Moving to a new city was lonely at first, but I slowly built a life of my own. That’s resilience to me.'
        count=min(len(en),int(t*47))
        para(d,en[:count],79,382,35,558,en=True,gap=1.45)
        d.line((80,695,640,695),fill='#E5EBF5',width=2)
        txt(d,(80,730),'我的记忆锚点',23,BLUE)
        para(d,'在陌生城市，慢慢安顿下来的自己。',80,786,34,550)
        pill(d,80,938,'resilience')
    elif index==5:
        title(d,'一点心理学','与自己有关，\n更有记忆线索')
        box(d,(46,435,674,880));txt(d,(80,486),'自我参照效应',42,BLUE)
        para(d,'把信息与自己联系起来，\n有助于记忆。',80,585,34,550)
        txt(d,(80,781),'从「一个词」到「我的生活」',26,MUTED)
        txt(d,(48,936),'Rogers, Kuiper & Kirker · 1977',20,MUTED,True)
        txt(d,(48,974),'研究支持设计思路，非本产品效果验证',20,MUTED)
    elif index==6:
        title(d,'04 / 再开口说一次','把记忆，练成表达')
        pill(d,46,325,'看中文说英文');pill(d,282,325,'看问题自由回答',False)
        box(d,(46,411,674,613));para(d,'刚搬到新城市时很孤单，后来慢慢有了自己的生活。',80,449,31,550)
        box(d,(46,646,674,1002));txt(d,(80,681),'我的回答',25,DARK)
        for j in range(43):
            ht=9+34*abs(math.sin(j*1.8+t*4));x=84+j*13
            d.rounded_rectangle((x,782-ht,x+6,782+ht),3,fill=BLUE)
        para(d,'Moving to a new city was lonely at first…',80,856,27,550,en=True,fill=MUTED)
        txt(d,(80,956),'录音 · 字幕 · 回放 · 反馈',22,BLUE)
        txt(d,(527,414),'交互示意',18,MUTED)
    else:
        d.ellipse((245,285,475,515),fill=BLUE)
        txt(d,(291,342),'有词',64,'white')
        txt(d,(191,575),'有词 · OwnWords',43,DARK)
        txt(d,(79,710),'把自己的故事，',46,DARK)
        txt(d,(79,785),'练成自己的英文。',46,BLUE)
        txt(d,(80,941),'你的 resilience，是哪件小事？',28,MUTED)
    captions=[s[1] for s in SCENES]
    subtitle(d,captions[index])
    d.rounded_rectangle((46,1221,674,1225),2,fill='#DFE6F3')
    elapsed=sum(s[0] for s in SCENES[:index])+t
    d.rounded_rectangle((46,1221,46+628*elapsed/sum(s[0] for s in SCENES),1225),2,fill=BLUE)
    # Brief fade-in on each beat, avoiding a blank gap between screens.
    a=min(1,t/.23)
    if a<1:im=Image.blend(Image.new('RGB',(W,H),BG),im,a)
    return im

def run(args,**kwargs):return subprocess.run(args,check=True,**kwargs)
def main():
    durations=[]; timeline=[];offset=0
    for i,(duration,speech) in enumerate(SCENES):
        audio=ASSETS/f'voice-{i}.aiff'
        run(['say','-v','Tingting','-r','185','-o',str(audio),speech])
        actual=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(audio)]))
        duration=max(duration,actual+.35);durations.append(duration)
        timeline.append({'start':offset,'duration':duration,'narration':speech});offset+=duration
        wav=ASSETS/f'voice-{i}.wav'
        run(['ffmpeg','-y','-v','error','-i',str(audio),'-af',f'apad,atrim=duration={duration}', '-ar','48000','-ac','1',str(wav)])
        proc=subprocess.Popen(['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','720x1280','-r',str(FPS),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p',str(ASSETS/f'scene-{i}.mp4')],stdin=subprocess.PIPE)
        for n in range(round(duration*FPS)):
            img=frame(i,n/FPS,duration)
            if n==round(duration*FPS/2):img.save(ASSETS/f'scene-{i}.jpg',quality=94)
            proc.stdin.write(img.tobytes())
        proc.stdin.close()
        if proc.wait()!=0:raise RuntimeError('FFmpeg render failed')
        print(f'Scene {i+1}/{len(SCENES)} rendered ({duration:.1f}s)',flush=True)
    for typ,ext in [('scene','mp4'),('voice','wav')]:
        (ASSETS/f'{typ}.txt').write_text('\n'.join(f"file '{typ}-{i}.{ext}'" for i in range(len(SCENES))))
        run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(ASSETS/f'{typ}.txt'),'-c','copy',str(ASSETS/f'{typ}-all.{ext}')])
    # Original, quiet electronic pulse. No licensed music or third-party audio.
    rate=48000
    with wave.open(str(ASSETS/'music.wav'),'wb') as w:
        w.setparams((1,2,rate,0,'NONE','not compressed'))
        data=bytearray()
        for n in range(int(offset*rate)):
            t=n/rate; beat=t%0.625
            note=[261.63,329.63,392,493.88][int(t/2.5)%4]
            v=.025*math.exp(-beat*9)*math.sin(2*math.pi*note*t)+.012*math.sin(2*math.pi*130.81*t)
            v*=min(1,t/1.5,(offset-t)/2)
            data.extend(struct.pack('<h',int(v*32767)))
        w.writeframes(data)
    run(['ffmpeg','-y','-v','error','-i',str(ASSETS/'scene-all.mp4'),'-i',str(ASSETS/'voice-all.wav'),'-i',str(ASSETS/'music.wav'),'-filter_complex','[1:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[v][2:a]amix=inputs=2:duration=first:normalize=0[a]','-map','0:v','-map','[a]','-vf','scale=1080:1920','-c:v','libx264','-preset','fast','-crf','19','-c:a','aac','-b:a','192k','-movflags','+faststart',str(OUT/'有词-把单词连到自己-竖屏初版.mp4')])
    (OUT/'timeline.json').write_text(json.dumps(timeline,ensure_ascii=False,indent=2))
    def stamp(sec):
        ms=round(sec*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    (OUT/'字幕.srt').write_text('\n\n'.join(f"{i+1}\n{stamp(s['start'])} --> {stamp(s['start']+s['duration'])}\n{s['narration']}" for i,s in enumerate(timeline))+'\n')
    sheet=Image.new('RGB',(720,640),'white')
    for i in range(8):
        thumb=Image.open(ASSETS/f'scene-{i}.jpg');thumb.thumbnail((180,320));sheet.paste(thumb,((i%4)*180,(i//4)*320))
    sheet.save(OUT/'分镜预览.jpg',quality=95)
    cover,_=base();d=ImageDraw.Draw(cover)
    title(d,'给「高输入 · 低输出」的你','你背过这个词，\n也经历过它。')
    box(d,(46,450,674,890));txt(d,(80,510),'resilience',69,BLUE,True)
    para(d,'在陌生城市，\n慢慢安顿下来的自己。',80,650,38,560)
    txt(d,(49,1050),'把自己的故事，练成自己的英文。',31,DARK)
    cover.resize((1080,1920),Image.Resampling.LANCZOS).save(OUT/'封面.jpg',quality=96)
    print(str(OUT),flush=True)
if __name__=='__main__':main()
