"""SQLite online snapshot plus content-addressed PNGs. X25519 + HKDF + AES-256-GCM."""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import tempfile, shutil, struct, zipfile, secrets
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey,X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.exceptions import InvalidTag
from .core import *

MAGIC=b'BRIEF01\n'
CHUNK=1024*1024
TABLES=('sources','events','items','item_versions','event_versions','posts','shots','post_links','issues','issue_history',
        'issue_events','jobs','analysis','runs','checks','feed_index','service_requests','audit','settings')
DB='briefing.sqlite'
def hashfile(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def write_exclusive(path,blob):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0),0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(blob);stream.flush();os.fsync(stream.fileno())

def keygen(key,out,file=None):
    if out.exists() or key.exists():
        raise Invalid('密钥或公钥路径已存在，不会覆盖')
    secret=X25519PrivateKey.generate()
    raw=secret.private_bytes_raw()
    kind='0600'
    if os.name=='nt' and key.suffix=='.dpapi':
        import win32crypt
        raw=b'DPAPI1'+win32crypt.CryptProtectData(raw,'Briefing backup',None,None,None,1)
        kind='Windows DPAPI'
    elif os.name=='nt':
        raise Invalid('Windows 请指定以 .dpapi 结尾的私钥文件，由当前用户保护')
    pub=secret.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    write_exclusive(key,raw)
    write_exclusive(out,pub)
    return dict(public_sha256=digest(pub),protection=kind)

def private(key):
    raw=key.read_bytes()
    if raw.startswith(b'DPAPI1'):
        import win32crypt
        raw=win32crypt.CryptUnprotectData(raw[6:],None,None,None,1)[1]
    return X25519PrivateKey.from_private_bytes(raw)

def cipher(sk,pk,header):
    k=HKDF(algorithm=hashes.SHA256(),length=32,salt=header[-16:],info=MAGIC+header[8:40]).derive(sk.exchange(pk))
    return AESGCM(k)

def encrypt(src,dst,pub):
    temp=X25519PrivateKey.generate()
    prefix=MAGIC+temp.public_key().public_bytes_raw()+os.urandom(16)
    aead=cipher(temp,pub,prefix)
    dst.write(prefix)
    index=0
    while True:
        block=src.read(CHUNK)
        nonce=index.to_bytes(12,'big')
        length=struct.pack('!I',len(block))
        dst.write(length)
        dst.write(aead.encrypt(nonce,block,prefix+length+nonce))
        if not block:
            break
        index+=1

def decrypt(src,dst,sk):
    prefix=src.read(56)
    if len(prefix)!=56 or not prefix.startswith(MAGIC):
        raise Invalid('加密包格式无效')
    aead=cipher(sk,X25519PublicKey.from_public_bytes(prefix[8:40]),prefix)
    idx=0
    while True:
        length=src.read(4)
        if len(length)!=4:raise Invalid('密文被截断')
        n=struct.unpack('!I',length)[0]
        if n>CHUNK:raise Invalid('加密块长度异常')
        nonce=idx.to_bytes(12,'big')
        try:
            part=aead.decrypt(nonce,src.read(n+16),prefix+length+nonce)
        except InvalidTag:
            raise Invalid('密钥错误或密文已被修改')
        if not n:
            if src.read(1):
                raise Invalid('末尾检测到多余数据')
            return
        dst.write(part);idx+=1

