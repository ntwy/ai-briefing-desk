"""Offline commands. Only the named, pinned demonstrations can render."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from .editorial import Invalid, changed, describe, load


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m video_studio",
                                     description="核对采编定稿。读取文件不触发音视频制作。")
    sub = parser.add_subparsers(dest="mode", required=True)
    check = sub.add_parser("check", help="离线检查导出文件和所选原图")
    check.add_argument("file", type=Path)
    check.add_argument("--images", type=Path, help="只读取文件名为摘要加 .png 的本机原图")
    check.add_argument("--previous", type=Path, help="同一稿件的另一份定稿，用于比较镜头")
    check.add_argument("--previous-images", type=Path)
    demo = sub.add_parser("demo", help="只制作内置的两版虚构演示，不读正式稿")
    demo.add_argument("--out", type=Path, required=True, help="一个新的本机目录")
    demo.add_argument("--kokoro", type=Path, help="可选的本机 Kokoro v1.1 模型目录")
    demo.add_argument("--speaker", type=int, default=16, help="可选模型的音色编号")
    demo.add_argument("--cache", type=Path, help="可选的本机演示语音缓存目录")
    demo.add_argument("--wide-only", action="store_true", help="仅生成横屏版本")
    demo.add_argument("--editing", action="store_true", help="附横屏纯画面和独立音轨")
    demo.add_argument("--portable", action="store_true", help="额外生成可单独打开的审片 HTML")
    args = parser.parse_args(argv)
    try:
        if args.mode == "demo":
            from .demo import build
            result = build(args.out, kokoro=args.kokoro, speaker=args.speaker, cache=args.cache,
                           portrait=not args.wide_only, editing=args.editing, portable=args.portable)
            print(f"已核对 {len(result)} 个演示视频。打开目标目录里的 index.html 审片。")
            return 0
        if args.previous_images is not None and args.previous is None:
            raise Invalid("请同时指定 --previous")
        proof = load(args.file, args.images)
        data = describe(proof)
        if args.previous is not None:
            data["comparison"] = changed(load(args.previous, args.previous_images), proof)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except (Invalid, OSError, subprocess.SubprocessError) as error:
        print(f"已停止。{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
