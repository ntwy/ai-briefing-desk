"""Offline verification and optional recovery into a fresh, user-selected subdirectory."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re, shutil, tempfile
from briefing.backups import restore
from briefing.core import Invalid, ROOT
from .station import KEY, PRIVATE, BACKUPS

def check(source, export_parent=None, key=KEY):
    source=Path(source)
    if not key.is_file() or key.is_symlink():
        raise Invalid('找不到本机恢复密钥。请先在工作站从加密密钥副本恢复。')
    if (not source.is_file() or source.is_symlink() or not re.fullmatch(r'brief-[0-9]{8}T[0-9]{12}Z\.abk', source.name)):
        raise Invalid('请选择由快报生成的原始 .abk 加密包，保留原文件名。')
    def ensure_space(parent):
        if 2*source.stat().st_size+128*1024**2>shutil.disk_usage(parent).free:
            raise Invalid('该位置可用空间不足，未开始解密。')
    if export_parent is None:
        area=key.parent
        ensure_space(area)
        with tempfile.TemporaryDirectory(dir=area,prefix='.verify-') as tmp:
            return restore(key,Path(tmp)/'copy',source),None
    folder=Path(export_parent).resolve(strict=True)
    if (not folder.is_dir() or any(folder.is_relative_to(p.resolve()) for p in (ROOT,PRIVATE,BACKUPS,source.parent,key.parent))):
        raise Invalid('请在项目、密钥与备份目录之外选择独立的本人专用位置。')
    ensure_space(folder)
    out=folder/('快报恢复-'+source.stem[6:])
    return restore(key,out,source),out

def summary(result):
    counts=result['counts']
    created=datetime.fromisoformat(result['created']).astimezone(timezone(timedelta(hours=8)))
    return ('快照时间　'+created.strftime('%Y-%m-%d %H:%M:%S')+' 北京时间\n'
          'SQLite 完整性、外键及文件清单均已通过。\n'
          f"信源 {counts['sources']}　资料 {counts['items']}　事件 {counts['events']}\n"
          f"已校验原图 {result['png_verified']} 张　稿件 {counts['issues']} 份\n"
          +'密文 SHA-256\n'+result['sha256'])

def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    root=tk.Tk()
    root.withdraw()
    title='开发者 AI 快报 · 离线恢复'
    try:
        src=filedialog.askopenfilename(parent=root,title='选择本人私存的快报密文',initialdir=str(BACKUPS) if BACKUPS.is_dir() else str(ROOT.parent),
                                       filetypes=[('快报加密备份','*.abk')])
        if not src:return
        choice=messagebox.askyesnocancel(title,'是否只校验备份？\n\n选「是」将在临时目录还原校验，结束后移除临时副本。\n选「否」将另存一份可读的数据库和原图。请保存在本人专用的非共享位置。\n\n两项操作均离线完成，服务器不受影响。',default='yes',parent=root)
        if choice is None:return
        parent=None
        if not choice:
            parent=filedialog.askdirectory(parent=root,title='在所选位置下新建恢复目录，已有目录不会被覆盖',mustexist=True)
            if not parent:return
        result,out=check(src,parent)
        msg='临时恢复已通过，未保留明文。' if out is None else '已恢复独立副本，请保护其中的私人数据。\n'+str(out)
        messagebox.showinfo(title,msg+'\n\n'+summary(result),parent=root)
    except Exception as exc:
        messagebox.showerror(title,str(exc) if isinstance(exc,Invalid) else '恢复未完成。请核对密钥、加密包、剩余磁盘空间和本地目录权限。',parent=root)
    finally:root.destroy()
if __name__=='__main__':main()
