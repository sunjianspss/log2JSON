from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple


# Common timestamp-like field names
TIMESTAMP_FIELD_CANDIDATES = {
    "ts",
    "time",
    "timestamp",
    "datetime",
    "date",
    "logtime",
    "event_time",
    "eventTime",
}


@dataclass
class ParseResult:
    data: Dict[str, Any]
    unparsed: Optional[str] = None


def _to_iso8601(dt: datetime) -> str:
    dt_utc = dt.astimezone(timezone.utc)
    iso = dt_utc.isoformat()
    # Normalize +00:00 to Z
    if iso.endswith("+00:00"):
        iso = iso[:-6] + "Z"
    return iso


def _parse_epoch_maybe(value: float) -> Optional[datetime]:
    # Heuristics: if value is large, likely milliseconds or microseconds
    try:
        if value > 1e14:  # microseconds
            seconds = value / 1_000_000
        elif value > 1e12:  # milliseconds with extra digits
            seconds = value / 1_000
        elif value > 1e10:  # milliseconds
            seconds = value / 1_000
        elif value > 1e9:  # seconds (near current epoch)
            seconds = value
        elif value >= 0:
            # Could be seconds for old timestamps
            seconds = value
        else:
            return None
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except Exception:
        return None


def _try_parse_iso_datetime(value: str) -> Optional[datetime]:
    value = value.strip()
    # First, try Python's fromisoformat (handles many cases)
    try:
        # Handle trailing Z
        if value.endswith("Z") and "T" in value:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass

    # Try common datetime formats
    formats = [
        "%Y-%m-%d %H:%M:%S,%f",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%d/%b/%Y:%H:%M:%S %z",  # Apache
        "%Y-%m-%d",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(value, fmt)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None


def _coerce_number(value: str) -> Optional[int | float]:
    s = value.strip()
    if not s:
        return None
    # Integer
    if re.fullmatch(r"[-+]?\d+", s):
        try:
            return int(s)
        except Exception:
            return None
    # Float (including scientific notation)
    if re.fullmatch(r"[-+]?\d*\.\d+(e[-+]?\d+)?", s, flags=re.IGNORECASE) or re.fullmatch(
        r"[-+]?\d+e[-+]?\d+", s, flags=re.IGNORECASE
    ):
        try:
            return float(s)
        except Exception:
            return None
    return None


def _looks_like_json(s: str) -> bool:
    t = s.strip()
    return (t.startswith("{") and t.endswith("}")) or (t.startswith("[") and t.endswith("]"))


def _maybe_parse_message_json(value: str) -> Any:
    if not isinstance(value, str):
        return value
    if _looks_like_json(value):
        try:
            return json.loads(value)
        except Exception:
            return value
    return value


def _maybe_parse_bracket_keyed_value(value: str) -> Any:
    """Parse strings like "[Type: {...}]" into structured objects.

    If value is a string enclosed in square brackets and contains a colon (or full-width
    colon) separating a key token and a JSON-looking payload, convert to a dict of the form
    {Type: parsed_payload}. If payload isn't valid JSON, keep it as a string. If the string
    does not match the pattern, return the original value unchanged.
    """
    if not isinstance(value, str):
        return value
    s = value.strip()
    if not (len(s) >= 2 and s[0] == "[" and s[-1] == "]"):
        return value
    inner = s[1:-1].strip()
    if not inner:
        return value
    sep_idx = -1
    for i, ch in enumerate(inner):
        if ch in (":", "："):
            sep_idx = i
            break
    if sep_idx == -1:
        return value
    left = inner[:sep_idx].strip()
    right = inner[sep_idx + 1 :].strip()
    if not left:
        return value
    parsed_right: Any
    if _looks_like_json(right):
        try:
            parsed_right = json.loads(right)
        except Exception:
            parsed_right = right
    else:
        parsed_right = right
    return {left: parsed_right}


def _maybe_parse_colon_labeled_json(value: str) -> Any:
    """If a string contains a JSON payload and is immediately preceded by a 'Label:' pattern,
    convert it into {Label: <parsed_json>}.

    Supports ASCII ':' and full-width '：'. The label token is the contiguous sequence of
    letters/digits/underscore/CJK characters immediately before the separator.
    """
    if not isinstance(value, str):
        return value
    s = value.strip()
    extracted = _extract_json_with_span(s)
    if extracted is None:
        return value
    obj, start, _end = extracted
    # Find the nearest separator before the JSON start
    pre = s[:start]
    if not pre:
        return value
    # find last occurrence of ':' or '：'
    pos_ascii = pre.rfind(":")
    pos_full = pre.rfind("：")
    sep_pos = max(pos_ascii, pos_full)
    if sep_pos == -1:
        return value
    # Walk left to get a token label
    j = sep_pos - 1
    # Skip whitespace
    while j >= 0 and pre[j].isspace():
        j -= 1
    if j < 0:
        return value
    # Collect label characters (alnum, underscore, CJK)
    def _is_label_char(ch: str) -> bool:
        return ch.isalnum() or ch == "_" or ("\u4e00" <= ch <= "\u9fff")

    i = j
    while i >= 0 and _is_label_char(pre[i]):
        i -= 1
    label = pre[i + 1 : j + 1].strip()
    if not label:
        return value
    # Build result
    return {label: obj}


def _is_timestamp_field(name: str) -> bool:
    lowered = name.lower()
    if lowered in TIMESTAMP_FIELD_CANDIDATES:
        return True
    if lowered.endswith("_ts") or lowered.endswith("_time") or lowered.endswith("time_ms"):
        return True
    return False


def _coerce_timestamp(value: Any, field_name: Optional[str] = None) -> Optional[str]:
    # Numeric epoch values
    if isinstance(value, (int, float)):
        v = float(value)
        # Field-name hints for units
        unit_hint = None
        if field_name:
            fn = field_name.lower()
            if fn.endswith("_ms") or "millis" in fn or fn.endswith("ms"):
                unit_hint = "ms"
            elif fn.endswith("_us") or "micros" in fn or fn.endswith("us"):
                unit_hint = "us"
            elif fn.endswith("_ns") or "nanos" in fn or fn.endswith("ns"):
                unit_hint = "ns"

        if unit_hint == "ms":
            dt = datetime.fromtimestamp(v / 1000.0, tz=timezone.utc)
        elif unit_hint == "us":
            dt = datetime.fromtimestamp(v / 1_000_000.0, tz=timezone.utc)
        elif unit_hint == "ns":
            dt = datetime.fromtimestamp(v / 1_000_000_000.0, tz=timezone.utc)
        else:
            dt = _parse_epoch_maybe(v)
        return _to_iso8601(dt) if dt else None
    # String values: try number, then parse
    if isinstance(value, str):
        num = _coerce_number(value)
        if isinstance(num, (int, float)):
            # Use field-name unit hints if available
            if field_name:
                iso = _coerce_timestamp(float(num), field_name)
                if iso:
                    return iso
            dt = _parse_epoch_maybe(float(num))
            if dt:
                return _to_iso8601(dt)
        dt = _try_parse_iso_datetime(value)
        if dt:
            return _to_iso8601(dt)
    return None


def _read_quoted(s: str, i: int) -> Tuple[str, int]:
    quote = s[i]
    i += 1
    start = i
    escaped = False
    buf: List[str] = []
    while i < len(s):
        ch = s[i]
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == quote:
            return ("".join(buf), i + 1)
        else:
            buf.append(ch)
        i += 1
    # Unterminated; return what we have
    return ("".join(buf), i)


def _read_balanced(s: str, i: int) -> Tuple[str, int]:
    # s[i] is either { or [
    start_brace = s[i]
    i += 1
    stack: List[str] = [start_brace]
    buf: List[str] = [start_brace]
    in_string: Optional[str] = None
    escaped = False
    pairs = {"{": "}", "[": "]"}
    while i < len(s):
        ch = s[i]
        buf.append(ch)
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
        else:
            if ch in ('"', "'"):
                in_string = ch
            elif ch in "[{":
                stack.append(ch)
            elif ch in "]}":
                if not stack:
                    break
                open_brace = stack.pop()
                if pairs[open_brace] != ch:
                    # Mismatched; continue but do not pop
                    stack.append(open_brace)
                if not stack:
                    return ("".join(buf), i + 1)
        i += 1
    return ("".join(buf), i)


def _is_key_char(ch: str) -> bool:
    return ch.isalnum() or ch in "._-"


def _is_valid_key(name: str) -> bool:
    if not name:
        return False
    # Require first char to be alpha or underscore to avoid numeric keys like "18"
    first = name[0]
    if not (first.isalpha() or first == "_"):
        return False
    # Must contain at least one alpha somewhere
    return any(c.isalpha() for c in name)


def _normalize_key(name: str) -> str:
    """Normalize raw key tokens by stripping leading marker characters.

    Designed to handle prefixes like '$$key' or '@@key' by removing leading
    '$' and '@'.
    """
    return name.lstrip("$").lstrip("@").strip()


def _extract_key_values_with_prefix(line: str, prefix: str = "$$") -> Tuple[Dict[str, str], str]:
    """Parse lines composed of repeated prefix-delimited key/value segments.

    Example: "$$k1=v1 $$k2=v2 with spaces $$k3=[x]"

    Within each segment, only the FIRST occurrence of one of the separators
    ':', '=', '：' is treated as the key/value delimiter. The value then spans
    to the next segment prefix or the end of the line (after trimming ends).
    """
    result: Dict[str, str] = {}
    leftovers: List[str] = []

    parts = line.split(prefix)
    for part in parts:
        s = part.strip()
        if not s:
            continue
        # find first separator
        sep_idx = -1
        for i, ch in enumerate(s):
            if ch in (":", "=", "："):
                sep_idx = i
                break
        if sep_idx == -1:
            leftovers.append(s)
            continue

        raw_key = s[:sep_idx].strip()
        key = _normalize_key(raw_key)
        val = s[sep_idx + 1 :].strip()

        if not _is_valid_key(key):
            leftovers.append(s)
            continue

        result[key] = val

    leftover_str = " ".join(x for x in leftovers if x)
    if result:
        return result, leftover_str
    leftover_str = " ".join(x.strip() for x in leftovers if x.strip())
    if leftover_str:
        return result, leftover_str
    stripped = line.strip()
    return result, stripped if stripped else ""


def _extract_key_values_with_scanned_prefixes(line: str, prefixes: List[str]) -> Tuple[Dict[str, str], str]:
    """Boundary-aware extraction for lines that may use multiple prefixes like '@@' or '$'.

    Detection is conservative to avoid splitting inside values (e.g., SQL '@@IDENTITY').
    A prefix occurrence qualifies as a segment start only if:
      - it's at the beginning of the line or preceded by whitespace, and
      - immediately followed by a valid key (first char alpha or underscore), and
      - that key is immediately followed by a key/value separator (':', '=', '：') without
        intervening whitespace.

    Values then span until the next qualified segment or line end.
    """
    if not prefixes:
        return {}, ""

    # Prefer longer prefixes first (e.g., '$$' before '$') when matching
    prefixes_sorted = sorted(prefixes, key=len, reverse=True)

    n = len(line)
    starts: List[Tuple[int, str]] = []
    i = 0
    while i < n:
        matched = False
        for p in prefixes_sorted:
            plen = len(p)
            if i + plen > n:
                continue
            if not line.startswith(p, i):
                continue
            # Boundary: start of line or whitespace before
            if not (i == 0 or line[i - 1].isspace()):
                continue
            j = i + plen
            # Read key token
            if j >= n:
                continue
            # First char must be alpha or underscore (valid key start)
            first = line[j]
            if not (first.isalpha() or first == "_"):
                continue
            k = j + 1
            while k < n and _is_key_char(line[k]):
                k += 1
            # Immediate separator required to avoid false positives (no spaces)
            if k < n and line[k] in (":", "=", "："):
                starts.append((i, p))
                i = i + plen  # advance past prefix to avoid re-matching at same place
                matched = True
                break
        if not matched:
            i += 1

    if not starts:
        return {}, ""

    # Build segments between starts
    result: Dict[str, str] = {}
    leftovers: List[str] = []

    # Any leading text before the first segment is leftover
    if starts[0][0] > 0:
        lead = line[: starts[0][0]].strip()
        if lead:
            leftovers.append(lead)

    for idx, (pos, pfx) in enumerate(starts):
        seg_start = pos + len(pfx)
        seg_end = starts[idx + 1][0] if idx + 1 < len(starts) else n
        s = line[seg_start:seg_end].strip()
        if not s:
            continue
        # Find first separator
        sep_idx = -1
        for m, ch in enumerate(s):
            if ch in (":", "=", "："):
                sep_idx = m
                break
        if sep_idx == -1:
            leftovers.append(s)
            continue
        raw_key = s[:sep_idx].strip()
        key = _normalize_key(raw_key)
        val = s[sep_idx + 1 :].strip()
        if not _is_valid_key(key):
            leftovers.append(s)
            continue
        result[key] = val

    leftover_str = " ".join(x for x in leftovers if x)
    return result, leftover_str


def _parse_bracket_segment(content: str) -> Tuple[Dict[str, str], str]:
    # Parse inside [...] treating first separator as key/value delimiter
    placeholder = f"[{content}]"
    s = content.strip()
    if not s:
        return {}, placeholder
    # Find first separator
    sep_idx = -1
    for idx, ch in enumerate(s):
        if ch in (":", "=", "："):
            sep_idx = idx
            break
    if sep_idx == -1:
        return {}, placeholder
    key = _normalize_key(s[:sep_idx].strip())
    val = s[sep_idx + 1 :].strip()
    if not _is_valid_key(key):
        return {}, placeholder
    return {key: val}, ""


def _extract_key_values(line: str) -> Tuple[Dict[str, str], str]:
    # Detect and parse prefix-segmented styles first: '$$', '@@', '$'
    # Try boundary-aware multi-prefix scanner; if it yields nothing but we have '$$'
    # keep backward-compat with the simpler splitter for '$$'.
    if ("$$" in line) or ("@@" in line) or ("$" in line):
        scanned_pairs, scanned_left = _extract_key_values_with_scanned_prefixes(line, prefixes=["$$", "@@", "$"])
        if scanned_pairs:
            return scanned_pairs, scanned_left
        if "$$" in line:
            return _extract_key_values_with_prefix(line, prefix="$$")

    i = 0
    n = len(line)
    result: Dict[str, str] = {}
    leftovers: List[str] = []

    while i < n:
        # Skip whitespace and common separators like '|'
        while i < n and (line[i].isspace() or line[i] == "|"):
            i += 1
        if i >= n:
            break

        # Bracketed segment: [ ... ]
        if line[i] == "[":
            seg, jnext = _read_balanced(line, i)
            if not seg.endswith("]"):
                leftovers.append(line[i:])
                break
            content = seg[1:-1]
            seg_pairs, seg_left = _parse_bracket_segment(content)
            for k, v in seg_pairs.items():
                result[k] = v
            if seg_left:
                leftovers.append(seg_left)
            i = jnext
            continue

        # Regular key outside brackets
        key_start = i
        # Read key
        while i < n and _is_key_char(line[i]):
            i += 1
        key = line[key_start:i]
        if not key or not _is_valid_key(key):
            # Not a valid key, consume token as leftover
            j = i
            while j < n and not line[j].isspace():
                j += 1
            leftovers.append(line[key_start:j])
            i = j
            continue

        # Separator
        if i < n and line[i] in (":", "=", "："):
            i += 1
        else:
            leftovers.append(key)
            continue

        # Skip whitespace before value
        while i < n and line[i].isspace():
            i += 1
        if i >= n:
            result[key] = ""
            break

        # Read value token (outside brackets): quoted, json, or until whitespace
        ch = line[i]
        if ch in ('"', "'"):
            value, i = _read_quoted(line, i)
        elif ch in "[{":
            value, i = _read_balanced(line, i)
        else:
            j = i
            while j < n and not line[j].isspace():
                j += 1
            value = line[i:j]
            i = j
        result[key] = value

    leftover_str = " ".join(x for x in leftovers if x)
    return result, leftover_str


def _extract_json_with_span(s: str) -> Optional[Tuple[Any, int, int]]:
    if not isinstance(s, str):
        return None
    # Find first balanced JSON object/array substring
    start = -1
    for idx, ch in enumerate(s):
        if ch in "{[":
            start = idx
            break
    if start == -1:
        return None
    sub, end = _read_balanced(s, start)
    try:
        obj = json.loads(sub)
        return (obj, start, end)
    except Exception:
        return None


def parse_line(line: str) -> ParseResult:
    """Parse a single log line into a JSON-serializable dict.

    - Extract key:value (and key=value) pairs.
    - Attempt JSON parsing for 'message' field.
    - Coerce numeric fields to int/float.
    - Convert timestamp-like fields to ISO8601 in UTC.
    - If nothing is parsed or extra text remains, store it in 'unparsed'.
    """
    stripped_line = line.rstrip("\n")
    raw_pairs, leftovers = _extract_key_values(stripped_line)

    data: Dict[str, Any] = {}

    # First pass: apply special handling for message
    for key, raw_val in raw_pairs.items():
        if key.lower() in {"message", "msg"}:
            parsed = _maybe_parse_message_json(raw_val)
            data[key] = parsed
        else:
            data[key] = raw_val

    # Second pass (A): normalize bracket-keyed values like "[Type: {...}]"
    for key, value in list(data.items()):
        if isinstance(value, str):
            converted = _maybe_parse_bracket_keyed_value(value)
            if converted is not value:
                data[key] = converted
    # Second pass (A2): normalize colon-labeled JSON like "HttpResponse:{...}"
    for key, value in list(data.items()):
        if isinstance(value, str):
            converted = _maybe_parse_colon_labeled_json(value)
            if converted is not value:
                data[key] = converted

    # Second pass (B): timestamps and numeric coercion
    for key, value in list(data.items()):
        # Skip if this is message and already parsed as object/array
        if key.lower() in {"message", "msg"}:
            # Keep string or parsed JSON; do not coerce numerically
            if isinstance(value, str):
                # Still try timestamp only if field name implies it (unlikely for message)
                if _is_timestamp_field(key):
                    iso = _coerce_timestamp(value)
                    if iso:
                        data[key] = iso
            continue

        # Timestamps
        if _is_timestamp_field(key):
            iso = _coerce_timestamp(value, key)
            if iso:
                data[key] = iso
                continue

        # Numeric coercion for other fields (only if value is str)
        if isinstance(value, str):
            num = _coerce_number(value)
            if num is not None:
                data[key] = num

    # Post-process message to extract embedded JSON if present and normalize
    for mkey in ("message", "msg"):
        if mkey in data and isinstance(data[mkey], str):
            s = data[mkey]
            extracted = _extract_json_with_span(s)
            if extracted is not None:
                obj, start, end = extracted
                prefix = s[:start].strip()
                suffix = s[end:].strip()
                data[mkey] = obj
                if prefix or suffix:
                    extra = (prefix + (" " if prefix and suffix else "") + suffix).strip()
                    if extra:
                        data[mkey + "_text"] = extra

    # Handle leftovers / completely unparsed lines
    unparsed: Optional[str] = None
    if leftovers:
        unparsed = leftovers
    if not raw_pairs:
        if unparsed:
            pass
        else:
            unparsed = stripped_line

    return ParseResult(data=data, unparsed=unparsed or None)


