"""Original 2D motion graphics, dynamic score and female narration.
Requires Pillow, FFmpeg and the generated mg-v3/timeline.json.
Existing videos and application code remain untouched.
"""
from pathlib import Path
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont
import json,math,random,wave,struct,subprocess

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/promo-youci/mg-v3';A=OUT/'assets'
FPS=30;W=720;H=1280
BLUE='#3567DF';NAVY='#152D58';INK='#20314F';MUTED='#7787A1'
WHITE='#FAFCFF';PALE='#E8EFFC';PEACH='#FFC9A7';TEAL='#58BEAE';YELLOW='#FFD57B'
TIMELINE=json.loads((OUT/'timeline.json').read_text())
TARGET='resilience';MEANING='韧性'
END_QUESTION='你的 resilience，是哪件小事？'
VIDEO_NAME='有词-MG动效女声版.mp4'

@lru_cache(maxsize=256)
def font(size,en=False,bold=False):
    return ImageFont.truetype('/System/Library/Fonts/HelveticaNeue.ttc' if en else '/System/Library/Fonts/Hiragino Sans GB.ttc',size,index=(1 if bold else 0) if en else (2 if bold else 0))
def text(d,x,y,s,size=30,fill=INK,en=False,bold=False):d.text((x,y),s,font=font(size,en,bold),fill=fill)
def centered(d,y,s,size=40,fill=INK,en=False,bold=False):
    text(d,(W-d.textlength(s,font=font(size,en,bold)))/2,y,s,size,fill,en,bold)
def paragraph(d,s,x,y,size=30,width=590,fill=INK,en=False,bold=False,spacing=1.5):
    line='';lines=[]
    for token in (s.split(' ') if en else s):
        if token=='\n':lines.append(line);line='';continue
        candidate=(line+' '+token if line and en else line+token)
        if d.textlength(candidate,font=font(size,en,bold))>width and line:lines.append(line);line=token
        else:line=candidate
    if line:lines.append(line)
    for l in lines:text(d,x,y,l,size,fill,en,bold);y+=size*spacing
    return y
def rect(d,b,fill,r=25,outline=None,width=2):d.rounded_rectangle(tuple(round(v) for v in b),r,fill=fill,outline=outline,width=width)
def ease(x):x=max(0,min(1,x));return 1-(1-x)**3
def smooth(x):x=max(0,min(1,x));return x*x*(3-2*x)
def lerp(a,b,t):return a+(b-a)*t
def color(a,b,p):
    a=tuple(int(a[i:i+2],16) for i in (1,3,5));b=tuple(int(b[i:i+2],16) for i in (1,3,5))
    return tuple(round(lerp(x,y,p)) for x,y in zip(a,b))
def curve(points,n=80):
    p0,p1,p2,p3=points;result=[]
    for j in range(n+1):
        p=j/n;q=1-p
        result.append((q**3*p0[0]+3*q*q*p*p1[0]+3*q*p*p*p2[0]+p**3*p3[0],q**3*p0[1]+3*q*q*p*p1[1]+3*q*p*p*p2[1]+p**3*p3[1]))
    return result
def draw_path(d,points,p,fill=BLUE,width=5):
    pts=points[:max(2,int(len(points)*max(0,min(1,p))))];d.line(pts,fill=fill,width=width,joint='curve')
    return pts[-1]
def brand(d,dark=False):
    text(d,46,42,'有词',27,'#EDF3FF' if dark else BLUE,bold=True)
    text(d,115,45,'OwnWords',22,'#AEBFE0' if dark else MUTED,en=True)
def circle(d,x,y,r,fill,outline=None,width=2):d.ellipse((x-r,y-r,x+r,y+r),fill=fill,outline=outline,width=width)
def user(d,x,y,s=1,fill=BLUE):
    circle(d,x,y-24*s,17*s,fill)
    rect(d,(x-27*s,y,x+27*s,y+45*s),fill,round(23*s))
def spark(d,x,y,s=1,fill=BLUE):
    pts=[(x,y-14*s),(x+4*s,y-4*s),(x+14*s,y),(x+4*s,y+4*s),(x,y+14*s),(x-4*s,y+4*s),(x-14*s,y),(x-4*s,y-4*s)]
    d.polygon(pts,fill=fill)
def home(d,x,y,s,fill=BLUE):
    d.polygon([(x,y),(x+32*s,y-26*s),(x+64*s,y),(x+64*s,y+48*s),(x,y+48*s)],fill=fill)
    rect(d,(x+26*s,y+17*s,x+41*s,y+48*s),WHITE,2)
