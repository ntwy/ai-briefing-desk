from __future__ import annotations
import re, json, html
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from .core import *

POST_RX=re.compile(r'https://(?:(?:mobile|www)\.)?(?:x|twitter)\.com/([a-zA-Z0-9_]{1,15})/status/([0-9]{5,22})(?![0-9A-Za-z_])',re.I)
PRE=re.compile(r'(?i)(?:nightly|canary|alpha|beta|pre[- ]?release|preview|(?:^|[.-])rc[0-9.-])')

def parse_post(url):
    m=POST_RX.fullmatch((url or '').strip().split('?')[0].split('#')[0].rstrip('/'))
    if not m or m.group(1).lower() in ('i','intent','share','home','search','explore','login'):
        raise Invalid("请提供含作者和帖子编号的 https://x.com/作者/status/数字 原帖链接")
    return m.group(1),m.group(2)

def add_post(db,url,method,event=None):
    author,pid=parse_post(url)
    db.execute("INSERT OR IGNORE INTO posts(post_id,author,url,found,method) VALUES(?,?,?,?,?)",
               (pid,author,f"https://x.com/{author}/status/{pid}",now(),method))
    row=db.execute('SELECT id,author FROM posts WHERE post_id=?',(pid,)).fetchone()
    if row['author'].lower()!=author.lower():
        raise Invalid('该帖子 ID 已记录为另一作者，请先核对')
    if event:
        added=db.execute('INSERT OR IGNORE INTO post_links VALUES(?,?)',(row['id'],event)).rowcount
        if added and db.execute("SELECT 1 FROM posts WHERE id=? AND state='本人已核对'",(row['id'],)).fetchone():
            mark_change(db,event,'关联已核对的原帖，需重新确认')
    return row['id']

def classify(title,text,name):
    label=title.casefold()
    if '个人博客' in name and re.search(r'\b(?:we expect|i predict|i expect|i think that in|humanity is close to|i believe that in|in the next (?:few|ten|five))\b',text,re.I):
        return 'forecast'
    if re.search(r'(?i)\b(?:advent day|refactoring|optimizing|getting started|tuning evaluation|step.by.step|cookbook)\b',label):
        return 'guide'
    if re.search(r'\b(leads,|is a beast at|times faster|we tried|when does it help|wins on|hands-on|i tried)\b',label) or ' leads,' in label:
        return 'review'
    if re.search(r'\b(prediction[s]?|forecast[s]?|will ai|what i expect|future of|next year|roadmap|outlook for)\b|预测|展望',label):
        return 'forecast'
    if re.search(r'\b(benchmarks?|evals?|evaluat\w+|compar\w+|testing|review|tested|versus|vs\.?|how well|leaderboard|performance analysis)\b|评测|测评|实测',label):
        return 'review'
    if (re.search(r'\b(how (to|i|we)|building|cookbook|build|guide[s]?|tips|tutorial|introduc(?:tion|ing) to|getting started|deep dive|implementing|using|running|step.by.step|a practical|fine-tun\w*)\b|教程|技巧',label)
        or '技术博客' in name and re.search('learn how|tutorial',text,re.I)):
        return 'guide'
    return 'release'

def event_key(title,url):
    key=re.sub(r'[\W_]+',' ',html.unescape(title).casefold()).strip()
    codex=re.fullmatch(r'codex cli release:\s*([0-9]+\.[0-9]+\.[0-9]+)',title,re.I) or re.search(r'github\.com/openai/codex/releases/tag/(?:rust-)?v?([0-9]+\.[0-9]+\.[0-9]+)$',url)
    if codex:
        return digest('codex-cli:'+codex.group(1))
    if urlsplit(url).fragment:
        return digest(url)
    if len(key)<22 or re.fullmatch(r'(?:release |version )?v?[\d. ]+',key):
        return digest(url)
    return digest('title:'+key)

def related(db,title,pub,sid,cat):
    """Conservative announcement matching. Never group tests with releases."""
    if not pub or cat!='release':
        return None
    start=datetime.fromisoformat(pub)
    dates=[(start+timedelta(hours=h)).isoformat(timespec='seconds') for h in (-48,48)]
    def product(t):
        hit=re.fullmatch(r'(?:meet|introducing|announcing)\s+([a-zA-Z][a-zA-Z0-9-]{5,24})[.!]?',t,re.I)
        if hit and hit[1].lower() not in ('codex','chatgpt','gemini','anthropic','openai','claude','google','deepmind','microsoft','python'):
            return hit[1].casefold()
    found=set()
    for row in db.execute('''SELECT i.title,i.event_id FROM items i JOIN events e ON e.id=i.event_id
                WHERE i.source_id<>? AND i.published BETWEEN ? AND ? AND e.category='release' AND i.withdrawn=0''',(sid,*dates)):
        prod=product(row['title']) or product(title)
        if prod:
            other=title if product(row['title']) else row['title']
            if re.search(r'\b'+re.escape(prod)+r'\b',other,re.I):
                found.add(row['event_id'])
    return next(iter(found)) if len(found)==1 else None

def visibility(source,title,text):
    blob=(title+' '+text).casefold()
    has=lambda words:any(w.strip().casefold() in blob for w in re.split('[,，]',words) if w.strip())
    if source['include_words'].strip() and not has(source['include_words']):
        return 1
    return int(bool(source['muted'] or has(source['exclude_words'])))

