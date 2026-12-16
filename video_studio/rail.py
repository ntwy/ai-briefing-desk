"""Original parallax railway illustration for the offline dictation example."""
from functools import lru_cache
import math
import random
from PIL import Image, ImageOps

from .paint import (INK, WHITE, SKY, BLUE, LEMON, NIGHT,
                    dot, ease, line, plane, polygon, rect, relative, text)


@lru_cache(maxsize=4)
def sky(w, h):
    field = Image.linear_gradient("L").resize((1, h))
    return ImageOps.colorize(field, "#D5EBF1", "#FFF0CF").resize((w, h))


@lru_cache(maxsize=6)
def hills(layer):
    # The endpoints share a common elevation so the panorama tiles seamlessly.
    w, h = 2500, 470
    im = Image.new("RGBA", (w, h))
    rng = random.Random(17 * layer)
    color, shade = [("#B3CFD9", "#D0E0DC"), ("#6197B4", "#8FBAC6"), ("#255279", "#356E92")][layer]
    heights = [
        [(0, 320), (218, 210), (350, 280), (682, 114), (848, 180), (1160, 42),
         (1410, 205), (1630, 127), (1900, 300), (2150, 158), (2500, 320)],
        [(0, 320), (266, 120), (410, 200), (620, 160), (895, 228), (1400, 74),
         (1670, 138), (2020, 113), (2210, 240), (2500, 320)],
        [(0, 290), (482, 245), (765, 303), (1170, 183), (1340, 211), (1680, 132),
         (1930, 213), (2125, 85), (2500, 290)]][layer]
    polygon(im, heights + [(w, h), (0, h)], color)
    for j, ((x,y), (nx,ny)) in enumerate(zip(heights, heights[1:])):
        if y < ny:
            polygon(im, [(x,y),(nx,ny),(x+17,ny+100),(x+54,ny+14)], shade)
            if layer == 0 and y < 180:
                relative(im, x, y, [(-99, 35), (0,0),
                                    (102, 66), (30,44), (31,67), (-13,37)], "#FFFDF5")
        if layer == 2:
            for sx in range(x, nx, 11):
                sy = y + (ny-y) * (sx-x) / (nx-x)
                sz = rng.randint(6,21)
                relative(im, sx, sy+4, [(-.45,0),(0,-1.6),(.42,0)], color, sz)
    return im


@lru_cache(maxsize=2)
def township():
    rng = random.Random(210)
    im = Image.new("RGBA", (2060, 180))
    x = 0
    while x < 1840:
        width = rng.randrange(40, 120)
        y = rng.randrange(28, 140)
        c = rng.choice(("#9ABFC6", "#779CB6", "#F4E6CD", "#EAD8BD"))
        rect(im, (x,y,x+width,180),c)
        rect(im, (x+width*.7,y,x+width,180), "#597E95")
        rect(im, (x+7,y-7,x+width*.5,y), c)
        for row in range(y+11,176,20):
            for col in range(x+8, round(x+width*.7)-10,16):
                rect(im, (col,row,col+8,row+5), "#426B8E")
        x += width+rng.randrange(2,22)
    return im


@lru_cache(maxsize=2)
def express():
    # Nose profile, bogies, ribs, joined carriages, double stripe, glass and reflections.
    im = Image.new("RGBA", (2380, 244))
    for x in (120, 582, 801, 1270, 1490, 1970, 2160):
        rect(im, (x-80,189,x+84,224), NIGHT, 13)
        for dx in (x-43, x+43):
            dot(im, dx, 217, 23, INK)
            dot(im, dx, 217, 16, "#708696")
            dot(im, dx, 217, 6, NIGHT)
    line(im, [(1060,62),(986,28),(1095,5)],INK,5)
    line(im, [(1030,5),(1170,5)], INK, 6)
    for x in (0,674,1348):
        rect(im, (x-8,68,x+7,185), "#475A73")
        rect(im, (x+100,42,x+521,70), "#8AA5B3", 13)
        rect(im, (x+1,55,x+670,204), "#D5E0DF", 13)
        rect(im, (x+1,55,x+670,178), WHITE, 13)
        rect(im, (x+1,74,x+670,132), BLUE)
        rect(im, (x+1,137,x+670,143), "#2A8BDC")
        rect(im, (x+1,177,x+670,183), "#9CB0BF")
        rect(im, (x+1,198,x+670,204), "#748DA3")
        for j in range(6):
            u = x+96+83*j
            rect(im, (u,84,u+65,124), "#0C223C", 8)
            relative(im, u, 84, [(26,0),(52,0),(28,39),(4,39)], "#314967")
            rect(im, (u+9,119,u+57,122), "#4D6783", 1)
        for u in (x+22,x+596):
            rect(im, (u,63,u+52,190), None, 7, "#758EA2", 2)
            rect(im, (u+10,79,u+42,127), INK, 7)
            rect(im, (u+18,139,u+34,142), INK)
        plane(im,x+99,162,15)
        text(im,x+127,162,"纸舟",20,INK,800)
    relative(im, 1950, 55, [(0,0),(75,0),(138,5),(182,15),(230,34),(278,61),
                              (323,91),(382,109),(410,124),(417,138),(411,150),(10,150)], WHITE)
    relative(im,1950,55,[(47,19),(173,19),(201,28),(245,47),(290,72),(314,90),
                         (174,59),(47,59)],BLUE)
    relative(im,1950,55,[(140,12),(172,12),(219,29),(279,63),(301,80),
                         (217,57),(186,46)],INK)
    relative(im,1950,55,[(161,16),(184,19),(220,34),(258,56),(193,37)], "#758FA6")
    relative(im,1950,55,[(37,82),(138,82),(310,100),(171,91),(37,88)],"#2A8BDC")
    relative(im,1950,55,[(5,122),(270,122),(417,138),(411,150),(5,150)],"#C4D4D6")
    line(im,[(2035,204),(2360,204),(2366,193)],INK,3)
    rect(im,(2280,162,2333,174),INK,5)
    rect(im,(2297,165,2329,170),LEMON,2)
    rect(im,(1997,75,2111,115),BLUE)
    rect(im,(2029,83,2097,108),INK,6)
    relative(im,2032,84,[(20,0),(44,0),(31,23),(6,23)],"#314967")
    for x in (2000,2013,2026,2039,2052):
        rect(im,(x,151,x+7,168),"#A4B7BC",2)
    return im


