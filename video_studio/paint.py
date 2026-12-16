"""Small drawing primitives shared by the landscape and portrait cuts."""
from __future__ import annotations

from functools import lru_cache
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from briefing.core import Invalid

PAPER = "#F6F4EA"
WHITE = "#FFFEF7"
INK = "#102038"
DIM = "#42546A"
BLUE = "#164CD9"
SKY = "#BEE5F6"
MINT = "#B6F4D9"
LEMON = "#FDD966"
RED = "#F55832"
ORANGE = "#FF8053"
LINE = "#C8D0CD"
NIGHT = "#0A1831"
SLATE = "#253757"
LIGHT = "#D2DFE8"


def ramp(x):
    return min(1., max(0., x))


def ease(x):
    x = ramp(x)
    return 1 - (1 - x)**3


def smooth(x):
    x = ramp(x)
    return x * x * (3 - 2 * x)


def blend(a, b, v):
    return a + (b - a) * v


@lru_cache(maxsize=96)
def font(size, weight=650, kind="sans"):
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    name = "NotoSerifSC-VF.ttf" if kind == "serif" else "NotoSansSC-VF.ttf"
    if (folder / name).is_file():
        f = ImageFont.truetype(str(folder / name), size)
        f.set_variation_by_axes([weight])
        return f
    for candidate in [folder / ("msyhbd.ttc" if weight > 525 else "msyh.ttc"),
                      Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")]:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size, index=2 if candidate.name.endswith("CJK-Regular.ttc") else 0)
    raise Invalid("需要本机的思源黑体、Noto Sans CJK 或微软雅黑")


@lru_cache(maxsize=280)
def label(s, size, weight, color, kind):
    f = font(size, weight, kind)
    l, t, r, b = f.getbbox(s)
    im = Image.new("RGBA", (max(1, r-l+6), max(1, b-t+6)))
    ImageDraw.Draw(im).text((3-l, 3-t), s, font=f, fill=color)
    # Optical centring uses ink, avoiding the variable side bearings of CJK fonts.
    box = im.getbbox()
    return im.crop(box) if box else im


def text(im, x, y, s, size, color=INK, weight=650, align="l", maxw=None, kind="sans"):
    if not s:
        return 0
    size = round(size)
    layer = label(str(s), size, weight, color, kind)
    if maxw and layer.width > maxw:
        size = max(1, int(size * maxw / layer.width))
        layer = label(str(s), size, weight, color, kind)
    shift = {"l": 0, "c": .5, "r": 1}[align]
    im.paste(layer, (round(x - layer.width*shift), round(y - layer.height/2)), layer)
    return layer.width


def rect(im, box, color, r=0, edge=None, stroke=1):
    x0, y0, x1, y1 = map(round, box)
    if x1 <= x0 or y1 <= y0:
        return
    if not r:
        ImageDraw.Draw(im).rectangle((x0, y0, x1-1, y1-1), fill=color, outline=edge, width=stroke)
        return
    ImageDraw.Draw(im).rounded_rectangle((x0, y0, x1-1, y1-1), r, fill=color, outline=edge, width=stroke)


def dot(im, x, y, radius, color):
    if radius > 0:
        ImageDraw.Draw(im).ellipse((round(x - radius), round(y - radius),
                                   round(x + radius), round(y + radius)), fill=color)


def line(im, pts, color=INK, width=3):
    ImageDraw.Draw(im).line([(round(x), round(y)) for x, y in pts], fill=color, width=width, joint="curve")


def polygon(im, pts, color=INK):
    ImageDraw.Draw(im).polygon([(round(x), round(y)) for x, y in pts], fill=color)


def circle_pos(x, y, r, p):
    return x + math.sin(p * math.tau) * r, y - math.cos(p * math.tau) * r


def relative(im, x, y, pts, color, factor=1):
    polygon(im, [(x + a*factor, y + b*factor) for a, b in pts], color)


def tick(im, x, y, size, color):
    line(im, [(x-size, y), (x-size*.26, y+size*.67), (x+size, y-size*.74)],
         color, max(3, round(size*.34)))


def plane(im, x, y, s, dark=BLUE, light=SKY, fold=INK):
    # A paper glider, drawn from four folds.
    relative(im, x, y, [(-1, -.12), (1, -.8), (-.39, .22)], dark, s)
    relative(im, x, y, [(-.39, .22), (1, -.8), (-.22, .78)], fold, s)
    relative(im, x, y, [(-.15, .38), (1, -.8), (-.22, .78)], light, s)
    relative(im, x, y, [(-.15, .38), (1, -.8), (.45, .83)], dark, s)


def logo(im, x, y, dark):
    ink = WHITE if dark else INK
    rect(im, (x,y-29,x+58,y+29), MINT if dark else BLUE, 12)
    for j, w in enumerate((31, 22, 12)):
        relative(im, x+13, y-16+j*12, [(4,0),(w+4,0),(w,7),(0,7)], INK if dark else WHITE)
    text(im, x+78, y, "开发者 AI 快报", 39, ink, 800)


def header(im, story, dark, tick_frame, count):
    w, h = im.size
    tall = w < h
    margin, y = (66, 117) if tall else (100, 80)
    ink = WHITE if dark else INK
    logo(im, margin, y, dark)
    if not tall:
        end = margin + 412
        line(im, [(end,y-17),(end,y+17)], ink, 2)
        text(im, end+39, y, "纸舟桌面版  /  离线听写" if story == 1 else "枫叶工具包  /  请求耗时",
             34, ink, 610)
    text(im, w-margin-214, y, "虚构演示", 35, ink, 610, "r")
    for j in range(2):
        at = w-margin-168+j*91
        r = MINT if dark else BLUE
        rect(im, (at,y-7,at+74,y+7), (SLATE if dark else "#B2C3CB"), 6)
        if j+1 <= story:
            progress = 1 if j+1 < story else max(.08, tick_frame / max(count-1, 1))
            rect(im, (at,y-7,at+74*progress,y+7), r, 6)


def split_caption(words, width, size):
    if label(words, size, 650, WHITE, "sans").width <= width:
        return [words]
    cuts = [i for i in range(1, len(words)) if words[i] not in "。！？，、：”"]
    best = min(cuts, key=lambda i: abs(len(words) - 2*i) + (0 if words[i-1] in "，。！？、" else 4))
    return [words[:best], words[best:]]


def caption(im, words):
    w,h = im.size
    tall = w < h
    size = 56 if tall else 64
    lines = split_caption(words, w - (204 if tall else 240), size)
    middle = round(h * (.806 if tall else .842))
    widest = max(label(s,size,650,WHITE,"sans").width for s in lines)
    width = min(widest+78, w-110)
    height = len(lines)*75 + 30
    x = w//2
    rect(im, (x-width/2, middle-height/2, x+width/2, middle+height/2), "#08172A", 16)
    for j, s in enumerate(lines):
        text(im, x, middle + (j-(len(lines)-1)/2)*75, s, size, WHITE, 650, "c", width - 60)
