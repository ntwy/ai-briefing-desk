"""Fixed action operator. Only uses the bound Tailscale PC, server ID and host key."""
from __future__ import annotations
import base64,hashlib,hmac,io,ipaddress,json,logging,os,re,socket,subprocess,sys
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as ser
from briefing.core import Invalid,ROOT,pack
from briefing.backups import write_exclusive

COMMANDS=('status','backup','restart-web','pause-dispatch','resume-dispatch')
CONFIG='operator-binding.json'
SECRET='briefing-operator.dpapi'

def _load(folder):
    import win32crypt
    blob=(folder/SECRET).read_bytes()
    if not blob.startswith(b'BOP01'):raise Invalid('运维凭据格式错误')
    return Ed25519PrivateKey.from_private_bytes(win32crypt.CryptUnprotectData(blob[5:],None,None,None,1)[1])

def bind(folder,binding):
    """Only used on initial setup with the server identity checked independently."""
    import win32crypt
    if (folder/CONFIG).exists() and json.loads((folder/CONFIG).read_text())!=binding:
        raise Invalid('目标绑定不匹配，拒绝替换')
    if (folder/SECRET).exists() and not (folder/CONFIG).exists():
        raise Invalid('缺少原有设备绑定')
    if not (folder/CONFIG).exists():
        write_exclusive(folder/CONFIG,pack(binding).encode('ascii'))
    if not (folder/SECRET).exists():
        sk=Ed25519PrivateKey.generate()
        write_exclusive(folder/SECRET,b'BOP01'+win32crypt.CryptProtectData(sk.private_bytes_raw(),'Briefing Tailscale operator',None,None,None,1))
    return _load(folder).public_key().public_bytes(ser.Encoding.OpenSSH,ser.PublicFormat.OpenSSH).decode('ascii')

def _check(binding):
    status=json.loads(subprocess.check_output(['tailscale','status','--json'],timeout=18,stderr=subprocess.DEVNULL))
    pc=status['Self']
    peer=next((x for x in status['Peer'].values() if x.get('ID')==binding['server_id']),None)
    if (status.get('BackendState')!='Running' or pc['ID']!=binding['client_id'] or binding['client_ip'] not in pc['TailscaleIPs']
        or not peer or not peer.get('Online') or pc['UserID']!=peer['UserID'] or binding['server_ip'] not in peer['TailscaleIPs']
        or pc.get('Tags') or peer.get('Tags') or any(ipaddress.ip_address(binding[side+'_ip']) not in ipaddress.ip_network('100.64.0.0/10') for side in ('client','server'))):
        raise Invalid('未找到原先绑定的同一账号、电脑和私网服务器，请检查 Tailscale')

def _call(folder,action):
    import paramiko
    logging.getLogger('paramiko').setLevel(logging.CRITICAL)
    cfg=json.loads((folder/CONFIG).read_text(encoding='ascii'))
    _check(cfg)
    sock=socket.create_connection((cfg['server_ip'],22),timeout=24,source_address=(cfg['client_ip'],0))
    t=paramiko.Transport(sock)
    try:
        t.get_security_options().key_types=('ssh-ed25519',)
        t.start_client(timeout=25)
        fingerprint='SHA256:'+base64.b64encode(hashlib.sha256(t.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
        if not hmac.compare_digest(fingerprint,cfg['server_pin']):
            raise Invalid('SSH 主机指纹与原绑定不符，请通过服务器控制台独立核对')
        secret=_load(folder).private_bytes(ser.Encoding.PEM,ser.PrivateFormat.OpenSSH,ser.NoEncryption())
        key=paramiko.Ed25519Key.from_private_key(io.StringIO(secret.decode('ascii')))
        t.auth_publickey('briefops',key)
        ch=t.open_session(timeout=20)
        ch.settimeout(180)
        ch.set_combine_stderr(True)
        ch.exec_command(action)
        output=ch.makefile('rb',-1).read(4096).decode('utf8','replace')
        rc=ch.recv_exit_status()
        ch.close()
        return rc,output
    finally:t.close()

def execute(action,folder=None):
    if action not in COMMANDS:raise Invalid('只允许快报运维菜单中的固定操作')
    from .paths import folders
    folder=folder or folders()[0]
    rc,txt=_call(folder,action)
    if rc:raise Invalid('受限运维请求未执行，请先核对本人 Tailscale 和专用凭据')
    if action=='status':
        if 'BRIEFING_OPERATOR_OK' not in txt:raise Invalid('运维权限检查未通过')
        labels={'briefing-web.service':'审核工作台','briefing-collect.timer':'采集调度','briefing-backup.timer':'每日备份'}
        lines=[]
        for field,label in labels.items():
            hit=re.search(r'^'+re.escape(field)+r' ([a-z-]+)$',txt,re.M)
            lines.append(label+'　'+({'active':'运行中','inactive':'已停止','failed':'异常'}.get(hit.group(1),'请检查') if hit else '未返回'))
        return '\n'.join(lines)
    return dict(backup='已生成服务器加密备份，可在工作站点击「立即同步并领取」。',
                **{'restart-web':'已请求重启工作台，请再检查状态。','pause-dispatch':'已停止采集调度器，本轮和备份不受影响。重启服务器会恢复。',
                   'resume-dispatch':'采集调度器已恢复。网页中的暂停开关单独生效。'})[action]

def main():
    names=['查看服务状态','立即生成加密备份','重启审核工作台','临时停止采集调度器','恢复采集调度器']
    if len(sys.argv)>1:
        print(execute(sys.argv[1]));return
    print('开发者 AI 快报  ·  受限运维\n')
    while True:
        for n,title in enumerate(names,1):print(n,title)
        cmd=input('输入编号，回车退出　').strip()
        if not cmd:return
        if cmd not in ('1','2','3','4','5'):continue
        if cmd!='1' and input('确认'+names[int(cmd)-1]+'？输入 Y 继续　').strip().upper()!='Y':continue
        print(execute(COMMANDS[int(cmd)-1])+'\n')
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except Exception as e:
        sys.exit(str(e) if isinstance(e,Invalid) else '无法完成受限运维。请检查设备、权限和私网连接。')
