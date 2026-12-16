"""Build a self-contained review kit for synthetic material, never for a supplied file."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from briefing.core import Invalid, pack
from .art import Artist
from .editorial import sha
from .encode import digest_file, encode, verify
from .mix import mix
from .sample import FIXTURE, script
from .speech import speech_engine, utterance
from .timing import FPS, assemble, chapter_file, chapters, subtitles


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def build_page(data, output, portable=False):
    presentation = json.loads(pack(data))
    if portable:
        for item in presentation["cuts"].values():
            for layout in item["files"].values():
                for key, mime in (("poster", "image/jpeg"), ("video", "video/mp4")):
                    content = (output / layout[key]).read_bytes()
                    layout[key] = f"data:{mime};base64," + base64.b64encode(content).decode("ascii")
    page = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    # This is inert JSON. It never receives manuscript data or editor notes.
    page = page.replace("@@DATA@@", pack(presentation).replace("<", "\\u003c"))
    (output / ("portable.html" if portable else "index.html")).write_text(page, encoding="utf8")


def build_cut(name, engine, speak, work, root, layouts, editing, cache):
    beats = script(name)
    cues, pcm = assemble(beats, (utterance(b,engine,speak,cache) for b in beats))
    (work / "chapters.txt").write_text(chapter_file(cues), encoding="utf8")
    (root / f"{name}.srt").write_text(subtitles(cues), encoding="utf-8-sig")
    mix(cues, pcm, work)
    entry = dict(cues=[c.export() for c in cues], chapters=chapters(cues), files={},
                 duration=round(cues[-1].end/FPS, 3), fixture=FIXTURE if name=="short" else None)
    results = {}
    for ratio in layouts:
        stem = name if ratio == "wide" else name+"-portrait"
        print("正在制作虚构演示", stem, flush=True)
        art = Artist(cues,ratio,name)
        mp4 = root / (stem + ".mp4")
        encode(art, work, mp4)
        results[mp4.name] = verify(mp4,ratio,cues)
        poster = root / (stem + ".jpg")
        art.frame(cues[0].end * 2 // 5, captions=False).save(poster, quality=95, subsampling=0)
        entry["files"][ratio] = {"poster":poster.name,"video":mp4.name,"sha256":digest_file(mp4)}
        if editing and ratio == "wide":
            clean = root / (name + "-clean.mp4")
            encode(art, work, clean, clean=True)
            results[clean.name] = verify(clean,ratio,cues,clean=True)
            for audio in ("voice", "music"):
                shutil.copyfile(work / (audio + ".wav"), root / f"{name}-{audio}.wav")
    return entry, results


def build(out: Path, *, kokoro=None, speaker=16, cache=None, portrait=True, editing=False, portable=False):
    if out.exists() or out.is_symlink():
        raise Invalid("请使用尚不存在的输出目录，保留旧样片")
    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        raise Invalid("需要可从命令行调用的 FFmpeg 和 ffprobe")
    if cache is not None and cache.resolve().is_relative_to(out.resolve()):
        raise Invalid("语音缓存应放在输出目录以外")
    script("short")  # Fail before rendering if the upstream fixture changed.
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="brief-demo-",dir=out.parent) as temp:
        work = Path(temp)
        root = work / "review"
        root.mkdir()
        engine, speak = speech_engine(kokoro, speaker, work)
        versions, report = {}, {}
        layouts = ("wide", "tall") if portrait else ("wide",)
        for name in ("story","short"):
            folder = work / name
            folder.mkdir()
            versions[name], checks = build_cut(name, engine, speak, folder, root, layouts, editing, cache)
            report.update(checks)
        data = dict(schema="ai-briefing-desk.demo.v1", fps=FPS, voice=engine,
                    cuts=versions, revision=sha(pack(versions).encode()))
        write_json(root / "timeline.json", data)
        write_json(root / "checks.json", report)
        build_page(data,root)
        if portable:
            build_page(data,root,portable=True)
        hashes = {path.name:digest_file(path) for path in sorted(root.iterdir())}
        write_json(root / "sha256.json",hashes)
        if out.exists() or out.is_symlink():
            raise Invalid("输出目录已被占用，未覆盖原有文件")
        root.rename(out)
    return report
