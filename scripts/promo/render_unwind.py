"""Life-first revision: question -> sofa and cat -> English -> memory cue.
Reuses the MG visual vocabulary, soundtrack and approved female narration.
"""
import json,math
from PIL import Image,ImageDraw
import render_mg as mg

mg.OUT=mg.ROOT/'outputs/promo-youci/mg-unwind-v4';mg.A=mg.OUT/'assets'
mg.TIMELINE=json.loads((mg.OUT/'timeline.json').read_text())
mg.TARGET='unwind';mg.MEANING='放松下来'
mg.END_QUESTION='忙完一天，你最喜欢怎么放松？'
mg.VIDEO_NAME='有词-unwind生活记忆版.mp4'
base_frame=mg.frame
from render_mg import text,centered,paragraph,rect,circle,curve,draw_path,ease,smooth,brand,font
from render_mg import WHITE,BLUE,INK,MUTED,PALE,NAVY,PEACH,TEAL,YELLOW

def subtitle(d,i,t):
    chunks=[['英文看得懂','轮到自己说，却突然没词了'],['让单词先和自己发生点关系'],['unwind，放松下来','忙完一天，你最喜欢怎么放松？'],['回家躺在沙发上，摸摸我的猫'],['有词把这句话变成英文','想到 unwind，就想到回家撸猫的自己'],['自我参照效应','把信息和自己联系起来，有助于记忆'],['再试着说出来','看中文说英文，或看问题自由回答'],['把自己的故事，练成自己的英文']][i]
    spoken=mg.TIMELINE[i]['spoken_duration'];idx=min(len(chunks)-1,int(t/max(.1,spoken/len(chunks))))
    centered(d,1160,chunks[idx],24,'#EAF0FF' if i in (0,5) else INK)

def living_room(t,w=624,h=490):
    """Original flat illustration: one relaxed person, one cat, a gentle petting loop."""
    im=Image.new('RGB',(624,490),'#FFF4E9');d=ImageDraw.Draw(im)
    # Evening outside, a warm room inside.
    rect(d,(423,29,575,212),'#B9CDEF',19)
    rect(d,(436,41,562,198),'#D8E4F8',12)
    d.line((499,41,499,198),fill=WHITE,width=5)
    d.line((436,121,562,121),fill=WHITE,width=5)
    circle(d,529,77,16,YELLOW)
    d.line((0,414,624,414),fill='#E3CBB9',width=3)
    # Plant has a slight slow sway, not unrelated ornamental movement.
    sway=3*math.sin(t*1.1)
    rect(d,(42,340,88,411),PEACH,10)
    d.line([(65,347),(65+sway,260)],fill=TEAL,width=5)
    for x,y in [(48,280),(78,300),(47,323)]:
        d.ellipse((x-15+sway,y-10,x+15+sway,y+10),fill=TEAL)
    # Sofa and rug.
    d.ellipse((93,400,591,465),fill='#EEDFD4')
    rect(d,(122,214,535,376),'#7E9FEB',38)
    rect(d,(123,319,536,410),'#638CE5',25)
    rect(d,(105,287,160,409),BLUE,20)
    rect(d,(503,287,556,409),BLUE,20)
    d.line((336,328,336,395),fill='#8EAEF1',width=2)
    rect(d,(140,405,158,432),NAVY,4);rect(d,(505,405,523,432),NAVY,4)
    # Reclining figure: knees and legs rest on the sofa.
    d.line([(275,327),(349,365),(443,363)],fill=NAVY,width=27)
    d.line([(443,363),(464,373)],fill=PEACH,width=17)
    d.polygon([(228,248),(276,273),(304,324),(267,343),(216,299)],fill=TEAL)
    d.ellipse((206,198,261,257),fill=NAVY)
    circle(d,239,232,25,PEACH)
    d.pieslice((208,195,259,249),180,310,fill=NAVY)
    d.arc((244,224,253,235),0,150,fill=NAVY,width=2)
    # Cat breathes subtly; the person strokes its head.
    breath=1.8*math.sin(t*2.6);cx=418;cy=320+breath
    d.ellipse((385,cy-4,477,cy+49),fill='#E6A063')
    tail=curve([(472,cy+30),(526,cy+40),(512,cy-17),(491,cy+2)])
    d.line([(x,y+3*math.sin(t*2.0)*(j/len(tail))) for j,(x,y) in enumerate(tail)],fill='#E6A063',width=12)
    d.polygon([(393,cy-17),(398,cy-53),(419,cy-35)],fill='#E6A063')
    d.polygon([(428,cy-36),(448,cy-51),(448,cy-13)],fill='#E6A063')
    circle(d,cx+5,cy-12,30,'#E6A063')
    d.polygon([(399,cy-36),(402,cy-47),(410,cy-37)],fill=PEACH)
    d.arc((404,cy-21,416,cy-11),0,180,fill=NAVY,width=2)
    d.arc((428,cy-21,440,cy-11),0,180,fill=NAVY,width=2)
    d.polygon([(419,cy-8),(426,cy-8),(422,cy-3)],fill=NAVY)
    d.line((396,cy-4,377,cy-8),fill='#B57443',width=2)
    d.line((445,cy-4,463,cy-8),fill='#B57443',width=2)
    d.ellipse((403,cy+31,429,cy+45),fill='#F3C098')
    handx=407+9*math.sin(t*2.1);handy=cy-43+2*math.cos(t*2.1)
    d.line([(271,280),(325,299),(handx,handy)],fill=PEACH,width=14)
    circle(d,handx,handy,9,PEACH)
    if math.sin(t*2.1)>.1:
        d.arc((447,cy-62,463,cy-41),260,40,fill='#BD8758',width=2)
        d.arc((457,cy-66,478,cy-37),260,40,fill='#BD8758',width=2)
    return im.resize((w,h),Image.Resampling.LANCZOS)

