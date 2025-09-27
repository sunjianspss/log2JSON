# log2json

Convert plain-text logs to structured JSON. Supports key:value and key=value pairs, message JSON parsing, timestamp normalization, numeric coercion, and unparsed fallback. Input can be stdin, a file, or a directory of .txt files; output can be NDJSON or a JSON array.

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

## Behavior

- Each input line becomes one JSON object in output.
- Fields are detected from `key:value` or `key=value` pairs.
- `message` (or `msg`) is parsed as JSON if it looks like JSON; otherwise kept as a string.
- Timestamp-like fields (e.g., `ts`, `time`, `timestamp`, `*_time`, `*_ts`) are converted to ISO8601 UTC (`Z`). Unit hints like `_ms`, `_us`, `_ns` are honored.
- Numeric-looking strings are converted to `int`/`float`.
- Unparseable remainder (or fully unparseable lines) are preserved in an `unparsed` field.

## Notes

- JSON array output collects all items in memory. NDJSON streams line-by-line.
- Input files are opened as UTF-8 with replacement for invalid bytes.

## License

MIT
