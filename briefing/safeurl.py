"""Only public HTTPS on 443. Resolve every hop once and dial the checked IP."""
import http.client, ssl, socket, ipaddress, re, time, zlib, os
from urllib.request import getproxies
from urllib.parse import urlsplit,urlunsplit,urljoin,parse_qsl,urlencode,quote
from .core import Invalid
LIMIT=8*1024*1024
REDIRECTS={301,302,303,307,308}

def allowed_ip(s):
    ip=ipaddress.ip_address(s.split('%')[0])
    return (ip.is_global and not (ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved)
            and not any(ip in ipaddress.ip_network(x) for x in (
                "64:ff9b::/96","64:ff9b:1::/48","2002::/16","2001::/32","::ffff:0:0/96","192.0.0.0/24","168.63.129.16/32")))

def normalize(s,*,article=False):
    s=(s or '').strip()
    if len(s)>2048 or re.search(r'[\x00-\x20\\\x7f]',s):
        raise Invalid("地址为空、含空格或特殊字符")
    try:
        p=urlsplit(s)
        host=(p.hostname or '').encode('idna').decode().lower().rstrip('.')
        port=p.port
    except (ValueError,UnicodeError):
        raise Invalid("无效地址")
    if p.scheme!='https' or port not in (None,443) or p.username is not None or p.password is not None:
        raise Invalid("仅支持无凭据的 HTTPS 公共地址（443）")
    if (len(host)>253 or '.' not in host or host.endswith(('.localhost','.local','.internal','.localdomain','.home','.lan','.arpa','.onion','.test','.invalid'))
        or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}',host)):
        raise Invalid("仅允许公开域名，不支持 IP 或内部主机")
    query=p.query
    if article:
        query=urlencode([(k,v) for k,v in parse_qsl(query,keep_blank_values=True)
                         if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid','mc_cid','mc_eid','ref_src')])
    fragment=quote(p.fragment,safe="-._~/%:@") if article and not p.fragment.startswith(':~:text=') else ''
    return urlunsplit(('https',host,quote(p.path or '/',safe="/%:!$&'()*+,;=@-._~"),quote(query,safe="%/:?&=+,;@-._~"),fragment))

def resolved(host):
    ips=sorted({i[4][0] for i in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}, key=lambda ip:(':' in ip,ip))
    if not ips or not all(allowed_ip(ip) for ip in ips):
        raise Invalid("解析包含非公网地址，已阻止")
    return ips

def validate_feed(url):
    clean=normalize(url)
    try:
        resolved(urlsplit(clean).hostname)
    except OSError:
        raise Invalid("域名目前无法解析")
    return clean

class FetchError(Exception):
    def __init__(self,msg,code=0,retry=False):
        super().__init__(msg)
        self.code=code
        self.retry=retry

def bounded(resp,start,budget):
    enc=(resp.getheader('Content-Encoding') or 'identity').lower().strip()
    if enc not in ('identity','gzip','deflate'):
        raise FetchError("不支持此压缩格式")
    dec=None if enc=='identity' else zlib.decompressobj(31 if enc=='gzip' else 15)
    parts=[]
    n=0
    while True:
        if time.monotonic()-start>budget:
            raise TimeoutError
        b=resp.read1(65536)
        if not b:
            break
        if dec:
            b=dec.decompress(b,LIMIT+1-n)
        n+=len(b)
        if n>LIMIT:
            raise FetchError("响应超过 8 MiB")
        parts.append(b)
    if dec and not dec.eof:
        raise FetchError("压缩数据不完整",retry=True)
    return b''.join(parts)

def dial(ip,timeout):
    # Explicit Windows opt-in only. CONNECT to the validated numeric address,
    # never to a user-supplied hostname. Original host still checked by TLS.
    if os.name=='nt' and os.getenv('BRIEF_USE_SYSTEM_NETWORK')=='1':
        p=urlsplit(getproxies().get('https',''))
        if p.scheme=='http' and p.port and p.hostname in ('127.0.0.1','localhost') and p.username is None and p.password is None and ':' not in ip:
            proxy=http.client.HTTPConnection('127.0.0.1',p.port,timeout=timeout)
            proxy.set_tunnel(ip,443)
            proxy.connect()
            return proxy.sock
    return socket.create_connection((ip,443),timeout)

def fetch(url,etag=None,modified=None,previous=None,timeout=24,*,single_host=None):
    u=normalize(url)
    began=time.monotonic()
    ctx=ssl.create_default_context()
    for _ in range(6):
        p=urlsplit(u)
        if single_host and p.hostname!=single_host:
            raise Invalid("不允许跳转到其他服务")
        headers={'User-Agent':'BriefingDesk/1.0 (+RSS reader)','Accept':'application/rss+xml, application/atom+xml, application/xml, text/xml, */*;q=0.4',
                 'Accept-Encoding':'gzip','Connection':'close'}
        if single_host:
            headers['Accept']='application/json'
        if u==(previous or url):
            for k,v in (('If-None-Match',etag),('If-Modified-Since',modified)):
                if v and len(v)<600 and v.isascii() and '\r' not in v and '\n' not in v:
                    headers[k]=v
        ips=resolved(p.hostname)
        for idx,ip in enumerate(ips[:2]):
            remaining=timeout-(time.monotonic()-began)
            if remaining<=0:
                raise TimeoutError
            con=http.client.HTTPSConnection(p.hostname,443,timeout=min(remaining,14),context=ctx)
            # Preserve the original SNI and hostname verification, pin only the socket.
            con._create_connection=lambda addr,*args,selected=ip,**kw:dial(selected,con.timeout)
            try:
                con.request('GET',urlunsplit(('','',p.path,p.query,'')), headers=headers)
                resp=con.getresponse()
                if resp.status in REDIRECTS:
                    dst=resp.getheader('Location')
                    if not dst:
                        raise FetchError("重定向缺少地址",resp.status)
                    u=normalize(urljoin(u,dst))
                    break
                if resp.status not in (200,304):
                    raise FetchError(f"HTTP {resp.status}",resp.status,resp.status in (500,502,503,504))
                return dict(url=u,code=resp.status,body=bounded(resp,began,timeout) if resp.status==200 else b'',
                            etag=resp.getheader('ETag'),modified=resp.getheader('Last-Modified'),
                            mime=resp.getheader('Content-Type',''))
            except (ssl.SSLError,FetchError):
                raise
            except (OSError,http.client.HTTPException):
                if idx+1>=min(len(ips),2):
                    raise
            finally:
                con.close()
    raise FetchError("重定向超出上限")

def reason(e):
    if isinstance(e, (Invalid,FetchError)):
        return str(e)
    if isinstance(e,ssl.SSLCertVerificationError):
        return "TLS 证书校验失败"
    if isinstance(e,ssl.SSLError):
        return "TLS 握手失败"
    if isinstance(e,socket.gaierror):
        return "域名解析失败"
    if isinstance(e,TimeoutError):
        return "连接或读取超时"
    if isinstance(e,(ConnectionError,http.client.HTTPException)):
        return "连接中断"
    if isinstance(e,zlib.error):
        return "响应解压失败"
    if isinstance(e,OSError):
        return "网络错误 "+str(e.errno or '')
    return "处理异常 "+type(e).__name__
