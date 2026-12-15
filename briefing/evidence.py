import io, warnings
from PIL import Image,ImageStat
from .events import parse_post,mark_change
from .core import *

def read_png(data):
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data)>10*1024*1024:
        raise Invalid('请上传 10 MiB 以内的原始 PNG')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data),formats=['PNG']) as img:
                w,h=img.size
                if w*h>16000000 or min(w,h)<160 or getattr(img,'is_animated',False):
                    raise Invalid('截图尺寸异常或包含动画')
                img.verify()
            with Image.open(io.BytesIO(data)) as img:
                img.thumbnail((480,480))
                bg=Image.new('RGB',img.size,'white')
                rgb=img.convert('RGBA')
                bg.paste(rgb,mask=rgb.getchannel('A'))
                if ImageStat.Stat(bg.convert('L')).stddev[0]<4:
                    raise Invalid('截图近乎空白，不能留作证据')
        return w,h
    except Invalid:
        raise
    except Exception as e:
        raise Invalid('图片损坏或缺少可读 PNG 内容') from e

def parse_bj(s):
    try:
        dt=datetime.strptime(s,'%Y-%m-%dT%H:%M').replace(tzinfo=BJ).astimezone(UTC)
        if dt>datetime.now(UTC)+timedelta(minutes=1) or dt.year<2006:
            raise ValueError
        return dt.isoformat(timespec='seconds')
    except (ValueError,TypeError):
        raise Invalid('请提供准确的北京时间，不能使用未来时间')

def upload(db,post,data,captured):
    w,h=read_png(data)
    stamp=parse_bj(captured)
    sha=digest(data)
    folder=data_dir()/'shots'
    folder.mkdir(exist_ok=True,mode=0o700)
    path=folder/(sha+'.png')
    if not path.exists():
        tmp=folder/(secrets.token_hex(10)+'.partial')
        with tmp.open('xb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        tmp.replace(path)
    if digest(path.read_bytes())!=sha:
        raise Invalid('已有附件完整性校验失败')
    if (db.execute('SELECT id FROM shots WHERE sha=?',(sha,)).fetchone() or
            db.execute('SELECT id FROM edition_images WHERE sha=?',(sha,)).fetchone()):
        raise Invalid('此原图已上传，不重复保存')
    db.execute("INSERT INTO shots(post,sha,captured,added,method,width,height) VALUES(?,?,?,?,?,?,?)",
               (post,sha,stamp,now(),'本人上传',w,h))
    audit(db,'原图待核实',post,sha[:12])

def assess(db,post,form):
    p=db.execute('SELECT * FROM posts WHERE id=?',(post,)).fetchone()
    if not p:
        raise Invalid('未找到原帖')
    state=form.get('state')
    if state not in ('待核实','本人已核对','无法核实'):
        raise Invalid('无效状态')
    note=form.get('note','').strip()[:500]
    body=form.get('body','').strip()[:6000]
    posted=parse_bj(form.get('posted')) if form.get('posted') else None
    shot=db.execute("SELECT * FROM shots WHERE post=? AND id=?",(post,form.get('shot'))).fetchone()
    if state=='本人已核对':
        if not (shot and posted and body and form.get('verified')=='yes' and form.get('visible')=='yes'):
            raise Invalid('需选择原图，核对正文、日期、作者、编号并排除错误页')
        author,pid=parse_post(form.get('check_url',''))
        if author.casefold()!=p['author'].casefold() or pid!=p['post_id'] or posted>shot['captured']:
            raise Invalid('原帖作者、编号或时间与截图不一致')
        if re.search(r'(?i)(?:log in to x|something went wrong|rate limit exceeded|this post (?:was deleted|is unavailable)|登录以继续|人机验证|超出速率限制|帖子已删除|无法查看此帖子)',body):
            raise Invalid('正文疑似登录、验证、限流或错误页面，不能标记为已核对')
        path=data_dir()/'shots'/(shot['sha']+'.png')
        if not path.is_file() or digest(path.read_bytes())!=shot['sha']:
            raise Invalid("原图校验失败")
    db.execute("UPDATE shots SET state='待核实' WHERE post=?",(post,))
    if shot:
        db.execute("UPDATE shots SET state=? WHERE id=?",(state,shot['id']))
    db.execute("UPDATE posts SET posted=?,body=?,state=?,note=? WHERE id=?",(posted,body,state,note,post))
    for e in db.execute("SELECT event FROM post_links WHERE post=?",(post,)).fetchall():
        mark_change(db,e[0],'相关原帖核验信息更新')
    audit(db,'核验原帖',post,state)
