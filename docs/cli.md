# PaperDock CLI 使用手册

适用版本 `0.1.1`，扫描引擎 `portable-1.2`。首次安装看 [README](../README.md)。文件处理命令可独立运行，无需启动工作台。`serve` 单独负责启动工作台。

## 1. 从内置样张开始

在包含 `requirements.txt` 的源码根目录打开终端，先激活本目录的虚拟环境。下文的 `python` 均指此环境的解释器。

```sh
# macOS 或 Linux，使用 sh、bash 或 zsh
. .venv/bin/activate
```

```bat
:: Windows 命令提示符
.venv\Scripts\activate.bat
```

不激活也可以，把每行的 `python` 换成 `.venv/bin/python` 或 Windows 的 `.venv\Scripts\python.exe`。仅安装 wheel 的用户可在安装它的环境中使用 `paperdock` 代替 `python -m paperdock`，需自备输入或使用源码包里的样张。

### 可顺序复制的自测

以下用两张虚构样张，拼版时刻意复用同一张卡来验证两个位置。用真实材料时请分别传入人像面和国徽面。第一次运行前确认 `output/demo` 未被占用。再次执行请换一个新的目录名。

```sh
python -m paperdock --version
python -m paperdock scan paperdock/web/certificate.jpg -o output/demo/certificate.pdf
python -m paperdock compress paperdock/web/card.jpg --max-kb 150 -o output/demo/card.jpg
python -m paperdock merge paperdock/web/card.jpg paperdock/web/card.jpg -o output/demo/sides.pdf --out-jpg output/demo/sides.jpg
python -m paperdock pack output/demo/certificate.pdf output/demo/card.jpg output/demo/sides.pdf --name example -o output/demo
python -m paperdock extract output/demo/example.zip -o output/demo/extracted
python -m paperdock bundle --name combined -o output/demo --scan paperdock/web/certificate.jpg --compress paperdock/web/card.jpg --card paperdock/web/card.jpg paperdock/web/card.jpg --include output/demo/sides.pdf
```

预期 `certificate.pdf` 为单页，旁边有 JPG 和 JSON。`card.jpg` 不超过 150,000 字节。`sides.pdf` 为单页 A4 竖版。`example.zip` 含 3 件，解包后会保留 PDF 并可能多出嵌入图。`combined.zip` 含 `certificate.pdf`、`card.jpg`、`身份证.pdf` 和原样加入的 `sides.pdf`。这些操作只验证处理流程。

## 2. 参数和结果约定

- `python -m paperdock --help` 查看总览，`python -m paperdock scan --help` 查看指定命令，可换成下文任一命令。`--version` 显示产品版本，`scan --version` 显示扫描引擎版本。`-o` 等同 `--out`。路径带空格时用双引号。
- 相对路径以**执行命令时的工作目录**为准。输出自动创建父目录，避免输入与输出目录相同。指定单个目标文件或同名 ZIP 已存在时拒绝覆盖。目录输出时，扫描、压缩和提取会尝试给重名结果编号。
- `scan`、`compress`、`extract` 和 `pack` 可传多文件或目录，递归选择支持的文件，忽略隐藏路径、临时文件和目录中的符号链接文件。显式传入不支持的文件可能报错。务必核对实际处理数。`pack` 传目录会把符合条件的下级材料一起打包。
- 扫描和压缩仅支持静态图片，最多 5200 万像素，长边最多 16,000 像素。扫描还要求短边至少 8 像素，长短边比不超过 12。CLI 无网页单张 50 MiB 的传输限制。大批材料按可用内存分批。

| 情况 | 退出码与输出 |
| --- | --- |
| 文件处理成功 | `0`。`scan` 每个成功项在 stdout 输出一行 JSON，其他五条文件命令输出一个 JSON 对象 |
| 参数缺失、类型错误或不合法的枚举 | 通常 `2`，帮助和错误在 stderr，stdout 可能为空 |
| `scan` 计划或单项处理失败 | `2`，stderr 有原因。批次中成功项仍可能已写入并打印 JSON |
| 其他五条文件命令的业务错误 | `1`，通常有 `tool`、`error`、`failures`，压缩逐项错误见 `results[].error` |
| 服务、版本或帮助 | 普通文本。`serve` 打印本机地址并持续运行，正常停止为 `0` |

任何非零码都要保留诊断，勿把已存在的文件当成本批成功。应用 `warnings` 与 OpenCV 可能输出的 stderr 日志要分开处理。退出码为零仍可能有质量警告。除 `scan` 的报告外，命令不会自动把 stdout 另存为 JSON。

## 3. scan · 复印件扫描

```text
python -m paperdock scan INPUT... [-o OUT] [--report REPORT] [--mode color|bw] [--paper a4|raw] [--enhance 0|1|2|3|4]
```

