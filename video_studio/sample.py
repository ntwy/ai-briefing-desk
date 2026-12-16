"""Two deliberately fictional cuts. Neither accepts an exported user manuscript."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .editorial import Invalid, load

EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "examples" / "editorial-v1.json"
FIXTURE = "aa74497dc4a9b4e9b1b4ff810077a737190b3bdfaaba7405147d01399af6d0cd"


@dataclass(frozen=True)
class Beat:
    story: int
    art: str
    words: str
    pause: float = 0.13


SHORT = (
    Beat(1, "train", "纸舟桌面版能离线听写了。"),
    Beat(1, "install", "出门前，记得先把语音包下载好。", .48),
    Beat(2, "split", "另一条消息来自枫叶工具包。"),
    Beat(2, "parts", "现在，排队花了多久、生成花了多久，"),
    Beat(2, "parts_done", "可以分开看了。", .62),
)

# A separate writing exercise. The ten-second example is invented for teaching.
STORY = (
    Beat(1, "train", "火车开进隧道，电脑还能听写吗？", .22),
    Beat(1, "offline", "纸舟桌面版，断网也能听写。"),
    Beat(1, "condition", "有件事，要在出发前做。"),
    Beat(1, "install", "趁着有网，先把语音包下载好。", .27),
    Beat(1, "mic", "不放心的话，断开网络，试着说一句。", .22),
    Beat(1, "type", "下一站见。", .32),
    Beat(1, "typed", "看看屏幕上有没有这四个字。", .5),
    Beat(2, "question", "等了十秒，模型真的算了十秒吗？", .18),
    Beat(2, "split", "枫叶工具包把等待时间拆成了两段。"),
    Beat(2, "parts", "一段在排队，一段在生成。", .25),
    Beat(2, "queue", "举个例子，第一次排队八秒，"),
    Beat(2, "first", "生成只用了两秒。", .3),
    Beat(2, "next", "第二次，排队两秒，"),
    Beat(2, "second", "生成用了八秒。", .26),
    Beat(2, "both", "同样等了十秒，慢的地方正好相反。", .2),
    Beat(2, "recap", "下次遇到卡顿，先找最费时间的那一步。", .82),
)


def script(cut: str) -> tuple[Beat, ...]:
    if cut == "story":
        return STORY
    if cut != "short":
        raise Invalid("只有 short 和 story 两个固定的虚构示范")
    proof = load(EXAMPLE)
    if (proof.fingerprint != FIXTURE or len(proof.shots) != 2 or
            any(s.image_sha is not None for s in proof.shots)):
        raise Invalid("公开样例已经改变，不能用于本次演示")
    for i, shot in enumerate(proof.shots, 1):
        if "".join(b.words for b in SHORT if b.story == i) != shot.voice:
            raise Invalid("分句与合成样例口播不一致")
    return SHORT
