from __future__ import annotations
import json, re, shutil, tempfile, math,html
from pathlib import Path
from briefing.core import digest,pack,Invalid
from briefing.backups import hashfile
from .client import validate
from .voice import voice_track,command,probe,split_lines
from .design import cover,poster,board,chapters,ImageDraw

def asstime(t):
    n=int(round(t*100))
    return f'{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}'

def subtitles(timing,path):
    header="""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Speech,Microsoft YaHei,60,&H00FFFFFF,&H00FFFFFF,&H00142312,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,5,40,40,5,1
Style: Progress,Arial,20,&H0078F5B8,&H0078F5B8,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    end=asstime(timing['seconds'])
    lines=[header,f'Dialogue: 0,0:00:00.00,{end},Progress,,0,0,0,,'+r'{\move(-1920,1069,0,1069)\p1}m 0 0 l 1920 0 1920 11 0 11{\p0}']
    for row in timing['captions']:
        text=row['text'].translate(str.maketrans({'{':'｛','}':'｝','\\':'＼','\n':' '}))
        lines.append(f"Dialogue: 1,{asstime(row['start'])},{asstime(row['end'])},Speech,,0,0,0,,"+r"{\pos(960,982)\fad(55,40)}"+text)
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')

def scenes(data,test,timing):
    result=[]
    for i,chapter in enumerate(chapters(data,test)):
        rows=[c for c in timing['captions'] if c['section']==i]
        if not rows:continue
        if not i:
            result.append(dict(at=0,section=0,focus=-1,heading=chapter[0]))
        if test:
            # Cue a change when the narration moves to a new point.
            edits=[[(1,0),(2,2),(3,1)],[(0,0),(2,1),(3,2)],[(0,0),(2,1),(4,2)],
                   [(0,0),(1,1),(2,2)],[(0,0),(2,1),(3,2)],[(0,0),(2,1),(5,2)],[(0,0),(1,1),(2,2)]][i]
        else:
            edits=[]
            start=0
            for n,point in enumerate(chapter[2]):
                index=next((idx for idx in range(start,len(rows)) if rows[idx]['text']==point),None)
                if index is None:continue
                edits.append((0 if not n else index,n))
                start=index+1
        for index,focus in edits:
            if index>=len(rows):continue
            at=round(max(0,rows[index]['start']-.055),3)
            if i==0 and at<2.5:continue
            if result and at-result[-1]['at']<.4:continue
            result.append(dict(at=at,section=i,focus=focus,heading=chapter[0]))
    for idx,item in enumerate(result):
        item['end']=result[idx+1]['at'] if idx+1<len(result) else timing['seconds']
    return result

def video(data,test,timing,folder,scratch):
    timeline=scenes(data,test,timing)
    concat=['ffconcat version 1.0']
    for i,scene in enumerate(timeline):
        im=board(data,test,scene['section'],scene['focus'])
        if scene['focus']==-1:
            ImageDraw.Draw(im).rectangle((0,901,1920,1080),fill='#081427')
        name=f'board-{i:03d}.png';im.save(scratch/name,compress_level=3)
        concat.extend([f"file '{name}'",f"duration {scene['end']-scene['at']:.4f}"])
    concat.append(f"file '{name}'")
    (scratch/'frames.txt').write_text('\n'.join(concat)+'\n',encoding='utf8')
    subtitles(timing,scratch/'timed.ass')
    output=folder/'brief.mp4'
    command(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','1','-i','frames.txt',
        '-i',folder/'voice.wav','-map','0:v:0','-map','1:a:0','-vf','fps=25,ass=timed.ass,format=yuv420p',
        '-t',str(timing['seconds']),'-c:v','libx264','-threads','4','-preset','veryfast','-crf','16','-tune','stillimage',
        '-c:a','aac','-ar','48000','-b:a','160k','-movflags','+faststart','-map_metadata','-1',output],cwd=scratch,timeout=1200)
    seconds,streams=probe(output)
    if (seconds>=180 or abs(seconds-timing['seconds'])>.2 or not any(x.get('codec_name')=='h264' and x['width']==1920 and x['height']==1080 for x in streams)
        or not any(x.get('codec_name')=='aac' for x in streams)):
        raise Invalid('导出未通过音视频编码、分辨率或时长校验')
    (folder/'timeline.json').write_text(json.dumps(dict(**timing,scenes=timeline),ensure_ascii=False,indent=2),encoding='utf8')
    return seconds

def copywriting(data,test,folder):
    badge='【独立制作测试，非正式稿】' if test else ''
    title=badge+data['title']
    source='\n'.join(f"{k}. {s['name']} · {s['title']}\n{s['url']}" for k,s in enumerate([s for t in data['topics'] for s in t['sources']],1))
    def safe_text(value):
        return re.sub(r'([\\\[\]_*!\x60])',r'\\\1',html.escape(value,quote=False))
    refs='\n\n'.join(f"{k}. {safe_text(s['name'])} · {safe_text(s['title'])}  \n   <{s['url']}>" for k,s in enumerate([s for t in data['topics'] for s in t['sources']],1))
    text=data['script']+('\n\n我的判断\n'+data['viewpoint'] if data['viewpoint'] else '')
    ai='AI 辅助制作'+('，使用 Windows 离线合成语音。' if data['mode']=='video' else '。')
    for filename,body in [('title.txt',title),('caption.txt',badge+data['caption']+'\n\n'+ai),
                           ('article.md','# '+safe_text(title)+'\n\n'+safe_text(text).replace('\n','\n\n')+'\n\n## 参考资料\n\n'+refs+'\n\n'+ai),
                           ('sources.txt',source),('description.txt',title+'\n\n'+data['caption']+'\n\n资料来源\n'+source+'\n\n'+ai),
                           ('script.json',json.dumps(data,ensure_ascii=False,indent=2))]:
        (folder/filename).write_text(body+'\n',encoding='utf-8-sig')

def produce(data,folder,test=False,reuse_voice=None):
    folder=Path(folder).resolve()
    validate(data)
    folder.mkdir(exist_ok=True,parents=True)
    copywriting(data,test,folder)
    cover(data,test).save(folder/'cover.png')
    poster(data,test,1440).save(folder/'wechat.png')
    poster(data,test,1920).save(folder/'douyin.png')
    seconds=None
    if data['mode']=='video':
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            raise Invalid('请先安装 FFmpeg 与 ffprobe。已保留图文稿，无静音占位视频。')
        with tempfile.TemporaryDirectory(dir=folder.parent,prefix='.render-') as tmp:
            scratch=Path(tmp)
            if reuse_voice and test:
                timing=json.loads((reuse_voice/'timing.json').read_text(encoding='utf8'))
                if [x['text'] for x in timing['captions']]!=[s for block in split_lines(data['script']) for s in block]:
                    raise Invalid('测试音轨和脚本不匹配')
                for name in ('subtitles.srt','voice.wav'):shutil.copy2(reuse_voice/name,folder/name)
            else:
                text=data['script']+('\n'+data['viewpoint'] if data['viewpoint'] else '')
                timing=voice_track(text,folder,scratch)
            seconds=video(data,test,timing,folder,scratch)
    manifest=dict(hash=digest(pack(data)),test=test,seconds=seconds,files={p.name:hashfile(p) for p in sorted(folder.iterdir())
        if p.is_file() and not p.is_symlink() and p.name!='manifest.json'})
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    return manifest
