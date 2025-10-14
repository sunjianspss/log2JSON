# log2json

将纯文本日志转换为结构化JSON/NDJSON格式。支持键值对（key:value 或 key=value）、消息JSON解析、时间戳标准化（ISO8601 Z格式）、数字类型强制转换、未解析内容回退、输入编码自动检测及可选的CJK乱码修复功能。输入源支持标准输入、单个文件或包含`.txt`文件的目录；输出格式可选NDJSON或JSON数组。

## 安装

直接从源代码运行：

```bash
python -m log2json --help
```

## 使用说明

- 输入源：
  - `-`（标准输入）
  - `.txt`文件路径
  - 目录路径（递归读取所有`.txt`文件）
- 输出目标：
  - `-`（标准输出）
  - 文件路径
- 格式：`array`（默认）或`ndjson`
- 美化输出：`--pretty`
- 编码：`--encoding auto|utf-8|gb18030|gbk|...`（默认：`auto`）
- 乱码修复：`--fix-mojibake`

### 选项参数

- `-i, --input`       输入`.txt`文件路径、目录或`-`表示标准输入（默认）
- `-o, --output`      输出文件路径或`-`表示标准输出（默认）
- `-f, --format`      输出格式：`array`或`ndjson`（默认：`array`）
- `--pretty`          美化JSON输出（仅array模式）
- `--encoding`        输入文本编码。`auto`优先尝试UTF-8再尝试GB18030；可指定为`utf-8`、`gbk`、`gb18030`等
- `--fix-mojibake`    尝试修复字符串中的CJK乱码（启发式）
- `--version`         打印版本信息并退出

### 使用示例

- 从文件输出NDJSON到标准输出：

```bash
python -m log2json -i logs/app.txt -f ndjson
```

- 从标准输入转换为美化后的JSON数组文件：

```bash
# Windows PowerShell
Get-Content logs\app.txt | python -m log2json -i - -o out.json --pretty

# Bash
cat logs/app.txt | python -m log2json -i - -o out.json --pretty
```

- 从`.txt`文件目录输出NDJSON文件：

```bash
python -m log2json -i logs/ -o out.ndjson -f ndjson
```

- 显式指定输入编码：

```bash
python -m log2json -i logs/app.txt -o out.json --encoding gb18030
```

- 从标准输入流式处理时尝试修复CJK乱码：

```bash
type app.txt | python -m log2json -i - -f ndjson --fix-mojibake
```

- 显示版本信息：

```bash
python -m log2json --version
```

# 完整示例：
```bash
python -m log2json -i dev\tmp_e2e\123.log -o dev\tmp_e2e\out_123.json -f array --pretty --encoding auto --fix-mojibake
```

## 处理规则

- 每行输入将转换为一个JSON输出对象
- 通过`key:value`或`key=value`格式检测字段（支持ASCII字符`:`、`=`或全角`：`）
- 若`message`（或`msg`）内容类似JSON则进行解析，否则保留为字符串。若在`message`中发现嵌入式JSON，会将其提取到`message`字段，外围文本保存在`message_text`字段
- 时间戳类字段转为ISO8601 UTC格式（`Z`）。识别字段包括`ts`、`time`、`timestamp`、`datetime`、`date`、`logtime`、`event_time`、`eventTime`，以及以`_time`、`_ts`或`time_ms`结尾的字段名
- 通过字段名识别单位提示：`_ms`、`_us`、`_ns`或`millis`、`micros`、`nanos`等标记
- 数字形式的字符串转为`int`/`float`类型
- 未能解析的内容（或完全无法解析的行）保存在`unparsed`字段

## 注意事项

- JSON数组输出会缓存所有条目，NDJSON采用逐行流式处理
- 编码：默认`--encoding auto`会先尝试UTF-8（采样检测），文件处理失败时回退到GB18030。采用严格解码模式，必要时可通过`--encoding`覆盖。标准输入时会尝试重新配置为请求的编码
- 若存在UTF-8 BOM头将自动移除

## 开源协议

MIT