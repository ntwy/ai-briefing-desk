# AI Briefing Desk · 开发者 AI 快报

[中文首页](README.md) · [Maintenance guide](AGENTS.md) · [Project index](llms.txt)

A **self-hosted, single-editor newsroom for Chinese AI newsletters and videos**. It collects RSS and Atom updates, groups related coverage, preserves sources and tracks the exact draft a human approved. A Windows workstation renders offline narration, subtitles, artwork and video. The editor publishes manually.

For example, a fictional product announcement promises offline dictation. A second source limits it to desktops with a downloaded language pack. Both records stay attached to one topic. The editor can check that caveat before writing a headline, keep an independent test separate and pause production if a correction arrives.

## Try the sample issue

These technical steps are for the owner and authorized maintainers. The interface is in Simplified Chinese. From the checkout root, use **Python 3.11 x64 on Windows** or **Python 3.12 on Ubuntu 24.04 x86-64**. The initial dependency installation requires access to the packages or a local wheel cache.

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r requirements-windows.lock
.\.venv\Scripts\python.exe demo.py
```

```bash
# Ubuntu
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-linux.lock
.venv/bin/python demo.py
```

Open [the loopback demo](http://127.0.0.1:8768/). It uses five synthetic items in a temporary database. Links are placeholders. No API key, cloud host, Tailscale connection or media tools are needed. Stop with Ctrl+C to discard the sample edits.

| On screen | What it means |
| --- | --- |
| 选题台 → 测评 | Browse topics, then filter for hands-on tests. |
| 加入今日稿 | Add the item to today's issue. One lead and up to two briefs fit. |
| 保存新版本 | Save a new draft revision. Production still requires separate approval. |
| 确认制作 | Authorize that version for the workstation. The demo never sends work out. |
| 退回修改 / 审片通过 | Return for revision or accept the result. Publishing stays manual. |

## Boundaries

- The [OPML list](sources.opml) contains 19 candidate feeds covering AI product news, developer tools, SDK releases and independent commentary. Source quality and availability vary. The feed parser and grouping rules work without a language model.
- Optional model analysis has a disabled switch and zero budget by default. Availability, rates and usage approval must be checked separately. No automatic account provisioning or social posting.
- X links are leads. A human verifies a matching post and original screenshot before citation. There is no full timeline crawler.
- The production desk uses Flask, Waitress, SQLite and Tailscale Serve on a private Ubuntu host. Windows handles SAPI voices, Pillow, FFmpeg and ffprobe. Originals, credentials, private URLs and real issues are outside this repository.

See the [Chinese operator runbook](RUNBOOK.md), [architecture](docs/architecture.md), [security policy](SECURITY.md) and [changelog](CHANGELOG.md). The repository is public for inspection. No additional open-source license has been granted. Third-party packages keep their own licenses.