def import_sources(db,path):
    from .safeurl import normalize
    import xml.etree.ElementTree as ET
    raw=Path(path).read_bytes()
    if len(raw)>256000 or re.search(br'<!\s*(?:DOCTYPE|ENTITY)',raw,re.I):
        raise Invalid("OPML 不符合导入限制")
    tree=ET.fromstring(raw)
    rows=[];seen=set()
    for group in tree.findall('body/outline'):
        for n in ([group] if group.get('xmlUrl') else group.findall('.//outline[@xmlUrl]')):
            url=normalize(n.get('xmlUrl'))
            if url in seen:
                continue
            name=(n.get('title') or n.get('text') or '').strip()
            if not name or len(name)>130:
                raise Invalid('订阅缺少有效名称')
            seen.add(url)
            prio=90 if '官方' in name or '平台更新' in name else (45 if '版本' in name else 70)
            inc='Muse' if name=='Meta Newsroom' else ''
            exc='nightly,alpha,canary,preview,beta,-rc.' if 'CLI 版本' in name else ''
            rows.append((name,url,group.get('text',''),n.get('description',''),prio,inc,exc,now()))
    if not rows:
        raise Invalid("没有找到有效的 OPML 订阅")
    with tx(db):
        count=db.executemany('''INSERT OR IGNORE INTO sources(name,url,group_name,note,priority,include_words,exclude_words,created)
                               VALUES(?,?,?,?,?,?,?,?)''',rows).rowcount
        audit(db,'导入订阅','OPML',str(count))
    return count

def get_event(db,eid):
    row=db.execute('SELECT * FROM events WHERE id=?',(eid,)).fetchone()
    if not row:
        raise Invalid('未找到这条选题')
    return row

def mark_change(db,eid,why):
    e=get_event(db,eid)
    db.execute('INSERT INTO event_versions(event_id,at,content) VALUES(?,?,?)',(eid,now(),pack(dict(e))))
    db.execute('UPDATE events SET updated=?,revision=revision+1,needs_review=1 WHERE id=?',(now(),eid))
    db.execute("UPDATE analysis SET state='过期' WHERE event=? AND state='等待中'",(eid,))
    from .editor import invalidate
    for i in db.execute('SELECT issue FROM issue_events WHERE event=?',(eid,)).fetchall():
        invalidate(db,i['issue'],why)
    audit(db,'资料变更',eid,why)

def store_item(db,source,item,stamp):
    sid=source['id']
    title=item['title']
    norm=item['url']
    text=item['excerpt']
    pub=item['published']
    h=digest(pack([title,text]))
    mute=visibility(source,title,text)
    old=db.execute('''SELECT * FROM items WHERE source_id=? AND (external_id=? OR url=? OR (content_hash=? AND length(excerpt)>90))
                      ORDER BY external_id=? DESC, url=? DESC LIMIT 1''',(sid,item['uid'],norm,h,item['uid'],norm)).fetchone()
    if old:
        eid=old['event_id']
        changed=(old['content_hash']!=h or old['url']!=norm or old['withdrawn'] or (pub and old['published'] and old['published']!=pub))
        if changed:
            db.execute('INSERT INTO item_versions(item_id,at,content,reason) VALUES(?,?,?,?)',(old['id'],stamp,pack(dict(old)),'原文或时间有更新'))
            mark_change(db,eid,'来源内容更新，需复核')
            if get_event(db,eid)['title']==old['title']:
                db.execute('UPDATE events SET title=? WHERE id=?',(title,eid))
        db.execute('''UPDATE items SET title=?,excerpt=?,url=?,content_hash=?,last_seen=?,published=coalesce(?,published),
                     modified=coalesce(?,modified),muted=?,withdrawn=0 WHERE id=?''',
                   (title,text,norm,h,stamp,pub,item['modified'],mute,old['id']))
        outcome='changed' if changed else 'repeats'
    else:
        key=event_key(title,norm)
        cat=classify(title,text,source['name'])
        linked=db.execute('''SELECT event_id FROM items WHERE url=? OR (content_hash=? AND length(excerpt)>90)
                          UNION ALL SELECT id FROM events WHERE event_key=? LIMIT 1''',(norm,h,key)).fetchone()
        eid=linked[0] if linked else related(db,title,pub,sid,cat)
        if eid:
            mark_change(db,eid,'新增独立来源，需复核')
        else:
            eid=db.execute('''INSERT INTO events(event_key,title,category,discovered,latest,updated)
                              VALUES(?,?,?,?,?,?)''',(key,title,cat,stamp,pub,stamp)).lastrowid
        db.execute('''INSERT INTO items(source_id,event_id,external_id,url,title,excerpt,content_hash,published,modified,found,last_seen,muted)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(sid,eid,item['uid'],norm,title,text,h,pub,item['modified'],stamp,stamp,mute))
        outcome='added'
    if pub:
        db.execute('UPDATE events SET latest=? WHERE id=? AND (latest IS NULL OR latest<?)',(pub,eid,pub))
    for link in item.get('posts',[])[:12]:
        try:
            add_post(db,link,'订阅内链接',eid)
        except Invalid:
            pass
    return outcome

def retract(db,sid,uid,stamp):
    old=db.execute('SELECT * FROM items WHERE source_id=? AND external_id=? AND withdrawn=0',(sid,uid)).fetchone()
    if old:
        db.execute('INSERT INTO item_versions(item_id,at,content,reason) VALUES(?,?,?,?)',(old['id'],stamp,pack(dict(old)),'订阅明确撤回'))
        db.execute('UPDATE items SET withdrawn=1,last_seen=? WHERE id=?',(stamp,old['id']))
        mark_change(db,old['event_id'],'订阅明确撤回，禁止沿用')
        return 1
    return 0
