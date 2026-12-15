# 用 AI 接手这份代码

[维护约定](../AGENTS.md) · [架构导航](architecture.md) · [运维手册](../RUNBOOK.md)

仓库的完整名字是 **ntwy/ai-briefing-desk**。给搜索助手或编程助手发链接时，用 [GitHub 项目首页](https://github.com/ntwy/ai-briefing-desk)，再附上要解决的问题。只需要解释项目时，不必交出服务器权限。公开代码也能说明大部分行为。

## 可直接复制的任务

**了解项目**

> 阅读 ntwy/ai-briefing-desk 的 README、llms.txt 和 docs/architecture.md。用中文向一名第一次做新闻视频的作者解释如何从两个来源选一条主线。指出哪一步会创建制作任务，哪些步骤可以断网完成。每项结论给出文件路径。

**修复问题**

> 接手 ntwy/ai-briefing-desk，先读 AGENTS.md，检查当前分支和未提交修改。问题是【操作、预期、实际】。用 demo.py 的虚构资料复现，补回归测试，再做最小修改。验证正常流程和拒绝流程。只在本地处理，报告改了什么、怎么确认、哪些地方没实测。

**增加功能**

> 在开发者 AI 快报中添加【功能】，使用场景为【谁在何时做什么】。先说明会涉及哪些表、路由、模板和 Windows 文件。保留现有审核与撤回规则，写清历史数据怎么办。用独立数据库验证，更新中文指南、维护索引和变更记录。另行说明发布与回退步骤。

**核对一次更新**

> 对比【旧提交】和【新提交】，列出用户可见变化、配置变化、迁移风险、需要重新确认的权限和费用。用当前测试结果给出上线建议。区分仓库已提交、Windows 已更新、服务器已切换三个状态。

## 如何验证改动

在仓库根目录，使用锁定依赖的解释器。默认测试只用临时目录、回环 HTTP 与虚构数据。没有部署动作。

```text
python -m pip check
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p test_edition.py
python -m unittest discover -s tests -p test_core.py -k native_form
python -m unittest discover -s tests -p test_core.py -k untrusted_origins
python demo.py
```

| 修改范围 | 首先检查 | 还要手动验证 |
| --- | --- | --- |
| 信源、时间、归并 | [test_core.py](../tests/test_core.py) 中的 OPML、Atom、修订、时钟和重复测试 | 用合成响应验证未提供首发时间、撤回、无更新与错误分开处理 |
| 选题和表单 | [test_core.py](../tests/test_core.py) 与 [test_demo.py](../tests/test_demo.py) | 用浏览器从选题台和详情各加入同一条，再保存。检查版本、来源数和待办数 |
| 多选和审稿 | [test_edition.py](../tests/test_edition.py) · [演示](first-issue.md) | 在桌面和窄屏选三件不同的事。允许跳过核对。定稿前只改第二段并删掉第三段，核对首段、配文、用图和旧版 |
| Codex 与交接 | [文字交换](../briefing/writing.py) · [只读格式](editorial-v1.md) | 常规测试完全离线。检查原图、私人笔记和旧意见不外发，过期结果和撤回版本不再可用。两侧在 [#1](https://github.com/ntwy/ai-briefing-desk/issues/1) 留提交与夹具指纹 |
| 旧版证据与制作确认 | [editor.py](../briefing/editor.py) 和 [test_core.py](../tests/test_core.py) | 确认后撤回，用旧凭据交付应失败。预览和未核实截图不能进入稿件 |
| Windows 续做 | [test_station.py](../tests/test_station.py) | Windows 下真实字体渲染，模拟断线、重领和制作中撤回。重复执行不多出第二份成品 |
| 设备和备份 | [test_desktop.py](../tests/test_desktop.py) 与恢复回执测试 | 只在新目录恢复，核对 SQLite、附件、回执。校验坏密文必须失败 |
| 依赖或发布 | [deploy/build.py](../deploy/build.py) 和 [RUNBOOK](../RUNBOOK.md) | 在全新环境按锁安装，检查两次构建的 SHA-256，再验证目标平台。不要把 wheel、成品和真实配置推入仓库 |

### 独立验证 Windows 成片

安装 Microsoft Huihui Desktop 中文 SAPI 语音，确保可用微软雅黑、等线、Segoe UI 与 Consolas 字体，并让 `ffmpeg` 和 `ffprobe` 在 PATH 中可用。选择新的空目录，项目自带的[样稿](../studio/test_script.json)不会进入正式制作队列。

```powershell
.\.venv\Scripts\python.exe -m studio sample --out .local\outputs\独立测试样片
ffprobe -v error -show_entries stream=codec_name,width,height,avg_frame_rate:format=duration -of json .local\outputs\独立测试样片\brief.mp4
```

核对测试标志、音轨、字幕是否对齐、横屏分辨率、两版竖图、来源文件和清单。目标时长约 155 秒，成片必须少于 180 秒。短稿保持自然节奏。缺少语音或视频工具时记录缺项，不拿静音文件替代。

## 提交前交接清单

- 写明问题、影响版本、复现步骤、对应测试名称，以及修复后用户能看到什么。
- 确认文档相对链接和大小写正确。涉及按钮时一起更新新手指南与排障页。
- 审核暂存文件及差异。运行 `python tools/check_public.py` 检查暂存区全部文件的常见敏感内容、路径和文档链接。加 `--head` 检查已提交版本。脚本只能识别部分格式，仍需人工检查。只使用虚构身份和示例主机，公开仓库不接收私人运维记录。
- 对已获授权的发布，记录远端提交、产物哈希、测试平台、版本切换和回退办法。不要把成功推送当作服务器已升级。
