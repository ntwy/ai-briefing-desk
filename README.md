# 开发者 AI 快报 · AI Briefing Desk

**给做中文科技快报的作者用。** 把分散在 RSS、Atom 和更新日志里的英文消息读成简短的中文导读。挑几件想讲的事，排好顺序，让这台 Windows 上的 Codex 写出分镜、口播和配文。你可以逐段改，最后由你定稿。

Self-hosted RSS and Atom news reader for Chinese tech creators. Translate English summaries, assemble independent stories with Codex, review each scene and its sources, then export a versioned script for video production.

[跟着例子做第一期](docs/first-issue.md) · [English](README.en.md) · [部署与回退](RUNBOOK.md) · [给 AI 和维护者](AGENTS.md) · [更新记录](CHANGELOG.md)

![先读一条中文导读，再把离线听写和接口教程放入同一期，最后对照来源审口播、画面和用图。](docs/desk.svg)

## 从选题到定稿

比如今天看到两条消息。一款编辑器支持离线听写，另一篇文章教人怎样换 Python 接口。它们可以放进同一期，分别讲清各自的事情。

| 现在想做什么 | 页面上怎么操作 |
| --- | --- |
| 先看值不值得讲 | 点标题读中文导读。英文长摘要有译文，原文可展开。没整理过的消息可以单独翻译，也可以一次补齐本页缺少的导读。 |
| 看看原文有没有这么说 | 打开来源网站，回来点「确认」「无法核对」或「错误」。也可以直接跳过。想再读深一点才点中文分析。 |
| 记住自己的看法 | 在选题下写「我的判断」。默认只给自己看。勾选允许 AI 参考，写稿或改这条时才会带上。 |
| 把几件事放到一起 | 连续点「加入今日稿」，留在列表接着挑。进入「今日稿」调顺序、移出不讲的内容。每期 1 至 12 条，按北京时间每天一份。 |
| 先看分析，或者直接出稿 | 点「只看整期分析」先了解每条发生了什么、为什么值得讲、哪里还不确定。也可以点「合并分析并写稿」连续完成两步。无需再填一轮观点。 |
| 听起来像我说的话吗 | 切换「逐镜审稿」和「连读口播」。改文字，核对出处，挑截图或不用图。标「保留」「让 AI 改」或「删除」。只有标明要改并写了意见的段落会被重写。 |
| 确定这一版 | 检查标题、口播和配文，点「确认定稿」。可以导出定稿 JSON，也能回去再改一轮。此处不会开始制作或发布视频。 |

**一个容易漏掉的细节**　公告说“支持离线听写”，更新日志写了“首批仅限桌面版，先下载语音包”。把后一句留在口播里，观众就知道出差前该做什么。下面的演示可以实际试一遍。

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

打开 [本机演示](http://127.0.0.1:8768/)，把纸舟和 Python 教程都加入今日稿，点「合并分析并写稿」。把一段设为「让 AI 改」，写“短一点”，保留其余段落，点「只改标记的段落」。演示采用手写的模拟回复，能断网运行。真实的 Codex 连接需要另外启用。

## 使用前需要知道什么

- **内容范围**　[19 个候选订阅](sources.opml)包含 OpenAI、Codex、Claude、Gemini、xAI、Meta 及第三方博客，部分仅覆盖 SDK 或特定专题。导读根据标题和公开摘要生成，无法代替全文。缺少发布日期会单独标出。归并重复来源与把几件事编成一期是两个独立操作。
- **模型和隐私**　私网服务器保管资料、历史和原图。启用 Windows 采编助手后，你点击相应按钮才会通过已登录的 Codex 在线处理指定文字，使用 ChatGPT 账户额度。服务器付费 API 默认关闭。也能手动复制材料、粘贴结果。见[启用和暂停](RUNBOOK.md)。
- **证据**　对照原文上传确实核对过的 PNG，也可补充经本人核实的 X 原帖。AI 只能引用可用的截图编号。没有合适的截图可以用文字画面。系统不会凭空生成证据或保证报道准确。
- **交给视频制作**　新版流程止于人审定稿。[导出格式和虚构样例](docs/editorial-v1.md)供视频分支 `feature/video-studio` 对接，进度记在 [GitHub #1](https://github.com/ntwy/ai-briefing-desk/issues/1)。旧版手写稿与 Windows 离线制作工具仍可独立使用。
- **访问**　代码可公开查阅。实际工作台只允许所有者经 Tailscale Serve 访问。这里没有真实稿库、账号或公开在线演示。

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
