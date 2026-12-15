"""Disposable, single-user preview. Run with python demo.py, never on a server."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
import os
from tempfile import TemporaryDirectory

from flask import flash, request
from waitress import serve

from briefing.core import Invalid, UTC, connect, digest, init, now, put, tx
from briefing.events import store_item
from briefing.web import create_app


# Synthetic articles; the first two share an original URL but have different
# provenance. No real company, private source or customer data is involved.
STORIES = (
    (1, 'release', '纸舟编辑器 2.0 增加离线听写',
     '产品公告说，中文听写可在断网状态下运行。请对照第二条来源，确认支持的系统。'),
    (2, 'release', '纸舟 2.0 更新日志补充运行条件',
     '首批仅支持桌面版，需要先下载语音包。手机端尚无上线日期。'),
    (3, 'review', '实测两种听写方式，嘈杂环境下谁更准？',
     '演练记录只使用同一段一分钟录音。换成多人对话，结论可能会不同。'),
    (2, 'guide', '教程：先用十行数据试跑新的 Python 接口',
     '先用十行虚构数据试跑，核对返回的字段名、顺序和空值，再考虑处理整张表。'),
    (3, 'forecast', '展望：小模型会住进家用路由器吗？',
     '作者设想把小模型放在路由器上做家庭设备问答。现有材料没有功耗测试，也没有产品计划。'),
)


def seed():
    with closing(connect()) as db:
        init(db)
        with tx(db):
            stamp = now()
            for number, name in enumerate(('产品公告', '版本日志', '独立观察'), 1):
                db.execute('INSERT INTO sources(name,url,created) VALUES (?,?,?)',
                           ('示例 · ' + name, f'https://example.org/feed/{number}', stamp))
            for index, (sid, slug, title, excerpt) in enumerate(STORIES):
                src = db.execute('SELECT * FROM sources WHERE id=?', (sid,)).fetchone()
                published = (datetime.now(UTC) - timedelta(minutes=index * 7)).isoformat(timespec='seconds')
                item = dict(title=title, uid=digest('demo-' + str(index)), excerpt=excerpt,
                            url='https://example.org/' + slug, published=published, modified=None)
                store_item(db, src, item, stamp)
            put(db, 'paused', '1')
            from briefing import reader
            from demo_replies import simulate
            jid=reader.queue(db,'guide',ids=['R'+str(n) for n in range(1,len(STORIES)+1)])
            task=db.execute('SELECT * FROM reading_requests WHERE id=?',(jid,)).fetchone()
            reader.finish(db,task,simulate(reader.unpack(task)))


@contextmanager
def preview(port=8768):
    if os.getenv('BRIEF_PRODUCTION') == '1' or os.getenv('INVOCATION_ID'):
        raise Invalid('演示只允许在自己的电脑上运行')
    if not 1024 <= port <= 65535:
        raise Invalid('请选择 1024 至 65535 之间的本机端口')
    before = {key: os.environ.get(key) for key in ('BRIEF_DATA', 'BRIEF_ALLOW_API')}
    with TemporaryDirectory(prefix='briefing-demo-') as tmp:
        try:
            os.environ.update(BRIEF_DATA=tmp, BRIEF_ALLOW_API='off')
            seed()
            app = create_app(local=True, port=port)
            from demo_replies import simulate
            app.config['EDITION_DEMO'] = simulate

            @app.before_request
            def demo_limits():
                # Keep the real gate, CSRF and origin checks. Do not run a
                # feed fetcher, an analysis process or a production worker.
                if request.method == 'POST':
                    allowed = {'star', 'archive', 'topic', 'edit', 'merge'}
                    if request.endpoint == 'change' and request.view_args['action'] in allowed:
                        return
                    if request.endpoint in ('edit_draft', 'edition_action','reading_action'):
                        return
                    raise Invalid('演示只开放选题与稿件编辑，未连接外部服务。')
                if request.endpoint in {'index', 'event', 'draft', 'sources', 'posts', 'ops'}:
                    flash('本机演示 · 资料均为虚构，原文链接仅占位。退出后清空，不会制作或发布。')

            yield app
        finally:
            for key, value in before.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def main():
    parser = argparse.ArgumentParser(description='开发者 AI 快报 · 本机演示')
    parser.add_argument('--port', type=int, default=8768)
    args = parser.parse_args()
    try:
        with preview(args.port) as app:
            print(f'打开 http://127.0.0.1:{args.port}/   按 Ctrl+C 退出并清理临时数据', flush=True)
            serve(app, host='127.0.0.1', port=args.port, threads=2, expose_tracebacks=False,
                  max_request_body_size=1024 * 1024, ident='briefdesk-demo')
    except (Invalid, OSError) as exc:
        parser.exit(1, f'无法启动演示。{exc}\n')


if __name__ == '__main__':
    main()
