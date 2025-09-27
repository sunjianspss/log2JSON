from __future__ import annotations

import io
import json
import os
import sys
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, Optional


@contextmanager
def _open_output(path: str):
    if path == "-":
        yield sys.stdout
        return
    # Ensure parent dir exists
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yield f


def write_ndjson(objs: Iterable[Dict[str, Any]], output: str = "-") -> None:
    with _open_output(output) as f:
        for obj in objs:
            f.write(json.dumps(obj, ensure_ascii=False))
            f.write("\n")


def write_array(objs: Iterable[Dict[str, Any]], output: str = "-", pretty: bool = False) -> None:
    indent = 2 if pretty else None
    # Collect all in memory; suitable for moderate-sized inputs. Streaming array requires more complexity.
    data = list(objs)
    with _open_output(output) as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
        if indent:
            f.write("\n")


