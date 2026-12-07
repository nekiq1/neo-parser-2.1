#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Сборку macOS нужно запускать на Mac." >&2
  exit 1
fi
if [[ "$(uname -m)" != "arm64" ]]; then
  echo "Нужен Mac с Apple Silicon (M1 или новее), чтобы собрать arm64-приложение." >&2
  exit 1
fi

python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 -m pip install "pyinstaller>=6.10,<7" pyinstaller-hooks-contrib

pyinstaller --noconfirm --clean --onedir --windowed \
  --target-architecture arm64 \
  --osx-bundle-identifier com.nekiq1.neostudio \
  --name "Neo Studio" \
  --add-data "static:static" \
  --add-data "assets:assets" \
  --collect-all playwright \
  --collect-all webview \
  --collect-all telethon \
  --hidden-import=playwright.async_api \
  --hidden-import=playwright.sync_api \
  --hidden-import=telethon.sync \
  --hidden-import=webview.platforms.cocoa \
  --exclude-module=tkinter \
  --exclude-module=matplotlib \
  --exclude-module=numpy \
  --exclude-module=pandas \
  --exclude-module=webview.platforms.android \
  app.py

"dist/Neo Studio.app/Contents/MacOS/Neo Studio" --self-test
ditto -c -k --sequesterRsrc --keepParent \
  "dist/Neo Studio.app" "Neo_Studio_macOS_arm64.zip"
echo "Готово: Neo_Studio_macOS_arm64.zip"
