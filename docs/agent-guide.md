# PaperDock Agent 调用指南

PaperDock 可以被其他 Agent 当作本地文件工具调用。推荐使用 CLI，不需要启动浏览器，也不需要把图片传给模型或云端服务。

## 1. Agent 的最小调用协议

Agent 必须把 PaperDock 当作一个会产生文件和 JSON 的本地程序：

1. 建立独立的任务目录，例如 `work/task-001/input` 和 `work/task-001/output`。
2. 不修改原始输入，结果写入新的输出目录。
3. 用项目虚拟环境调用 CLI。
4. 检查退出码。
5. 解析标准输出中的 JSON。
6. 检查结果文件和必要的业务约束。
7. 把警告和低置信度明确交给上层流程，不要静默通过。

```sh
PY=.venv/bin/python
"$PY" -B -m paperdock scan input/毕业证.jpg -o output/毕业证.pdf
status=$?
if [ "$status" -ne 0 ]; then
  echo "PaperDock failed" >&2
  exit "$status"
fi
```

## 2. 根据任务选择命令

| 任务 | 命令 | 主要结果 |
|---|---|---|
| 把拍照材料变成扫描件 | `scan` | JPG、图片型 PDF、JSON，必要时透明 PNG |
| 满足报名图片大小限制 | `compress` | 限定字节数以内的 JPG |
| 身份证正反面合成一页 | `merge` | A4 PDF，可选 JPG |
| 从 ZIP、DOCX、PDF 拿出材料 | `extract` | 原件或内嵌图片 |
| 将明确材料整理成一个 ZIP | `pack` | 同名目录结构的 ZIP |
| 一次完成扫描、压缩、拼版和原件归档 | `bundle` | 最终交付 ZIP |

如果上层流程已经知道所有材料，优先使用 `bundle`。如果需要逐步检查每一步的结果，分别调用工具。

## 3. Python 读取 JSON

`scan` 每成功处理一张照片输出一行 JSON。其他命令输出一个 JSON 对象。Agent 不要把所有标准输出直接当作单个 JSON 解析，应按命令类型处理。

```python
import json
import subprocess
from pathlib import Path

project = Path('/path/to/paperdock')
python = project / '.venv/bin/python'
out = project / 'work/task-001/output'
out.mkdir(parents=True, exist_ok=True)

completed = subprocess.run(
    [str(python), '-B', '-m', 'paperdock',
     'scan', '/path/to/input.jpg', '-o', str(out / 'result.pdf')],
    cwd=project,
    text=True,
    capture_output=True,
)
if completed.returncode != 0:
    raise RuntimeError(completed.stderr or completed.stdout)

report = json.loads(completed.stdout.strip().splitlines()[-1])
for key in ('output', 'pdf', 'report'):
    if report.get(key) and not Path(report[key]).is_file():
        raise RuntimeError(f'missing output: {key}')
if report.get('warnings') or report.get('checks', {}).get('safe_fallback'):
    print('needs review', report.get('warnings', []))
```

## 4. 扫描结果的安全判断

Agent 至少检查以下字段：

- `confidence`。它是处理线索的分数，不是真实性评分。
- `warnings`。非空表示需要查看具体风险。
- `checks.safe_fallback`。为 `true` 时，系统没有确认纸面外缘，保留了整幅输入。
- `checks.rectified`。为 `false` 时，没有确认透视校正。
- `checks.transparent_corners`。为 `true` 时，PNG 或 PDF 可能包含确认的透明圆角轮廓。
- `checks.long_edge_ge_2200`。为 `false` 时，输出长边不足 2200 像素。
- `checks.skew_lt_0_5`。为 `false` 或 `null` 时，不能确认倾角小于 0.5 度。
- `geometry.source_clipped`。为 `true` 时，原照片可能已经把纸张拍出画面。

建议的处理策略如下：

- 低置信度、保留全图或出现风险警告时，交付结果并标记“需要人工复核”。
- 不要自动把 `safe_fallback` 当成失败重试。它是保护内容完整性的保守策略。
- 不要通过裁剪、填白或生成像素来掩盖风险。
- 不要用 OCR 或生成式模型重写扫描结果中的文字。

## 5. 组合交付的建议

报名材料通常可以使用以下流程：

```sh
.venv/bin/python -B -m paperdock bundle \
  --name '张三+药士' \
  -o work/task-001/output \
  --scan input/毕业证.jpg \
  --card input/身份证正面.jpg input/身份证反面.jpg \
  --compress input/证件照.png --max-kb 150 \
  --include input/报名表.pdf
```

之后 Agent 应检查：

- 退出码为 `0`。
- `output` 指向的 ZIP 存在。
- ZIP 可以正常打开，内部目录与包名相同。
- `warnings` 为空，或者已经把警告交给人工复核。
- `full_frame_count` 是否大于零。
- `files` 中是否包含预期的扫描 PDF、压缩 JPG、拼版 PDF 和原件。

`bundle` 不会自动扫描整个目录，也不会自动把未列出的文件加入包中。

## 6. 输入限制

- 扫描输入是静态 JPG、JPEG、PNG。
- 压缩和拼版支持 JPG、JPEG、PNG、WebP、BMP。
- 打包支持图片、PDF、DOC、DOCX、TXT、XLS、XLSX、GIF、TIFF 等材料。
- 素材提取支持 ZIP、DOCX、PDF 和其他支持的材料文件。
- 页面服务单张照片最大 50 MiB。CLI 还受解码后像素、最长边和比例限制。
- 提取结果总量最多 160 MiB、300 个文件，压缩包访问条目最多 2000 个，嵌套最多 3 层。

## 7. 能力边界

PaperDock 的扫描链路是传统图像处理加离线模型推理。它会做纸面检测、透视变换、方向分类、光照和颜色增强以及真实圆角掩膜处理。它不会：

- 识别并重写文字
- 生成缺失的笔画、印章、签名或人像
- 判断身份证正反面是否属于同一人
- 判断材料是否真实、有效或符合报名资格
- 将结果上传到远程服务

Agent 应把 PaperDock 当作文件预处理工具，上层业务判断应保留自己的证据链。
