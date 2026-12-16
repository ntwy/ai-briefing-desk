"""A single frame clock for motion, burned captions, chapters and the review player."""
from __future__ import annotations

from array import array
from dataclasses import dataclass
from math import ceil

from briefing.core import Invalid
from studio.voice import srt_time
from .sample import Beat
from .speech import RATE

FPS = 30
PER_FRAME = RATE // FPS
assert RATE % FPS == 0


@dataclass(frozen=True)
class Cue:
    beat: Beat
    start: int     # frame inclusive, including lead-in
    speech: int    # actual PCM starts
    stop: int      # frame exclusive, rounded up from the last sample
    end: int       # frame exclusive, including designed pause

    @property
    def subtitle_end(self):
        return min(self.end, self.stop + 4)

    def export(self):
        return dict(story=self.beat.story, art=self.beat.art, words=self.beat.words,
                    start=self.start, speech=self.speech, stop=self.stop,
                    subtitle_end=self.subtitle_end, end=self.end)


def assemble(beats, clips):
    timeline, raw = [], array("h")
    for b, clip in zip(beats, clips, strict=True):
        if not clip or not any(clip):
            raise Invalid("口播片段为空")
        first = not timeline or b.story != timeline[-1].beat.story
        start = len(raw) // PER_FRAME
        speech = start + (6 if first else 0)
        stop = speech + ceil(len(clip) / PER_FRAME)
        end = stop + round(FPS * b.pause)
        if end >= 180 * FPS:
            raise Invalid("请缩短脚本后重新确认")
        raw.extend(array("h", [0]) * ((speech - start) * PER_FRAME))
        raw.extend(clip)
        raw.extend(array("h", [0]) * (end * PER_FRAME - len(raw)))
        timeline.append(Cue(b, start, speech, stop, end))
    if not timeline:
        raise Invalid("演示缺少镜头")
    return timeline, raw


def subtitles(cues):
    return "\n".join(
        f"{i}\n{srt_time(c.speech / FPS)} --> {srt_time(c.subtitle_end / FPS)}\n{c.beat.words}\n"
        for i, c in enumerate(cues, 1))


def chapters(cues):
    out = []
    for c in cues:
        if not out or out[-1]["story"] != c.beat.story:
            title = {1: "断网听写", 2: "排队和生成"}[c.beat.story]
            out.append(dict(story=c.beat.story, title=title, start=c.start, end=c.end))
        else:
            out[-1]["end"] = c.end
    return out


def chapter_file(cues):
    lines = [";FFMETADATA1"]
    for part in chapters(cues):
        lines += ["[CHAPTER]", f"TIMEBASE=1/{FPS}", f"START={part['start']}",
                  f"END={part['end']}", "title=" + part["title"]]
    return "\n".join(lines) + "\n"