| 参数 | 规则 |
| --- | --- |
| `INPUT...` | JPG、JPEG、PNG。按解析后的路径去重，多张照片分别生成单页 PDF |
| `-o` | 默认 `output`。多文件或目录输入必须用目录。单张可指定 `.jpg`、`.jpeg`、`.png` 或 `.pdf` |
| `--report` | 省略时 JSON 与 JPG 同目录同主名。单文件输入指定 `.json` 文件，多文件或目录输入指定报告目录 |
| `--mode` | 默认 `color` 彩色。`bw` 为增强灰度，会丢失颜色，适合无彩色标记的材料 |
| `--paper` | 默认 `a4`，横竖自适应，等比居中，最小边距约 10 mm。`raw` 按输出像素和 300 DPI 换算页面，无额外页边距。只影响 PDF 版式 |
| `--enhance` | 默认 `2`。`0` 关闭增强，`1` 轻度，`2` 标准，`3` 较强，`4` 强力。只改变亮度、颜色和清晰度，不改变边界、透视、方向、圆角和主体结构 |

```sh
python -m paperdock scan "毕业证.jpg" -o "output/毕业证.pdf" --report "output/检查.json"
python -m paperdock scan raw/ -o output/scans --report output/reports
python -m paperdock scan "表格.png" -o "output/表格.png" --mode bw --paper raw --enhance 1
```

第一条同时产生 `毕业证.jpg`、`毕业证.pdf`、`检查.json`。目录输出用 `原名-通用扫描`，重名追加 `-2` 等。确认透明圆角时自动额外输出 PNG。**显式指定 `.png` 即使没有圆角也会写 PNG**，透明与否看 `checks.transparent_corners`。同组文件名冲突也可能使整次任务在处理前退出。JPG 为白底，PDF 为单页图片，无 OCR 文本层。

| 报告字段 | 读取方式 |
| --- | --- |
| `input`、`output`、`pdf`、`png`、`report` | 原图、**JPG**、PDF、可选 PNG 和报告路径。即便 `-o` 写的是 PDF，`output` 仍指 JPG |
| `source_size`、`output_size`、`quad` | 宽高像素和四个 `[x,y]`。原图坐标已考虑 EXIF 朝向。保留全图时不可当作确认的纸边 |
| `confidence`、`warnings` | 综合分数 0–1 及警告数组，分数不代表内容完整率 |
| `orientation_deg`、`orientation_method`、`orientation_confidence` | 额外顺时针转正角度 0、90、180、270，方法和置信度。方向证据不足时可能保留原方向 |
| `enhancement_level`、`enhancement_name` | 实际使用的增强档位及名称。档位只作用于增强阶段 |
| `geometry` | `source_clipped` 提示可能出画，`rounded_corners_cleaned` 为处理的圆角数，`residual_deg` 为残余倾角估计 |
| `checks` | `safe_fallback` 保留全幅，`rectified` 已做透视校正，`orientation_supported` 方向有依据，`long_edge_ge_2200` 长边达标，`skew_lt_0_5` 残余倾角估计小于 0.5°，`dark_edge_detected` 存在边缘暗像素 |

`null` 表示无法确认。`content_preserved`、`edge_error_le_2px` 和 `background_removed` 在本版均未自动验收。报告不能证明保留全部内容或外缘误差不超过 2 像素。

## 4. compress · 图片压缩

```text
python -m paperdock compress INPUT... -o OUT [--max-kb N]
```

支持 JPG、JPEG、PNG、WebP、BMP。`--max-kb` 默认 150，整数 1–50,000，按 1 KB = 1,000 字节。单文件可输出 `.jpg` 或 `.jpeg`，多图或目录用输出目录。输出为白底 JPG，已达标 JPEG 保持原始字节。必要时降低分辨率。

```sh
python -m paperdock compress photos/ -o output/compressed --max-kb 150
python -m paperdock compress "output/毕业证.jpg" -o "output/毕业证-限额.jpg" --max-kb 300
```

检查 `failures` 和 `results[]`。每个成功项含 `input`、`output`、`input_bytes`、`output_bytes`、`max_bytes`、`output_size`、`quality`、`passthrough`。原样保留时 `quality` 为 `null`。失败项可能只有 `input` 和 `error`。

## 5. merge · 双面拼版

```text
python -m paperdock merge FRONT BACK -o OUT.pdf [--scan|--no-scan] [--enhance 0|1|2|3|4] [--dpi N] [--out-jpg OUT.jpg]
```

第一张在上，第二张在下。默认 `--scan` 先分别扫描静态 JPG、JPEG 或 PNG。`--enhance` 设置两面共同的增强档位，默认 2，只在扫描时生效。成品图用 `--no-scan`，此时也支持 WebP、BMP。`--dpi` 默认 300，整数 72–600。`--out-jpg` 可另存 `.jpg` 或 `.jpeg` 预览。输出是单页 A4 竖版白底，不保证证件实际物理尺寸。

