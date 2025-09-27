from __future__ import annotations

from typing import Any, Dict, Iterable


def _cjk_ratio(s: str) -> float:
    if not s:
        return 0.0
    cjk = sum(1 for ch in s if '\u4e00' <= ch <= '\u9fff')
    return cjk / max(1, len(s))


def try_fix_mojibake(text: str) -> str:
    """Attempt to repair common CJK mojibake by assuming text was UTF-8 but decoded with a legacy codec.

    Strategy: encode current Unicode string with a candidate legacy codec to bytes, then decode as UTF-8.
    Accept the repair if it significantly increases the proportion of CJK characters.
    """
    original_score = _cjk_ratio(text)
    candidates = ["gbk", "gb18030", "big5", "cp950", "cp1252", "latin1"]
    best = text
    best_score = original_score
    for enc in candidates:
        try:
            data = text.encode(enc, errors="ignore")
            fixed = data.decode("utf-8", errors="ignore")
            fixed_score = _cjk_ratio(fixed)
            if fixed_score > best_score + 0.05:
                best, best_score = fixed, fixed_score
        except Exception:
            continue
    return best


def fix_strings(obj: Any) -> Any:
    if isinstance(obj, str):
        return try_fix_mojibake(obj)
    if isinstance(obj, list):
        return [fix_strings(x) for x in obj]
    if isinstance(obj, dict):
        return {k: fix_strings(v) for k, v in obj.items()}
    return obj


