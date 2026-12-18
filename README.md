# PaperDock

本地文档工具箱，支持复印件扫描、图片压缩、双面证件拼版、素材提取和 ZIP 打包。工作台和命令行共用处理代码。运行时无需联网、账号、Apple Vision 或云模型。

## 下载安装

[打开 GitHub 发布页](https://github.com/chou8157/paperdock/releases/latest)，按电脑选择一个安装包。桌面版自带 Python 和模型，下载安装包后可断网安装和使用。

| 平台 | 文件 | 安装方式 |
| --- | --- | --- |
| macOS 15 及以上，Apple Silicon（M 系列） | `PaperDock-0.2.0-macOS-arm64.dmg` | 打开 DMG，将 PaperDock 拖到 Applications，从「应用程序」启动 |
| Windows 10 / 11，x64 | `PaperDock-0.2.0-Windows-x64-Setup.exe` | 双击安装，完成后从开始菜单打开 PaperDock |

这两个安装包用于桌面电脑。Mac 版未做 Apple 公证，Windows 版未签名，首次运行可能有系统提示。请核对下载来源和 [SHA-256 校验方法](docs/troubleshooting.md)。

启动后默认浏览器会打开本机工作台。请保留 PaperDock 启动窗口，完成后先下载结果，再点「退出」。下次直接打开 PaperDock，不用重新安装。

| 谁来用 | 从这里开始 |
| --- | --- |
| 普通用户 | [离线 HTML 手册](docs/manual.html) · [页面使用手册](docs/user-guide.md) · [故障排查](docs/troubleshooting.md) |
| 批处理、脚本开发者 | [CLI 使用手册](docs/cli.md)，含可顺序运行的完整样例 |
| 有本地执行权限的 Agent | [Agent 调用指南](docs/agent-guide.md)，含交接提示词、校验代码和失败处理 |
| 维护者 | [桌面版构建](docs/desktop.md) · [产品范围与设计](docs/product.md) · [第三方模型与许可](THIRD_PARTY.md) |

![工作台对比原始照片和扫描件，图中为虚构证书](docs/workbench.png)

## 源码安装（CLI、Agent 或开发者）

桌面版用户可跳过本节。命令行用户从同一发布页下载 Source code (zip) 并完整解压。源码包含模型、虚构样张、启动脚本和手册。以下以 Python 3.10 为例。

解压后进入包含 `requirements.txt` 的项目目录。初次安装依赖通常需要联网，处理材料时可以断网。下列命令只在项目内创建环境。已有能用的 `.venv` 时直接启动，无需重复安装。

### macOS

在“终端”输入 `cd `（末尾留一个空格），将解压后的项目文件夹拖入终端，按回车。逐行执行，遇到错误先停下并查看[故障排查](docs/troubleshooting.md)。

```sh
python3.10 --version
python3.10 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m paperdock --version
.venv/bin/python -m paperdock serve --open
```

### Windows

在文件资源管理器打开项目文件夹，在地址栏输入 `cmd` 并回车，逐行执行。

```bat
py -3.10 --version
py -3.10 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m paperdock --version
.venv\Scripts\python.exe -m paperdock serve --open
```

看到版本 `0.2.0` 后，最后一行会启动工作台。保持终端打开。浏览器没有自动打开时，复制终端显示的 `http://127.0.0.1:端口/` 地址。需要自己选择浏览器时，去掉 `--open`。用完先下载结果，然后在终端按 `Ctrl+C`。

### 目标电脑完全离线

在系统、CPU 架构、Python 版本均相同的联网电脑上，进入解压目录并按上文创建 `.venv`。运行下面的第一条命令准备完整的 `wheels/`。把源码包和 `wheels/` 带到目标电脑，解压后将 `wheels/` 放在 `requirements.txt` 旁，**用目标电脑自己的 Python 创建 `.venv`**，再执行其余命令。Windows 将 `.venv/bin/python` 换为 `.venv\Scripts\python.exe`。

```sh
# 联网电脑
.venv/bin/python -m pip download --only-binary=:all: -r requirements.txt -d wheels

# 离线电脑，创建好虚拟环境后
.venv/bin/python -m pip install --no-index --find-links wheels -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m paperdock --version
```

如果找不到适配的二进制包，此组合尚未具备离线安装条件。不要复制另一台电脑的 `.venv`。模型已经随源码分发。

## 不用个人材料，先试一次

**工作台**　点「试扫圆角卡片」，完成后点「加入打包」，再点「压缩 JPG」。压缩完成后再次点「加入打包」。打开「ZIP 打包」，应能看到一份 PDF 和一张 JPG。点「打包下载」。

各工具可直接下载。需要改名时，点文件名或批量下载按钮旁的铅笔。扫描增强默认第 2 档，切换只影响当前图片，已生成的档位可直接复用。

**命令行**　在项目根目录的新终端执行下列命令。Windows 使用上文对应的 Python 路径。

```sh
.venv/bin/python -B -m paperdock bundle --name example -o output --scan paperdock/web/certificate.jpg --compress paperdock/web/card.jpg
```

成功后 `output/example.zip` 里应有 `example/certificate.pdf` 和 `example/card.jpg`，后者不超过 150,000 字节。重复运行时换一个名称或输出目录。若要先扫描再压缩同一张图，请按 [CLI 手册](docs/cli.md) 分步调用。

## 处理边界和分发

- 自动校正、轮廓拟合、重采样和光照增强会改变像素。程序不会补写文字、签名和印章，也不提供 OCR 文本层。无法可靠找边时可能保留整幅照片。保留原件，按报告区分成功生成与质量风险。
- 运行过程只访问本机。已达标的 JPEG、原样打包的文件可能保留定位等元数据。报告可能含原文件名或路径。页面关闭或刷新会丢失未下载结果。
- 分享时使用发布页上的安装包或源码。不要压缩整个开发目录，里面可能有 `private/` 中的真实材料、环境和本地输出。项目自身的开源许可证尚未选定。

## 开发验证

```sh
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B tests/verify_rotations.py
.venv/bin/python -B -m pip check
```
