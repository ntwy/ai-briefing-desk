"""Outbound-only HTTPS worker. No shell commands, templates or paths from the server."""
from __future__ import annotations
import os,http.client,ssl,re,json,hashlib,shutil,uuid,contextlib
from pathlib import Path
from urllib.parse import urlsplit
from briefing.core import Invalid,digest,pack
from briefing.safeurl import normalize

class Client:
    def __init__(self,origin,allow_local=False):
        p=urlsplit(origin.strip())
        if not (p.path in ('','/') and not p.query and not p.fragment and p.username is None and p.password is None):
            raise Invalid('只需填写快报私网根地址')
        self.local=bool(allow_local and p.scheme=='http' and p.hostname=='127.0.0.1' and p.port)
        if not self.local and not (p.scheme=='https' and p.port in (None,443) and re.fullmatch(r'[a-z0-9-]+\.[a-z0-9.-]+\.ts\.net',p.hostname or '')):
            raise Invalid('制作客户端只允许指定的 Tailscale HTTPS 地址')
        self.host=p.hostname; self.port=p.port or 443
        self.origin=p.scheme+'://'+p.netloc
        session=self.request('/api/session')
        if session.get('mode')!=('local' if self.local else 'private') or not isinstance(session.get('csrf'),str):
            raise Invalid("私网身份校验失败")
        self.csrf=session['csrf']

    def connection(self):
        if self.local:return http.client.HTTPConnection(self.host,self.port,timeout=60)
        return http.client.HTTPSConnection(self.host,443,context=ssl.create_default_context(),timeout=120)

    def request(self,path,body=None,output=None):
        con=self.connection()
        try:
            if body is not None:
                con.request('POST',path,body=pack(body).encode(),headers={'Content-Type':'application/json','X-Brief-CSRF':self.csrf,'Origin':self.origin})
            else:
                con.request('GET',path)
            r=con.getresponse()
            if r.status!=200:
                raise Invalid(f'私网服务 HTTP {r.status}，请检查账号、任务状态和网络')
            if output is None:
                data=r.read(1048577)
                if len(data)>1048576 or 'application/json' not in r.getheader('Content-Type',''):
                    raise Invalid("响应格式或大小不符合预期")
                return json.loads(data)
            total=int(r.getheader('Content-Length','-1'))
            if not 56<total<8*1024**3 or total>shutil.disk_usage(output.parent).free-128*1024**2:
                raise Invalid('密文尺寸异常或磁盘空间不足')
            with output.open('xb') as f:
                shutil.copyfileobj(r,f,1024*512)
            if output.stat().st_size!=total:
                raise Invalid('下载不完整，稍后重试')
        finally:
            con.close()
    def claim(self,client):
        return self.request('/api/claim',{'client':client})['task']
    def check(self,job):
        return self.request('/api/jobs/'+str(job['job'])+'/check',{'lease':job['lease']})['hash']
    def finish(self,job,result):
        return self.request('/api/jobs/'+str(job['job'])+'/finish',{'lease':job['lease'],'result':result})
    def sync(self,folder,verify_key=None):
        from briefing.backups import restore, MAGIC,hashfile
        import tempfile
        folder=Path(folder).resolve()
        folder.mkdir(exist_ok=True,parents=True)
        synced=[]
        batch=self.request('/api/backups')
        receipts=batch.get('receipts',{})
        for name in batch['files']:
            if not isinstance(name,str) or not re.fullmatch(r'brief-[0-9]{8}T[0-9]{12}Z\.abk',name):
                raise Invalid('非法备份名')
            dest=folder/name
            if dest.exists() or dest.is_symlink():
                if not dest.is_file() or dest.is_symlink():
                    raise Invalid('本机备份路径冲突')
                if not verify_key or receipts.get(name,{}).get('sha256')==hashfile(dest):
                    continue
                with tempfile.TemporaryDirectory(dir=folder) as d:
                    result=restore(verify_key,Path(d)/'verified',dest)
            else:
                with tempfile.TemporaryDirectory(dir=folder) as d:
                    tmp=Path(d)/name
                    self.request('/api/backups/'+name,output=tmp)
                    with tmp.open('rb') as f:
                        if f.read(len(MAGIC))!=MAGIC:
                            raise Invalid('无法识别的加密备份')
                    if verify_key:
                        result=restore(verify_key,Path(d)/'verified',tmp)
                    tmp.rename(dest)
            sha=hashfile(dest)
            if verify_key and 'receipts' in batch:
                if result['sha256']!=sha:
                    raise Invalid('密文在本地校验后发生了变化')
                self.request('/api/backups/'+name+'/verified',{'sha256':sha,'integrity':result['integrity']})
            synced.append(dict(file=name,sha256=sha,verified=bool(verify_key)))
        return synced

