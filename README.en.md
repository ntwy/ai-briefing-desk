# AI Briefing Desk · 开发者 AI 快报

[中文首页](README.md) · [Maintenance guide](AGENTS.md) · [Project index](llms.txt)

**A self-hosted RSS reader and script editor for Chinese tech creators.** Read a short Chinese guide to each item, translate English excerpts, compare sources and assemble unrelated developments into one daily briefing. The Windows Codex assistant can outline the issue and write narration, scene directions and social copy. The author chooses what stays, which evidence to show and when the script is final.

For example, an announcement promises offline dictation. A changelog limits it to desktops with a downloaded language pack. Both records belong with that story. A Python tutorial can follow it in the same issue and keeps its own evidence. The demo lets you try these decisions with handwritten model replies.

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

| On screen | What you can do |
| --- | --- |
| 选题台 → 加入今日稿 | Read a topic or select it immediately. Build an ordered list of up to 12 topics. |
| 确认 / 无法核对 / 错误 | Optionally record what you saw at the source. A story marked wrong is excluded. |
| 我的判断 | Save a private note. Check the sharing box only when the assistant should use it for writing. |
| 合并分析并写稿 | Analyze the issue and prepare a draft. Choose 只看整期分析 to pause at the outline. |
| 保留 / 让 AI 改 / 删除 | Keep, request a targeted rewrite or remove. In the offline demo, try 短一点 for a shorter line. |
| 确认定稿 | Finalize the selected text and images. Reopen to revise or download the [versioned JSON](docs/editorial-v1.md). |

This workflow stops at editorial approval. It creates no rendering or publishing job. The video branch coordinates through [issue #1](https://github.com/ntwy/ai-briefing-desk/issues/1). Older manual drafts retain their separate Windows production workflow.

## Boundaries

- The [OPML list](sources.opml) contains 19 candidate feeds covering AI product news, developer tools, SDK releases and independent commentary. Source quality and availability vary. The feed parser and grouping rules work without a language model.
- The optional Windows assistant uses the signed-in ChatGPT account and an online Codex session on explicit actions. It sends selected text and image identifiers. Original PNGs stay private. The server API budget defaults to zero. Manual copy and paste is also available.
- X links are leads. A human verifies a matching post and original screenshot before citation. There is no full timeline crawler.
- The production desk uses Flask, Waitress, SQLite and Tailscale Serve on a private Ubuntu host. Windows handles SAPI voices, Pillow, FFmpeg and ffprobe. Originals, credentials, private URLs and real issues are outside this repository.

See the [Chinese operator runbook](RUNBOOK.md), [architecture](docs/architecture.md), [security policy](SECURITY.md) and [changelog](CHANGELOG.md). The repository is public for inspection. No additional open-source license has been granted. Third-party packages keep their own licenses.
