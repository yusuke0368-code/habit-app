#!/bin/bash
# Kindle2PDF ダブルクリックランチャー
# Finder からこのファイルをダブルクリックすると Terminal が開いて GUI モードで起動します。
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  osascript -e 'display dialog "python3 が見つかりません。\nApp Store で Xcode コマンドラインツールをインストールするか、Homebrew で python3 を入れてください。" with title "Kindle2PDF" buttons {"OK"} default button "OK"'
  exit 1
fi

if ! python3 -c "import img2pdf" 2>/dev/null; then
  echo "img2pdf をインストールしています..."
  python3 -m pip install --user img2pdf || {
    osascript -e 'display dialog "img2pdf のインストールに失敗しました。\nターミナルで `pip3 install img2pdf` を実行してください。" with title "Kindle2PDF" buttons {"OK"} default button "OK"'
    exit 1
  }
fi

exec python3 "$(dirname "$0")/kindle2pdf.py" --gui