def subtitle(d,i,t):
    # Semantic chunks keep the text light; timing follows the generated take.
    chunks=[['英文看得懂','轮到自己说，却突然没词了'],['让单词先和自己发生点关系'],['比如韧性','哪件小事，让你觉得自己还挺能扛？'],['刚搬到新城市时很孤单','后来，慢慢有了自己的生活'],['慢慢安顿下来的自己','就是这个词的记忆锚点'],['自我参照效应','把信息和自己联系起来，有助于记忆'],['再试着说出来','看中文说英文，或看问题自由回答'],['把自己的故事，练成自己的英文']][i]
    spoken=TIMELINE[i]['spoken_duration'];idx=min(len(chunks)-1,int(t/max(.1,spoken/len(chunks))))
    s=chunks[idx];dark=i in (0,5);fg='#EAF0FF' if dark else INK
    f=25 if len(s)<24 else 23
    centered(d,1160,s,f,fg)

def city(d,t,x0=0,y0=0,scale=1,mini=False):
    """A lonely evening becomes a lived-in city; restrained parallax and light."""
    p=smooth((t-1.8)/3)
    def xy(x,y):return (x0+x*scale,y0+y*scale)
    def r(b,fill,rad=8):rect(d,(*xy(b[0],b[1]),*xy(b[2],b[3])),fill,round(rad*scale))
    def c(x,y,rr,fill):xx,yy=xy(x,y);circle(d,xx,yy,rr*scale,fill)
    # Horizon, architecture and windows are linked to adaptation, not decor.
    c(565,230-25*p,46,color('#CFDDF6',YELLOW,p))
    for j,(x,y,w,h) in enumerate([(20,340,130,350),(165,255,155,435),(338,320,125,370),(485,220,174,470)]):
        drift=math.sin(t*.35+j)*3 if not mini else 0
        r((x+drift,y,x+w+drift,y+h),color('#BECDE6','#95B4D8',p))
        for row in range(int(h/60)-1):
            for col in range(2):
                lit=p>(((row+col+j)%5)/6)
                r((x+22+col*52+drift,y+32+row*60,x+46+col*52+drift,y+62+row*60),YELLOW if lit else '#DCE6F5',3)
    r((0,688,720,714),'#C2D1E7',0)
    # A small person, a home and a plant: an ordinary life taking shape.
    px=lerp(205,332,ease(t/3.5));xx,yy=xy(px,654)
    circle(d,xx,yy-36*scale,15*scale,PEACH)
    rect(d,(xx-18*scale,yy-18*scale,xx+18*scale,yy+29*scale),BLUE,round(13*scale))
    d.line([xy(px-8,683),xy(px-12,705)],fill=NAVY,width=max(1,round(7*scale)))
    d.line([xy(px+8,683),xy(px+14,705)],fill=NAVY,width=max(1,round(7*scale)))
    if p>.35:
        r((555,645,590,689),PEACH)
        d.line([xy(572,647),xy(572,595)],fill=TEAL,width=max(1,round(5*scale)))
        for sx,sy in [(557,610),(578,596),(588,620)]:c(sx,sy,13,TEAL)
    if p>.7:
        for dx in [-70,80]:
            xx,yy=xy(px+dx,650);circle(d,xx,yy-24*scale,12*scale,PEACH)
            rect(d,(xx-15*scale,yy-9*scale,xx+15*scale,yy+29*scale),TEAL if dx<0 else '#E1A079',round(9*scale))

