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


def _parse_bracket_segment(content: str) -> Tuple[Dict[str, str], str]:
    # Parse inside [...] treating first separator as key/value delimiter
    s = content.strip()
    if not s:
        return {}, ""
    # Find first separator
    sep_idx = -1
    for idx, ch in enumerate(s):
        if ch in (":", "=", "："):
            sep_idx = idx
            break
    if sep_idx == -1:
        return {}, s
    key = s[:sep_idx].strip()
    val = s[sep_idx + 1 :].strip()
    if not _is_valid_key(key):
        return {}, s
    return {key: val}, ""


def _extract_key_values(line: str) -> Tuple[Dict[str, str], str]:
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
    return result, leftover_str.strip()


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
    raw_pairs, leftovers = _extract_key_values(line.rstrip("\n"))

    data: Dict[str, Any] = {}

    # First pass: apply special handling for message
    for key, raw_val in raw_pairs.items():
        if key.lower() in {"message", "msg"}:
            parsed = _maybe_parse_message_json(raw_val)
            data[key] = parsed
        else:
            data[key] = raw_val

    # Second pass: timestamps and numeric coercion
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
    if not raw_pairs and not unparsed:
        # Nothing parsed
        unparsed = line.strip()

    return ParseResult(data=data, unparsed=unparsed or None)


