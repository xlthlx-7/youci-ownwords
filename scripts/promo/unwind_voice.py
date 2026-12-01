"""Unwind revision; reuse approved voice direction and unchanged recordings."""
import shutil
import mg_voice as voice

voice.OUT=voice.ROOT/'outputs/promo-youci/mg-unwind-v4'
voice.LINES=[
 ('认识很多词，开口却卡住','英文看得懂，轮到自己说，却突然没词了。',4.0),
 ('让单词与自己连接','也许，可以让单词先和自己发生点关系。',3.8),
 ('先问一句生活里的话','比如 unwind，放松下来。忙完一天，你最喜欢怎么放松？',5.2),
 ('中文回答与撸猫画面','回家躺在沙发上，摸摸我的猫。',4.3),
 ('生成英文并点明记忆联系','有词把这句话变成英文。以后想到 unwind，就想到回家撸猫的自己。',8.6),
 ('自我参照效应','心理学里，这叫自我参照效应。把信息和自己联系起来，有助于记忆。',6.0),
 ('开口练习','再试着说出来。看中文说英文，或者看问题自由回答。',5.2),
 ('有词','有词。把自己的故事，练成自己的英文。',3.8),
]

if __name__=='__main__':
    assets=voice.OUT/'assets';assets.mkdir(parents=True,exist_ok=True)
    for i in (0,1,5,6,7):
        src=voice.ROOT/f'outputs/promo-youci/mg-v3/assets/voice-{i}.wav'
        dest=assets/f'voice-{i}.wav'
        if src.exists() and not dest.exists():shutil.copyfile(src,dest)
    voice.main()
