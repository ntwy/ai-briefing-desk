"""Offline commands. Only the named, pinned demonstrations can render."""
import argparse
import json
from pathlib import Path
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
    args = parser.parse_args(argv)
    try:
        if args.previous_images is not None and args.previous is None:
            raise Invalid("请同时指定 --previous")
        proof = load(args.file, args.images)
        data = describe(proof)
        if args.previous is not None:
            data["comparison"] = changed(load(args.previous, args.previous_images), proof)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except Invalid as error:
        print(f"已停止。{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