def check_snapshot(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
        c.execute("PRAGMA trusted_schema=OFF")
        if c.execute("PRAGMA integrity_check").fetchall()!=[('ok',)] or c.execute("PRAGMA foreign_key_check").fetchone():
            raise Invalid("SQLite 完整性或外键检查未通过")
        extra = ('editions','edition_history','edition_requests','edition_images','editorial_choices','reading_requests') if c.execute('PRAGMA user_version').fetchone()[0] >= 3 else ()
        counts={t:c.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in TABLES+extra}
        query='SELECT sha FROM shots'+(' UNION SELECT sha FROM edition_images' if extra else '')
        attachments=sorted({r[0] for r in c.execute(query)})
        if not all(re.fullmatch('[a-f0-9]{64}',h) for h in attachments):
            raise Invalid('截图索引无效')
        sample=c.execute("SELECT id,url,title,content_hash,excerpt FROM items ORDER BY random() LIMIT 1").fetchone()
        if sample and (not sample[1].startswith('https://') or digest(pack([sample[2],sample[4]]))!=sample[3]):
            raise Invalid('随机来源抽查失败')
        return dict(version=c.execute('PRAGMA user_version').fetchone()[0],counts=counts,
                    shots=attachments,sample=sample[0] if sample else None,
                    clock=setting(c,'clock'),paused=setting(c,'paused'))

def backup(key,out,file=None):
    if not (data_dir()/DB).is_file():
        raise Invalid("正式库不存在")
    pub=serialization.load_pem_public_key(key.read_bytes())
    if not isinstance(pub,X25519PublicKey):
        raise Invalid("需要 X25519 备份公钥")
    out.mkdir(parents=True,mode=0o700,exist_ok=True)
    name='brief-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')+'.abk'
    dst=out/name
    with mutex('backup'), tempfile.TemporaryDirectory(prefix='.snapshot-',dir=data_dir()) as work:
        folder=Path(work);snapshot=folder/DB
        with closing(connect()) as src,closing(sqlite3.connect(snapshot)) as dest:
            src.backup(dest,pages=128,sleep=.1)
            dest.execute('PRAGMA journal_mode=DELETE')
        check=check_snapshot(snapshot)
        members={DB:hashfile(snapshot)}
        with zipfile.ZipFile(folder/'backup.zip','x',compression=zipfile.ZIP_DEFLATED,compresslevel=5,allowZip64=True) as z:
            z.write(snapshot,DB)
            for sha in check['shots']:
                rel='shots/'+sha+'.png'
                p=data_dir()/rel
                if p.is_symlink() or not p.is_file() or hashfile(p)!=sha:
                    raise Invalid("原图缺失或哈希不匹配，已停止备份")
                z.write(p,rel,compress_type=zipfile.ZIP_STORED)
                members[rel]=sha
            manifest=dict(created=now(),files=members,**check)
            z.writestr('manifest.json',pack(manifest))
        temp=out/('.'+name+'.partial')
        with (folder/'backup.zip').open('rb') as src, temp.open('xb') as f:
            encrypt(src,f,pub)
            f.flush();os.fsync(f.fileno())
        temp.rename(dst)
    return dict(file=name,sha256=hashfile(dst),size=dst.stat().st_size,counts=check['counts'],integrity='ok')

def restore(key,out,file):
    if out.exists() or out.is_symlink():
        raise Invalid('恢复目录必须尚不存在，拒绝覆盖现有数据')
    out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.recover-',dir=out.parent) as tmp:
        folder=Path(tmp);staging=folder/'restored';staging.mkdir(mode=0o700)
        with file.open('rb') as src,(folder/'received.zip').open('xb') as dst:
            decrypt(src,dst,private(key))
        with zipfile.ZipFile(folder/'received.zip') as z:
            names=z.namelist()
            if len(set(names))!=len(names) or len(names)>100000 or 'manifest.json' not in names or z.getinfo('manifest.json').file_size>16000000:
                raise Invalid("备份文件清单异常")
            m=json.loads(z.read('manifest.json'))
            if set(names)!={*m['files'],'manifest.json'} or DB not in names:
                raise Invalid('文件清单不一致')
            total=sum(x.file_size for x in z.infolist())
            if total>shutil.disk_usage(folder).free-128*1024**2:
                raise Invalid('恢复空间不足')
            for name,h in m['files'].items():
                if name!=DB and not re.fullmatch(r'shots/[0-9a-f]{64}\.png',name):
                    raise Invalid('检测到越界文件')
                p=staging/name;p.parent.mkdir(mode=0o700,exist_ok=True)
                with z.open(name) as f,p.open('xb') as o:
                    shutil.copyfileobj(f,o,1024*512)
                if hashfile(p)!=h or (name!=DB and p.stem!=h):
                    raise Invalid('附件或数据库校验失败')
        check=check_snapshot(staging/DB)
        if any(check[k]!=m[k] for k in ('counts','version','shots','clock','paused')) or \
                set(m['files'])!={DB,*('shots/'+h+'.png' for h in check['shots'])}:
            raise Invalid('备份中的数据库和清单不匹配')
        # Check the evidence picked when the snapshot was created as well as a fresh random row.
        if m['sample'] is not None:
            with closing(sqlite3.connect((staging/DB).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
                s=c.execute('SELECT title,excerpt,content_hash FROM items WHERE id=?',(m['sample'],)).fetchone()
                if not s or digest(pack([s[0],s[1]]))!=s[2]:
                    raise Invalid('抽样资料与清单不符')
        if out.exists() or out.is_symlink():
            raise Invalid('恢复目标已存在')
        staging.rename(out)
    return dict(integrity='ok',foreign_keys='ok',sha256=hashfile(file),sample=check['sample'],
                counts=check['counts'],png_verified=len(check['shots']),created=m['created'])