def footer(d,i,t):
    text(d,47,1099,'动画演示 · 示例内容',17,MUTED)
    subtitle(d,i,t);text(d,48,1230,'AI 合成配音',15,'#8A97AA')

def frame(i,t):
    if i not in (2,3,4,6):return base_frame(i,t)
    im=Image.new('RGB',(720,1280),WHITE);d=ImageDraw.Draw(im);brand(d)
    if i==2:
        text(d,48,164,'先问一句生活里的话',43,bold=True)
        rect(d,(48,306,344,392),BLUE,24)
        text(d,76,318,'unwind',45,'white',True,True)
        text(d,373,332,'放松下来',30,MUTED)
        pts=curve([(315,392),(510,403),(489,471),(577,518)])
        draw_path(d,pts,ease(t/.8),BLUE,4)
        top=550+25*(1-ease((t-.25)/.6))
        rect(d,(48,top,672,top+278),PALE,37)
        d.polygon([(551,top),(590,top-30),(602,top)],fill=PALE)
        q='忙完一天，\n你最喜欢怎么放松？'
        paragraph(d,q[:min(len(q),int(max(0,t-.3)*30))],86,top+54,39,548,bold=True)
        text(d,52,952,'不用先想英文。',30,MUTED)
        text(d,52,1007,'说说自己的习惯就好。',30,BLUE)
    elif i==3:
        text(d,48,158,'你的回答，是一句生活',43,bold=True)
        rect(d,(48,281,672,440),BLUE,26)
        paragraph(d,'回家躺在沙发上，\n摸摸我的猫。',82,312,35,555,fill='white',bold=True,spacing=1.45)
        room=living_room(t);im.paste(room,(48,480));d=ImageDraw.Draw(im)
        centered(d,1002,'沙发、猫，还有放松下来的你。',29,MUTED)
    elif i==4:
        # Keep exactly the same illustration as the answer scene, now smaller.
        text(d,48,156,'同一个画面，变成英文',43,bold=True)
        room=living_room(3.2,568,446);im.paste(room,(76,262));d=ImageDraw.Draw(im)
        sentence='I unwind by relaxing on the sofa and petting my cat.'
        partial=sentence[:min(len(sentence),int(max(0,t-.35)*42))]
        paragraph(d,partial,61,758,35,598,en=True,spacing=1.5)
        # Only unwind is highlighted, while the rest of the scene stays still.
        if t>.75:
            x=61+d.textlength('I ',font=font(35,True));width=d.textlength('unwind',font=font(35,True))
            text(d,x,758,'unwind',35,BLUE,True)
            d.line((x,804,x+width*ease((t-.7)/.7),804),fill=BLUE,width=3)
        if t>3.4:
            d.line((61,899,659,899),fill='#DDE5F2',width=2)
            text(d,61,935,'我的记忆锚点',23,MUTED)
            text(d,61,987,'下班后的沙发，还有我的猫。',31,NAVY,bold=True)
    else:
        text(d,48,158,'再把自己的话，说出来',43,bold=True)
        dur=mg.TIMELINE[i]['duration']
        rect(d,(48,304,672,401),PALE,24)
        mode='看中文说英文' if t<dur*.5 else '看问题自由回答'
        centered(d,332,mode,33,BLUE)
        if t<dur*.5:
            paragraph(d,'我在沙发上放松，摸摸我的猫。',67,454,27,580,fill=MUTED)
        else:
            paragraph(d,'How do you like to unwind?',67,454,29,580,fill=MUTED,en=True)
        for j in range(47):
            h=(10+38*abs(math.sin(j*1.7+t*6)))*ease(t/.8);x=76+j*12
            rect(d,(x,628-h,x+6,628+h),BLUE,3)
        circle(d,360,801,63,BLUE)
        rect(d,(348,771,372,808),'white',11)
        d.arc((337,782,383,827),0,180,fill='white',width=4)
        d.line((360,827,360,840),fill='white',width=4);d.line((347,840,373,840),fill='white',width=4)
        paragraph(d,'I unwind by relaxing on the sofa and petting my cat.',68,918,29,580,en=True)
        centered(d,1054,'录音 / 实时字幕 / 回放 / 反馈',24,MUTED)
    footer(d,i,t)
    return im

mg.subtitle=subtitle
mg.frame=frame

if __name__=='__main__':mg.main()