def validate(d):
    if not isinstance(d,dict) or set(d)!={'id','version','day','mode','title','script','viewpoint','caption','topics'}:
        raise Invalid('制作数据的结构不符合约定')
    for k,n in [('title',140),('script',3000),('viewpoint',650),('caption',600)]:
        if not isinstance(d[k],str) or len(d[k])>n or (k!='viewpoint' and not d[k].strip()) or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',d[k]):
            raise Invalid('稿件不完整或内容超限')
    if any(type(d[k])!=int or not 1<=d[k]<10**10 for k in ('id','version')) or d['mode'] not in ('video','cards'):
        raise Invalid('稿件编号或模式不正确')
    if not isinstance(d['day'],str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',d['day']) or not isinstance(d['topics'],list) or not 1<=len(d['topics'])<=3:
        raise Invalid('日期或选题数量错误')
    for t in d['topics']:
        if (not isinstance(t,dict) or set(t)!={'event','revision','title','sources'} or not isinstance(t['title'],str)
            or len(t['title'])>360 or not isinstance(t['sources'],list) or not 1<=len(t['sources'])<=50
            or any(type(t[k])!=int or not 1<=t[k]<10**10 for k in ('event','revision'))):
            raise Invalid('来源或标题不符合约定')
        for s in t['sources']:
            if not isinstance(s,dict) or set(s)!={'url','title','name'} or not all(isinstance(s[k],str) for k in s):
                raise Invalid('不支持的来源格式')
            normalize(s['url'],article=True)
            if len(s['title'])>360 or len(s['name'])>130 or re.search(r'[\x00-\x1f]',s['title']+s['name']):
                raise Invalid('来源名过长')
    return d

@contextlib.contextmanager
def single(folder):
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/'studio.lock').open('a+b') as f:
        try:
            if os.name=='nt':
                import msvcrt
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise Invalid('已有制作客户端在此目录运行')
        yield

def work(client,folder,build):
    folder=Path(folder).resolve()
    with single(folder):
        marker=folder/'.worker-id'
        if not marker.exists():
            marker.write_text(uuid.uuid4().hex,encoding='ascii')
        worker=marker.read_text(encoding='ascii').strip()
        j=client.claim(worker)
        if not j:
            return '没有待领取的已确认稿件'
        if type(j.get('job'))!=int or not 1<=j['job']<10**10 or not isinstance(j.get('lease'),str) or len(j['lease'])>200:
            raise Invalid('任务标识无效')
        data=validate(j['payload']);h=digest(pack(data))
        if h!=j['hash']:raise Invalid('收到的稿件与确认摘要不符')
        name=f"{data['day']}-issue{data['id']}-v{data['version']}-{h[:10]}"
        final=folder/name
        temp=folder/('.staging-'+name)
        if temp.is_symlink() or final.is_symlink():raise Invalid('交付目录不能是符号链接')
        folder=final if final.exists() else temp
        if folder==temp:
            temp.mkdir(exist_ok=True)
            if not (temp/'manifest.json').exists():
                build(data,temp,False)
        manifest=(folder/'manifest.json').read_bytes()
        meta=json.loads(manifest)
        expected={'title.txt','caption.txt','article.md','sources.txt','description.txt','script.json','cover.png','wechat.png','douyin.png'}
        if data['mode']=='video':expected.update(('brief.mp4','subtitles.srt','voice.wav','timeline.json'))
        if meta['hash']!=h or meta.get('test') is not False or set(meta.get('files',{}))!=expected:
            raise Invalid('已存在的成品与本次授权不一致')
        from briefing.backups import hashfile
        for k,v in meta['files'].items():
            if not re.fullmatch(r'[A-Za-z0-9_.-]+',k) or (folder/k).is_symlink() or hashfile(folder/k)!=v:
                raise Invalid('本机成品被修改或缺失，请检查清单')
        if client.check(j)!=h:
            raise Invalid('制作中确认已撤回，停止交付')
        if folder==temp:
            temp.rename(final)
        client.finish(j,dict(hash=h,manifest=digest(manifest),seconds=meta.get('seconds')))
        return str(final)
