"""Build an offline Ubuntu package from public Linux wheels, never from Windows site-packages."""
from pathlib import Path
import argparse, gzip, hashlib, email, zipfile, tarfile, io, re
root=Path(__file__).resolve().parents[1]
def sha(blob):
    return hashlib.sha256(blob).hexdigest()
def canon(s):
    return re.sub('[-_.]+','-',s.lower())
def lock(wheels,requirements):
    required={canon(x.split('==')[0]):x.split('==')[1].split(';')[0].strip() for x in requirements.splitlines() if '==' in x and 'sys_platform' not in x}
    files={}
    lines=[]
    for wheel in sorted(wheels.glob('*.whl')):
        if wheel.is_symlink() or not re.fullmatch(r'[a-zA-Z0-9_.+-]+\.whl',wheel.name):
            raise ValueError('Unsupported wheel path')
        with zipfile.ZipFile(wheel) as z:
            if z.testzip() is not None:raise ValueError('Broken wheel '+wheel.name)
            info=email.message_from_bytes(z.read(next(n for n in z.namelist() if n.endswith('.dist-info/METADATA'))))
        name=canon(info['Name'])
        if name=='colorama':continue
        if required.pop(name,None)!=info['Version'] or not ('manylinux' in wheel.name or wheel.name.endswith('-none-any.whl')):
            raise ValueError('Unexpected distribution '+wheel.name)
        data=wheel.read_bytes()
        files['wheels/'+wheel.name]=data
        lines.append(f"{name}=={info['Version']} --hash=sha256:{sha(data)}")
    if required:
        raise ValueError('Missing packages '+str(required))
    return files,('\n'.join(sorted(lines))+'\n').encode()
def build(wheels,out):
    d,locked=lock(wheels,(root/'requirements.txt').read_text())
    if (root/'requirements-linux.lock').read_bytes().replace(b'\r\n',b'\n')!=locked:
        raise ValueError('Files or versions differ from the reviewed requirements-linux.lock')
    for item in (root/'briefing',root/'migrations',root/'deploy'):
        for f in item.rglob('*'):
            # The operator is a separate, opt-in installation. Do not distribute partial scaffolding.
            if f.is_relative_to(root/'deploy'/'ops'):continue
            if f.suffix in ('.py','.sql','.service','.timer','.js','.css','.svg','.html','.sh','.example'):
                if not f.is_file() or f.is_symlink() or f.resolve()!=f.absolute():raise ValueError('Non-regular project path')
                d[f.relative_to(root).as_posix()]=f.read_bytes().replace(b'\r\n',b'\n')
    d['requirements-linux.lock']=locked
    d['sources.opml']=(root/'sources.opml').read_bytes()
    d['requirements.txt']=(root/'requirements.txt').read_bytes().replace(b'\r\n',b'\n')
    d['SHA256SUMS']=''.join(sha(d[k])+'  '+k+'\n' for k in sorted(d)).encode()
    out.parent.mkdir(exist_ok=True,parents=True)
    with out.open('xb') as f, gzip.GzipFile(fileobj=f,filename='',mode='wb',compresslevel=3,mtime=0) as g, tarfile.open(fileobj=g,mode='w|') as t:
        for name,blob in sorted(d.items()):
            info=tarfile.TarInfo(name)
            info.mode=0o755 if name.endswith('.sh') else 0o644
            info.size=len(blob)
            t.addfile(info,io.BytesIO(blob))
    print('Files',len(d),'bytes',out.stat().st_size,'SHA-256',sha(out.read_bytes()))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('wheels',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args()
    build(a.wheels,a.out)
