# 架构与代码导航

[项目首页](../README.md) · [维护约定](../AGENTS.md) · [验收方法](maintenance.md)

一个编辑账号控制一份资料库。Ubuntu 保管资料、修订记录、稿件和制作状态。Windows 主动向私网请求任务，渲染并保留文件。浏览器和工作站都使用同一个私网入口。

```mermaid
flowchart LR
  F["公开 RSS / Atom"] --> C["采集和事件归并"]
  C --> DB[("SQLite + 原图目录")]
  A["作者的手机或电脑"] --> S["Tailscale Serve"]
  S --> W["Flask + Waitress"]
  W <--> DB
  D["Windows 工作站"] -->|"领取和回执"| S
  D --> R["SAPI / Pillow / FFmpeg"]
  R --> P["本机视频、字幕和图文"]
  DB --> B["加密快照"]
  B -->|"经私网下载并校验"| D
```

## 按问题定位

| 要查的问题 | 主入口 | 检查点 |
| --- | --- | --- |
| 信源请求、重定向、缓存 | [safeurl.py](../briefing/safeurl.py) · [collector.py](../briefing/collector.py) | 公开 HTTPS，解析结果、重定向目标、体积、超时、条件请求及失败分类 |
| 同一篇文章还是同一个事件 | [events.py](../briefing/events.py) · [notes.py](../briefing/notes.py) | `store_item`、`event_key`、`mark_change`。导读绑定原文 URL 和内容摘要 |
| 手机按钮、筛选、原生表单 | [web.py](../briefing/web.py) · [templates](../briefing/templates) · [desk.js](../briefing/static/desk.js) | `gate` 和 `protect` 覆盖全部路由。加入稿件是普通表单，收藏可走异步请求 |
| 稿件历史、制作授权、撤回 | [editor.py](../briefing/editor.py) · [draft.html](../briefing/templates/draft.html) | `add_topic`、`save`、`approve`、`invalidate`、`claim`、`recheck`、`finish` |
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
4. `issues` 每日唯一，`issue_events.pos` 为 0 时表示主线。`issue_history` 存版本，`jobs` 存确认后的制作任务。正文和来源一起计算摘要。增加快讯会改变稿件版本，重复添加同一选题不增行。
5. 工作站先领取 60 分钟的任务使用权，按版本和摘要分目录制作。它先核对清单与文件，再请求服务器复验，最后登记交付。中断重试可复用通过校验的本地结果。服务端持续检查版本、有效期、凭据和授权摘要。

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
| `POST /event/<eid>/topic` | 303 跳转到 `/draft/<iid>` | 403 先查身份和来源。400 查选题、当日状态和数量 |
| `POST /draft/<iid>/save` | 303，产生新草稿版本 | 过期版本会被拒绝 |
| `POST /draft/<iid>/approve` | 核对版本、内容摘要与本人勾选后排队 | 缺有效来源、标题、正文、配文或仍待复核时拒绝 |
| `POST /api/claim`、`/api/jobs/<jid>/check`、`/api/jobs/<jid>/finish` | 领取、复查、交付 | 身份或来源失败为 403，业务冲突为 409 |
| `GET /api/backups`、`POST /api/backups/<name>/verified` | 密文目录与已校验回执 | 下载完成不等于已恢复。只有验证成功才能回执 |

真实服务入口、密钥位置和恢复方案见[运维手册](../RUNBOOK.md)。