def tile(im, layer, offset, y):
    start = round(offset) % layer.width - layer.width
    for x in range(start, im.width, layer.width):
        im.paste(layer,(x,round(y)),layer)


def railway(im, seconds, progress, short):
    w,h = im.size
    tall = w < h
    rail = 1330 if tall else 787
    im.paste(sky(w,h))
    sunx = round(w*.81)
    suny = rail - (580 if tall else 447)
    dot(im,sunx,suny,154 if tall else 158,"#FF8256")
    for x, y, spread in [(.38,181,115),(.82,161,180),(.64,295,102),(.94,405,161)]:
        start = x*w - seconds*11
        height = (y + 355) if tall else y
        rect(im, (start,height,start+spread,height+6), WHITE,3)
        rect(im, (start+15,height-12,start+spread*.65,height-5), WHITE,3)
    for layer, (offset, y, speed) in enumerate(((238, -414, 20), (245, -346, 45), (80, -232, 82))):
        if layer == 2:
            tile(im,township(),-seconds*67,rail-248)
        tile(im,hills(layer),offset-seconds*speed,rail+y)
    # Natural occlusion of distant scenery by the train and bridge.
    rect(im,(0,rail+18,w,h),INK)
    rect(im,(0,rail-3,w,rail+14),NIGHT)
    rect(im,(0,rail+12,w,rail+19),SKY)
    rect(im,(0,rail+19,w,rail+30),"#536C7C")
    for x in range(-(round(seconds*494)%276),w+36,276):
        relative(im,x,rail+28,[(0,0),(30,0),(274,157),(274,180)], "#273F5B")
        relative(im,x,rail+28,[(243,0),(274,0),(0,180),(0,157)], "#273F5B")
        rect(im,(x+2,rail+29,x+18,h),"#34506F")
    nose = w * (.67 + .35*progress)
    train = express()
    im.paste(train, (round(nose - train.width), rail-240), train)
    # A portal physically passes in front of the nose at the end of the shot.
    offset = w + 110 - max(0, progress-.5) * (w * .42)
    if offset < w:
        x = round(offset)
        a = rail - 320
        polygon(im, [(x,a+44),(x+38,a),(w+150,a-115),(w+150,h),(x,h)], "#102C45")
        relative(im,x,a,[(0,44),(38,0),(88,0),(46,52),(46,h-a),(0,h-a)], "#527188")
        rect(im,(x+25,a+48,x+36,h),SKY)
        rect(im,(x+72,a+104,x+153,a+144),LEMON,10)
    dy = (300 if tall else 238) + (1-ease(seconds/.34))*23
    x = 69 if tall else 105
    title1, title2 = ("没网，也能", "把话变成字。") if short else ("没信号，", "还能听写吗？")
    text(im, x, dy, title1, 115 if tall else 109, INK, 850)
    text(im, x, dy + (152 if tall else 137), title2, 133 if tall else 123, INK, 890)
    u = ease((seconds-.13)/.53)
    if u > 0:
        rect(im,(x,dy+(257 if tall else 225),x+u*(518 if tall else 471),dy+(272 if tall else 240)),BLUE,5)
    if tall:
        text(im,x,dy+357,"纸舟  /  桌面端",45,DIM_RAIL,690)
    for j in range(3):
        x0 = w*.68 + 59*j - 13*seconds
        y0 = suny + (36 if j == 0 else -7*j) + 6*math.sin(2*seconds+j)
        line(im,[(x0-12,y0-6),(x0,y0),(x0+14,y0-9)],INK,4)


DIM_RAIL = "#314A67"
