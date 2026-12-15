"""Offline Windows SAPI rendering. Each caption is timed from its own PCM sample count."""
from __future__ import annotations
import os,re,wave,subprocess,shutil,math,json,unicodedata
from pathlib import Path
from briefing.core import Invalid
def command(args,cwd=None,timeout=240):
    done=subprocess.run([str(a) for a in args],cwd=cwd,capture_output=True,timeout=timeout,check=False,shell=False)
    if done.returncode:
        raise Invalid('制作工具失败 '+Path(args[0]).name+' '+done.stderr.decode('utf-8','replace')[-1000:])
    return done.stdout

def probe(p):
    result=json.loads(command(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_name,width,height,sample_rate,channels,codec_type','-of','json',p]))
    return round(float(result['format']['duration']),3),result['streams']

def split_lines(text):
    text=re.sub('[ \t]+',' ',text.strip().replace('\r',''))
    def weight(s):return sum(2 if unicodedata.east_asian_width(ch) in ('W','F') else 1 for ch in s)
    all_lines=[]
    for paragraph in text.splitlines():
        if not paragraph.strip():continue
        pieces=re.split(r'(?<=[。？！；!?])|(?<=\.)\s+',paragraph)
        phrases=[]
        for piece in pieces:
            piece=piece.strip()
            while weight(piece)>48:
                limit=max(i for i in range(1,min(49,len(piece))) if weight(piece[:i])<=46)
                clean=[i+1 for i in range(limit) if piece[i] in '，、：,：—； ' and weight(piece[:i+1])>=18]
                cut=clean[-1] if clean else limit
                if cut<len(piece) and piece[cut] in '，、。！？；,：”』」）':
                    cut+=1
                phrases.append(piece[:cut].strip());piece=piece[cut:].strip()
            if piece:
                if phrases and weight(piece)<9 and weight(phrases[-1]+piece)<=48:
                    phrases[-1]+=piece
                else:phrases.append(piece)
        body=[s for s in phrases if s.strip()]
        count=math.ceil(len(body)/7)
        for part in range(count):
            all_lines.append(body[round(part*len(body)/count):round((part+1)*len(body)/count)])
    return all_lines

def srt_time(t):
    n=int(round(t*1000))
    return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}'

def create_voice(name='Huihui',rate=0):
    if os.name!='nt':raise Invalid('视频制作需要 Windows SAPI 中文语音')
    import win32com.client
    voice=win32com.client.Dispatch('SAPI.SpVoice')
    selected=next((v for v in voice.GetVoices() if name.casefold() in v.GetDescription().casefold()),None)
    if selected is None:
        raise Invalid('未找到所选的离线配音，未生成静音视频')
    voice.Voice=selected;voice.Rate=rate;voice.Volume=100
    return voice

def say(voice,line,target):
    import win32com.client
    st=win32com.client.Dispatch('SAPI.SpFileStream')
    st.Format.Type=22
    st.Open(str(target.resolve()),3,False)
    try:
        voice.AudioOutputStream=st
        # SPF_IS_NOT_XML prevents interpretation as SSML or external references.
        speech=line.replace('AI 快报','A I 快报').replace('SQLite','S Q L lite').replace('RSS','R S S')
        voice.Speak(speech,16)
    finally:
        st.Close()
    with wave.open(str(target),'rb') as w:
        data=w.readframes(w.getnframes())
        if not data or w.getsampwidth()!=2 or w.getnchannels()!=1 or not any(data):
            raise Invalid('语音为空或格式不受支持')
        return w.getframerate(),data

def voice_track(text,folder,scratch,target=155):
    paragraphs=split_lines(text)
    if not paragraphs:raise Invalid("没有口播正文")
    voice=create_voice()
    voice_name=voice.Voice.GetDescription()
    raw=scratch/'raw.wav';chunks=[];frames=0
    with wave.open(str(raw),'wb') as out:
        for p,phrases in enumerate(paragraphs):
            for idx,phrase in enumerate(phrases):
                hz,data=say(voice,phrase,scratch/'line.wav')
                if not frames:
                    out.setparams((1,2,hz,0,'NONE','not compressed'))
                    frames=int(hz*.42);out.writeframesraw(b'\0\0'*frames)
                if hz!=out.getframerate():raise Invalid("语音采样率改变")
                start=frames/hz
                out.writeframesraw(data);frames+=len(data)//2
                end=frames/hz
                silence=round(hz*(.14 if idx==len(phrases)-1 else .045))
                out.writeframesraw(b'\0\0'*silence);frames+=silence
                chunks.append(dict(start=start,end=end,text=phrase,section=p))
        out.writeframesraw(b'\0\0'*round(hz*.8))
    raw_time=probe(raw)[0]
    # Keep a natural speaking pace. Short scripts are never padded to fake a full episode.
    factor=max(.91,min(1.24,raw_time/target))
    if raw_time/factor>=179.5:raise Invalid(f'口播过长（原速 {raw_time:.1f} 秒），请缩稿并重新确认')
    if raw_time<target*.6:factor=1
    final=folder/'voice.wav'
    command(['ffmpeg','-y','-hide_banner','-loglevel','error','-i',raw,'-af',f'atempo={factor:.8f},aresample=48000,alimiter=limit=0.96:latency=1','-c:a','pcm_s16le','-ar','48000','-ac','1',final])
    seconds=probe(final)[0];stretch=seconds/raw_time
    for row in chunks:
        row['start']=round(row['start']*stretch,3)
        row['end']=round(row['end']*stretch,3)
    if seconds>=179.8 or seconds<1:
        raise Invalid('音轨时长不合格')
    (folder/'subtitles.srt').write_text('\n'.join(f"{n}\n{srt_time(r['start'])} --> {srt_time(r['end'])}\n{r['text']}\n" for n,r in enumerate(chunks,1)),encoding='utf-8-sig')
    return dict(voice=voice_name,raw=raw_time,seconds=seconds,ratio=round(factor,5),captions=chunks)
