# AI Briefing Desk 运维手册

适用于已获授权的维护者。第一次只想看看界面，读[试用步骤](README.md)即可。已有实例的日常操作从[暂停、补采与状态](#暂停补采与状态)开始。这里使用通用路径和虚构示例，真实地址只在所有者自己的配置中保存。

## 环境和目录

| 位置 | 内容 | 维护约定 |
| --- | --- | --- |
| Ubuntu 24.04 x86_64，Python 3.12 | Flask + Waitress、SQLite、systemd、Tailscale Serve | 独立的受信主机，仅回环 `127.0.0.1:8767`。保留已有管理员救援方式 |
| `/opt/ai-briefing/releases/<版本标识>` | 只读代码、锁定依赖及专用虚拟环境 | `current` 指向当前版，`previous` 指向上个可回退版。每次安装使用全新目录 |
| `/var/lib/ai-briefing` | `briefing.sqlite`、日志型数据库旁文件、`shots/`、`outbox/` | 仅供 `briefdesk` 服务账号使用，升级时保留 |
| `/etc/ai-briefing` | `desk.env`、`backup.pub` 和可选模型配置 | 只传备份公钥。私钥保留在 Windows |
| Windows 64 位，Python 3.11 | 工作站、恢复工具、可选受限运维 | 使用自己的系统账号。视频另需中文 SAPI Huihui、Windows 字体、ffmpeg 和 ffprobe |
| 新检出目录下 `.local/private` 和 `.local/outputs` | 私人绑定与密钥、密文、成品 | 推荐用 `BRIEF_PRIVATE_HOME` 和 `BRIEF_OUTPUT_HOME` 指向仓库外的本人专属目录。已有工作站保留部署时配置 |

部署前核对目标、系统、现有服务、空闲空间、备份路径和救援入口。安装脚本要求至少约 1.2 GB 可用空间。备份与截图会持续增长，另行规划容量。不要将开发机或多租户服务器上的其他进程视为可信代理。

## 仅在本地保存资料

安装首页对应的依赖后，在自己的电脑上运行。以下的 `python` 代表该环境里的解释器。本地工作库默认为 `data/`，也可以用 `BRIEF_DATA` 指定一个新的独立目录。请先确认环境变量不会指到正式资料。

```text
python -m briefing init
python -m briefing status
python -m briefing collect --source 1
python -m briefing serve --local --port 8767
```

`collect` 会请求真实公开信源。省略 `--source 1` 会处理启用的订阅。打开本机 `http://127.0.0.1:8767/`。本地模式只处理手动补采，不安装定时服务，没有 Tailscale 身份校验。不要在 VPS 上用此模式，也不要转发此端口。

## 首次部署到私网

### 一、在 Windows 准备备份公钥

从受信任的检出目录运行 `Setup-Windows.cmd`，或按首页创建 `.venv`。若使用自定义目录，需要给命令行和桌面工作站设置同样的路径。下例采用新检出的默认目录。

```powershell
.\.venv\Scripts\python.exe -m briefing keygen --key .local\private\briefing-backup.dpapi --out .local\private\briefing-backup.pub
```

已有密钥时不要重新生成。记录命令返回的公钥 SHA-256。通过已核对的私网管理通道把 **.pub 公钥** 交给目标主机。私钥只留 Windows。用工作站「另存加密恢复密钥」，选择独立私有介质，设置至少 14 个字符的独立口令。把恢复副本、口令和备份文件分开保存，换机前先验证恢复流程。

### 二、构建固定依赖包

在干净的 Ubuntu 24.04 x86_64 构建目录执行。`python3.12-venv` 需可用。构建端需要能获取哈希锁中的 Linux wheels，或使用已有的已核验副本。构建时不要混用 Windows wheels。以下临时目录在打印后可用于转交文件。

```bash
set -eu
bundle_dir=$(mktemp -d)
python3.12 -m venv "$bundle_dir/env"
"$bundle_dir/env/bin/python" -m pip download --only-binary=:all: --require-hashes -r requirements-linux.lock -d "$bundle_dir/wheels"
"$bundle_dir/env/bin/python" deploy/build.py "$bundle_dir/wheels" "$bundle_dir/desk.tar.gz"
sha256sum "$bundle_dir/desk.tar.gz"
```

从受信的源码提交构建，记下提交、产物摘要、版本和上个版本。构建程序校验 wheel 名称、版本和摘要，包内包含 `SHA256SUMS`。同一个归档中的清单只能检查文件是否一致，部署前还要将包的整体摘要与受信构建记录独立核对。受限运维脚本、个人资料和 Windows 工作站不随服务端包安装。

### 三、安装服务

目标主机应先加入自己的 Tailscale 网络，登录身份与访问设备匹配。选用专用节点，先确认 `tailscale serve status`、Web 端口、用户和目录没有冲突。不要覆盖已有的站点映射。确保现有管理员通道可用。

1. 在受保护的临时目录接收 `desk.tar.gz`、公钥和按 [desk.env.example](deploy/desk.env.example) 准备的 `desk.env`。`BRIEF_HOST` 填本机完整的私网 DNS 名，不带协议、端口或结尾点。`BRIEF_OWNER` 填本人实际登录标识。费用相关开关保持关闭。
2. 以下以该临时目录为工作目录，只适用于首次安装。先核对两个 SHA-256，确认与 Windows 公钥记录和构建端记录一致，再进行安装。示例中的 `release_id` 每次都使用新名称。
3. 安装器以管理员身份建立专用服务账号、版本环境、数据目录和 systemd 单元。若缺 Python venv 系统包，会尝试通过系统包管理器安装，完全离线时请事先准备好。安装器不会配置公网入口。

```bash
sha256sum desk.tar.gz briefing-backup.pub
```

核对通过后执行。

```bash
set -eu
base=/opt/ai-briefing
release_id="v1.2.0-$(sha256sum desk.tar.gz | cut -c1-10)"
release="$base/releases/$release_id"
sudo test ! -e "$base/current"
sudo test ! -e /etc/ai-briefing/desk.env
sudo test ! -e /etc/ai-briefing/backup.pub
sudo install -d -m 0755 "$base" "$base/releases"
sudo install -d -m 0750 /etc/ai-briefing
sudo install -m 0600 desk.env /etc/ai-briefing/desk.env
sudo install -m 0600 briefing-backup.pub /etc/ai-briefing/backup.pub
sudo mkdir -m 0755 "$release"
sudo tar --no-same-owner --no-same-permissions -xzf desk.tar.gz -C "$release"
cd "$release"
sudo sha256sum --quiet -c SHA256SUMS
sudo bash deploy/install.sh
```

第一次成功启动后，未附私网身份的回环请求应得到 403。仅在已确认此节点的 Serve 映射可用时设置私网入口。用 [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) 代理至回环服务，核对身份头和私网访问策略。命令选项见 [Serve CLI](https://tailscale.com/docs/reference/tailscale-cli/serve)。避免启用公网 Funnel。

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8767/
sudo tailscale serve --bg http://127.0.0.1:8767
tailscale serve status
```

请用本人 Windows 在私网打开输出的 HTTPS 网址并核对「私网 · 本人」。未登录或不匹配的身份不应看到任何内容。手机用相同身份登录 Tailscale，在竖屏检查筛选、详情和稿件导航。不开真实稿件就能完成只读检查。表单操作可在演示库完整验证。

### 四、首轮采集和备份

第一次安装后手动启用两个定时器。调度服务每分钟检查一次是否到点或有补采请求，按北京时间默认每天 08:00、13:00、20:00 采集。错过多轮只补最近一轮。备份计划为北京时间 02:30，允许短暂调度延迟。

```bash
sudo systemctl enable --now briefing-collect.timer briefing-backup.timer
sudo systemctl start briefing-collect.service
sudo systemctl start briefing-backup.service
systemctl is-active briefing-web.service briefing-collect.timer briefing-backup.timer
systemctl list-timers 'briefing-*'
```

核对「运行」的逐源结果和「加密备份」。在 Windows 将经过核对的私网 HTTPS 根地址单独写入私人目录的 `private-origin.txt`，使用 ASCII，不带尾斜杠。启动 `启动工作站.cmd`。首次连接前确认这是自己的工作台，且已明确允许领取队列中已确认的任务。新检出默认分别在 `.local/outputs/私网备份` 和 `.local/outputs/正式成品` 下存放文件。

工作站开着并保持检查时，每两分钟查制作任务，每 30 分钟查备份。「立即同步并领取」会执行两项操作。如只想同步密文，可以用以下 PowerShell 命令，按实际配置调整目录。

```powershell
$origin = (Get-Content -LiteralPath .local\private\private-origin.txt -Raw).Trim()
.\.venv\Scripts\python.exe -m studio sync --server $origin --key .local\private\briefing-backup.dpapi --out .local\outputs\私网备份
```

**可选组件。** 常规私网浏览和工作站同步不要求安装 SSH 运维账号。`打开快报.cmd` 为已绑定设备提供单独的 Chrome 窗口，依赖设备绑定和 `briefing-news` 系列节点名，兼容本机单端口代理。普通浏览器可直接用自有私网 URL。`快报运维.cmd` 需要另行授权和部署，见[设备与权限](docs/operations.md)。

## 启用 Windows 采编助手

服务器上的付费模型 API 与本项独立。默认都关闭。要接入采编助手，先核对所有者、Windows 绑定、专用窗口和账户用量，再由管理员在私有 `desk.env` 设置 `BRIEF_CODEX_DESKTOP=1` 并重启 `briefing-web.service`。明确设成 `0` 可以关闭此接口。未写该项时读取数据库中的 `desktop_codex`，新安装默认未开启。请保持 `BRIEF_ALLOW_API=off` 和预算为零。

1. 在这台 Windows 安装 Microsoft Store 版 Codex，用 ChatGPT 登录。助手只选取匹配的本机应用包，拒绝 API 密钥回退。需保持网络可用，会计入该账号的 Codex 用量。参见 [Codex 登录](https://developers.openai.com/codex/auth/)和[非交互运行](https://developers.openai.com/codex/noninteractive/)。
2. 从绑定好的 `打开快报.cmd` 进入。「运行」→「采编 AI」应显示电脑连接状态。该状态表明最近有电脑来领取任务，登录和余额在实际处理时另行检查。助手由专用窗口启动，无需打开旧制作工作站，不安装计划任务，不改系统代理。关闭页面一段时间后助手会退出。
3. 只在点击时申请文字处理。导读和单条分析发送公开标题与摘要，每条最多 1,200 字。整期分析使用所选来源的公开文字、核对提示和可用截图编号。写稿还会发送选中要点与本人允许参考的判断。局部修订只含目标段落、意见和关联材料。重写配文只用未删除的口播。正文可能原本就有网址。没有原始 PNG、私人笔记字段或整库上传。
4. 「合并分析并写稿」连续申请分析与写稿，可能消耗两次推理额度。待领请求超过 30 分钟后不再派发。失败和超时先查看提示与用量再决定是否手动重试。「暂停采编 AI」取消待处理请求，已发送的内容不能撤回。关闭接口前建议先暂停。
5. 未启用助手时可手动交换整期材料与回复。演示只使用静态示例。新稿「确认定稿」仅允许[只读导出](docs/editorial-v1.md)。上文的制作工作站只领取旧流程已明确授权的制作任务。

## 暂停、补采与状态

- 在「运行」点「暂停后续采集」，当前执行中的任务可能继续。恢复时点「恢复采集」。这里还能修改三个不重复的北京时间。暂停不影响备份。
- 在「信源」按来源点「单独补采」，需要时用「全部补采」。请求会排队，在调度运行后到「运行」查看新增、重复、更正、跳过和失败。不要用并行抓取来加速故障重试。
- 选题台空白时先核对时间范围、归档、静音和待复核筛选。抓取失败保留原始记录。缺少发布日期时使用带标签的更新或发现时间。
- 服务器模型 API 默认关闭。网页可以停用分析。管理员还可停止 `briefing-analysis.service`，保持预算配置关闭，不再触发分析任务。已发出的请求需另行核对用量。模型、费率和账户额度要在启用前独立验证。采集、审稿和离线配音均可在零模型预算下使用。
- 只读检查可用 `systemctl is-active`、`systemctl list-timers` 和 `journalctl -u briefing-web.service -n 30 --no-pager`。日志留在私有环境。不要把完整配置、令牌、身份头、稿件或访问地址发到公开 Issue。

## 恢复演练和换机

1. 核对「运行」里的备份时间和 Windows 回执。被验证的密文仍需和密钥分别保管。备份包括一致的数据库快照、受管截图和清单。它不包含 Windows 成品、部署配置、恢复密钥或所有系统设置。
2. 先用 `校验或恢复备份.cmd` 选择保持原名的 `.abk` 文件。默认恢复进临时目录，校验解密、SQLite 完整性、外键、记录数和附件摘要。要留存副本请另选空的私有目标位置。
3. 换机时，在全新的私人目录用工作站的「从密钥副本恢复」，输入独立口令。核对公钥指纹，再验证至少一份备份。仅有 DPAPI 文件或密文不足以完成换机恢复。
4. 正式灾难恢复时先暂停写入、保留当前库与文件，选择相容代码及已经验证的副本。把恢复内容放到独立目录，核对库版本、权限、所有附件及一条随机资料，复查制作队列和旧授权。经所有者确认后再安排切换，避免工作站领取过期任务。不要直接覆盖正在使用的 SQLite 文件。

## 更新与回退

1. 先记录当前提交、`readlink -f /opt/ai-briefing/current`、结构版本与定时器状态，准备救援登录。生成一次加密备份，完成异机恢复验证。检查是否正在编辑、采集、分析或制作，安排短暂维护窗口。
2. 在干净目录运行测试，读变更记录。按构建步骤准备新包，核对整体摘要。重复安装步骤中**创建新版本目录、解包、校验和运行安装器**的部分，保留现有配置、公钥和数据。切勿在当前版本下解包。常规安装器会再次备份、短暂停服务、以服务用户运行 `python -m briefing migrate` 升级已有库并保留上个版本指针。首次安装才使用 `init` 导入默认信源。1.2.0 的结构版本为 3，升级前请保留可恢复的结构 2 副本。
3. 确认 Web、采集和备份状态，复查 Serve 映射、私网访问、未授权 403、页面响应头，以及下轮时刻。`/health` 中的 `version` 是数据库结构版本。软件版本在 `briefing/__init__.py`，两者分别核对。更新 Windows 前保留私人目录与成品。
4. 只有 **上个版本与数据库结构兼容** 时，才在已核验的版本目录运行 `sudo bash deploy/rollback.sh`。它会生成备份，停止本项目服务、切换代码与单元、重新启动并保留数据。恢复后再次核对网页与计划。迁移有不兼容时用前一节的独立恢复流程，保留新数据以便核对。
5. 首次安装无上个版本时，可停止本项目 Web、采集及备份单元，按维护前记录只撤回本项目的 Serve 映射。保留原登录、数据、密文和密钥，不重置整台机器的 Serve 或网络配置。

[操作故障速查](docs/troubleshooting.md) · [维护测试清单](docs/maintenance.md) · [安全说明](SECURITY.md)
