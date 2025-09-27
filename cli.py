import argparse
import sys
from typing import Dict, Iterator, Optional

from . import __version__
from .input import iter_input_lines
from .parser import parse_line
from .output import write_array, write_ndjson
from .encoding_util import fix_strings


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="log2json",
        description="Convert plain-text logs to JSON/NDJSON.",
    )
    parser.add_argument(
        "-i",
        "--input",
        type=str,
        default="-",
        help="Input .txt file path, directory, or '-' for stdin (default).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default="-",
        help="Output .json file path or '-' for stdout (default).",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=["array", "ndjson"],
        default="array",
        help="Output format: JSON array or NDJSON.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output.",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="auto",
        help="Input text encoding. 'auto' (default) tries UTF-8 then GB18030; can set to 'utf-8', 'gbk', 'gb18030', etc.",
    )
    parser.add_argument(
        "--fix-mojibake",
        action="store_true",
        help="Attempt to repair CJK mojibake in strings (heuristic).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _iter_objects(input_spec: str, encoding: str, fix_mojibake: bool) -> Iterator[Dict]:
    for item in iter_input_lines(input_spec, encoding=encoding):
        result = parse_line(item.text)
        obj: Dict = {}
        obj.update(result.data)
        if result.unparsed:
            obj["unparsed"] = result.unparsed
        if fix_mojibake:
            obj = fix_strings(obj)  # type: ignore
        yield obj


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        objs = _iter_objects(args.input, args.encoding, args.fix_mojibake)
        if args.format == "ndjson":
            write_ndjson(objs, output=args.output)
        else:
            write_array(objs, output=args.output, pretty=args.pretty)
        return 0
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    except BrokenPipeError:
        # Common when piping to head; exit cleanly
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


