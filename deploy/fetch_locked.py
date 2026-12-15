"""Recover only missing wheels with exact local hashes. No redirects or remote installers."""
import argparse,hashlib,json,http.client,re,tarfile,ssl
from pathlib import Path
from urllib.parse import urlsplit
def sha(body):
    return hashlib.sha256(body).hexdigest()

def read(host,path,limit):
    con=http.client.HTTPSConnection(host,timeout=30,context=ssl.create_default_context())
    try:
        con.request('GET',path,headers={'User-Agent':'BriefingDesk/1.1 dependency verification','Accept-Encoding':'identity'})
        r=con.getresponse()
        if r.status!=200:raise RuntimeError('Download HTTP '+str(r.status))
        data=r.read(limit+1)
        if len(data)>limit:raise ValueError('Download too large')
        return data
    finally:con.close()

def download(name,expected):
    pkg,version=name.split('-')[:2]
    if not re.fullmatch('[A-Za-z0-9_.]+',pkg) or not re.fullmatch('[A-Za-z0-9.]+',version):raise ValueError('Unexpected wheel name')
    j=json.loads(read('pypi.org','/pypi/'+pkg.replace('_','-')+'/'+version+'/json',3500000))
    ref=next(x for x in j['urls'] if x['filename']==name and x['digests']['sha256']==expected and not x.get('yanked'))
    p=urlsplit(ref['url'])
    if p.scheme!='https' or p.netloc!='files.pythonhosted.org' or not p.path.startswith('/packages/') or p.query or p.fragment:
        raise ValueError('Unexpected distribution host')
    return read(p.netloc,p.path,12000000)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--partial',type=Path)
    parser.add_argument('--cache-only',action='store_true')
    args=parser.parse_args()
    required={}
    for line in Path('SHA256SUMS').read_text().splitlines():
        h,name=line.split('  ',1)
        if not name.startswith('wheels/'):continue
        if not re.fullmatch('wheels/[A-Za-z0-9_.-]+[.]whl',name) or not re.fullmatch('[0-9a-f]{64}',h):
            raise ValueError('Unexpected checksum record')
        required[name]=h
    if not required:raise ValueError('No wheels in SHA256SUMS')
    folder=Path('wheels');folder.mkdir(exist_ok=True)
    if folder.is_symlink():raise ValueError('No links permitted')
    def save(name,data):
        if sha(data)!=required[name]:raise ValueError('Untrusted wheel '+name)
        with Path(name).open('xb') as out:out.write(data)
    if args.partial is not None and args.partial.is_file() and not args.partial.is_symlink():
        try:
            with tarfile.open(args.partial,mode='r|gz') as t:
                for item in t:
                    if item.name not in required or Path(item.name).exists():continue
                    if not item.isreg() or item.size>12000000:raise ValueError('Unexpected tar member')
                    data=t.extractfile(item).read()
                    if len(data)!=item.size:break
                    save(item.name,data)
        except (EOFError,tarfile.TarError):
            pass
    todo=[]
    for name,h in required.items():
        p=Path(name)
        if p.is_symlink():raise ValueError('Unexpected symlink')
        if not p.exists():
            todo.append(name)
        elif sha(p.read_bytes())!=h:
            raise ValueError('Cached wheel mismatch '+name)
    print('Verified cache',len(required)-len(todo),'missing',len(todo),flush=True)
    for name in todo:
        if args.cache_only:
            print('Missing',name)
        else:
            save(name,download(Path(name).name,required[name]))
            print('Verified distribution',name,flush=True)
if __name__=='__main__':main()
