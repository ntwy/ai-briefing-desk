"""Typeset the desk's original cover, news cards and horizontal section boards."""
from __future__ import annotations
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
from functools import lru_cache
import os,math,re,unicodedata
from .voice import split_lines

INK='#0C1933'
BLUE='#1648D9'
ICE='#ECF1FA'
PAPER='#F6F8F3'
TEAL='#B8F578'
WHITE='#FFFFFF'
AQUA='#8FE1DA'
MUTED='#536484'
GOLD='#FFD478'
fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
@lru_cache(maxsize=300)
def face(sz,kind='bold'):
    file={'mono':'consolab.ttf','bold':'msyhbd.ttc','normal':'msyh.ttc','big':'segoeuib.ttf','medium':'Dengb.ttf'}[kind]
    return ImageFont.truetype(str(fonts/file),size=max(int(sz),8))
def txt(d,p,s,size,color=INK,kind='bold',anchor='lt'):
    d.text(p,str(s),font=face(size,kind),fill=color,anchor=anchor)
def measure(s,size,kind='bold'):
    return face(size,kind).getlength(s)
def wrap(s,size,width,kind='bold'):
    s=re.sub(r'\s+',' ',s).strip()
    lines=[]
    buf=''
    for part in re.findall(r'[A-Za-z0-9#@+_./%-]+|.',s):
        if measure(part,size,kind)>width:
            for ch in part:
                if buf and measure(buf+ch,size,kind)>width:
                    lines.append(buf.strip());buf=''
                buf+=ch
        elif buf and measure(buf+part,size,kind)>width and part not in '。，：；、？！,.)」”':
            lines.append(buf.strip());buf=part.lstrip()
        else:
            buf+=part
    if buf.strip():lines.append(buf.strip())
    return lines or ['']
def fitted(s,width,lines,start,low=24,kind='bold'):
    for sz in range(start,low-1,-2):
        result=wrap(s,sz,width,kind)
        if len(result)<=lines and all(measure(x,sz,kind)<width*1.025 for x in result):
            return sz,result
    result=wrap(s,low,width,kind)
    if len(result)>lines:
        result=result[:lines]
        while result[-1] and measure(result[-1]+'…',low,kind)>width:result[-1]=result[-1][:-1]
        result[-1]+='…'
    return low,result
def lines_at(d,pos,lines,sz,color,kind='bold',gap=1.3):
    x,y=pos
    for s in lines:
        txt(d,(x,y),s,sz,color,kind);y+=round(sz*gap)
    return y
def rr(d,box,r,fill=None,line=None,width=1):
    d.rounded_rectangle(tuple(round(v) for v in box),radius=round(r),fill=fill,outline=line,width=width)
def logo(d,x,y,s,bg=BLUE,fg=WHITE):
    rr(d,(x,y,x+s,y+s),s*.25,bg)
    def poly(points,fill):
        d.polygon([(round(x+s*a/36),round(y+s*b/36)) for a,b in points],fill)
    poly([(7,27),(7,9),(29,9),(25,14),(12,14),(12,27)],fg)
    poly([(15,18),(28,18),(24,23),(15,23)],fg)
    d.ellipse((x+.62*s,y+.67*s,x+.78*s,y+.83*s),fill=TEAL if bg!=TEAL else BLUE)
def star(d,x,y,s,col):
    d.polygon([(x,y-s),(x+.23*s,y-.23*s),(x+s,y),(x+.23*s,y+.23*s),(x,y+s),(x-.23*s,y+.23*s),(x-s,y),(x-.23*s,y-.23*s)],fill=col)
def plus(d,x,y,col,s=8):
    d.line((x-s,y,x+s,y),fill=col,width=2);d.line((x,y-s,x,y+s),fill=col,width=2)
