"""Windows desktop companion. While open it polls outwards. It does not register autorun."""
import sys,os,threading,time,json,queue,re,webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from briefing.core import Invalid,ROOT
from briefing.backups import write_exclusive
from .client import Client,work,single
from .render import produce
from .recovery import encode_recovery,import_key
from .paths import folders

PRIVATE, DEST = folders()
KEY=PRIVATE/'briefing-backup.dpapi'
BACKUPS=DEST/'私网备份'
PRODUCTS=DEST/'正式成品'
ORIGIN=PRIVATE/'private-origin.txt'
def server():
    if not ORIGIN.is_file():
        raise Invalid('尚未配置私网地址。请参照项目说明恢复本机配置。')
    url=ORIGIN.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'https://[a-z0-9-]+\.[a-z0-9.-]+\.ts\.net',url):
        raise Invalid('请检查本机私网地址')
    return url

def status(exc):
    if isinstance(exc,Invalid):
        if str(exc).startswith('制作工具失败'):return '制作工具执行失败。请检查本机 FFmpeg 与字体。'
        return str(exc)[:105]
    if isinstance(exc,OSError):return '连接或文件不可用。请检查 Tailscale 和本机目录。'
    return '操作未完成。请检查工作站依赖和文件完整性。'

def cycle(report,download=True):
    client=Client(server())
    if client.request('/health').get('mode')!='private':raise Invalid('工作台身份校验失败')
    report('state','已连接本人私网')
    verified=False
    if download:
        try:
            if not KEY.is_file():raise Invalid('待恢复本机密钥。加密包仍保留在服务器。')
            report('backup','正在核对加密包与恢复记录…')
            changed=client.sync(BACKUPS,KEY)
            n=len(list(BACKUPS.glob('brief-*.abk')))
            report('backup',f'本机有 {n} 份密文，本轮校验 {len(changed)} 份' if n else '等待服务器生成首份备份')
            verified=True
        except Exception as exc:report('backup',status(exc))
    try:
        def render(data,folder,test):
            report('queue','制作中，请保持此窗口开启…')
            return produce(data,folder,test)
        result=work(client,PRODUCTS,render)
        report('queue',result if result.startswith('没有') else '已交付，待本人审片　'+Path(result).name)
    except Exception as exc:report('queue',status(exc))
    return verified