```sh
python -m paperdock merge "人像面.jpg" "国徽面.jpg" -o "output/身份证.pdf" --out-jpg "output/身份证.jpg"
python -m paperdock merge "成品正面.png" "成品反面.png" --no-scan --dpi 200 -o "output/成品拼版.pdf"
```

`output` 指向 PDF，另存的 JPG 使用自己传入的路径。`page_px` 为页面像素，`front_box`、`back_box` 为 `[x,y,宽,高]`。检查 `scanned`、`scans[]`、`warnings` 和 `full_frame_sides`（保留整图的 `front` 或 `back`）。`scans[]` 内部路径仅用于描述临时处理，不能作为交付文件。

## 6. extract · 提取材料

```sh
python -m paperdock extract "材料.zip" "附件.docx" "扫描.pdf" -o output/inbox
```

`extract INPUT... -o OUT_DIR` 支持目录。输入类型为 ZIP 及下节 `pack` 支持的全部格式。ZIP 递归展开，DOCX 只取 `word/media` 中支持的图片，PDF 保留原件，其余支持的材料原样输出。需要保留 DOCX 时另用 `pack` 或 `bundle --include`。

- 只有简单的图片型 PDF 才可能额外返回嵌入图。加密、超过 100 页、含文字或复杂布局的 PDF 可能只有原件，且不一定有警告。提取不还原 PDF 页面排版和旋转。
- ZIP 和 DOCX 的外层记为 0，允许处理到层级 3，累计访问最多 2,000 个归档条目。累计展开量和最终输出量分别不超过 160 MiB，最多输出 300 件。拒绝不安全路径，仅处理可信文件。
- `output` 是目录，实际文件路径由 `output` 与 `files[].name` 拼接。`kind` 标注来源，`bytes` 为字节数，`key` 是内部标识。核对 `warnings` 及清单，避免漏件。

## 7. pack · 直接打包成品

```sh
python -m paperdock pack "output/毕业证.pdf" "output/身份证.pdf" --name "示例+材料" -o output/packages
```

`pack INPUT... --name NAME -o OUT_DIR` 支持 JPG、JPEG、PNG、WebP、BMP、GIF、TIF、TIFF、PDF、DOC、DOCX、TXT、XLS、XLSX。不能直接加入 ZIP 或 JSON。文件内容保持不变。输入目录会递归收集，压平原目录结构。不要对项目根目录或混有私人材料的父目录执行 `pack`。

`--name` 传名称，不传路径。去掉末尾 `.zip`，整理加号、空格，拒绝路径符号、无效名称及过长名称。内部文件会整理日期尾缀、微信图片编号等，重名追加 `(2)` 等。以上输出为 `output/packages/示例+材料.zip`，包内路径为 `示例+材料/文件名`。返回 `output`、`package`、`files[]`（`name`、`bytes`）、`structure_ok` 及 `output_bytes`。

## 8. bundle · 组合处理并交付

```sh
python -m paperdock bundle --name "示例+材料" -o output/delivery --scan "毕业证.jpg" --compress "证件照.png" --max-kb 150 --card "人像面.jpg" "国徽面.jpg" --include "报名表.pdf"
```

`--name` 和 `-o OUT_DIR` 必填。至少选一项材料，每个选项可重复，传具体文件。`--enhance` 同时作用于 `--scan` 和 `--card`，默认 2。按操作分组生成 ZIP，命名规则同 `pack`。

| 选项 | 放入包内的内容 |
| --- | --- |
| `--scan PHOTO` | 彩色 A4 扫描 PDF |
| `--compress PHOTO` | 限额 JPG。`--max-kb N` 只作用于压缩项，范围和默认值同 `compress` |
| `--card FRONT BACK` | 先扫描再拼版的 `身份证.pdf`，多组自动编号 |
| `--include FILE` | 原样纳入 `pack` 支持的单个文件 |

各项独立处理。把同一原图同时交给 `--scan` 和 `--compress` 会得到扫描 PDF 和**原图的压缩版**。需要压缩扫描后的图片时，先 `scan` 再 `compress`。已处理好的双面图、黑白扫描或自定义版式可先用对应独立命令，再用 `pack`。

只写最终 ZIP，报告留在 stdout。处理失败时不会交付缺件的新包。返回值含 `pack` 字段、`warnings` 和 `full_frame_count`（按输入面计），`files[]` 另含 `operation`、`warnings`、`confidence` 和 `full_frame`。后两项为数组，扫描有一个值，拼版有两个，压缩和直通为空。

## 9. serve · 本机工作台

```sh
python -m paperdock serve --port 0 --idle-minutes 30
```

仅监听 `127.0.0.1`，打印实际地址。`--open` 会打开默认浏览器。`--port` 默认 0 自动选端口。`--idle-minutes` 默认 30，无访问后退出，设为 0 禁用自动退出。页面定期发送保活请求。停止服务按 `Ctrl+C`。

自动化示例见 [Agent 调用指南](agent-guide.md)，常见异常见 [故障排查](troubleshooting.md)。
