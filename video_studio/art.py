"""Frame-addressable layouts. Portrait is composed separately, never centre-cropped."""
from bisect import bisect_right
from PIL import Image

from .dictation import offline, preparation, trial
from .latency import BAR_KEYS, bars, parts, question, recap
from .paint import BLUE, INK, MINT, caption, header, polygon, smooth
from .rail import railway
from .timing import FPS

SIZES = {"wide": (1920, 1080), "tall": (1080, 1920)}
DARK = {"offline", "mic", "type", "typed", *BAR_KEYS}


class Artist:
    def __init__(self, cues, size, cut):
        self.cues = cues
        self.starts = [c.start for c in cues]
        self.ranges = {s: (min(c.start for c in cues if c.beat.story == s),
                          max(c.end for c in cues if c.beat.story == s))
                       for s in {c.beat.story for c in cues}}
        self.size = SIZES[size]
        self.cut = cut
        self.end = cues[-1].end
        self.elapsed = {c.beat.art: c.start for c in cues}

    def frame(self, n, captions=True):
        if not 0 <= n < self.end:
            raise IndexError(n)
        c = self.cues[bisect_right(self.starts, n)-1]
        dt = n-c.start
        t = dt/FPS
        p = dt/(c.end-c.start)
        b = c.beat
        art = b.art
        im = Image.new("RGB",self.size)
        short = self.cut == "short"
        if art == "train":
            railway(im, t, p, short)
        elif art == "offline":
            offline(im, t, p)
        elif art in ("condition","install"):
            preparation(im, art, t, p, short)
        elif art in ("mic","type","typed"):
            trial(im, art, t, p, (n-self.elapsed["mic"])/FPS)
        elif art == "question":
            question(im,t,p)
        elif art in ("parts", "parts_done", "split"):
            parts(im, art, t, p, (n-self.elapsed["split"])/FPS)
        elif art in BAR_KEYS:
            bars(im, art, t, p)
        elif art == "recap":
            recap(im, t, p)
        else:
            raise ValueError("Unknown demo layout")
        begin, end = self.ranges[b.story]
        header(im,b.story,art in DARK,n-begin,end-begin)
        if captions and c.speech <= n < c.subtitle_end:
            caption(im,b.words)
        # The wipe sits inside the silent tail/lead between independent news items.
        boundary = self.ranges[2][0]
        if boundary-6 <= n < boundary+5:
            w,h = self.size
            u = smooth((n-boundary+6)/11)
            center = -w*.8 + u*w*2.6
            for offset,color in ((0,INK),(-w*.12,BLUE),(-w*.24,MINT)):
                x = center + offset
                polygon(im,[(x-w*.53,0),(x+w*.52,0),(x+w*.42,h),(x-w*.63,h)],color)
        return im
