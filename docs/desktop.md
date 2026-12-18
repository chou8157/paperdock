# 桌面版构建与验证

正式发布使用同一提交构建两个平台。构建机需要 Python 3.10（含 Tk 8.6）。安装包自带运行时、依赖、模型、虚构样张和离线手册。普通用户从[发布页](https://github.com/chou8157/paperdock/releases)下载安装包即可。

## macOS 15 及以上，Apple Silicon

在仓库根目录运行，使用原生 arm64 Python。构建中会临时挂载 DMG，复制应用到独立目录再卸载。不会打开访达或浏览器。

```sh
python3.10 -m venv build/desktop-env
build/desktop-env/bin/python -m pip install --only-binary=:all: -r desktop/requirements-build.txt
build/desktop-env/bin/python -B desktop/build.py
```

`dist/PaperDock-版本-macOS-arm64.dmg` 内含可拖入「应用程序」的应用和目标文件夹快捷方式。当前 OpenCV macOS wheel 要求 macOS 15。构建使用本地临时签名，不含 Developer ID 签名和 Apple 公证。

## Windows x64

在仓库 Actions 的 Windows installer 运行构建。该流程在 Windows 运行单元测试，通过 PyInstaller 和 Inno Setup 6 生成按用户安装的 EXE，静默安装到临时目录，验证运行后卸载。仅成功后上传 `PaperDock-Windows-x64` 构建产物，流程没有发布权限。EXE 未签名。

如需手动复现，请使用没有安装过 PaperDock 的 Windows x64 测试机，预装 Inno Setup 6.7。此步骤会实际安装并卸载应用。

```bat
py -3.10 -m venv .venv
.venv\Scripts\python.exe -m pip install --only-binary=:all: -r desktop\requirements-build.txt
.venv\Scripts\python.exe -B desktop\build.py
```

## 验证与分发

- `desktop/PaperDock.spec` 复用 `pyproject.toml` 中的资源清单，额外收录启动器图标、手册及许可。禁止复制整个开发目录、个人材料或旧构建产物。
- `tests/verify_installer.py` 启动安装后的程序，隐藏启动窗口，用应用自带的虚构样张经过本机 HTTP 检查模型、五个工具及关停。测试不会操作系统安全提示，也不验证默认浏览器关联。
- 版本号与页面、CLI 手册、离线手册保持同步。发布前核对提交、构建记录及两个文件的 SHA-256，单独上传本版文件和 `SHA256SUMS`。保留源码入口供 CLI 和 Agent 使用。
