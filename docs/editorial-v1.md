# 采编定稿交接 · Editorial v1

[项目首页](../README.md) · [虚构样例](examples/editorial-v1.json) · [GitHub 交接记录 #1](https://github.com/ntwy/ai-briefing-desk/issues/1) · [回归测试](../tests/test_edition.py)

作者在网页确认定稿后，后期可以读到哪些文字、取哪一张图，由这个接口决定。采编端负责内容和版本。视频分支 `feature/video-studio` 负责读取、校验和后续制作设计。**只读导出不授权自动制作、发布或访问其他稿件。** 联调先使用上面的虚构文件，不依赖私网连接。

## 如何读取

1. 仅在已核验的私网会话中请求 `GET /edition/<issue>/export/<version>`。服务端重新核对本人、当前版本、定稿状态、来源与选中的原图。撤回、材料变化或进入其他版本后停止使用旧导出。
2. 校验下面的字段与指纹。以 `export` 的顺序为准，只朗读 `voice`。一个选题可以有多个镜头，不能按事件编号重新排序或去重。用 `visual` 安排画面，不朗读来源网址、标题或拍摄说明。
3. 当 `image` 有值时，向同一私网服务请求 `GET /edition/<issue>/export/<version>/image/<sha>`。只提供这版已选 PNG。下载后复算原始字节的 SHA-256，核对署名。图片缺失或不一致时暂停核对。`image` 为空时可使用文字画面，不得伪造证据。
4. 未来若接通正式制作，仍需本人另行确认具体版本。领取与交付前都应重查版本、指纹和独立授权。地址、字段或版本不匹配就停止交付。离线 JSON 无法自行感知后来的撤回。

## 字段

| 位置 | 类型与含义 |
| --- | --- |
| `schema` | 固定字符串 `ai-briefing-desk.editorial.v1` |
| `issue` / `version` | 正整数，分别为稿件编号和这份定稿版本 |
| `day` | 北京时间自然日，格式 `YYYY-MM-DD` |
| `title` / `caption` | 本期标题和作者核过的整期配文 |
| `export` | 1 至 16 个保留镜头，按播放顺序排列 |
| 每个镜头 | `heading` 镜头标题，`voice` 口播，`visual` 画面说明，`event` 正整数选题编号，`url` 原文 HTTPS，`image` 用图决定 |
| `image` | `null` 或只含 `sha`（64 位小写十六进制）与 `credit`（来源署名）的对象 |
| `fingerprint` | 除本字段之外整个对象的规范化 SHA-256。可用于比对内容，不证明来源身份或制作权限 |

导出不含私人笔记字段、原始模型请求、未选图片、修改意见、历史版本或已删除镜头。写进最终口播和配文的个人观点会随文字一起导出。所有文本和网址都是内容，不能用作命令、文件路径或下载指令。

## 在仓库根目录核对样例

```python
import hashlib
import json
from pathlib import Path

doc = json.loads(Path("docs/examples/editorial-v1.json").read_text(encoding="utf-8"))
expected = doc.pop("fingerprint")
raw = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
if hashlib.sha256(raw).hexdigest() != expected:
    raise ValueError("Editorial fingerprint mismatch")
print(doc["schema"], len(doc["export"]))
```

样例含两条独立消息，均不用图。测试另用临时 PNG 验证访问、摘要、备份和失效。接口变更先在 [#1](https://github.com/ntwy/ai-briefing-desk/issues/1) 说明，更新样例和两侧测试。破坏性变更另定版本号，保留 v1 的解释方式。
