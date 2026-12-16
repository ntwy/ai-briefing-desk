"""Explain a split without pretending fictional times are a benchmark."""
import math
from PIL import ImageDraw

from .paint import (BLUE, DIM, INK, LEMON, LIGHT, MINT, NIGHT, PAPER, SLATE, WHITE,
                    circle_pos, dot, ease, line, plane, rect, smooth, text)


def stopwatch(im,x,y,r,progress):
    phase = smooth(progress/.55)
    d = ImageDraw.Draw(im)
    dot(im,x+15,y+17,r, "#DDD9C8")
    rect(im,(x-r*.094,y-r*1.17,x+r*.094,y-.9*r),INK)
    rect(im,(x-r*.21,y-r*1.21,x+r*.21,y-r*1.105),INK,13)
    line(im,[circle_pos(x,y,r*.92,.11),circle_pos(x,y,r*1.09,.11)],INK,round(.19*r))
    dot(im,x,y,r,INK)
    dot(im,x,y,r*.935,WHITE)
    dot(im,x,y,r*.845,BLUE)
    for i in range(60):
        major = i % 5 == 0
        line(im,[circle_pos(x,y,r*(.716 if major else .76),i/60),
                 circle_pos(x,y,r*.806,i/60)],WHITE if major else "#7396ED",7 if major else 3)
    a = r*.886
    d.arc((x-a,y-a,x+a,y+a), -90, -90 + max(1,phase*357),
          LEMON, max(12,int(.088*r)))
    pos = circle_pos(x,y,r*.887,phase)
    dot(im,*pos,r*.05,LEMON)
    text(im,x,y-r*.076,str(round(phase*10)),round(r*.79),WHITE,850,"c")
    text(im,x,y+r*.43,"秒",round(r*.21),MINT,810,"c")


