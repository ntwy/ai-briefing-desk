import argparse,os,sys
from contextlib import closing
from .core import *
from .events import import_sources
from .collector import collect,tick

def main():
    p=argparse.ArgumentParser(description="开发者 AI 快报")
    cmd=p.add_subparsers(dest='action',required=True)
    setup=cmd.add_parser('init')
    setup.add_argument('--opml',default=str(ROOT/'sources.opml'))
    cmd.add_parser('migrate',help='仅升级已有数据库，不重新导入默认信源')
    cli=cmd.add_parser('collect')
    cli.add_argument('--force',action='store_true',help='不带缓存条件重新读取')
    cli.add_argument('--source',type=int)
    cmd.add_parser('tick')
    serve=cmd.add_parser('serve')
    serve.add_argument('--local',action='store_true',help='仅单用户本机预览，禁止用于 VPS')
    serve.add_argument('--port',type=int,default=8767)
    cmd.add_parser('status')
    cmd.add_parser('pause')
    cmd.add_parser('resume')
    cmd.add_parser('analyze')
    notes=cmd.add_parser('notes',help='导入与已采集摘要指纹匹配的中文导读')
    notes.add_argument('--file',required=True)
    for name in ('keygen','backup','restore'):
        z=cmd.add_parser(name)
        z.add_argument('--key',required=True)
        z.add_argument('--file',required=name=='restore')
        z.add_argument('--out',required=True)
    a=p.parse_args()
    if a.action in ('keygen','backup','restore'):
        from . import backups
        print(pack(getattr(backups,a.action)(Path(a.key),Path(a.out),Path(a.file) if a.file else None)))
        return
    if a.action=='serve':
        from .web import serve_app
        serve_app(a.local,a.port)
        return
    if a.action=='migrate':
        path=data_dir()/'briefing.sqlite'
        if not path.is_file() or path.is_symlink():
            raise Invalid('找不到可升级的数据库。首次安装请使用 init。')
        with closing(connect(path)) as c:
            before=c.execute('PRAGMA user_version').fetchone()[0]
            if before < 1 or c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone():
                raise Invalid('现有数据库未通过检查，请先核对备份')
            init(c)
            if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone():
                raise Invalid('升级后数据库检查失败，请保留现场并使用备份恢复')
            print(pack(dict(previous=before,version=c.execute('PRAGMA user_version').fetchone()[0])))
        return
    with closing(connect()) as c:
        if a.action=='init':
            init(c)
            print('导入',import_sources(c,a.opml),'个新订阅')
        elif a.action=='collect':
            collect(c,a.source,a.force)
        elif a.action=='tick':
            tick(c)
        elif a.action=='status':
            print(pack(dict(sources=c.execute('SELECT count(*) FROM sources WHERE removed=0').fetchone()[0],
                            items=c.execute('SELECT count(*) FROM items').fetchone()[0],
                            events=c.execute('SELECT count(*) FROM events').fetchone()[0],
                            next=[t.isoformat() for t in slots(setting(c,'clock'))],
                            integrity=c.execute('PRAGMA integrity_check').fetchone()[0],
                            paused=setting(c,'paused')=='1')))
            for r in c.execute('''SELECT r.id,r.reason,r.started,r.ended,r.status,count(c.id) checked,
                sum(c.state='失败') failed,sum(c.added) added,sum(c.repeats) repeats,sum(c.changed) changed
                FROM runs r LEFT JOIN checks c ON c.run_id=r.id GROUP BY r.id ORDER BY r.id DESC LIMIT 8'''):
                print(pack(dict(r)))
        elif a.action=='analyze':
            from .model import process
            print(process(c))
        elif a.action=='notes':
            from .notes import add_notes
            print(pack(add_notes(c,a.file)))
        else:
            put(c,'paused',1 if a.action=='pause' else 0)
            audit(c,a.action,'采集')
if __name__=='__main__':
    try:
        main()
    except Invalid as ex:
        sys.exit(str(ex))
