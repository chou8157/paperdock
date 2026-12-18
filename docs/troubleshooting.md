# PaperDock 故障排查

## 校验下载和首次打开

仅从 [PaperDock 发布页](https://github.com/chou8157/paperdock/releases) 下载，选择对应版本的安装包和 `SHA256SUMS`。在下载目录运行下方对应命令，将输出与清单中同名文件的 64 位摘要比对。摘要不一致时不要打开。

- Mac 终端运行 `shasum -a 256 PaperDock-0.2.0-macOS-arm64.dmg`。适用 macOS 15 及以上的 M 系列 Mac。应用未获 Apple 公证，如提示无法验证开发者，请先确认来源和校验值，再按系统「隐私与安全性」中的单个应用提示操作。
- Windows PowerShell 运行 `Get-FileHash .\PaperDock-0.2.0-Windows-x64-Setup.exe -Algorithm SHA256`。安装程序未签名，可能提示未知发布者。请遵循设备安全策略，无需关闭安全保护。

## 桌面版没有打开工作台

在启动窗口点「打开工作台」，或将窗口内的地址复制到本机浏览器。每次启动的端口可能不同。旧页面无法连接时，请使用当前地址。重新安装或卸载前请先保存结果并退出 PaperDock。Mac 可将应用移入废纸篓，Windows 可从系统的「已安装的应用」卸载。

## 源码版双击没有打开页面

确认项目根目录存在 `.venv/bin/python`。如果没有，先按 README 创建虚拟环境并安装依赖。也可以在终端运行：

```sh
.venv/bin/python -B -m paperdock serve --open
```

如果浏览器未打开，复制终端输出的 `http://127.0.0.1:端口/` 到浏览器。服务只允许本机访问。

## 源码版页面提示无法连接本机服务

通常是启动终端已经退出，或者浏览器页面来自旧端口。关闭旧页面，重新运行 `start.command`，然后使用新终端输出的地址。

## 输出文件已经存在

PaperDock 默认拒绝覆盖已有文件。为本次任务创建新的输出目录，或删除已经确认不需要的旧结果后重试。

## 扫描结果保留了背景

查看 JSON 报告中的 `checks.safe_fallback` 和 `warnings`。浅色背景、纸张出画、阴影、低对比度或弯折都可能让纸外缘证据不足。系统会优先保留完整材料，不建议用强制裁剪代替检查。

## 扫描出现形变

优先使用更高分辨率原图，拍全四角，保持手机与纸面尽量平行，减少反光和折痕。低分辨率无法恢复已经丢失的细节。

## 压缩后仍然不符合要求

检查目标值是否按字节计算。PaperDock 使用 `1 KB = 1,000 字节`。CLI 输出 JSON 中的 `output_bytes` 是最终实际字节数。

## ZIP 提取或打包失败

检查文件是否被加密、损坏或包含不安全路径。提取和打包有文件数量、展开体积和格式限制。PDF 原件即使不能提取内嵌图片，也可能仍然可以作为原件保留。

## Agent 需要判断是否成功

不要只看标准输出。按顺序检查退出码、JSON、输出文件和 `warnings`。建议使用 [Agent 调用指南](agent-guide.md) 中的 Python 示例。

## 开发者自检

```sh
.venv/bin/python -B -m pip check
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B tests/verify_rotations.py
```