def question(im,t,progress):
    w,h = im.size
    tall = w < h
    im.paste(PAPER,(0,0,w,h))
    x,y = (70,328) if tall else (110,294)
    text(im,x,y,"等了 10 秒，",112 if tall else 106,INK,840)
    text(im,x,y+157,"全在生成吗？",133 if tall else 128,BLUE,890)
    text(im,x,y+303,"枫叶工具包  /  耗时示例",48,DIM,590)
    stopwatch(im,w//2 if tall else 1436,1080 if tall else 504,310 if tall else 263,progress)


def people(im,x,y,t):
    for j in range(3):
        scale = 1 if j==2 else .85
        cx = x+(j-1)*74
        cy = y+math.sin(4*t+j)*5
        c = (MINT,"#D4F8EB",WHITE)[j]
        rect(im,(cx-35*scale,cy-7,cx+35*scale,cy+49),c,24)
        dot(im,cx,cy-43*scale,28*scale,c)


def writer(im,x,y,t):
    for j in range(3):
        u = .5+.5*math.sin(t*4+j)
        width = (191,119,158)[j]
        rect(im,(x-91,y-62+j*54,x-91+width*(.62+.38*u),y-34+j*54),INK,10)
    dot(im,x+116,y-48,12,INK)


def parts(im, art, t, p, local):
    w,h = im.size
    tall = w<h
    im.paste(PAPER,(0,0,w,h))
    x = 68 if tall else 102
    cy = 325 if tall else 237
    title = ("一次请求，两段时间" if art=="split" else
             "现在可以分开看" if art=="parts_done" else "时间花在哪儿？")
    text(im,x,cy,title,96 if tall else 100,INK,855,maxw=w-2*x)
    if not tall:
        text(im,w-x,cy,"过程示意",38,DIM,580,"r")
    if tall:
        boxes = [(x,516,w-x,895),(x,946,w-x,1325)]
    else:
        boxes = [(x,365,w//2-18,758),(w//2+18,365,w-x,758)]
    for j,(l,top,r,bottom) in enumerate(boxes):
        u = ease((local-j*.22)/.56)
        is_active = art=="parts" and ((p < .5) == (j==0))
        lift = round((1-u)*39) - (9 if is_active else 0)
        cy = (top+bottom)/2 + lift
        rect(im,(l,top+lift,r,bottom+lift),MINT if j else BLUE,30)
        color = INK if j else WHITE
        icon_x = l+177 if tall else l+162
        if j==0:
            people(im,icon_x,cy+8,local)
        else:
            writer(im,icon_x,cy+10,local)
        x0 = l+(356 if tall else 327)
        text(im,x0,cy-49,("等待处理","生成内容")[j],42,color,570)
        text(im,x0,cy+56,("排队","生成")[j],100,color,830)
        if is_active:
            rect(im,(x0,cy+135,x0+196,cy+145),LEMON if j==0 else BLUE,3)


BAR_KEYS = ("queue", "first", "next", "second", "both")


def bars(im, art, t, progress):
    w,h = im.size
    tall = w < h
    im.paste(NIGHT,(0,0,w,h))
    x = 65 if tall else 103
    index = BAR_KEYS.index(art)
    y = 290 if tall else 230
    if index < 2:
        headline = "时间主要花在排队上"
    elif index < 4:
        headline = "这次，生成用时更久"
    else:
        headline = "同样 10 秒，原因不同"
    text(im,x,y,headline,94 if tall else 98,WHITE,825,maxw=(w-2*x if tall else 1300))
    if tall:
        text(im,x,431,"示例数据  /  非实测",45,LEMON,650)
    else:
        text(im,w-x,y+5,"示例数据  /  非实测",40,LEMON,650,"r")
    for row in range(2):
        yy = (734+436*row) if tall else (448+255*row)
        parts = (8,2) if not row else (2,8)
        total = w-2*x
        mid = x+int(total*parts[0]/10)
        bar_height = 170 if tall else 124
        if row and index < 2:
            text(im,x,yy-bar_height/2-52,"第二次",49 if tall else 44,"#8093AF",640)
            rect(im,(x,yy-bar_height/2,w-x,yy+bar_height/2),None,15,SLATE,4)
            for j in range(3):
                dot(im,w//2+36*(j-1),yy,8,SLATE)
            continue
        rect(im,(x,yy-bar_height/2,w-x,yy+bar_height/2),SLATE,15)
        text(im,x,yy-bar_height/2-52,("第一次","第二次")[row],49 if tall else 44,LIGHT,640)
        if index>row*2+1 or (index==row*2+1 and progress>=.5):
            text(im,w-x,yy-bar_height/2-52,"共 10 秒",46,WHITE,690,"r")
        for j in range(2):
            stage = row*2+j
            if index < stage:
                continue
            delay = .23 if index==0 else .02
            u = ease((progress-delay)/.46) if index==stage else 1
            start,stop = ((x,mid-4),(mid+4,w-x))[j]
            cw = stop-start
            left = start
            right = start+cw*u
            if u < .023:
                continue
            rect(im,(left,yy-bar_height/2,right,yy+bar_height/2),"#255CEC" if not j else MINT,15)
            color = WHITE if not j else INK
            if u >= .93:
                name = ("排队","生成")[j]
                phrase = f"{parts[j]} 秒"
                center = (left+stop)*.5
                if tall and parts[j]==2:
                    text(im,center,yy-35,name,43,color,750,"c")
                    text(im,center,yy+31,phrase,58,color,850,"c")
                else:
                    text(im,center,yy,f"{name}  {phrase}",66 if tall else 61,
                         color,820,"c",cw-27)
            if index==4 and parts[j]==8:
                accent = ease(t*1.7)
                rect(im,(left+2,yy+bar_height/2+14,left+accent*(cw-2),yy+bar_height/2+23),LEMON,4)


def recap(im,t,progress):
    w,h = im.size
    tall = w < h
    im.paste(PAPER,(0,0,w,h))
    x = 66 if tall else 108
    y = 320 if tall else 213
    text(im,x,y,"今天记住这两件事",100 if tall else 99,INK,850,maxw=w-2*x)
    if not tall:
        plane(im,w-x-93+28*ease(progress),y+10-40*progress,66)
    for j,(left,right) in enumerate([("出门之前","下载语音包"),("请求太慢","分开看耗时")]):
        amount = ease((t-.12*j)/.45)
        top = (507+425*j if tall else 350+225*j)+(1-amount)*20
        bottom = top+(368 if tall else 193)
        cy = (top+bottom)/2
        rect(im,(x,top,w-x,bottom),BLUE if not j else INK,24)
        accent = MINT if not j else LEMON
        if tall:
            text(im,x+54,cy-83,f"0{j+1}    {left}",57,accent,650)
            text(im,x+50,cy+59,right,115,WHITE,850)
        else:
            text(im,x+73,cy,f"0{j+1}",67,accent,760)
            text(im,x+244,cy,left,78,WHITE,660)
            line(im,[(x+702,cy),(x+813,cy)],accent,7)
            line(im,[(x+786,cy-25),(x+813,cy),(x+786,cy+25)],accent,7)
            text(im,x+1002,cy,right,85,WHITE,800)
