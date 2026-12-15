"""An outbound, single-user Windows bridge for explicitly requested text tasks.

Runs while the private reading window is in use. Never receives a shell command,
model identifier, URL, executable path or workspace from the server. No API-key
fallback, session resume, retry of a failed inference, or access to raw PNGs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from briefing import writing
from briefing.core import Invalid, pack
from .client import Client, single

NO_WINDOW=getattr(subprocess,'CREATE_NO_WINDOW',0)
DISABLED=('shell_tool','unified_exec','apps','computer_use','plugins','hooks','image_generation',
          'view_image','multi_agent','memories','skill_mcp_dependency_install','tool_suggest')
ACTIONS={'reading':('analyze','guide'),'edition':('explain','write','revise','caption')}


class AssistantError(Exception):
    """Only these short status codes are allowed to leave the computer."""


def env():
    keep={'systemroot','windir','comspec','localappdata','userprofile','appdata','programfiles',
          'programfiles(x86)','programw6432','programdata','temp','tmp','path','pathext','username',
          'homedrive','homepath','os','processor_architecture','number_of_processors',
          'https_proxy','http_proxy','all_proxy','no_proxy','ssl_cert_file','ssl_cert_dir'}
    result = {k:v for k,v in os.environ.items() if k.lower() in keep}
    if os.name=='nt' and not any(k.upper() in ('HTTPS_PROXY','ALL_PROXY') for k in result):
        # Honor an already enabled single local forward proxy in the CLI child only.
        # All Tailscale traffic stays on the dedicated direct HTTPS connection.
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\CurrentVersion\Internet Settings',0,winreg.KEY_READ) as key:
                if winreg.QueryValueEx(key,'ProxyEnable')[0]:
                    proxy=winreg.QueryValueEx(key,'ProxyServer')[0]
                    port=re.fullmatch(r'(?:http://)?(?:localhost|127\.0\.0\.1):([0-9]{1,5})',proxy,re.I)
                    if port and 1<=int(port[1])<=65535:
                        result['HTTPS_PROXY']='http://127.0.0.1:'+port[1]
        except OSError:
            pass
    return result


def binary():
    if os.name!='nt':
        raise AssistantError('unavailable')
    # Discover the Microsoft Store package even if the user opened our .cmd from Explorer.
    exe=Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    check="(Get-AppxPackage -Name OpenAI.Codex | Where-Object { $_.PublisherId -eq '2p2nqsd0c76g0' } | Select-Object -First 1).InstallLocation"
    query=subprocess.run([str(exe),'-NoLogo','-NonInteractive','-NoProfile','-Command',check],
                         capture_output=True,timeout=20,env=env(),creationflags=NO_WINDOW,check=False)
    root=Path(query.stdout.decode('ascii','ignore').strip())
    store=Path(os.environ['ProgramFiles'])/'WindowsApps'
    if (query.returncode or not root.is_absolute() or root.parent!=store
            or not re.fullmatch(r'OpenAI\.Codex_[0-9.]+_(x64|arm64)__2p2nqsd0c76g0',root.name,re.I)):
        raise AssistantError('unavailable')
    tool=root/'app/resources/codex.exe'
    if not tool.is_file() or tool.is_symlink():
        raise AssistantError('unavailable')
    return tool


def signed_in(executable):
    result=subprocess.run([str(executable),'login','status'],stdin=subprocess.DEVNULL,
                          capture_output=True,env=env(),timeout=20,creationflags=NO_WINDOW)
    if result.returncode or b'logged in using chatgpt' not in (result.stdout+result.stderr).lower():
        raise AssistantError('signin')


def prepare(task):
    if (not isinstance(task,dict) or set(task)!={'id','action','input','nonce'} or type(task['id'])!=int or
            not isinstance(task['nonce'],str) or not re.fullmatch('[0-9a-f]{24}',task['nonce']) or
            not isinstance(task['action'],str) or task['action'] not in ACTIONS['reading']+ACTIONS['edition']):
        raise AssistantError('format')
    action=task['action']
    data=task['input']
    keys={'guide':{'sources'}, 'analyze':{'sources'}, 'explain':{'sources'},
          'write':{'sources','blocks'}, 'revise':{'sources','targets','blocks'},'caption':{'scenes'}}
    if not isinstance(data,dict) or set(data)!=keys[action] or len(pack(data).encode('utf8'))>175000:
        raise AssistantError('format')
    if action!='caption':
        rows=data['sources']
        if not isinstance(rows,list) or not 1<=len(rows)<=84:
            raise AssistantError('format')
        for row in rows:
            allowed={'id','event','title','name','excerpt','published','images','verification'}
            if not isinstance(row,dict) or set(row)-allowed or 'id' not in row:
                raise AssistantError('format')
            if not isinstance(row.get('images',[]),list) or any(
                    not isinstance(p,dict) or set(p)!={'id'} or not isinstance(p['id'],str)
                    or not re.fullmatch(r'[PX][1-9][0-9]{0,11}',p['id']) for p in row.get('images',[])):
                raise AssistantError('format')
    schema=writing.schema_for(task)
    return writing.task_prompt(task),schema


def command(exe):
    args=[str(exe),'exec','--skip-git-repo-check','--ephemeral','--ignore-user-config',
          '--sandbox','read-only','--color','never','--output-schema','format.json',
          '--output-last-message','reply.json','-c','web_search="disabled"',
          '-c','model_reasoning_effort="low"']
    for feature in DISABLED:
        args+=['--disable',feature]
    return args+['-']


def generate(task, active=lambda:True):
    prompt,schema=prepare(task)
    try:
        exe=binary()
        signed_in(exe)
        with TemporaryDirectory(prefix='briefing-text-') as tmp:
            root=Path(tmp)
            (root/'format.json').write_text(pack(schema),encoding='utf-8')
            if not active():
                raise AssistantError('expired')
            with subprocess.Popen(command(exe),cwd=root,env=env(),shell=False,close_fds=True,
                                  stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=NO_WINDOW) as proc:
                end=time.monotonic()+420
                data=prompt.encode('utf-8')
                try:
                    while True:
                        try:
                            proc.communicate(input=data,timeout=12)
                            break
                        except subprocess.TimeoutExpired:
                            data=None
                            if time.monotonic()>=end:
                                raise AssistantError('timeout')
                            if not active():
                                raise AssistantError('expired')
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=8)
            reply=root/'reply.json'
            if proc.returncode or not reply.is_file():
                raise AssistantError('busy')
            if reply.is_symlink() or reply.stat().st_size>450000:
                raise AssistantError('format')
            return writing.read_json(reply.read_text(encoding='utf-8'))
    except AssistantError:
        raise
    except (UnicodeError,ValueError,KeyError):
        raise AssistantError('format') from None
    except subprocess.TimeoutExpired:
        raise AssistantError('timeout') from None
    except OSError:
        raise AssistantError('unavailable') from None


def cycle(client, engine=generate):
    poll=client.request('/api/desk/next',{})
    job=poll['task']
    if not job:
        return False,poll.get('open',False)
    if (not isinstance(job,dict) or set(job)!={'family','lease','task'} or job['family'] not in ACTIONS
            or job['task']['action'] not in ACTIONS[job['family']]):
        raise Invalid('不支持的编辑任务')
    tag=dict(family=job['family'],id=job['task']['id'],lease=job['lease'])
    def active():
        return client.request('/api/desk/check',tag).get('active') is True
    try:
        answer={'result':engine(job['task'],active)}
    except AssistantError as exc:
        answer={'error':str(exc)}
    except Exception:
        answer={'error':'busy'}
    client.request('/api/desk/finish',{**tag,**answer})
    return True,True


def run():
    from .station import server, PRIVATE
    if os.name!='nt':
        return
    with single(PRIVATE/'copydesk'):
        root=server()
        client=None
        idle=time.monotonic()
        delay=0
        while time.monotonic()-idle<240:
            time.sleep(delay)
            try:
                client=client or Client(root)
                filled,visible=cycle(client)
                if visible:
                    idle=time.monotonic()
                delay=0.25 if filled else 5
            except (OSError,Invalid,ValueError,KeyError):
                client=None
                delay=12


def start():
    if os.name!='nt':
        return
    # No task scheduler, open listener or machine-wide configuration.
    subprocess.Popen([sys.executable,'-m','studio.copydesk'],cwd=Path(__file__).resolve().parents[1],
                      stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                      close_fds=True,creationflags=NO_WINDOW)


if __name__=='__main__':
    try:
        run()
    except (OSError,Invalid):
        pass  # another window may own the single desktop session
