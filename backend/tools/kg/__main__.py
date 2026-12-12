"""``python -m tools.kg {split|convert}``(在 backend/ 執行)。"""

import argparse
import json
import sys
from pathlib import Path

from .convert import convert_graph
from .sources import ToolError, load_names, read_source, resolve_names
from .split_rule import DEFAULT_LIMIT, header, normalize_newlines, split_text


def _cmd_split(args: argparse.Namespace) -> int:
    names = load_names(args.names)
    resolved = resolve_names(args.sources, names)
    outputs: dict[str, bytes] = {}
    lines: list[str] = []
    for short, path in resolved.items():
        text, _ = read_source(path)
        segs = split_text(text, args.limit)
        for seg in segs:
            body = header(args.title, short, seg.index, len(segs)) + normalize_newlines(seg.text)
            # kg-split.py 以文字模式 write_text,在 Windows 把每個 \n 寫成 \r\n;這裡固定寫 CRLF
            outputs[f"{short}-{seg.index:02d}.txt"] = body.replace("\n", "\r\n").encode("utf-8")
        lines.append(f"{short} {len(normalize_newlines(text))} chars -> {len(segs)} parts")
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in outputs.items():
        (args.out / name).write_bytes(data)
    print("\n".join(lines))
    return 0


def _cmd_convert(args: argparse.Namespace) -> int:
    names = load_names(args.names)
    try:
        graph = json.loads(args.graph.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"讀不了 graph.json:{exc}") from exc
    if not isinstance(graph, dict):
        raise ToolError("graph.json 頂層必須是物件")
    doc, summary = convert_graph(
        graph, args.sources, names, limit=args.limit, title=args.title
    )
    data = json.dumps(doc, ensure_ascii=False, indent=None).encode("utf-8")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(f"{summary.line()};輸出 {len(data)} 位元組")
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m tools.kg")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("split", help="把原檔切成小檔")
    s.add_argument("--sources", type=Path, required=True)
    s.add_argument("--names", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    s.set_defaults(func=_cmd_split)

    c = sub.add_parser("convert", help="graph.json 轉成概念圖檔")
    c.add_argument("--graph", type=Path, required=True)
    c.add_argument("--sources", type=Path, required=True)
    c.add_argument("--names", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    c.add_argument("--title", default=None)
    c.set_defaults(func=_cmd_convert)
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        code: int = args.func(args)
    except ToolError as exc:
        print(f"錯誤:{exc}", file=sys.stderr)
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main())
