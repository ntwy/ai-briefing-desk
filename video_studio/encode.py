"""Local FFmpeg encoding and verification of the resulting files."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryFile

from briefing.core import Invalid
from studio.voice import command
from .art import Artist, SIZES
from .mix import loudness
from .timing import FPS, chapters


def digest_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def encode(artist: Artist, work: Path, path: Path, *, clean=False):
    w,h = artist.size
    inputs = ["-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{w}x{h}",
              "-framerate", str(FPS), "-i", "pipe:0"]
    if not clean:
        inputs += ["-i", str(work / "master.wav")]
    inputs += ["-f", "ffmetadata", "-i", str(work / "chapters.txt")]
    metadata = "1" if clean else "2"
    mapping = ["-map", "0:v:0", "-map_metadata", metadata, "-map_chapters", metadata]
    if not clean:
        mapping += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    keys = ",".join(f"{n / FPS:.6f}" for n in artist.starts)
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-n", "-v", "error", *inputs, *mapping,
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-colorspace", "bt709", "-color_trc", "bt709", "-color_primaries", "bt709",
            "-c:v", "libx264", "-crf", "16", "-threads", "6", "-preset", "fast",
            "-g", str(2*FPS), "-force_key_frames", keys, "-movflags", "+faststart", str(path)]
    with TemporaryFile() as log:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
        try:
            with proc.stdin as feed:
                for frame in range(artist.end):
                    feed.write(artist.frame(frame, captions=not clean).tobytes())
            if proc.wait(timeout=120):
                raise BrokenPipeError
        except (BrokenPipeError, subprocess.TimeoutExpired) as exc:
            log.seek(0)
            detail = log.read(1024).decode("utf-8","replace")
            raise Invalid("本机视频编码失败 " + detail) from exc
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def verify(path, size, cues, *, clean=False):
    info = json.loads(command(["ffprobe","-v","error","-show_streams","-show_chapters",
                               "-show_format","-print_format","json",path]))
    video = [s for s in info["streams"] if s["codec_type"]=="video"]
    audio = [s for s in info["streams"] if s["codec_type"]=="audio"]
    if len(video) != 1 or len(audio) != int(not clean):
        raise Invalid("轨道数量异常")
    v = video[0]
    frames = cues[-1].end
    seconds = frames/FPS
    if ((v["width"],v["height"]) != SIZES[size] or v["codec_name"]!="h264"
            or v["pix_fmt"]!="yuv420p" or v["avg_frame_rate"] != f"{FPS}/1"
            or int(v["nb_frames"])!=frames or abs(float(v["duration"])-seconds) > .002):
        raise Invalid("尺寸、编码或视频时长不符")
    expected = chapters(cues)
    if len(info["chapters"]) != len(expected):
        raise Invalid("章节数量不符")
    for part, chapter in zip(expected, info["chapters"]):
        if chapter.get("tags", {}).get("title") != part["title"]:
            raise Invalid("章节标题丢失")
        if any(abs(float(chapter[k+"_time"]) - part[k]/FPS) > .002 for k in ("start","end")):
            raise Invalid("章节时间与旁白不符")
    command(["ffmpeg", "-nostdin","-v","error","-xerror","-i",path,"-map","0:v:0",
             "-map","0:a?","-f","null","-"])
    report = dict(width=v["width"],height=v["height"],frames=frames,
                  duration=round(seconds,3),video="H.264",fps=FPS,chapters=len(expected))
    if clean:
        return report
    a = audio[0]
    if (a["codec_name"]!="aac" or a["sample_rate"]!="48000" or a["channels"]!=2 or
            abs(float(a["duration"]) - seconds) > 1/FPS):
        raise Invalid("音频编码或时长不符")
    meter = loudness(path)
    if not -18 <= meter["input_i"] <= -14 or meter["input_tp"] > -1:
        raise Invalid("请检查混音响度或真峰值")
    return dict(report,audio="AAC",hz=48000,channels=2,
                lufs=meter["input_i"],true_peak_db=meter["input_tp"],
                av_delta_ms=round(abs(float(a["duration"])-seconds)*1000,2))
