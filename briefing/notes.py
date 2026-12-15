"""Import one-off Chinese reading notes, bound to an existing unmodified source."""
import json,re
from pathlib import Path
from .core import tx,put,audit,Invalid,pack,setting
from .safeurl import normalize

def add_notes(db,path):
    file=Path(path)
    if not file.is_file() or file.stat().st_size>512000:
        raise Invalid('导读文件无效或超过 500 KiB')
    rows=json.loads(file.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list) or len(rows)>100:
        raise Invalid('每次最多导入 100 条中文导读')
    applied=skipped=0
    with tx(db):
        for n in rows:
            if not isinstance(n,dict) or set(n)!={'url','content_hash','heading','intro','check'} or not all(isinstance(x,str) for x in n.values()):
                raise Invalid('导读缺少链接、摘要指纹、标题、导语或核对提示')
            if (not re.fullmatch('[a-f0-9]{64}',n['content_hash']) or normalize(n['url'],article=True)!=n['url']
                or not all(1<=len(n[k].strip())<=m for k,m in [('heading',100),('intro',380),('check',250)])):
                raise Invalid('导读格式不正确或超长')
            found=db.execute("SELECT id FROM items WHERE url=? AND content_hash=? AND withdrawn=0",(n['url'],n['content_hash'])).fetchone()
            key='lead:'+n['content_hash']
            if not found or setting(db,key):
                skipped+=1
                continue
            put(db,key,pack(n))
            audit(db,'增加中文导读',found[0],'按已采集摘要整理，待本人核对')
            applied+=1
    return dict(imported=applied,skipped=skipped)
