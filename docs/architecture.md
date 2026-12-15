# 架构与代码导航

[项目首页](../README.md) · [维护约定](../AGENTS.md) · [验收方法](maintenance.md)

一个编辑账号控制一份资料库。Ubuntu 保管资料、修订记录、稿件和制作状态。Windows 主动领取本人发起的采编任务。新版只交接定稿，旧稿另有制作通道。浏览器和工作站都使用同一个私网入口。

```mermaid
flowchart LR
  F["公开 RSS / Atom"] --> C["采集和事件归并"]
  C --> DB[("SQLite + 原图目录")]
  A["作者的手机或电脑"] --> S["Tailscale Serve"]
  S --> W["Flask + Waitress"]
  W <--> DB
  D["Windows 工作站"] -->|"经本人申请的任务与回执"| S
  D -->|"选定文字"| M["Codex 采编助手"]
  W --> V["人审定稿 · Editorial v1"]
  D -->|"仅旧制作任务"| R["SAPI / Pillow / FFmpeg"]
  R --> P["本机视频、字幕和图文"]
  DB --> B["加密快照"]
  B -->|"经私网下载并校验"| D
```

## 按问题定位

| 要查的问题 | 主入口 | 检查点 |
| --- | --- | --- |
| 信源请求、重定向、缓存 | [safeurl.py](../briefing/safeurl.py) · [collector.py](../briefing/collector.py) | 公开 HTTPS，解析结果、重定向目标、体积、超时、条件请求及失败分类 |
| 同一篇文章还是同一个事件 | [events.py](../briefing/events.py) · [notes.py](../briefing/notes.py) | `store_item`、`event_key`、`mark_change`。导读绑定原文 URL 和内容摘要 |
| 手机按钮、筛选、原生表单 | [web.py](../briefing/web.py) · [templates](../briefing/templates) · [desk.js](../briefing/static/desk.js) | `gate` 和 `protect` 覆盖全部路由。选稿支持异步和原生表单两种提交 |
| 导读、核对和判断 | [reader.py](../briefing/reader.py) · [reader_web.py](../briefing/reader_web.py) | 资料指纹、原文版本、笔记授权、可选核对状态 |
| 多选、逐镜审阅和导出 | [edition.py](../briefing/edition.py) · [edition_web.py](../briefing/edition_web.py) · [模板](../briefing/templates/edition.html) · [交互](../briefing/static/edition.js) | 编辑版本、同源选图、失效、明确取舍与只读导出 |
| 文本交换和工作站 | [writing.py](../briefing/writing.py) · [desk_ai.py](../briefing/desk_ai.py) · [copydesk.py](../studio/copydesk.py) | 数据最小化、结构验证、领取、过期、拒收旧结果 |
| 旧稿历史、制作授权、撤回 | [editor.py](../briefing/editor.py) · [draft.html](../briefing/templates/draft.html) | `add_topic`、`save`、`approve`、`invalidate`、`claim`、`recheck`、`finish` |
| 原帖、预览和人工核对 | [evidence.py](../briefing/evidence.py) · [preview.py](../briefing/preview.py) | 预览由人发起。PNG 原图按摘要存储。链接和截图需要分别核对 |
| 可选模型分析 | [model.py](../briefing/model.py) · [budget.env.example](../deploy/budget.env.example) | 只取公开摘录。预算、到期、人工授权和账本须同时核实。可用性另验 |
| 数据目录、时间、事务 | [core.py](../briefing/core.py) · [migrations](../migrations) | SQLite WAL、外键、`BEGIN IMMEDIATE`、`user_version`、进程互斥和北京时间 |
| 制作领取、断线和交付 | [client.py](../studio/client.py) · [station.py](../studio/station.py) | 本机单实例、版本摘要、临时目录与交付清单 |
| 配音、字幕、视频、海报 | [voice.py](../studio/voice.py) · [render.py](../studio/render.py) · [design.py](../studio/design.py) | 按实际语音分句计时，检查编码、音轨、分辨率与时长 |
| 密文、恢复和校验回执 | [backups.py](../briefing/backups.py) · [recovery.py](../studio/recovery.py) · [restore_copy.py](../studio/restore_copy.py) | 一致快照、文件摘要、独立恢复、Windows 用户保护和恢复副本 |
| 发行包与受限运维 | [deploy](../deploy) · [operator.py](../studio/operator.py) · [window.py](../studio/window.py) | 服务部署和可选运维账号分开安装。日常账号不负责发布新版 |

## 一条消息的生命周期

