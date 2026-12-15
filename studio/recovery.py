"""User-initiated recovery key export and import. A passphrase is never a CLI argument."""
import io,os,re,sys
from pathlib import Path
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from briefing.core import Invalid,digest
from briefing.backups import private,write_exclusive

def encode_recovery(key,phrase):
    if len(phrase)<14 or len(phrase.encode('utf8'))>512 or phrase.isspace():
        raise Invalid('请选择 14 个字符以上的独立长口令')
    encoding=phrase.encode('utf8')
    original=private(Path(key))
    pem=original.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.BestAvailableEncryption(encoding))
    restored=decode_recovery(pem,phrase)
    if restored.public_key().public_bytes_raw()!=original.public_key().public_bytes_raw():
        raise Invalid('未能核对加密密钥副本')
    return pem

def decode_recovery(pem,phrase):
    if not pem.startswith(b'-----BEGIN ENCRYPTED PRIVATE KEY-----') or len(pem)>8192:
        raise Invalid('请选择由本工具保存的加密恢复密钥文件')
    try:
        secret=ser.load_pem_private_key(pem,password=phrase.encode('utf-8'))
    except Exception:
        raise Invalid('口令不正确或密钥文件无法读取') from None
    if not isinstance(secret,X25519PrivateKey):
        raise Invalid('恢复密钥类型不正确')
    return secret

def import_key(src,folder,phrase):
    if os.name!='nt':
        raise Invalid('仅支持恢复到 Windows 当前用户')
    import win32crypt
    dest=folder/'briefing-backup.dpapi'
    pub=folder/'briefing-backup.pub'
    if dest.exists() or dest.is_symlink():
        raise Invalid('此目录已有受保护的私钥，拒绝覆盖')
    if src.stat().st_size>8192 or src.is_symlink():
        raise Invalid('恢复文件无效')
    sk=decode_recovery(src.read_bytes(),phrase)
    public=sk.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo)
    if pub.exists() and pub.read_bytes()!=public:
        raise Invalid('该密钥与现有备份公钥不匹配')
    protected=b'DPAPI1'+win32crypt.CryptProtectData(sk.private_bytes_raw(),'Briefing backup',None,None,None,1)
    if not pub.exists():write_exclusive(pub,public)
    write_exclusive(dest,protected)
    return digest(public)
