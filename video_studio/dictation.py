"""Illustrated mic, preparation and offline trial. No external screenshots."""
from __future__ import annotations

from functools import lru_cache
import math
from PIL import Image, ImageDraw

from .paint import (BLUE, DIM, INK, LEMON, LIGHT, MINT, NIGHT, PAPER, RED,
                    WHITE, dot, ease, line, plane, polygon, rect, smooth, text, tick)


def waveform(im, x, y, count, t, level, color, gap=18, thickness=10):
    for i in range(count):
        p = i / (count - 1)
        a = math.sin(p*18 + t*6)**2
        b = math.cos(p*8 - t*5)**2
        jump = .13 + .87*math.sin(math.pi*p)**.8
        v = 5+level*jump*(.19+.38*a+.43*b)
        u = x+(i-(count-1)*.5)*gap
        rect(im,(u-thickness*.5,y-v,u+thickness*.5,y+v),color,thickness//2)


def microphone(im,x,y,s,color,inside):
    rect(im,(x-.39*s,y-.92*s,x+.39*s,y+.3*s),color,round(.38*s))
    ImageDraw.Draw(im).arc((x-.64*s,y-.72*s,x+.64*s,y+.56*s),0,180,color,max(3,round(s*.09)))
    line(im,[(x,y+.52*s),(x,y+.89*s)],color,round(s*.1))
    rect(im,(x-s*.36,y+s*.84,x+s*.36,y+s*.94),color,round(s*.05))
    for j in range(3):
        rect(im,(x-.4*s,y-.62*s+j*.19*s,x-s*.11,y-.56*s+j*.19*s),inside,max(1,round(.022*s)))


def offline(im, t, phase):
    w,h = im.size
    tall = w < h
    im.paste(BLUE, (0,0,w,h))
    x = 72 if tall else 108
    y = 335 if tall else 300
    text(im,x,y,"纸舟桌面版",65 if tall else 57,MINT,710)
    text(im,x,y+164,"断网也能",140 if tall else 141,WHITE,870)
    text(im,x,y+340,"听写。",160 if tall else 163,WHITE,900)
    x = w//2 if tall else 1360
    y = 1110 if tall else 476
    for j in range(3):
        p = ((t/2.15)+j/3)%1
        r = 191 + 243*p
        brightness = int((1-p)**2*56)
        ImageDraw.Draw(im).ellipse((x-r,y-r,x+r,y+r),
                                   outline=(22+brightness,76+brightness,217+brightness//2),width=4)
    waveform(im,x,y,55,t,142,WHITE,17,9)
    radius = 183 + 7*math.sin(t*5)
    dot(im,x,y,radius,WHITE)
    dot(im,x,y,159,MINT)
    microphone(im,x,y,110,INK,MINT)
    dot(im,x+124,y+119,58,LEMON)
    tick(im,x+124,y+119,27,INK)


def disconnected(im,x,y,r,color,slashed=True):
    d = ImageDraw.Draw(im)
    for scale in (1,.71,.42):
        a = r*scale
        d.arc((x-a,y-a,x+a,y+a),223,317,color,max(3,round(r*.1)))
    dot(im,x,y-r*.1,r*.09,color)
    if slashed:
        line(im,[(x-r*.76,y-r*1.07),(x+r*.63,y+r*.12)],color,max(3,round(r*.105)))


def bag(im,x,y,scale):
    def box(x0,y0,x1,y1,fill,r=0,stroke=None,sz=1):
        rect(im,(x+x0*scale,y+y0*scale,x+x1*scale,y+y1*scale),
             fill,round(r*scale),stroke,max(1,round(sz*scale)))
    box(-111,-255,111,-68,None,30,INK,22)
    box(-60,-261,60,-231,BLUE,10)
    box(-160,158,-115,221,INK,14)
    box(115,158,160,221,INK,14)
    box(-242,-166,242,183,INK,47)
    box(-228,-154,227,171,LEMON,39)
    box(-228,107,227,155,"#F5AD32",18)
    box(-228,70,227,123,LEMON)
    for u in (-149,117):
        box(u,-159,u+34,176,INK,5)
        box(u-7,-54,u+40,10,INK,7)
        box(u+1,-46,u+32,0,WHITE,2)
        box(u+4,-38,u+29,-10,INK,2)
    dot(im,x,y,82*scale,WHITE)
    plane(im,x-3,y,66*scale)


def preparation(im, cue, t, p, short):
    w,h = im.size
    tall = w < h
    im.paste(PAPER,(0,0,w,h))
    loading = cue == "install"
    x = 68 if tall else 107
    y = 291 if tall else 218
    title = "先下载语音包" if loading else "出发前，还差一步"
    text(im, x, y, title, 106 if tall else 98, INK, 860, maxw=w-2*x)
    if not tall:
        text(im,w-100,y+8,"操作示意",37,DIM,560,"r")
    top = 452 if tall else 335
    left, right = (62,w-62) if tall else (102,w-102)
    bottom = 1325 if tall else 784
    cy = (top+bottom)//2
    rect(im,(left+10,top+14,right+10,bottom+14), "#DBDBCF",34)
    rect(im,(left,top,right,bottom), WHITE,34,INK,4)
    if tall:
        part = top+400
        rect(im,(left+4,top+4,right-4,part), "#E0EEFA",30)
        rect(im,(left+4,part-51,right-4,part), "#E0EEFA")
        for i in range(left+15,right-15,26):
            rect(im,(i,part,i+13,part+4),INK)
        bx,by,s = w//2,top+211,.68
        px,py = left+65,part+108
        span = right-68-px
    else:
        part = left+607
        rect(im,(left+4,top+4,part-2,bottom-4),"#E0EEFA",31)
        rect(im,(part-52,top+4,part-2,bottom-4),"#E0EEFA")
        for i in range(top+9,bottom-14,27):
            rect(im,(part,i,part+4,i+14),INK)
        bx,by,s = left+300,cy+17,.72
        px,py = part+92,top+104
        span = right-100-px
    bag(im,bx,by+4*math.cos(t*3),s)
    u = smooth((p-.08)/.73) if loading else 0
    ok = u >= .999
    text(im,px,py, "中文语音包" if loading else "离线听写",62,INK,810)
    if ok:
        dot(im,px+span-42,py,41,MINT)
        tick(im,px+span-42,py,21,INK)
    elif loading:
        disconnected(im,px+span-52,py+32,65,BLUE,False)
    else:
        text(im,px+span,py,"?",87,RED,820,"r")
    if loading:
        rect(im,(px,py+92,px+span,py+130),"#DBE4F1",18)
        if u > .002:
            rect(im,(px,py+92,px+u*span,py+130),BLUE,18)
        status = "已就绪，可以断网" if ok else "联网下载中"
        text(im,px,py+225,status,58 if tall else 56,BLUE,710)
        if not ok:
            text(im,px+span,py+223,f"{int(100*u)}%",65,BLUE,750,"r")
    else:
        line(im,[(px,py+100),(px+span,py+100)],LIGHT,4)
        text(im,px,py+215,"语音包还没下载",66,RED,800,maxw=span-10)


@lru_cache(maxsize=2)
def device(w,h):
    tall = w < h
    im = Image.new("RGB",(w,h),NIGHT)
    for i in range(12):
        y = 204 + 97*i
        line(im,[(0,y),(w,y)],"#132642",2)
    for i in range(24):
        x = 82 + 100*i
        line(im,[(x,151),(x,h-130)],"#132642",2)
    center = w//2
    top = 442 if tall else 211
    bottom = 1325 if tall else 748
    bw = w-162 if tall else 1408
    l,r = center-bw//2, center+bw//2
    rect(im,(l,top,r,bottom+5),"#405673",44,"#A3B6C5",4)
    rect(im,(l+10,top+11,r-10,bottom),INK,40)
    rect(im,(l+28,top+31,r-28,bottom-20),PAPER,23)
    dot(im,center,top+17,5,"#718199")
    b = bottom+6
    polygon(im,[(l-56,b),(r+56,b),(r+44,b+24),(r,b+38),(l,b+38),(l-44,b+24)],"#9BB4C6")
    rect(im,(l-56,b,r+56,b+13),WHITE,5)
    rect(im,(center-98,b,center+98,b+15),"#63809D",6)
    plane(im,l+97,top+102,29)
    text(im,l+146,top+101,"纸舟",43,INK,810)
    disconnected(im,r-203,top+128,47,INK)
    text(im,r-69,top+102,"离线",44,INK,710,"r")
    line(im,[(l+68,top+163),(r-68,top+163)],"#CBD2CF",3)
    if tall:
        text(im,center,298,"断网试一句",93,WHITE,860,"c")
    return im, (top, bottom, l, r)


def trial(im, art, t, progress, elapsed):
    w,h = im.size
    tall = w < h
    base, (top, bottom, left, right) = device(w,h)
    im.paste(base)
    text(im, w//2, 1404 if tall else 156,
         "听写示意", 36, LIGHT, 560, "c")
    cy = top+(427 if tall else 272)
    active = art == "mic"
    typing = art == "type"
    if active:
        text(im,w//2,cy,"说一句试试",117 if tall else 104,INK,820,"c")
    else:
        n = min(4, 1+int(progress*5)) if typing else 4
        words = "下一站见"
        size = 153 if tall else 129
        for i, word in enumerate(words[:n]):
            local = ease((progress*5-i)*1.7) if typing else 1
            x = w/2 + (i-1.5) * (size+11)
            text(im,x,cy+12*(1-local),word,size,BLUE,850,"c")
        if n==4 and not typing:
            nudge = 1-ease(t/.32)
            u = (w/2-337, cy+88, w/2-337+674*(1-nudge), cy+100)
            rect(im,u,LEMON,6)
    amp = 48 if active else 56 if typing else 16
    y = bottom-(183 if tall else 92)
    for d in (-1, 1):
        waveform(im,w//2+d*(217 if tall else 263),y,16 if tall else 22,
                 elapsed + .26*d,amp,BLUE,14,8)
    dot(im,w//2,y,56 if tall else 49,BLUE if active or typing else MINT)
    if active or typing:
        microphone(im,w//2,y,35,WHITE,BLUE)
    else:
        tick(im,w//2,y,25,INK)
