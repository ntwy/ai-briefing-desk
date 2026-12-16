"""Offline voices for the two demos. Nothing here downloads a model."""
from array import array
import hashlib
from pathlib import Path
import wave

from briefing.core import Invalid
from studio.voice import command, create_voice, say
from .editorial import sha

RATE = 24000
MODEL = {
    "lexicon-us-en.txt": "7daaab53a181be9885b853a8582bf1838186317e5dadacbcef9c426d6fa0da14",
    "lexicon-zh.txt": "fea060803db3e59193987f1a3436f56917bda09f3b3595b6588e46ae60cebf93",
    "model.onnx": "99db0bc8fd0c5033d249fe922db16768b71b4a6b26cfd93d206fbf66c76efb5f",
    "tokens.txt": "931ab2df2400cd65d580a22402024c2347ced8ae9ea300e545144b1aacc48e14",
    "voices.bin": "e64a5a581d8c2a350d848f51c3121657cd83aa07ed6109172177345874a7244c",
}


def verify_model(folder: Path):
    if "," in str(folder) or folder.is_symlink() or not folder.is_dir():
        raise Invalid("请选择正确的本机 Kokoro 目录，路径不能含英文逗号")
    for name, expected in MODEL.items():
        p = folder / name
        if p.is_symlink() or not p.is_file():
            raise Invalid("离线语音包缺少文件 " + name)
        with p.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise Invalid("离线语音包版本或文件摘要不符 " + name)


def speech_engine(folder: Path | None, speaker: int, scratch: Path):
    if folder is None:
        try:
            voice = create_voice(rate=1)
            label = voice.Voice.GetDescription()
        except Invalid:
            raise
        except Exception as exc:
            raise Invalid("无法调用 Windows 中文语音，请检查 pywin32 与本机语音设置") from exc

        def speak(words):
            line = scratch / "line.wav"
            try:
                say(voice, words, line)
            except Invalid:
                raise
            except Exception as exc:
                raise Invalid("本机 Windows 中文语音没有完成这句配音") from exc
            pcm = command(["ffmpeg", "-v", "error", "-nostdin", "-i", line,
                           "-f", "s16le", "-ac", "1", "-ar", str(RATE), "pipe:1"])
            return array("h", pcm)

        return label + " · SAPI rate 1", speak
    try:
        import sherpa_onnx as so
    except ImportError as exc:
        raise Invalid("请在独立环境中安装可选的离线配音组件") from exc
    if so.__version__ != "2.0.4":
        raise Invalid("请使用 voice-windows.lock 中的版本")
    verify_model(folder)

    def file(name):
        return str(folder / name)

    model = so.OfflineTtsKokoroModelConfig(
        model=file("model.onnx"), voices=file("voices.bin"), tokens=file("tokens.txt"),
        lexicon=file("lexicon-us-en.txt") + "," + file("lexicon-zh.txt"))
    config = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=model, num_threads=4))
    if not config.validate():
        raise Invalid("本机配音引擎配置有误")
    engine = so.OfflineTts(config)
    if not 0 <= speaker < engine.num_speakers:
        raise Invalid("音色编号超出本机语音包范围")

    def speak(words):
        out = engine.generate(words, sid=speaker, speed=1.09)
        if out.sample_rate != RATE:
            raise Invalid("语音采样率不匹配")
        return array("h", (round(max(-1, min(1, v)) * 31500) for v in out.samples))

    return f"Kokoro v1.1 zh · {speaker} · 1.09", speak


def trim(pcm):
    """Keep breath and consonants, reserving explicit gaps for edits."""
    peak = max(map(abs, pcm), default=0)
    if peak < 160 or not RATE // 5 <= len(pcm) <= RATE * 15:
        raise Invalid("配音为空或长度异常")
    floor = max(42, peak // 280)
    start = next(i for i, v in enumerate(pcm) if abs(v) > floor)
    end = next(i for i, v in enumerate(reversed(pcm)) if abs(v) > floor)
    clip = pcm[max(0, start - 840):len(pcm) - max(0, end - 1800)]
    if len(clip) < RATE // 5:
        raise Invalid("有效口播太短，请检查配音")
    for i in range(168):
        clip[i] = round(clip[i] * i / 168)
        clip[-i - 1] = round(clip[-i - 1] * i / 168)
    return clip


def save_pcm(path: Path, samples):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        out.writeframes(samples.tobytes())


def utterance(beat, engine, speak, cache=None):
    """Cache demo lines only. Verify the raw file and PCM shape on every read."""
    if cache is None:
        return trim(speak(beat.words))
    key = sha(("demo-pcm-v1\n" + engine + "\n" + beat.words).encode())
    cache.mkdir(parents=True, exist_ok=True)
    stored = cache / (key + ".wav")
    checksum = cache / (key + ".sha256")
    if stored.is_symlink() or checksum.is_symlink() or cache.is_symlink():
        raise Invalid("不接受链接形式的配音缓存")
    if stored.exists() or checksum.exists():
        if (not stored.is_file() or not checksum.is_file() or stored.stat().st_size > RATE * 31
                or checksum.stat().st_size != 64 or checksum.read_bytes() != sha(stored.read_bytes()).encode()):
            raise Invalid("语音缓存不完整，请换用新的缓存目录")
        with wave.open(str(stored)) as w:
            if (w.getframerate(), w.getsampwidth(), w.getnchannels()) != (RATE, 2, 1):
                raise Invalid("缓存语音格式异常")
            pcm = array("h", w.readframes(w.getnframes()))
        if not RATE // 5 <= len(pcm) <= RATE * 15 or max(map(abs, pcm), default=0) < 160:
            raise Invalid("语音缓存损坏")
        return pcm
    pcm = trim(speak(beat.words))
    save_pcm(stored, pcm)
    with checksum.open("x", encoding="ascii") as f:
        f.write(sha(stored.read_bytes()))
    return pcm
