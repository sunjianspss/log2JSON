from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Generator, Iterable, Iterator, Optional


def _normalize_encoding_name(name: str) -> str:
    if name.lower() in {"gbk", "cp936"}:
        return "gb18030"
    return name


def _detect_file_encoding(path: str) -> str:
    # Heuristic: try utf-8 strict on first 64KB; fallback to gb18030
    try:
        with open(path, "rb") as fb:
            head = fb.read(65536)
        head.decode("utf-8")
        return "utf-8"
    except Exception:
        return "gb18030"


@dataclass
class InputLine:
    text: str
    source: str
    line_number: int


def _iter_stdin(encoding: str) -> Iterator[InputLine]:
    if encoding and encoding != "auto":
        try:
            sys.stdin.reconfigure(encoding=_normalize_encoding_name(encoding), errors="strict")
        except Exception:
            # Fall back to current stdin encoding
            pass
    line_no = 0
    for line_no, line in enumerate(sys.stdin, start=1):
        yield InputLine(text=line.rstrip("\n").lstrip("\ufeff"), source="-", line_number=line_no)


def _iter_file(path: str, encoding: str) -> Iterator[InputLine]:
    enc = _normalize_encoding_name(encoding)
    if enc == "auto":
        enc = _detect_file_encoding(path)
    line_no = 0
    with open(path, "r", encoding=enc, errors="strict") as f:
        for line_no, line in enumerate(f, start=1):
            yield InputLine(text=line.rstrip("\n").lstrip("\ufeff"), source=path, line_number=line_no)


def _iter_dir(path: str, encoding: str) -> Iterator[InputLine]:
    for root, _dirs, files in os.walk(path):
        for name in sorted(files):
            if not name.lower().endswith(".txt"):
                continue
            fp = os.path.join(root, name)
            yield from _iter_file(fp, encoding)


def iter_input_lines(spec: str, encoding: str = "auto") -> Iterator[InputLine]:
    """Yield `InputLine` from input spec.

    spec "-" -> stdin
    spec file.txt -> lines from file
    spec dir/ -> lines from all .txt files recursively
    """
    if spec == "-":
        yield from _iter_stdin(encoding)
        return

    if os.path.isdir(spec):
        yield from _iter_dir(spec, encoding)
        return

    if os.path.isfile(spec):
        yield from _iter_file(spec, encoding)
        return

    raise FileNotFoundError(f"Input path not found: {spec}")


