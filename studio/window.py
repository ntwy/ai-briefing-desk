"""Open a dedicated Chrome app window. Never write Windows or normal Chrome proxy settings."""
from __future__ import annotations
import os,re,sys,json,subprocess,socket
from pathlib import Path
from urllib.parse import urlsplit
from briefing.core import Invalid

def arguments(root,origin,proxy,exceptions):
    p=urlsplit(origin)
    host=p.hostname or ''
    if (not re.fullmatch(r'briefing-news(?:-\d+)?\.[a-z0-9-]+\.ts\.net',host)
        or origin!='https://'+host):
        raise Invalid('私网入口不符合已绑定工作台名称')
    args=['--user-data-dir='+str(root/'news-chrome'),'--app='+origin+'/','--no-first-run','--no-default-browser-check','--disable-sync','--window-size=1300,900']
    if proxy:
        m=re.fullmatch(r'(?:http://)?(?:127\.0\.0\.1|localhost):([0-9]{1,5})',proxy,re.I)
        if not m or not 1<=int(m[1])<=65535:
            raise Invalid('当前代理并非本机单端口配置，请核对专用窗口的连接方式')
        if len(exceptions)>7000 or re.search(r'[\x00-\x1f"@]',exceptions):
            raise Invalid('系统代理规则格式发生变化，未启动专用窗口')
        rules=exceptions.split(';') if exceptions else []
        if host not in rules:rules.append(host)
        args+=['--proxy-server=http://127.0.0.1:'+m[1],'--proxy-bypass-list='+';'.join(rules)]
    return args

def launch():
    if os.name!='nt':raise Invalid('快报专用窗口适用于 Windows')
    import winreg
    from .station import PRIVATE,server
    from .operator import CONFIG,_check
    origin=server()
    cfg=json.loads((PRIVATE/CONFIG).read_text(encoding='ascii'))
    _check(cfg)
    host=urlsplit(origin).hostname
    status=json.loads(subprocess.check_output(['tailscale','status','--json'],timeout=15,stderr=subprocess.DEVNULL))
    peer=next((x for x in status['Peer'].values() if x.get('ID')==cfg['server_id']),None)
    if not peer or peer['DNSName'].rstrip('.').lower()!=host:
        raise Invalid('工作台地址与已核对的私网节点不一致')
    ips={i[4][0] for i in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
    if not ips or not ips.issubset(set(peer['TailscaleIPs'])):
        raise Invalid('工作台域名未指向同一台 Tailscale 设备，请核对 MagicDNS')
    chrome=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Google'/'Chrome'/'Application'/'chrome.exe'
    if not chrome.is_file():raise Invalid('未在标准位置找到 Google Chrome')
    def value(key,name,default=''):
        try:return winreg.QueryValueEx(key,name)[0]
        except FileNotFoundError:return default
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Internet Settings',0,winreg.KEY_READ) as k:
        proxy=value(k,'ProxyServer') if value(k,'ProxyEnable',0) else ''
        exceptions=value(k,'ProxyOverride')
        if value(k,'AutoConfigURL'):raise Invalid('检测到自动代理配置，请先检查私网访问策略')
    profile=PRIVATE/'news-chrome'
    if profile.is_symlink() or (profile.exists() and profile.resolve()!=profile):
        raise Invalid('专用窗口的浏览器目录发生变化')
    profile.mkdir(mode=0o700,parents=True,exist_ok=True)
    args=arguments(PRIVATE,origin,proxy,exceptions)
    subprocess.Popen([str(chrome),*args],shell=False,close_fds=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    from .copydesk import start
    try:
        start()
    except OSError:
        pass  # reading and manual editing still work without Codex

if __name__=='__main__':
    try:launch()
    except Exception as e:
        from tkinter import Tk,messagebox
        root=Tk();root.withdraw()
        messagebox.showerror('快报专用窗口',str(e) if isinstance(e,Invalid) else '请检查 Tailscale、工作台地址与本机绑定文件。',parent=root)
        root.destroy()
        sys.exit(1)
