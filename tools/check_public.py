"""Check the Git index (or HEAD) without uploading files or printing matched secrets.

This is a project-specific guardrail, not a substitute for reading the diff.
Uses Python's standard library and the Git CLI, with no network calls.
"""
import argparse
from io import BytesIO
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
REPO = 'https://github.com/ntwy/ai-briefing-desk/'
REQUIRED = ('README.md', 'README.en.md', 'AGENTS.md', 'CHANGELOG.md', 'SECURITY.md',
            'RUNBOOK.md', 'llms.txt', 'demo.py', 'sources.opml', 'briefing/__init__.py')
PRIVATE = re.compile(
    r'(^|/)(\.local|\.venv|private|work|data|state|news-chrome|shots|outbox|outputs|backups|'
    r'\.use-work-layout|operator-binding\.json|private-origin\.txt|.*known_hosts.*|'
    r'本人使用指南\.md|验收记录\.md|status\.md|change_password\.py|本人修改服务器密码\.cmd|'
    r'id_rsa.*|id_ed25519.*|\.env(?:\..*)?|.+\.env|\.worker-id|.*\.(?:sqlite.*|db.*|key|pfx|p12|'
    r'ppk|pub|pem|dpapi|abk|log|har|lnk|whl|mp4|wav|srt|zip|gz|patch|dump|bak))($|/)', re.I)
SIGNALS = {
    'private key': r'(?m)^-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----',
    'credential': r'\b(?:gh[pousr]_[A-Za-z0-9]{32,}|github_pat_[A-Za-z0-9_]{40,}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|tskey-[\w-]{15,})',
    'user directory': r'(?i)\b[a-z]:[\\/]+users[\\/]+[^\\/\s]+',
    'secret URL': r'(?i)https?://[^\s/]+:[^\s/]+@|https?://[^\s]*[?&](?:token|key|signature|secret|access_token)=[^\s&]+',
    'SSH public key': r'(?m)^ssh-(?:ed25519|rsa) [a-zA-Z0-9+/=]{50,}',
    'real tailnet': r'(?i)\b[a-z0-9-]+\.(?!(?:example|sandbox|unit|tail)\.ts\.net\b)[a-z0-9-]+\.ts\.net\b',
}
LINK = re.compile(r'!?\[[^]\n]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')


def git(*args, data=None):
    return subprocess.run(['git', *args], cwd=ROOT, input=data, stdout=subprocess.PIPE, check=True).stdout


def snapshot(head=False):
    entries = git('ls-tree', '-r', '-z', 'HEAD') if head else git('ls-files', '-s', '-z')
    objects = {}
    for row in entries.split(b'\0'):
        if not row:
            continue
        meta, name = row.split(b'\t', 1)
        mode, middle, last = meta.split()
        if mode not in (b'100644', b'100755') or (not head and last != b'0'):
            raise ValueError('Unmerged file, link or submodule in the proposed snapshot')
        objects[name.decode('utf-8')] = last if head else middle
    stream = BytesIO(git('cat-file', '--batch', data=b''.join(sha + b'\n' for sha in objects.values())))
    result = {}
    for name, wanted in objects.items():
        sha, kind, length = stream.readline().split()
        if sha != wanted or kind != b'blob':
            raise ValueError('Unexpected object in Git snapshot')
        result[name] = stream.read(int(length))
        if stream.read(1) != b'\n':
            raise ValueError('Truncated Git object')
    return result


def local_target(doc, link):
    for prefix in ('blob/main/', 'tree/main/'):
        if link.startswith(REPO + prefix):
            return unquote(urlsplit(link).path.split('/main/', 1)[1]).rstrip('/')
    part = urlsplit(link)
    if part.scheme or part.netloc or not part.path:
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(doc), unquote(part.path)))


def inspect(files):
    errors = [name + ' missing' for name in REQUIRED if name not in files]
    entries = set(files) | {str(p) for name in files for p in PurePosixPath(name).parents}
    links = 0
    for name, blob in files.items():
        if PRIVATE.search(name):
            errors.append(name + ' — private/generated path')
            continue
        if b'\0' in blob or len(blob) > 1_000_000:
            errors.append(name + ' — unexpected binary or large file')
            continue
        try:
            data = blob.decode('utf-8')
        except UnicodeError:
            errors.append(name + ' — expected UTF-8')
            continue
        for label, pattern in SIGNALS.items():
            inspected = data
            if name == 'tests/test_core.py' and label == 'secret URL':
                # The URL parser's one synthetic userinfo rejection fixture.
                inspected = inspected.replace('https://user:' + 'pw@example.org\'', 'fixture\'')
            if re.search(pattern, inspected):
                errors.append(name + ' — check ' + label)
        if name.endswith(('.md', 'llms.txt')):
            for link in LINK.findall(data):
                target = local_target(name, link)
                if target is not None:
                    links += 1
                    if target not in entries:
                        errors.append(name + ' — missing local link target (check spelling and case)')
        if name.endswith(('.opml', '.svg')):
            try:
                ElementTree.fromstring(blob)
            except ElementTree.ParseError:
                errors.append(name + ' — invalid XML')
    return links, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--head', action='store_true', help='check HEAD instead of the full index')
    files = snapshot(parser.parse_args().head)
    links, errors = inspect(files)
    for line in errors:
        print(line, file=sys.stderr)
    print(f'{len(files)} files, {links} internal links, {len(errors)} warnings')
    return bool(errors)


if __name__ == '__main__':
    sys.exit(main())