def label(d,x,y,txtval,col,bg,size=24,pad=18):
    length=int(measure(txtval,size))+pad*2
    rr(d,(x,y,x+length,y+size+22),10,bg)
    txt(d,(x+pad,y+(size+22)//2),txtval,size,col,anchor='lm')
    return length
def stack_art(im,cx,cy,scale=1.,phase=0):
    # Draw the geometric paper stack from vector primitives at its intended resolution.
    d=ImageDraw.Draw(im)
    for i in range(-3,4):
        for j in range(-3,4):
            x=round(cx+i*98*scale);y=round(cy+j*90*scale)
            plus(d,x,y,'#5B7FE4',round(7*scale))
    for i,(color,rot,dx,dy) in enumerate([('#80A2FF',-16,-95,30),(AQUA,-4,-21,-14),(WHITE,10,50,-48)]):
        card=Image.new('RGBA',(460,515),(0,0,0,0));cd=ImageDraw.Draw(card)
        rr(cd,(5,6,455,509),27,color,INK,6)
        rr(cd,(35,42,110,58),7,INK)
        rr(cd,(120,42,154,58),7,INK)
        txt(cd,(421,50),f'0{i+1} / 03',20,INK,'mono','rm')
        cd.line((37,92,420,92),fill=INK,width=3)
        for j,length in enumerate((205,152,192)):
            rr(cd,(39,143+j*38,39+length,159+j*38),7,INK if j==0 else '#5676AE')
        rr(cd,(274,133,419,268),15,TEAL,INK,4)
        cd.ellipse((299,159,365,225),outline=INK,width=11)
        cd.line((355,215,390,249),fill=INK,width=12)
        for j,length in enumerate((366,296,344,276)):
            rr(cd,(39,311+j*26,39+length,318+j*26),3,'#A2B0CC')
        rr(cd,(35,448,167,472),10,BLUE)
        for j in range(16):
            w=[3,5,3,7][j%4]
            cd.rectangle((272+j*9,443,272+j*9+w,473),fill=INK)
        card=card.rotate(-rot,resample=Image.Resampling.BICUBIC,expand=True)
        card=card.resize((round(card.width*scale),round(card.height*scale)),Image.Resampling.LANCZOS)
        im.paste(card,(round(cx+dx*scale-card.width/2),round(cy+dy*scale-card.height/2)),card)
    star(d,cx+212*scale,cy-277*scale,67*scale,TEAL)
    star(d,cx-278*scale,cy+210*scale,40*scale,GOLD)
    star(d,cx-312*scale,cy+148*scale,18*scale,WHITE)
def brand(d,width,day,test,dark=False,small=False):
    x=64 if small else 96
    y=54 if small else 64
    size=46 if small else 52
    fg=WHITE if dark else INK
    logo(d,x,y,size,WHITE if dark else BLUE,BLUE if dark else WHITE)
    txt(d,(x+size+16,y+size//2),'开发者 AI 快报',32 if small else 36,fg,anchor='lm')
    meta=('制作测试   /   ' if test else 'AI 辅助   /   ')+day.replace('-','.')
    txt(d,(width-x,y+size//2),meta,24 if small else 27,fg,'normal','rm')
    d.line((x,y+size+32,width-x,y+size+32),fill='#6486E9' if dark else '#BAC6DC',width=2)
def cover(data,test):
    im=Image.new('RGB',(1920,1080),BLUE);d=ImageDraw.Draw(im)
    brand(d,1920,data['day'],test,True)
    stack_art(im,1453,555,1.13)
    label(d,96,245,'独立样片  /  非正式稿' if test else '今日主线',INK,TEAL,27)
    if test:
        lines=['同一条新闻，','为什么要留','三份证据？']
        for k,s in enumerate(lines):txt(d,(88,353+k*156),s,128,TEAL if k==2 else WHITE)
    else:
        sz,lines=fitted(data['title'],985,3,122,54)
        lines_at(d,(92,360+(400-round(len(lines)*sz*1.2))//2),lines,sz,WHITE,gap=1.22)
    d.line((96,929,1824,929),fill='#7594EF',width=2)
    txt(d,(96,972),'溯源   /   去重   /   本人审核' if test else '原始资料与相关链接见简介',32,WHITE)
    txt(d,(1824,975),'AI 辅助制作  ·  离线合成语音' if data['mode']=='video' else 'AI 辅助制作  ·  图文版',26,WHITE,'normal','rt')
    return im

DEMO=[
 ('同一条新闻，为什么要留三份证据？','从一条消息到一份可追溯的快报',['官方公告','产品日志','体验文章']),
 ('三类来源，各自能说明什么？','交叉阅读时，先确认每句话是谁说的。',['公告｜发布方的承诺','日志｜版本与开放范围','体验｜特定环境下的观察']),
 ('三条链接，可能指向同一件事','同一页面也可能包含多次独立更新。',['比对条目编号','保留链接锚点','核对实际变化']),
 ('首发、更新、发现，分开记','原文缺少日期时，保留空缺。',['首发｜原文发布','更新｜内容修订','发现｜首次入库']),
 ('一张截图，还需要哪些信息？','登录、限流和空白页面都不能作为证据。',['作者与帖子编号','发帖时间与正文','前后语境是否完整']),
 ('今天，有值得讲的变化吗？','改动事实或个人判断后，需要重新确认。',['一条主线','最多两条快讯','没有干货就跳过']),
 ('制作完成，还要回到原文','核对口播与字幕，最后由本人审阅。',['确认版本','本机制作','审阅后手动发布'])]
def chapters(data,test):
    if test:return DEMO
    ps=split_lines(data['script'])
    first_viewpoint=len(ps)
    if data['viewpoint']:ps.extend(split_lines(data['viewpoint']))
    rows=[]
    for n,phrases in enumerate(ps):
        title='我的判断' if n>=first_viewpoint else (data['title'] if n==0 else phrases[0].rstrip('，。'))
        more=phrases[1:] if 0<n<first_viewpoint and len(phrases)>1 else phrases
        picked=[more[i] for i in sorted(set((0,len(more)//2,len(more)-1)))]
        rows.append((title,'个人判断，供讨论。' if n>=first_viewpoint else '相关资料详见文末来源。',picked))
    return rows

def board(data,test,section,focus):
    title,sub,rows=chapters(data,test)[section]
    if section==0 and focus<0:
        return cover(data,test)
    dark=(section%3==0)
    bg=INK if dark else PAPER
    fg=WHITE if dark else INK
    secondary='#B8C6DD' if dark else MUTED
    accent=TEAL if dark else BLUE
    im=Image.new('RGB',(1920,1080),bg);d=ImageDraw.Draw(im)
    brand(d,1920,data['day'],test,dark)
    count=len(chapters(data,test))
    for i in range(count):
        w=1728/count
        start=96+round(i*w)
        d.rectangle((start,147,start+max(1,round(w-8)),152),fill=accent if i<=section else ('#324665' if dark else '#D6DDDF'))
    txt(d,(96,245),f'{section+1:02d}  /  {count:02d}',35,accent,'mono')
    sz,wrapped=fitted(title,815,3,90,48)
    y=lines_at(d,(92,333),wrapped,sz,fg,gap=1.26)
    z,short=fitted(sub,775,2,36,28,'normal')
    lines_at(d,(96,y+28),short,z,secondary,'normal',1.45)
    d.line((96,795,785,795),fill='#526383' if dark else '#CAD4DD',width=2)
    src='选题流程演示  ·  不用于发布' if test else ('本期引用 '+str(sum(len(t['sources']) for t in data['topics']))+' 条来源  ·  原文链接见简介')
    size,lines=fitted(src,730,1,26,21,'normal')
    txt(d,(96,825),lines[0],size,secondary,'normal')
    for n,body in enumerate(rows):
        active=focus==n
        x=962
        sy=218+n*199+(3-len(rows))*88
        color=(TEAL if dark else BLUE) if active else ('#1B3051' if dark else '#E8EDF4')
        textcolor=(INK if dark else WHITE) if active else fg
        rr(d,(x,sy,1824,sy+173),23,color)
        rr(d,(x+30,sy+44,x+112,sy+126),17,INK if dark and active else WHITE if active else ('#2D4467' if dark else '#D5E0EF'))
        txt(d,(x+71,sy+83),f'{n+1:02d}',34,TEAL if dark and active else BLUE if active else secondary,'mono','mm')
        size,ln=fitted(body,665,2,43,28)
        lines_at(d,(x+143,sy+(173-round((len(ln)-.21)*size*1.25))//2),ln,size,textcolor,gap=1.25)
    txt(d,(1824,850),'AI 辅助制作  ·  离线合成语音',23,secondary,'normal','rb')
    d.rectangle((0,901,1920,1080),fill='#081427')
    return im
def poster(data,test,height):
    w=1080
    tall=height>1500
    im=Image.new('RGB',(w,height),PAPER);d=ImageDraw.Draw(im)
    header=729 if tall else 560
    d.rectangle((0,0,w,header),fill=BLUE)
    top=132 if tall else 0
    if top:
        txt(d,(64,62),'B R I E F    /    0 1',23,'#B9CBFF','mono')
    band=Image.new('RGB',(w,150),BLUE)
    brand(ImageDraw.Draw(band),w,data['day'],test,True,True)
    im.paste(band,(0,top))
    stack_art(im,853,top+342,.485)
    if test:
        sz,ln=79,['同一条新闻，','为什么要留','三份证据？']
    else:sz,ln=fitted(data['title'],565,4,72,32)
    for n,line in enumerate(ln):
        txt(d,(61,top+182+n*round(sz*1.24)),line,sz,TEAL if n==len(ln)-1 else WHITE)
    if test:
        highlights=[('公告','核对发布方承诺的变化与开放范围。'),('日志','查看版本、日期和每次更新的原文。'),('体验','分清测试环境与局限，避免以偏概全。')]
    else:
        parts=[s.strip() for s in re.split('[。！？\n]+',data['caption']) if s.strip()]
        groups=min(3,len(parts)) or 1
        highlights=[]
        for i in range(groups):
            part='。'.join(parts[round(i*len(parts)/groups):round((i+1)*len(parts)/groups)])+'。'
            highlights.append((['主线','要点','补充'][i],part))
    start=header+(98 if tall else 65)
    txt(d,(64,start),'核对这三类来源' if test else '本期要点',44,INK)
    txt(d,(1014,start+5),'03   /   SOURCES' if test else f"{len(highlights):02d}   /   BRIEF",25,BLUE,'mono','rt')
    start+=98 if tall else 83
    footer=height-(310 if tall else 202)
    gap=(footer-start)/len(highlights)
    for i,(key,value) in enumerate(highlights):
        y=int(start+i*gap)
        d.line((64,y,1016,y),fill='#C8D1E0',width=2)
        rr(d,(64,y+31,136,y+103),16,BLUE if i!=1 else INK)
        txt(d,(100,y+66),f'{i+1:02d}',31,WHITE,'mono','mm')
        txt(d,(173,y+34),key,36,INK)
        sz,ln=fitted(value,830,3 if tall else 2,35 if tall else 31,23,'normal')
        lines_at(d,(173,y+91),ln,sz,MUTED,'normal',1.32)
    rr(d,(64,footer+3,1016,footer+83),15,TEAL)
    note='独立制作测试 · 无正式发布内容' if test else '来源与适用范围请参见随附原文链接'
    txt(d,(94,footer+43),note,31,INK,anchor='lm')
    star(d,963,footer+43,22,INK)
    txt(d,(64,footer+124),'AI 辅助制作    /    开发者 AI 快报',25,MUTED,'normal')
    txt(d,(1016,footer+126),data['day'].replace('-','.'),24,MUTED,'mono','rt')
    return im
