import argparse,json,sys,time
from pathlib import Path
from briefing.core import Invalid
from .client import Client,work
from .render import produce

def main():
    p=argparse.ArgumentParser(description='开发者 AI 快报 · Windows 本机工作站')
    p.add_argument('action',choices=('sample','pull','sync'))
    p.add_argument('--server')
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--key',type=Path,help='只在本机校验密文所需的备份私钥')
    args=p.parse_args()
    if args.action=='sample':
        if args.out.exists() and any(args.out.iterdir()):raise Invalid('样片请指定新的空目录')
        sample=json.loads(Path(__file__).with_name('test_script.json').read_text(encoding='utf8'))
        result=produce(sample,args.out,True)
        print('独立样片',result['seconds'],'秒',args.out)
        return
    if not args.server:raise Invalid('请输入私网 HTTPS 根地址')
    c=Client(args.server)
    if args.action=='sync':
        print(json.dumps(c.sync(args.out,args.key),ensure_ascii=False))
    else:
        print(work(c,args.out,produce))
if __name__=='__main__':
    try:main()
    except (OSError,Invalid) as e:
        sys.exit('任务未完成。'+(str(e) if isinstance(e,Invalid) else '请检查网络、磁盘与本机依赖，修复后重试。'))
