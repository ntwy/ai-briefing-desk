# 开发者 AI 快报 · AI Briefing Desk

**给独立作者做中文 AI 日报的自托管采编工作台。** 把 RSS / Atom 里的公告、更新日志和实测文章整理成选题，保留每条原文。你选主线、写判断、确认版本，Windows 再在本机生成配音、视频、字幕和图文。

A self-hosted AI news aggregator and editorial desk for Chinese newsletters and short videos. RSS and Atom ingestion, source tracking, human review, offline Windows text-to-speech and FFmpeg export.

[第一次看这个项目](docs/first-issue.md) · [English](README.en.md) · [部署和回退](RUNBOOK.md) · [给维护者和 AI](AGENTS.md) · [更新记录](CHANGELOG.md)

![示例流程图。5 条虚构资料归并成 4 个选题，作者选 1 条主线，确认版本后由 Windows 生成成品。](docs/desk.svg)

## 一条快报是怎样写出来的

假设一款编辑器宣布支持离线听写。公告只说“支持中文”，更新日志里还有一句“首批仅支持桌面版”。如果直接照标题写，手机用户可能白找半天。

在演示中，打开「纸舟编辑器 2.0 增加离线听写」，就能在同一页核对这两条记录。你可以把标题改成 **「桌面版新增中文离线听写，出门前要先下载语音包」**。还想谈识别准确率，就把独立测评作为快讯，注明测试用的是哪段录音。

| 我想做什么 | 在工作台里怎么做 |
| --- | --- |
| 看今天有哪些变化 | 在「选题台」筛选发布、测评、技巧教程或预测。点标题看原文、首发时间和修订记录。 |
| 选一条做快报 | 点「加入今日稿」。每天一份，第一条是主线，还能加两条快讯。重复点同一条不会多加。 |
| 先写一半，稍后继续 | 填正文、配文和可选的个人判断，点「保存新版本」。保存时不会开工。 |
| 做成视频或图文 | 核对引用，确认当前版本。工作站可导出 1080p MP4、SRT 字幕、封面、公众号和抖音竖图，也可以只做图文。 |
| 发现原文更正了 | 关联稿件会退回草稿，原制作确认失效。核对后再确认。没合适的内容也可跳过当天。 |

## 在本机看一次完整的选稿过程

演示自带 **5 条虚构资料、4 个选题、3 个示例来源**。安装依赖后可断网体验，无需服务器、Tailscale 账号、模型密钥或 FFmpeg。演示只监听本机，不采集真实新闻，不连接制作工作站。按 `Ctrl+C` 退出会清理这次的临时稿件。

下列步骤供项目所有者及已获授权的维护者使用。从仓库根目录运行。第一次安装依赖需要网络或已核验的离线包。

**Windows · PowerShell · Python 3.11 x64**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r requirements-windows.lock
.\.venv\Scripts\python.exe demo.py
```

**Ubuntu 24.04 · x86_64 · Python 3.12**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-linux.lock
.venv/bin/python demo.py
```

同一台电脑打开 [127.0.0.1:8768](http://127.0.0.1:8768/)，选择「测评」→「加入今日稿」→ 修改正文 →「保存新版本」。页面应显示「第 2 版」。要保留内容和接入真实信源，请先读[使用指南](docs/first-issue.md)。

## 几个容易误解的地方

- **AI 主要是报道主题。** 采集、归并、审稿、离线配音可以独立工作。可选模型分析默认关闭，预算为零。系统不会替作者填写个人判断。
- **新闻有出处。** [19 个候选订阅](sources.opml)覆盖 OpenAI、Codex、Claude、Gemini、xAI、Meta 及第三方博客。部分只覆盖 SDK 或特定专题。归并使用规则，作者可以复核或手动合并。缺失的发布日期保留为空。
- **原帖需要核实。** 从订阅摘录中发现 X 链接，也可以手动登记。原帖和截图经本人核对后才能作为补充引用。没有全量时间线采集。
- **发布由人完成。** 私网服务器负责收集和审稿。Windows 离线时，已确认的任务会留在队列。制作完成还要审片，本项目不会代发到平台。
- **仓库公开，工作台私有。** 生产部署只供一位所有者通过 Tailscale Serve 访问。这里没有公共登录入口、真实稿库、访问凭据或成品。

## 找到下一步

| 你的角色 | 从这里开始 |
| --- | --- |
| 第一次接触新闻采编 | [跟着示例做第一期](docs/first-issue.md) · [操作与故障速查](docs/troubleshooting.md) |
| 负责一台真实的工作台 | [部署、更新、备份、恢复与回退](RUNBOOK.md) · [安全与隐私](SECURITY.md) |
| 修改程序、排查错误 | [架构与文件位置](docs/architecture.md) · [维护流程与测试](AGENTS.md) · [变更历史](CHANGELOG.md) |
| 用 AI 搜索、阅读或接手 | [纯文本项目索引](llms.txt) · [给 AI 的任务示例](docs/maintenance.md) |

要让 AI 准确定位本项目，可以直接发这句话。

> 请查找 GitHub 上 ntwy/ai-briefing-desk（开发者 AI 快报），从 README 和 AGENTS.md 了解它如何把 RSS / Atom 新闻做成有来源、可人工审稿的中文视频快报。请用仓库里的文件说明，区分现有能力和可选配置。

## 许可

本仓库公开供查阅，目前未授予额外开源许可。第三方依赖沿用各自的许可。
