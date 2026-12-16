# 中文科技快报视频制作与逐句审片 · AI Briefing Desk Video Studio

[项目首页](../README.md) · [采编定稿格式](editorial-v1.md) · [两条虚构消息](examples/editorial-v1.json) · [视频分支代码](../video_studio/) · [采编与视频交接 #1](https://github.com/ntwy/ai-briefing-desk/issues/1)

**给想做中文 AI 新闻短视频的人。** 这个独立模块在 Windows 本机把两条虚构消息做成有中文配音、字幕和章节的 MP4。你能比较讲解和快讯两种节奏，切换横竖屏，逐句写意见。它也能单独检查采编端的 JSON 和已选截图。**正式稿只能检查，网页定稿不会触发制作。** 本次没有接入生产队列、模型 API 或发布平台。

**English.** An offline, Windows-first video prototype for Chinese AI and technology news. Verify Editorial v1 scripts and selected PNGs, or render two fixed fictional cuts with Chinese text to speech, animated diagrams, SRT captions, MP4 chapters and separate audio stems. A portable HTML review player supports line-level notes and both aspect ratios. Exported manuscripts cannot trigger rendering or publishing.

## 先看作者会怎样用

1. 打开生成的 `portable.html`。视频在按下播放前保持暂停。选「讲解版」先看出门前做什么，再看同样等十秒，时间可能花在两个不同的阶段。
2. 选「快讯版」听同两条消息的简版。两版的意见和播放位置分开记录。切换横竖屏保留同版位置和意见。
3. 点一句口播定位到对应画面，想听这一句才按「只播这句」。展开「查看分镜和用图依据」，核对画面在说明什么。两个样例都没有选用原图，图表、列车和听写界面均为虚构示意。
4. 按「保留」「要改」「删除」，再按一次可以撤销。比如在下载语音包那句写“让进度条多停一秒”。用「下一句待审」查遗漏，用「复看要改的」只看要修的句子。「删除」是剪辑意见，不会直接删文件。
5. 按「导出意见」。复制改稿清单给剪辑师或自己选用的 AI。清单只列有标记或文字意见的句子，包含版本、时间、原话。想下次接着看，就保存 JSON 文件或复制备份文本。重新打开同一份样片后，选择「导入意见」。时间、原文、顺序或版本不匹配会拒绝恢复。

页面在本机运行。没有账户、广告、推荐、连播或自动发送。**意见只保存在本页内存中，关闭前请确认备份已保存。** 改稿清单适合阅读，不用于恢复。检查后再决定是否把文字交给外部工具。这里的标注不会回写采编稿，也没有自动改片功能。

## 两个剪辑版本怎样取舍

| 版本 | 适合检查 | 内容边界 |
| --- | --- | --- |
| 讲解版 `story` | 先提生活中会遇到的问题，再演示一个动作或对照 | 独立编写的 16 句虚构讲解。两次请求各等十秒，8 + 2 和 2 + 8 只用于解释，画面标出「非实测」。 |
| 快讯版 `short` | 不加例子，检查短稿读音、字幕及信息密度 | 主线虚构样例第 7 期第 12 版，按原顺序分成 5 句。拼回每段时必须逐字等于 `voice`。不读网址、署名和画面指令。 |

在本次参考配置上，讲解版约 47 秒，快讯版约 15 秒。换声音后以实际音频长度为准。横屏为 1920 × 1080，竖屏为 1080 × 1920，均为 30 帧每秒。竖屏重新排图文。两条消息各有章节，改动一条不意味着另一条也要重写。

## 在 Windows 本机复现

下面的步骤供项目所有者及已获授权的维护者使用。切到包含本模块的分支，在仓库根目录操作。先按[主项目安装说明](../README.md)准备 Python 3.11 x64 和锁定的 Windows 依赖。下文假设已经激活该虚拟环境。只做定稿检查无需 FFmpeg、语音包或服务器。

### 1. 检查定稿

```powershell
python -m video_studio check docs/examples/editorial-v1.json
```

正常会看到第 7 期、第 12 版，2 条消息、2 个镜头、64 个口播字符、0 张截图。固定样例的指纹为 `aa74497dc4a9b4e9b1b4ff810077a737190b3bdfaaba7405147d01399af6d0cd`。

已有本人保存的本机文件时，可另行比较同一期两个版本。下面的文件名是占位示例。选图分别存入各版本的私有目录，以原始字节的 `<sha>.png` 命名。无图版可以省去图片目录参数。

```powershell
python -m video_studio check private/current.json --images private/current-png --previous private/older.json --previous-images private/older-png
```

只输出数量、版本、指纹和变动位置。位置从 1 算起，`unchanged` 表示原位保留，`moved` 表示内容相同但位置改变，`new_or_changed` 是新版要重看的部分，`old_unmatched` 是旧版未匹配部分。重复镜头只匹配一次。镜头未变也要看 `same_proof`，修改标题、配文或版本会改变整份定稿身份。

- 严格检查字段、日期、指纹、文字、来源网址格式、已选 PNG 原始字节和署名。来源网址仅做语法检查，不联网、不解析域名。文件内容不作为指令。
- 原图缺失、损坏、摘要不符或同图署名冲突时停止。没有选图不伪造证据。程序无法证明一张图能支持哪句话，仍由编辑判断。
- 离线文件不能感知后来的改稿或撤回。指纹用于比对，不能替代身份验证、作者同意或当前在线版本。

### 2. 只制作内置虚构样例

本机需要中文字体、[FFmpeg 与 ffprobe](https://ffmpeg.org/download.html)，编码器需要 libx264 和 AAC。默认使用 Windows SAPI 的中文 Huihui 语音。请使用尚不存在的输出目录，保留上一轮样片。弹出未安装语音的错误时，检查中文语音和 pywin32，或选用下方本地语音包。

```powershell
python -m video_studio demo --out outputs/demo-01 --portable --editing
```

只想先跑横屏可追加 `--wide-only`。重复演示可加 `--cache private/demo-voice-cache`，只复用同一声音和同一行文字的音频，读取时重新核对文件摘要和音频格式。缓存损坏请换新目录。演示命令不接受外部稿件、脚本、截图或网络地址。公开夹具改变时先更新双方的约定与测试，不能移除指纹检查。

### 3. 可选的离线中文配音

本次另一条验证路径采用 [Kokoro v1.1 中文语音](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) 和 [sherpa-onnx 本地推理](https://k2-fsa.github.io/sherpa/onnx/tts/pretrained_models/kokoro.html)。仅在单独的 Windows 3.11 x64 虚拟环境安装可选依赖。请自行核对所用模型、音色和字体的适用条件。代码、仓库和审片页面都不会下载模型。

1. 从 [sherpa-onnx 官方发布](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2) 获取对应模型包，放在 Git 忽略的私有目录。先比对压缩包 SHA-256，匹配后在本地解包。此版本摘要为 `b78e1ac42b852e839cceaafbe88f66806bf5860992d1d7b9a3f2ad1198427aed`。
2. `--kokoro` 指向直接含有 `model.onnx`、`voices.bin`、`tokens.txt` 和两份词典的目录。程序会分别校验五个文件。路径中不要使用英文逗号。
3. 用以下方式指定音色。换音色或换稿后重新听一遍读音，特别留意数字、多音字和英文产品名。

```powershell
python -m pip install --only-binary=:all: --require-hashes -r requirements-windows.lock -r video_studio/voice-windows.lock
python -m pip check
python -m video_studio demo --out outputs/demo-02 --kokoro private/kokoro-multi-lang-v1_1 --speaker 16 --cache private/demo-voice-cache --portable --editing
```

## 交给剪辑师的文件

| 生成文件 | 用途 |
| --- | --- |
| `index.html`、MP4、JPG | 解压后整套留在同一层，打开网页审片。单个 MP4 也可以直接打开。 |
| `portable.html` | 加 `--portable` 生成。已把预览音视频和封面放入单个文件，离线即可打开。 |
| `story.mp4`、`short.mp4` | 两版有旁白、背景音乐、中文字幕和章节的横屏文件。带 `-portrait` 的文件为竖屏。 |
| `*-clean.mp4`、`*-voice.wav`、`*-music.wav` | 加 `--editing` 生成两套横屏分轨素材。依次是无口播字幕的静音画面、干声、配乐与提示音。图内标题和图表仍属于画面。 |
| `story.srt`、`short.srt` | 与口播匹配的字幕轨，剪辑时从时间零点对齐同版底片与音轨。带字幕成片不用再叠一次。 |
| `timeline.json`、`checks.json`、`sha256.json` | 逐句帧数、音视频测量和文件摘要。识别出错时先保留原件，换输出目录重新生成。 |

混音采用 [FFmpeg loudnorm](https://ffmpeg.org/ffmpeg-filters.html#loudnorm) 两遍处理。项目目标约 −16 LUFS，编码后重测。允许范围为 −18 至 −14 LUFS，真峰值不高于 −1 dBTP。这是本样例的选择。画面、逐句字幕和章节共用 30 fps 时间轴，按真实配音样本计时。完整解码六个文件，检查时长、音轨、章节和峰值后才交付带分轨的双画幅整包。

## 维护与交接

```powershell
python -m unittest discover -s video_studio -t . -v
python -m unittest discover -s tests -q
python tools/check_public.py
```

- 定稿校验在 [editorial.py](../video_studio/editorial.py)。演示脚本在 [sample.py](../video_studio/sample.py)，画面调度在 [art.py](../video_studio/art.py)，语音和计时在 [speech.py](../video_studio/speech.py) 与 [timing.py](../video_studio/timing.py)，输出检查在 [encode.py](../video_studio/encode.py)，审片界面在 [review.html](../video_studio/review.html)。
- 测试用临时数据库、合成 PNG 和虚构口播。人工检查时，分别试横竖屏定位、标记、再审、导入损坏备份和恢复同版备份。配音、画面可读性和观众能否复述仍需人工评价。检查脚本不会替你作发布决定。
- 正式接入前，先在 [#1](https://github.com/ntwy/ai-briefing-desk/issues/1) 约定独立制作授权和失效处理。领取与交付都要重查版本和材料。只处理选中的内容，改动一镜只重做必要部分，重新计时和整体验收。生产接入与自动发布均未启用。
- 只把脱敏代码和说明放入公开仓库。保留原项目的许可状态。没有生产迁移，回退时停止使用此分支即可，原采编与旧工作站不依赖本模块。

### 本次分支变更

新增 Editorial v1 只读校验、改动位置比较、两版虚构样片、离线配音和原创图形、横竖屏输出、分轨素材、逐句审片及本机意见备份。本次不修改主线数据库、网页、服务配置或已有制作流程。
