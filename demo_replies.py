"""Handwritten fixtures for demo.STORIES. No model, internet, credentials or production data."""
from briefing.core import Invalid


# Facts, relevance and uncertainty appear separately in the reading view.
EXAMPLES = {
    'R1': ('离线能听写，出门前先装好语音包',
           '产品公告说纸舟 2.0 支持中文离线听写。版本日志又加了两个条件，第一批只支持桌面端，而且要预先下载语音包。',
           '出差时能否在飞机上转写，取决于出发前有没有装好。开发者做离线功能时，首次安装也要考虑进去。',
           '公告没有给出手机端日期，也没有证明离线更准确。',
           '先下载，再断网',
           '纸舟说，2.0 已经可以断网听写中文了。先别急着拔网线，首批只有桌面版，语音包得提前下好。',
           '展示更新日志，保留“桌面版”和“先下载语音包”所在的两行。'),
    'R3': ('一分钟录音能说明多少',
           '这次比较只用了一段一分钟的录音。它让两种方式听到的内容相同，却没有给出足够多的场景。',
           '如果你想用它记会议，先拿一段接近自己工作环境的对话验证，更能判断能不能用。',
           '材料里没有可复查的准确率，不能据此宣布哪一种更准。',
           '先看样本，再看结论',
           '再看一项听写实测。这次只试了一段一分钟的录音。换成好几个人抢着说话，结果还得再测。',
           '框出测试记录中样本的时长。不要绘制没有数据支撑的准确率图表。'),
    'R4': ('换接口之前，先拿十行数据试一遍',
           '教程建议用十行虚构数据试跑新的 Python 接口，对照字段名、顺序和空值。',
           '接口调用成功，也可能把列读错。跑整张表前先看几行结果，能少返工。',
           '小样本适合查格式，不能说明大表的处理速度。',
           '先试十行，再跑整表',
           '再说个换接口的小技巧。拿十行虚构数据跑一遍，字段名、顺序、空值都对上了，再考虑把整张表交过去。',
           '用一张标明“示意”的小表，依次圈出列名、顺序和空值。'),
    'R5': ('让路由器回答家里设备的问题，还只是设想',
           '一位作者设想让家用路由器运行小模型，在家里回答设备问题。',
           '要是常开设备能在家处理这些问题，用起来可能更方便。功耗会影响这个想法能否落地。',
           '作者没有给出功耗测试或产品计划。',
           '路由器也能跑模型吗',
           '最后是个脑洞。家里的路由器能不能跑个小模型，帮我们回答设备问题？现在还没有功耗测试，也没看到产品计划。',
           '画一个标注“设想”的路由器示意图，不显示虚构产品或跑分。'),
}


def simulate(task):
    data = task['input']
    out = dict(request=task['nonce'])
    if task['action']=='caption':
        return dict(out,caption=' '.join(x['voice'] for x in data['scenes'])[:500])
    by_id = {x['id']:x for x in data['sources']}
    if not set(by_id).issubset({'R1','R2','R3','R4','R5'}):
        raise Invalid('静态示例只适用于演示库的虚构资料')
    if task['action']=='guide':
        guides=[]
        for ref, source in by_id.items():
            if ref=='R2':
                heading, intro, caution=source['title'],source['excerpt'],'手机端时间仍未公布。'
            else:
                heading,intro,_,caution=EXAMPLES[ref][:4]
                if ref=='R1':
                    heading='纸舟编辑器 2.0 可以离线听写中文'
                    intro='纸舟说，新版断网也能把中文语音转成文字。出门前，先看自己的设备是否支持。'
            guides.append(dict(id=ref,heading=heading,intro=intro,translation=source['excerpt'],check=caution))
        return dict(out,guides=guides)
    if task['action']=='analyze':
        _,summary,impact,limit,_,example,_=EXAMPLES[next(iter(by_id))]
        return dict(out,summary=summary,impact=impact,example=example,limit=limit,refs=list(by_id))
    if task['action'] == 'explain':
        blocks = []
        for ref in by_id:
            if ref not in EXAMPLES:
                continue
            heading, facts, why, caution, *_=EXAMPLES[ref]
            refs = [ref] + (['R2'] if ref == 'R1' and 'R2' in by_id else [])
            if ref == 'R1' and 'R2' not in refs:
                heading, facts = '纸舟推出离线听写', by_id[ref]['excerpt']
                why, caution = '外出时可以考虑离线输入。', '现有资料没有列出运行条件。'
            blocks.append(dict(heading=heading, facts=facts, why=why, caution=caution, refs=refs))
        if not blocks:
            raise Invalid('请先选择一条演示选题')
        summary = '。'.join(b['heading'] for b in blocks) + '。'
        return dict(out, summary=summary, blocks=blocks)
    if task['action'] == 'write':
        rows = []
        for block in data['blocks']:
            if block['refs'][0] not in EXAMPLES:
                raise Invalid('自定义解读请继续使用手动交给 AI 的方式')
            heading, voice, visual = EXAMPLES[block['refs'][0]][4:]
            ref = block['refs'][-1]
            if block.get('intuition'):
                voice += ' 我自己的看法是，' + block['intuition'][:125].rstrip('。') + '。'
            images = by_id[ref]['images']
            rows.append(dict(block=block['id'], ref=ref, heading=heading, voice=voice,
                             visual=visual, image=images[0]['id'] if images else ''))
        headline = rows[0]['heading'] + (f'，还有 {len(rows)-1} 条开发者快讯' if len(rows)>1 else '')
        return dict(out, title=headline, caption=' '.join(x['voice'] for x in rows)[:550], scenes=rows)
    changes = []
    for row in data['targets']:
        note = row['feedback']
        voice = row['voice']
        if note.startswith(('改成：','改为：')):
            voice = note[3:].strip().replace('\n',' ')
        elif any(s in note for s in ('短','精简','简洁')):
            voice = {'R1':'纸舟宣布支持离线中文听写。','R2':'首批只支持桌面版，离线前先下载语音包。',
                     'R3':'录音只有一分钟，多人对话还得再测。','R4':'换接口先跑十行，检查列名、顺序和空值。',
                     'R5':'路由器跑小模型还只是个设想。'}[row['ref']]
        else:
            raise Invalid('静态演示仅支持“短一点”或“改成：你的新口播”。自由改写可用手动 AI 方式。')
        changes.append(dict(id=row['id'], heading=row['heading'], voice=voice, visual=row['visual']))
    return dict(out, changes=changes)
