from __future__ import annotations

import argparse
import json
import sys

from infra.metadata.metadata import MetadataError, probe, scan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m infra.metadata")
    sub = parser.add_subparsers(dest="command", required=True)

    one = sub.add_parser("probe", help="读取单个图片或视频的元数据")
    one.add_argument("path")
    one.add_argument("--ffprobe", default="ffprobe")
    one.add_argument("--hash", action="store_true", help="计算 sha256")
    one.add_argument("--gps", action="store_true", help="输出图片 GPS")
    one.add_argument("--strict", action="store_true", help="元数据不可用时返回非 0")

    many = sub.add_parser("scan", help="批量扫描图片和视频")
    many.add_argument("paths", nargs="+")
    many.add_argument("--recursive", action="store_true")
    many.add_argument("--workers", type=int, default=4)
    many.add_argument("--ffprobe", default="ffprobe")
    many.add_argument("--hash", action="store_true")
    many.add_argument("--gps", action="store_true")
    many.add_argument("--jsonl", action="store_true", help="每个文件输出一行 JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "probe":
            data = probe(
                args.path,
                ffprobe=args.ffprobe,
                include_hash=args.hash,
                include_gps=args.gps,
                strict=args.strict,
            )
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0 if data.get("metadata_available", True) else 1

        items = scan(
            args.paths,
            recursive=args.recursive,
            workers=args.workers,
            ffprobe=args.ffprobe,
            include_hash=args.hash,
            include_gps=args.gps,
        )
        if args.jsonl:
            for item in items:
                print(json.dumps(item, ensure_ascii=False))
        else:
            print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0
    except MetadataError as exc:
        print(f"[metadata] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