def frame(i,t):
    dark=i in (0,5)
    im=Image.new('RGB',(W,H),NAVY if dark else WHITE);d=ImageDraw.Draw(im);brand(d,dark)
    dur=TIMELINE[i]['duration']
    if i==0:
        # Words arrive quickly, then hit a narrow blocked exit.
        centered(d,167,'认识很多词',54,'white',bold=True)
        words=[('adapt',-3,410),(TARGET,1,520),('support',-2,630),('experience',0,740)]
        for j,(word,_,y) in enumerate(words):
            p=ease((t-j*.15)/.85);x=lerp(-330,58+(j%2)*40,p)
            width=d.textlength(word,font=font(31,True))+44
            rect(d,(x,y,x+width,y+66),'#284674',17)
            text(d,x+22,y+12,word,31,'#DBE7FF',True)
        path=curve([(396,535),(535,555),(437,745),(535,755)])
        draw_path(d,path,ease((t-.35)/1.2),'#6F99F4',5)
        if t>.5:
            for k in range(3):
                pt=path[int(((t*.7+k*.3)%1)*(len(path)-1))]
                circle(d,*pt,5,'#AFC8FF')
        if t>1:
            bounce=8*math.sin(t*13)*math.exp(-max(0,t-1.8)*2)
            rect(d,(528+bounce,655,550+bounce,850),PEACH,10)
            text(d,573,708,'…',46,'white',True)
        if t>1.8:
            centered(d,949,'开口，还是卡住。',49,'white',bold=True)
            if int(t*2)%2:rect(d,(603,966,608,1005),YELLOW,1)
    elif i==1:
        centered(d,164,'换一个连接方式',49,bold=True)
        center=(360,630)
        nodes=[(148,420,'经历'),(563,468,'感受'),(170,866,'偏好')]
        for j,(x,y,label) in enumerate(nodes):
            f=ease((t-.25-j*.13)/1.25)
            path=curve([(360,630),(360,y),(x,630),(x,y)])
            end=draw_path(d,path,f,BLUE,4)
            if f<1:circle(d,*end,7,PEACH)
            elif t>1.5:
                pt=path[int(((t*.32+j*.25)%1)*(len(path)-1))]
                circle(d,*pt,6,TEAL)
            size=52*ease((t-j*.1)/.5)
            if size>2:circle(d,x,y,size,PALE)
            text(d,x-30,y-18,label,30,BLUE)
        circle(d,*center,132,BLUE)
        tw=d.textlength(TARGET,font=font(42,True,True))
        text(d,360-tw/2,583,TARGET,42,'white',True,True)
        mw=d.textlength(MEANING,font=font(30))
        text(d,360-mw/2,650,MEANING,30,'#DCE7FF')
        circle(d,544,877,49,PEACH);user(d,544,875,.65,NAVY)
        draw_path(d,curve([(360,755),(355,925),(440,930),(498,878)]),ease((t-.8)/1.2),TEAL,5)
        centered(d,1030,'词汇 × 你自己',33,BLUE)
    elif i==2:
        # A question grows out of the word, instead of another full-screen UI.
        text(d,48,167,'从一个词，聊到你',46,bold=True)
        rect(d,(48,311,355,386),BLUE,22)
        text(d,77,324,'resilience',38,'white',True,True)
        path=curve([(322,386),(540,390),(500,470),(575,524)])
        draw_path(d,path,ease(t/.8),BLUE,4)
        e=ease((t-.25)/.6);top=lerp(584,550,e)
        rect(d,(48,top,672,top+300),PALE,38)
        d.polygon([(550,top),(589,top-31),(602,top)],fill=PALE)
        q='哪件小事，让你觉得\n自己还挺能扛的？'
        paragraph(d,q[:min(len(q),int(max(0,t-.3)*36))],86,top+61,39,548,bold=True,spacing=1.55)
        text(d,52,958,'不用先组织英文。',30,MUTED)
        text(d,52,1013,'先说说自己的事。',30,BLUE)
    elif i==3:
        # Illustrated life sequence, moving from cool evening to warm belonging.
        p=smooth((t-1)/2.4)
        d.rectangle((0,122,720,1040),fill=color('#EFF3FB','#FFF3E6',p))
        city(d,t,0,170,1)
        text(d,48,167,'刚搬到一座陌生城市',41,NAVY,bold=True)
        if t<dur*.48:
            text(d,49,974,'有点孤单。',39,NAVY)
        else:
            text(d,49,943,'后来，',33,NAVY)
            text(d,49,996,'慢慢有了自己的生活。',36,NAVY,bold=True)
        # Curved blue path is carried across the film as the memory thread.
        pts=curve([(72,904),(215,867),(420,949),(644,891)])
        end=draw_path(d,pts,ease(t/3),BLUE,4);circle(d,*end,6,BLUE)
    elif i==4:
        text(d,48,157,'这个词，有了你的画面',43,bold=True)
        # A tilted illustrated memory becomes a small collectible memory anchor.
        photo=Image.new('RGB',(490,265),'#FFF0DF');pd=ImageDraw.Draw(photo)
        city(pd,5,-8,-250,.69,True)
        # Keep the memory thumbnail intentionally sparse and quiet.
        angle=lerp(-5,0,ease(t/.9));photo=photo.rotate(angle,Image.Resampling.BICUBIC,expand=True,fillcolor=WHITE)
        im.paste(photo,((720-photo.width)//2,260));d=ImageDraw.Draw(im)
        text(d,61,583,'Moving to a new city was',32,INK,True)
        text(d,61,631,'lonely at first, but I slowly',32,INK,True)
        text(d,61,679,'built a life of my own.',32,INK,True)
        # Annotation draws under the target word, then rests.
        text(d,61,756,'That’s resilience to me.',36,BLUE,True,True)
        endx=lerp(188,373,ease((t-1)/.8))
        d.line([(188,807),(endx,807)],fill=BLUE,width=4)
        d.line((61,868,659,868),fill='#DDE5F2',width=2)
        text(d,61,910,'我的记忆锚点',23,MUTED)
        text(d,61,958,'在陌生城市，',34,NAVY)
        text(d,61,1010,'慢慢安顿下来的自己。',34,NAVY,bold=True)
    elif i==5:
        centered(d,157,'为什么是「自己的事」？',41,'white',bold=True)
        # One moving signal connects factual information to a personal network.
        nodes=[(128,451,'经历'),(584,475,'情感'),(149,828,'偏好'),(571,836,'记忆')]
        for j,(x,y,s) in enumerate(nodes):
            pts=curve([(x,y),(x,630),(360,y),(360,635)])
            end=draw_path(d,pts,ease((t-j*.16)/1.2),'#6F9BF4',3)
            circle(d,x,y,52,'#284674');text(d,x-28,y-17,s,28,'#E6EEFF')
            phase=(t*.5+j*.25)%1
            pt=pts[min(len(pts)-1,int(phase*(len(pts)-1)))];circle(d,*pt,6,PEACH)
        circle(d,360,635,97,BLUE);text(d,324,599,'自己',37,'white',bold=True)
        centered(d,971,'自我参照效应',39,'white',bold=True)
        centered(d,1031,'与自己联系起来，有助于记忆',26,'#C3D4F3')
        text(d,47,1110,'Rogers et al., 1977 · 研究并非产品效果验证',17,'#A9BDDF')
    elif i==6:
        text(d,48,158,'再把它，说出来',49,bold=True)
        # Waveform emerges from a central mic and expands into a response.
        e=ease(t/.8);cx=360
        for j in range(47):
            h=(10+41*abs(math.sin(j*1.7+t*6)))*e;x=76+j*12
            rect(d,(x,552-h,x+6,552+h),BLUE,3)
        circle(d,360,754,63,BLUE)
        rect(d,(348,724,372,761),'white',11)
        d.arc((337,735,383,780),0,180,fill='white',width=4)
        d.line((360,780,360,793),fill='white',width=4);d.line((347,793,373,793),fill='white',width=4)
        rect(d,(48,320,672,429),PALE,24)
        mode='看中文说英文' if t<dur*.5 else '看问题自由回答'
        centered(d,351,mode,33,BLUE)
        paragraph(d,'Moving to a new city was lonely at first…',68,924,30,580,en=True,fill=INK)
        centered(d,1064,'录音 / 实时字幕 / 回放 / 反馈',24,MUTED)
    else:
        # A thread draws itself into the brand mark, then settles.
        pts=curve([(84,409),(110,153),(622,789),(626,431)])
        draw_path(d,pts,ease(t/.8),'#9BB7F4',5)
        r=93*ease(t/.45);circle(d,360,439,r,BLUE)
        if t>.12: centered(d,393,'有词',56,'white',bold=True)
        centered(d,608,'有词 · OwnWords',38,NAVY)
        centered(d,786,'把自己的故事，',44,NAVY,bold=True)
        centered(d,857,'练成自己的英文。',44,BLUE,bold=True)
        if t>.7:centered(d,1036,END_QUESTION,26,MUTED)
    if i in (2,3,4,6):text(d,47,1099,'动画演示 · 示例内容',17,MUTED)
    subtitle(d,i,t)
    text(d,48,1230,'AI 合成配音',15,'#8A9ABA' if dark else '#8A97AA')
    return im

def score(total):
    """Original stereo score with arrangement changes and intentional breaks."""
    rate=48000;rng=random.Random(38);bpm=116;beat=60/bpm
    path=A/'original-score.wav'; starts=[s['start'] for s in TIMELINE]
    chordseq=[(261.63,329.63,392),(220,261.63,329.63),(174.61,220,261.63),(196,246.94,293.66)]
    with wave.open(str(path),'wb') as w:
        w.setparams((2,2,rate,0,'NONE','not compressed'));buf=bytearray();scene=0
        for n in range(round(total*rate)):
            t=n/rate
            while scene<7 and t>=starts[scene+1]:scene+=1
            local=t-starts[scene];b=t/beat;phase=t%beat;half=t%(beat/2)
            ch=chordseq[(int(b)//8)%4];noise=rng.uniform(-1,1)
            density=[1,.72,.2,.38,.48,.22,1,.35][scene]
            kick=.24*math.exp(-phase*31)*math.sin(2*math.pi*(47*phase+40*.022*(1-math.exp(-phase/.022))))
            clap=.055*noise*math.exp(-phase*39) if int(b)%4 in (1,3) else 0
            hat=.022*noise*math.exp(-half*145)
            bass=.05*math.sin(2*math.pi*(ch[0]/2)*t)*(.7+.3*math.exp(-phase*7))
            pluck=.037*math.exp(-half*12)*math.sin(2*math.pi*ch[int(b*2)%3]*2*t)
            pad=sum(math.sin(2*math.pi*f*t) for f in ch)*.008
            # Opening dropout accentuates the stuck cursor; question has space.
            gap=.12 if scene==0 and local>2.4 else 1
            v=(density*(kick+clap+hat)*gap+bass*.65+pluck*(.7 if scene in (3,4) else 1)+pad)
            # Brief synthesized transition sweeps, no downloaded/licensed audio.
            if local<.22 and scene>0:
                env=math.sin(math.pi*local/.22)**2
                v+=.035*noise*env
            if scene==7:
                v+=.023*math.exp(-local*1.5)*sum(math.sin(2*math.pi*f*2*t) for f in chordseq[0])
            fade=max(0,min(1,t/.3,(total-t)/1.1));v=math.tanh(v*fade)
            buf.extend(struct.pack('<hh',int(v*28000),int(v*27200)))
            if len(buf)>192000:w.writeframes(buf);buf.clear()
        w.writeframes(buf)
    return path

def run(args):subprocess.run(args,check=True)
def stamp(sec):
    ms=round(sec*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
def main():
    for i,s in enumerate(TIMELINE):
        target=A/f'mg-{i}.mp4';count=round(s['duration']*FPS)
        p=subprocess.Popen(['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','720x1280','-r',str(FPS),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(target)],stdin=subprocess.PIPE)
        for n in range(count):
            t=n/FPS;im=frame(i,t)
            # Very short dissolves soften chapter shifts without flattening pace.
            if i<7 and t>s['duration']-.14:
                im=Image.blend(im,frame(i+1,0),smooth((t-s['duration']+.14)/.14))
            if n==count//2:im.save(A/f'mg-{i}.jpg',quality=95)
            if i==3 and n in (15,count-20):im.save(A/f'city-{n}.jpg',quality=95)
            p.stdin.write(im.tobytes())
        p.stdin.close()
        if p.wait():raise RuntimeError('Video render failed')
        run(['ffmpeg','-y','-v','error','-i',str(A/f'voice-{i}.wav'),'-af',f"atempo={s.get('tempo',1)},apad,atrim=duration={s['duration']}",'-ar','48000','-ac','2',str(A/f'narration-{i}.wav')])
        print(f'MG scene {i+1}/8 rendered',flush=True)
    for name,prefix,ext in [('picture','mg','mp4'),('narration','narration','wav')]:
        lst=A/f'{name}.txt';lst.write_text('\n'.join(f"file '{prefix}-{i}.{ext}'" for i in range(8)))
        run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(lst),'-c','copy',str(A/f'{name}-all.{ext}')])
    total=sum(s['duration'] for s in TIMELINE);music=score(total)
    final=OUT/VIDEO_NAME
    graph='[1:a]loudnorm=I=-16:TP=-1.5:LRA=7,asplit=2[v][sc];[2:a]volume=0.42[m];[m][sc]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=280[duck];[v][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]'
    run(['ffmpeg','-y','-v','error','-i',str(A/'picture-all.mp4'),'-i',str(A/'narration-all.wav'),'-i',str(music),'-filter_complex',graph,'-map','0:v','-map','[a]','-vf','scale=1080:1920','-c:v','libx264','-preset','fast','-crf','18','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',str(final)])
    sheet=Image.new('RGB',(1080,960),WHITE)
    for i in range(8):
        im=Image.open(A/f'mg-{i}.jpg');im.thumbnail((270,480));sheet.paste(im,((i%4)*270,(i//4)*480))
    sheet.save(OUT/'MG分镜预览.jpg',quality=95)
    (OUT/'旁白字幕.srt').write_text('\n\n'.join(f"{i+1}\n{stamp(s['start'])} --> {stamp(s['start']+s['duration'])}\n{s['text']}" for i,s in enumerate(TIMELINE))+'\n')
    frame(0,2.5).resize((1080,1920),Image.Resampling.LANCZOS).save(OUT/'封面.jpg',quality=95)
    print(f'Finished {total:.2f}s: {final}',flush=True)
if __name__=='__main__':main()
