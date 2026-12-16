"""Original, synthesized instrumental bed and cues for the fictional demonstrations."""
from array import array
from functools import lru_cache
import json
import math
import random
import subprocess

from briefing.core import Invalid
from studio.voice import command
from .speech import RATE, save_pcm
from .timing import FPS

TAU = math.tau


@lru_cache(maxsize=64)
def note(midi, seconds, kind):
    count = round(seconds * RATE)
    pitch = 440 * 2 ** ((midi - 69) / 12)
    out = array("f")
    rng = random.Random(midi)
    last = 0
    for n in range(count):
        t = n / RATE
        phase = TAU * pitch * t
        if kind == "key":
            amp = math.exp(-3.3 * t) * min(t * 128, 1)
            v = math.sin(phase + .6 * math.exp(-10*t) * math.sin(2*phase)) + .13 * math.sin(3*phase)
        elif kind == "bass":
            amp = min(1, t * 45) * math.exp(-2.7 * t)
            v = .8 * math.sin(phase) + .35 * math.sin(2 * phase)
        elif kind == "pop":
            amp = min(1, 460*t) * math.exp(-15*t)
            v = math.sin(phase + 2.4 * (1 - math.exp(-75*t))) + .18 * math.sin(2.01*phase)
        elif kind == "brush":
            last = .88 * last + rng.uniform(-1, 1) * .12
            v = last
            amp = math.sin(math.pi * n / count) ** 2
        else:
            v = math.sin(TAU * (57 * t + 2 * (1 - math.exp(-48 * t))))
            amp = min(1, t * 220) * math.exp(-17*t)
        out.append(v * amp * min(1, (count - n) / 720))
    return out


def underscore(cues, size):
    bed = array("f", [0]) * size

    def put(t, midi, seconds, level, kind="key"):
        pos = round(t * RATE)
        for i, value in enumerate(note(midi, seconds, kind)):
            if 0 <= i + pos < size:
                bed[i + pos] += level * value

    # A restrained four-bar figure. Each change of subject starts on the beat.
    harmony = ((41, 57, 60, 64, 67), (48, 55, 59, 62, 64),
               (45, 55, 60, 64, 67), (43, 57, 59, 62, 67))
    beat = 60 / 106
    changes = [c.start / FPS for i, c in enumerate(cues)
               if i == 0 or c.beat.story != cues[i - 1].beat.story]
    for section, start in enumerate(changes):
        end = changes[section + 1] if section + 1 < len(changes) else size / RATE
        bar = 0
        while start + bar * beat * 4 < end - .22:
            t = start + bar * beat * 4
            chord = harmony[(bar + section * 2) % len(harmony)]
            put(t, chord[0], 1.1, 880, "bass")
            for at, key in [(0, 1), (.035, 2), (1.5, 3), (2.75, 4)]:
                if t + at * beat < end - .25:
                    put(t + at * beat, chord[key], 1, 450 if at < 1 else 330)
            if t + beat * 2 < end - .25:
                put(t + beat * 2, 0, .32, 510, "kick")
            bar += 1
        put(start, 76 if section else 72, .32, 1300, "pop")
        put(start + .103, 79 if section else 76, .31, 1100, "pop")
    for c in cues:
        t = c.start / FPS
        if c.beat.art in ("first", "second", "type"):
            put(t, 74, .18, 680, "pop")
        if c.beat.art in ("queue", "next", "install", "split"):
            put(t - .1, 0, .29, 1500, "brush")
        if c.beat.art == "install":
            put(c.stop / FPS - .16, 76, .35, 860, "pop")
            put(c.stop / FPS - .055, 81, .42, 880, "pop")
    put(size / RATE - .58, 72, .45, 720)
    put(size / RATE - .45, 79, .42, 750)
    return array("h", (round(max(-32000, min(32000, v)) * min(1, i/120, (size - i)/6800))
                       for i, v in enumerate(bed)))


def loudness(path, target=-16):
    # Use measured values for the second pass, then measure the encoded AAC again.
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path),
            "-map", "0:a:0", "-af", f"loudnorm=I={target}:TP=-2:LRA=8:print_format=json",
            "-f", "null", "-"]
    result = subprocess.run(args, capture_output=True, timeout=150, check=True)
    report = result.stderr.decode("utf8", "replace")
    raw = json.loads(report[report.rindex("{"):report.rindex("}") + 1])
    nums = {k: float(raw[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
    if not all(map(math.isfinite, nums.values())):
        raise Invalid("响度校验失败，未交付静音片")
    return nums


def mix(cues, pcm, folder):
    save_pcm(folder / "voice.wav", pcm)
    save_pcm(folder / "music.wav", underscore(cues, len(pcm)))
    base = ["ffmpeg", "-y", "-nostdin", "-v", "error"]
    # Mild compression before the two-pass master. The dialogue always stays in front.
    bus = ("[0:a]highpass=f=78,acompressor=threshold=0.105:ratio=2.3:attack=10:release=130:"
           "makeup=1.7[s];[1:a]volume=0.78[m];[s][m]amix=inputs=2:normalize=0,"
           "alimiter=limit=0.89:latency=1,pan=stereo|c0=c0|c1=c0[a]")
    command(base + ["-i", folder / "voice.wav", "-i", folder / "music.wav", "-filter_complex", bus,
                    "-map", "[a]", "-c:a", "pcm_s24le", folder / "bus.wav"])
    stats = loudness(folder / "bus.wav")
    filt = ("loudnorm=I=-16:TP=-2:LRA=8:linear=true:"
            "measured_I={input_i}:measured_TP={input_tp}:measured_LRA={input_lra}:"
            "measured_thresh={input_thresh}:offset={target_offset},aresample=48000").format(**stats)
    command(base + ["-i", folder / "bus.wav", "-af", filt, "-ac", "2", "-ar", "48000",
                    "-c:a", "pcm_s16le", folder / "master.wav"])
