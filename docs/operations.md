# 设备与权限

常规浏览与 Windows 制作需要能访问本人的 Tailscale HTTPS 工作台。日常查询服务状态或触发备份另有一条可选通道。它只为单台已绑定 Windows 电脑提供几个预设动作。没有明确授权时跳过这部分。

## 权限分工

| 身份 | 可以做什么 | 使用方式 |
| --- | --- | --- |
| 工作台所有者 | 查看资料、写稿、核实、确认、撤销、审片、管理信源 | 浏览器经 Tailscale Serve，应用逐请求检查登录标识 |
| Windows 工作站 | 领取已确认版本，回传制作摘要和恢复回执 | 向外发起 HTTPS，由本人私网身份访问，不需要远程桌面 |
| `briefdesk` | 在服务器读写应用数据 | Ubuntu systemd 低权限服务用户 |
| 可选 `briefops` | 只读状态、生成密文、重启网页、暂停或恢复采集调度 | 已绑定的 Windows 通过 Tailscale 和固定 SSH 主机密钥访问 |
| 服务器管理员 | 安装或回退版本、恢复系统和调整配置 | 使用所有者已核验的现有管理通道，独立于受限运维账号 |

## 已授权的新设备绑定

这一步会新增登录方式，仅适用于已审阅脚本并明确授权的全新安装。原有设备的凭据和绑定文件不应覆盖。迁移或更换设备时先通过现有管理员通道规划撤销与恢复。

1. 确认两端都在线，批准的账号一致，设备无标签。通过独立管理控制台核对服务器 Ed25519 主机指纹。把批准的两端节点 ID、私网 IPv4 与指纹留在仓库之外。不要将管理密码写进命令、文件或聊天。
2. 在 Windows 的本人私人目录准备仅自己可读的 `operator-binding.json`。字段为 `server_id`、`server_ip`、`client_id`、`client_ip` 和 `server_pin`。ID 对应 Tailscale 状态中的设备 `ID`，指纹采用 `SHA256:…` 格式。另在同目录准备 `private-origin.txt`。两者应指向同一台已确认的设备。
3. 在已授权的 Windows 虚拟环境中执行下列 Python 代码。它检查设备一致性并生成由当前 Windows 用户保护的专用凭据。保管好本机目录，管理员只需收到导出的公钥。

```python
import json
from studio import operator
from studio.station import PRIVATE
from briefing.backups import write_exclusive

binding = json.loads((PRIVATE / operator.CONFIG).read_text(encoding="ascii"))
operator._check(binding)
public = operator.bind(PRIVATE, binding)
write_exclusive(PRIVATE / "operator.pub", (public + "\n").encode("ascii"))
```

4. 服务器管理员在独立受保护的目录里核对 [deploy/ops](../deploy/ops) 下三个文件和 `operator.pub`。从该目录使用 `sudo bash install-operator.sh "$WINDOWS_TS_IP" "$SERVER_TS_IP" ./operator.pub`，两个变量应来自事先独立核对的私网地址。安装器会建立专用用户、限制来源、固定命令和最小 sudo 规则，检查冲突。不要在已有同名账户的机器上重复安装。
5. 从绑定的 Windows 运行 `python -m studio.operator status`。正常结果包含网页、采集和备份三项状态。用本地测试验证未列明的动作不会被转发。不授予上传、安装、任意命令或其他系统服务的控制权。

`pause-dispatch` 只临时停止采集定时器，重启后可能恢复。需要持续暂停请在「运行」页面操作。版本更新由管理员执行。更换主机公钥或网络归属时，遇到绑定不符就停止，先独立核实新身份。

## 独立快报窗口

已绑定的 Windows 可使用 `打开快报.cmd`。程序只读取系统代理信息，使用专属 Chrome 用户目录和该进程的代理例外。例外只增补核验过的工作台主机。程序要求标准安装位置的 Chrome、符合命名约定的主机和可验证的私网解析。若有自动代理脚本或复杂代理规则，应让管理员评估连接方式，保留原系统设置。用普通浏览器可以直接尝试自己的私网 HTTPS 地址。

[返回运维手册](../RUNBOOK.md)