1. `python -m briefing init` 按编号运行迁移，导入 OPML。`sources` 记录信源，`runs` 和 `checks` 记录每轮及逐源结果。`feed_index` 保留订阅条目标识。初次每源限收 8 条新记录，后续每源每轮至多 40 条新记录。
2. `items` 是来源记录，`events` 是可选进稿件的事件。一个事件可有多个来源。规则结合 URL、外部标识、内容摘要、标题和部分产品版本。更新日志锚点可能代表不同变更。归并有局限，人工审核负责最后判断。
3. 新来源、更正和撤回可触发 `mark_change`。`item_versions` 和 `event_versions` 保留先前状态。选题进入待复核，关联稿件的旧授权失效。`posts`、`post_links`、`shots` 补充经核查的原帖证据。
4. `issues` 每日唯一，`issue_events.pos` 存选题顺序。新流程使用 `editions`、`edition_history` 和 `edition_images` 保存各版内容和图。可选判断和核对标记通过 `editorial_choices` 绑定原文版本。
5. `reading_requests` 和 `edition_requests` 记录一次性文字请求。每次响应均要匹配请求、来源、状态和范围。整期分析每个事件一组，选中的各组至少各有一个镜头。局部修订不能替换已经保留的口播、删除的镜头或旧版内容。
6. 选题 → 整期分析 → 审稿 ↔ 修订 → 定稿。可以回到前面重新取舍。通过定稿校验后得到 [Editorial v1](editorial-v1.md) 只读交接内容。脚本和截图决定仍由作者确认，不写入制作任务表。

## 旧手写稿和制作队列

1. 旧稿中首条是主线。`issue_history` 存版本，`jobs` 存确认后的制作任务。正文和来源一起计算摘要。增加快讯会改变稿件版本，重复添加同一选题不增行。
2. 工作站先领取 60 分钟的任务使用权，按版本和摘要分目录制作。它先核对清单与文件，再请求服务器复验，最后登记交付。中断重试可复用通过校验的本地结果。服务端持续检查版本、有效期、凭据和授权摘要。

```mermaid
stateDiagram-v2
    [*] --> Draft: 加入主线
    Draft --> Draft: 保存新版
    Draft --> Skipped: 本人跳过
    Skipped --> Draft: 恢复
    Draft --> Queued: 核对来源并确认版本
    Queued --> Working: Windows 领取
    Working --> Review: 登记成品摘要
    Review --> Accepted: 本人审片通过
    Review --> Draft: 退回
    Queued --> Draft: 撤销或更正
    Working --> Draft: 撤销或更正
    Accepted --> Draft: 撤销或更正
```

审片通过仍需作者手动发布。曾经交付的旧文件可能仍在电脑上，决定能否使用的是工作台当前版本和审核状态。

## 关键请求的约定

| 请求 | 成功时 | 失败时 |
| --- | --- | --- |
| `GET /health` | 返回运行模式和数据库结构版本 | 非法身份返回 403。结构版本与软件版本分别记录 |
| `GET /api/session` | 返回模式及供本次操作使用的 CSRF 值 | 仅在内存使用，不记录响应正文 |
| `POST /event/<eid>/topic` | 多选表单带 `batch=yes` 和日期，异步请求返回选中清单，原生提交 303 回列表。旧表单仍跳到对应稿件 | 403 先查身份和来源。400 查选题、当日状态和数量 |
| `POST /reading/<eid>/<action>` | 保存核对和笔记，或请求导读与中文分析 | 版本冲突需要刷新 |
| `POST /edition/<iid>/<action>` | 保存取舍、申请改写或定稿 | 过期版本、无效来源和不完整决定拒绝提交 |
| `POST /api/desk/next`、`check`、`finish` | Windows 领取、复查和交回文字结果 | 暂停、取消或过期时拒收 |
| `GET /edition/<iid>/export/<version>` | 下载仍然有效的定稿 | 过时版本和无权访问的图片不得返回 |
| 旧版 `POST /draft/<iid>/save` | 303，产生新草稿版本 | 过期版本会被拒绝 |
| 旧版 `POST /draft/<iid>/approve` | 核对版本、内容摘要与本人勾选后排队 | 缺有效来源、标题、正文、配文或仍待复核时拒绝 |
| `POST /api/claim`、`/api/jobs/<jid>/check`、`/api/jobs/<jid>/finish` | 领取、复查、交付 | 身份或来源失败为 403，业务冲突为 409 |
| `GET /api/backups`、`POST /api/backups/<name>/verified` | 密文目录与已校验回执 | 下载完成不等于已恢复。只有验证成功才能回执 |

真实服务入口、密钥位置和恢复方案见[运维手册](../RUNBOOK.md)。
