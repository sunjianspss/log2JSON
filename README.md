# log2json

Convert plain-text logs to structured JSON/NDJSON. Supports key:value and key=value pairs, message JSON parsing, timestamp normalization (ISO8601 Z), numeric coercion, unparsed fallback, input encoding auto-detection, and optional CJK mojibake repair. Input can be stdin, a file, or a directory of `.txt` files; output can be NDJSON or a JSON array.


## Install

Run directly from source:

```bash
python -m log2json --help
```

## Usage

- Input:
  - `-` (stdin)
  - path to `.txt` file
  - directory path (recursively reads all `.txt` files)
- Output:
  - `-` (stdout)
  - file path
- Formats: `array` (default) or `ndjson`
- Pretty printing: `--pretty`
- Encoding: `--encoding auto|utf-8|gb18030|gbk|...` (default: `auto`)
- Mojibake repair: `--fix-mojibake`

### Options

- `-i, --input`       Input `.txt` file path, directory, or `-` for stdin (default)
- `-o, --output`      Output file path or `-` for stdout (default)
- `-f, --format`      Output format: `array` or `ndjson` (default: `array`)
- `--pretty`          Pretty-print JSON output (array mode)
- `--encoding`        Input text encoding. `auto` tries UTF-8 then GB18030; can set to `utf-8`, `gbk`, `gb18030`, etc.
- `--fix-mojibake`    Attempt to repair CJK mojibake in strings (heuristic)
- `--version`         Print version and exit

### Examples

- From a file to NDJSON on stdout:

```bash
python -m log2json -i logs/app.txt -f ndjson
```

- From stdin to a pretty JSON array file:

```bash
# Windows PowerShell
Get-Content logs\app.txt | python -m log2json -i - -o out.json --pretty

# Bash
cat logs/app.txt | python -m log2json -i - -o out.json --pretty
```

- From a directory of `.txt` files to NDJSON file:

```bash
python -m log2json -i logs/ -o out.ndjson -f ndjson
```

- Specify input encoding explicitly:

```bash
python -m log2json -i logs/app.txt -o out.json --encoding gb18030
```

- Attempt to repair CJK mojibake while streaming from stdin:

```bash
type app.txt | python -m log2json -i - -f ndjson --fix-mojibake
```

- Show version:

```bash
python -m log2json --version
```

## Behavior

- Each input line becomes one JSON object in output.
- Fields are detected from `key:value` or `key=value` pairs (ASCII `:`, `=`, or full-width `：`).
- `message` (or `msg`) is parsed as JSON if it looks like JSON; otherwise kept as a string. If embedded JSON is detected inside `message`, it is extracted to `message` and surrounding text is kept in `message_text`.
- Timestamp-like fields are converted to ISO8601 UTC (`Z`). Candidates include `ts`, `time`, `timestamp`, `datetime`, `date`, `logtime`, `event_time`, `eventTime`, and names ending with `_time`, `_ts`, or `time_ms`.
- Unit hints are honored via field names: `_ms`, `_us`, `_ns`, or tokens like `millis`, `micros`, `nanos`.
- Numeric-looking strings are converted to `int`/`float`.
- Unparseable remainder (or fully unparseable lines) are preserved in an `unparsed` field.

## Notes

- JSON array output collects all items in memory. NDJSON streams line-by-line.
- Encoding: by default `--encoding auto` attempts UTF-8 first (on a sample), then falls back to GB18030 for files. Decoding is strict; override with `--encoding` if needed. For stdin, the tool attempts to reconfigure to the requested encoding.
- A leading UTF-8 BOM is removed if present.

## License

MIT
