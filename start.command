#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo '请先按本目录 README.md 完成项目环境安装。'
    exit 1
fi
exec .venv/bin/python -B -m paperdock serve --open