class Station:
    def __init__(self,root):
        import tkinter as tk
        self.tk=tk
        self.root=root
        self.next=0
        self.synced=0
        self.busy=False
        self.closing=False
        self.auto=tk.BooleanVar(value=True)
        self.msg=queue.SimpleQueue()
        self.state={k:tk.StringVar(value=v) for k,v in dict(state='正在连接…',backup='等待同步',queue='等待检查',when='运行期间每两分钟检查一次制作任务').items()}
        self.blue='#1648d9';self.ink='#11213e';self.muted='#50617e';self.bg='#f1f5fb'
        root.title('开发者 AI 快报  ·  Windows 工作站')
        root.geometry('740x580');root.minsize(680,560);root.configure(bg=self.bg)
        def label(parent,text,fg=None,bg=None,size=11,bold=False,**kw):
            return tk.Label(parent,**({'textvariable':text} if isinstance(text,tk.Variable) else {'text':text}),
               font=('Microsoft YaHei UI',size,'bold' if bold else 'normal'),bg=bg or 'white',fg=fg or self.ink,anchor='w',**kw)
        def btn(parent,caption,action,primary=False):
            return tk.Button(parent,text=caption,command=action,relief='flat',cursor='hand2',borderwidth=0,padx=15,pady=9,
                bg=self.blue if primary else '#e6edff',fg='white' if primary else self.blue,font=('Microsoft YaHei UI',10,'bold'),
                activebackground='#d4e3ff',activeforeground=self.ink)
        top=tk.Frame(root,bg=self.ink,padx=28,pady=22);top.pack(fill='x')
        label(top,'开发者 AI 快报','white',self.ink,19,True).pack(side='left')
        label(top,self.state['state'],'#c0f69a',self.ink,10,True,wraplength=325).pack(side='right')
        main=tk.Frame(root,bg=self.bg,padx=26,pady=20);main.pack(fill='both',expand=True)
        line=tk.Frame(main,bg=self.bg);line.pack(fill='x',pady=(0,16))
        btn(line,'打开快报专用窗口',self.open_site,True).pack(side='left')
        self.again=btn(line,'立即同步并领取',lambda:self.check(True));self.again.pack(side='left',padx=10)
        tk.Checkbutton(line,text='保持检查',font=('Microsoft YaHei UI',10),variable=self.auto,bg=self.bg,
            command=self.toggle,activebackground=self.bg,fg=self.muted).pack(side='right')
        for key,heading,button,where in [('queue','已确认的制作任务','成品目录',PRODUCTS),('backup','异机加密备份','备份目录',BACKUPS)]:
            box=tk.Frame(main,bg='white',padx=18,pady=14);box.pack(fill='x',pady=(0,12))
            btn(box,button,lambda path=where:self.open_dir(path)).pack(side='right')
            label(box,heading,size=12,bold=True).pack(anchor='w')
            label(box,self.state[key],self.muted,size=10,wraplength=480,justify='left').pack(anchor='w',pady=(6,0))
        tail=tk.Frame(main,bg=self.bg);tail.pack(fill='x',pady=(4,12))
        btn(tail,'另存加密恢复密钥',self.save_key).pack(side='left')
        btn(tail,'从密钥副本恢复',self.recover).pack(side='left',padx=10)
        btn(tail,'打开测试样片',lambda:self.open_dir(DEST/'独立测试样片')).pack(side='right')
        label(main,self.state['when'],self.blue,self.bg,10,True).pack(anchor='w',pady=(4,8))
        label(main,'只制作你在私网明确确认的版本。请在本机核对成品后回工作台审片。关闭此窗口会暂停本机同步和领取，服务器继续采集并保留待下载的备份。',self.muted,self.bg,10,wraplength=640,justify='left').pack(anchor='w')
        root.protocol('WM_DELETE_WINDOW',self.stop)
        root.after(250,self.listen)
    def open_site(self):
        from tkinter import messagebox
        from .window import launch
        try:launch()
        except Exception as exc:messagebox.showerror('私网地址',status(exc),parent=self.root)
    def open_dir(self,folder):
        from tkinter import messagebox
        try:
            folder.mkdir(exist_ok=True,parents=True)
            os.startfile(str(folder))
        except Exception as exc:messagebox.showerror('打开目录',status(exc),parent=self.root)
    def save_key(self):
        from tkinter import messagebox,simpledialog,filedialog
        try:
            if not KEY.is_file():raise Invalid('本机未找到受保护的恢复密钥')
            dst=filedialog.asksaveasfilename(title='请选择本人保管的位置，例如独立移动硬盘',defaultextension='.pem',initialfile='briefing-recovery.pem',parent=self.root)
            if not dst:return
            dest=Path(dst).resolve()
            if dest.is_relative_to(ROOT) or dest.is_relative_to(BACKUPS):
                raise Invalid('请选择项目和密文文件夹之外的独立位置')
            if dest.exists():raise Invalid('已有同名文件，请选择新文件名')
            phrase=simpledialog.askstring('独立恢复口令','请设置至少 14 个字符的独立长口令并妥善保管。',show='●',parent=self.root)
            if not phrase:return
            second=simpledialog.askstring('确认口令','再输入一次。口令不会写入文件或发给服务器。',show='●',parent=self.root)
            if phrase!=second:raise Invalid('两次口令不一致')
            write_exclusive(dest,encode_recovery(KEY,phrase))
            messagebox.showinfo('恢复副本','已导出并核对。请将口令和加密密钥分开保管。',parent=self.root)
        except Exception as exc:messagebox.showerror('保存恢复密钥',status(exc),parent=self.root)
    def recover(self):
        from tkinter import messagebox,simpledialog,filedialog
        try:
            if KEY.exists():raise Invalid('本机已有密钥，拒绝覆盖。此功能用于重新安装 Windows 后恢复。')
            src=filedialog.askopenfilename(title='选择加密的恢复密钥副本',parent=self.root)
            if not src:return
            phrase=simpledialog.askstring('恢复副本','请输入导出时设置的独立口令。',show='●',parent=self.root)
            if not phrase:return
            import_key(Path(src),PRIVATE,phrase)
            messagebox.showinfo('恢复副本','已绑定至当前 Windows 用户。请同步并检查备份状态。',parent=self.root)
            self.check(True)
        except Exception as exc:messagebox.showerror('恢复密钥',status(exc),parent=self.root)
    def check(self,manual=False):
        if self.busy:return
        self.busy=True;self.again.configure(state='disabled')
        self.state['when'].set('正在访问私网，请稍候…')
        def worker():
            try:
                if cycle(lambda k,v:self.msg.put((k,v)),manual or time.monotonic()-self.synced>=1800 or not self.synced):
                    self.msg.put(('synced',time.monotonic()))
            except Exception as exc:self.msg.put(('state',status(exc)))
            finally:self.msg.put(('done',None))
        threading.Thread(target=worker,daemon=True).start()
    def toggle(self):
        if self.auto.get():self.check(True)
        elif not self.busy:self.state['when'].set('已暂停定期检查，可手动同步')
    def listen(self):
        while not self.msg.empty():
            k,v=self.msg.get()
            if k=='done':
                self.next=time.monotonic()+120;self.busy=False
                self.again.configure(state='normal')
                self.state['when'].set('上次检查 '+datetime.now().strftime('%H:%M:%S')+('　每 2 分钟查任务，每 30 分钟查备份' if self.auto.get() else '　已暂停定期检查'))
                if self.closing:
                    self.root.destroy();return
            elif k=='synced':self.synced=v
            else:self.state[k].set(v)
        if self.auto.get() and not self.busy and time.monotonic()>=self.next:self.check()
        self.root.after(350,self.listen)
    def stop(self):
        if self.busy:
            self.closing=True
            self.auto.set(False)
            self.state['when'].set('当前操作结束后将安全退出，请稍候…')
        else:self.root.destroy()

def main():
    import tkinter as tk
    from tkinter import messagebox
    view=tk.Tk()
    try:
        with single(PRIVATE/'desktop'):
            Station(view);view.mainloop()
    except Exception as exc:messagebox.showerror('Windows 工作站',status(exc),parent=view)
if __name__=='__main__':main()
