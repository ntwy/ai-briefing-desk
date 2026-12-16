"""Read a bounded Editorial v1 proof. No network, job, artwork or speech creation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import hmac
import json
from pathlib import Path
import re

from briefing.core import Invalid, pack
from briefing.evidence import read_png
from briefing.safeurl import normalize
from briefing.writing import LIMIT, MAX_SCENES, same_keys, text

SCHEMA = "ai-briefing-desk.editorial.v1"
HEX = re.compile(r"[0-9a-f]{64}")
TOP = {"schema", "issue", "version", "day", "title", "caption", "export", "fingerprint"}
SCENE = {"heading", "voice", "visual", "event", "url", "image"}
MAX_DOCUMENT = 512 * 1024
MAX_PNG = 10 * 1024 * 1024


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def bounded(path: Path, size: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise Invalid("缺少需要核对的本机普通文件")
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    if len(data) > size:
        raise Invalid("文件超过大小限制")
    return data


def unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise Invalid("有重复字段，停止读取")
    return values


def identifier(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise Invalid("稿件、版本和选题编号必须是正整数")
    return value


def checked_text(value, limit, *, line=True):
    if text(value, limit, line=line) != value:
        raise Invalid("定稿含未规范化的文字，请检查导出版本")
    return value


def fingerprint(doc):
    payload = {key: value for key, value in doc.items() if key != "fingerprint"}
    return sha(pack(payload).encode("utf-8"))


@dataclass(frozen=True)
class Shot:
    event: int
    heading: str
    voice: str
    visual: str
    url: str
    image_sha: str | None
    credit: str | None

    @property
    def key(self):
        """Content identity for review. It is never a production capability."""
        return sha(pack(vars(self)).encode("utf-8"))


@dataclass(frozen=True)
class Proof:
    issue: int
    version: int
    day: str
    title: str
    caption: str
    fingerprint: str
    shots: tuple[Shot, ...]

    @property
    def script(self):
        return "\n".join(s.voice for s in self.shots)

    @property
    def identity(self):
        return self.issue, self.version, self.fingerprint


def check_picture(data, expected_sha):
    if len(data) > MAX_PNG or not hmac.compare_digest(sha(data), expected_sha):
        raise Invalid("原图与所选摘要不符，请重新核对")
    return read_png(data)


def decode(raw: bytes, images: Path | None = None) -> Proof:
    """Accept v1 only. An image reference requires a verified, matching local PNG."""
    if not 1 <= len(raw) <= MAX_DOCUMENT:
        raise Invalid("定稿文件大小异常")
    try:
        doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
        same_keys(doc, TOP)
        if doc["schema"] != SCHEMA:
            raise Invalid("需要 Editorial v1 定稿")
        identifier(doc["issue"])
        identifier(doc["version"])
        day = checked_text(doc["day"], 10)
        if date.fromisoformat(day).isoformat() != day:
            raise Invalid("日期格式应为 YYYY-MM-DD")
        checked_text(doc["title"], 140)
        checked_text(doc["caption"], 600, line=False)
        fp = doc["fingerprint"]
        if not isinstance(fp, str) or not HEX.fullmatch(fp) or not hmac.compare_digest(fp, fingerprint(doc)):
            raise Invalid("定稿指纹不符，停止读取")
        rows = doc["export"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SCENES:
            raise Invalid("保留镜头应有 1 至 16 个")
        shots = []
        verified = {}
        for row in rows:
            same_keys(row, SCENE)
            eid = identifier(row["event"])
            checked_text(row["heading"], 32)
            checked_text(row["voice"], 300)
            checked_text(row["visual"], 180, line=False)
            url = checked_text(row["url"], 2048)
            normalize(url)  # Syntax only. Do not resolve, follow, or rewrite a source URL.
            pic = row["image"]
            digest = credit = None
            if pic is not None:
                same_keys(pic, {"sha", "credit"})
                digest = pic["sha"]
                if not isinstance(digest, str) or not HEX.fullmatch(digest):
                    raise Invalid("无效的 PNG 摘要")
                credit = checked_text(pic["credit"], 90)
                if images is None or images.is_symlink() or not images.is_dir():
                    raise Invalid("有选图，请提供本版原图目录，不能自动改为无图")
                if digest not in verified:
                    check_picture(bounded(images / (digest + ".png"), MAX_PNG), digest)
                    verified[digest] = (url, credit)
                elif verified[digest] != (url, credit):
                    raise Invalid("同一原图对应不同的来源或署名")
            shots.append(Shot(eid, row["heading"], row["voice"], row["visual"], url, digest, credit))
        if len({s.event for s in shots}) > LIMIT:
            raise Invalid("超出单期选题上限")
        result = Proof(doc["issue"], doc["version"], day, doc["title"], doc["caption"], fp, tuple(shots))
        checked_text(result.script, 3000, line=False)
        return result
    except Invalid:
        raise
    except (ValueError, OverflowError, RecursionError, TypeError, OSError) as exc:
        raise Invalid("无法读取定稿或原图，请检查文件与版本") from exc


def load(path: Path, images: Path | None = None):
    try:
        return decode(bounded(path, MAX_DOCUMENT), images)
    except OSError as exc:
        raise Invalid("无法打开本机定稿") from exc


def describe(proof: Proof):
    return {
        "schema": SCHEMA,
        "issue": proof.issue,
        "version": proof.version,
        "fingerprint": proof.fingerprint,
        "scenes": len(proof.shots),
        "events": len({s.event for s in proof.shots}),
        "with_image": sum(s.image_sha is not None for s in proof.shots),
        "voice_characters": sum(len(s.voice) for s in proof.shots),
        "status": "只读检查通过。没有请求制作或发布。",
    }


def changed(previous: Proof, current: Proof):
    """Compare in playback order, matching repeated shots at most once."""
    if previous.issue != current.issue:
        raise Invalid("只能比较同一稿件的两个版本")
    from collections import defaultdict, deque
    positions = defaultdict(deque)
    for i, shot in enumerate(previous.shots, 1):
        positions[shot.key].append(i)
    same, moved, new = [], [], []
    for i, shot in enumerate(current.shots, 1):
        origin = positions[shot.key]
        if not origin:
            new.append(i)
        else:
            old = origin.popleft()
            if old == i:
                same.append(i)
            else:
                moved.append({"from": old, "to": i})
    return {"unchanged": same, "moved": moved, "new_or_changed": new,
            "old_unmatched": sorted(i for remaining in positions.values() for i in remaining),
            "same_proof": previous.identity == current.identity}
