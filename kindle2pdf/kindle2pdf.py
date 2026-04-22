#!/usr/bin/env python3
"""Kindleの書籍ページを自動でスクショしPDFにまとめる (macOS専用)。

事前準備:
  1) pip install img2pdf
  2) システム設定 > プライバシーとセキュリティ > アクセシビリティ
     で、このスクリプトを実行するターミナル (Terminal.app / iTerm) を許可
     (System Events へのキー送信に必要)
  3) Kindleアプリで対象書籍の最初のページを開いておく

使用例:
  # 全画面キャプチャで200ページ、page.pdf に出力
  python kindle2pdf.py -n 200 -o page.pdf

  # 事前にキャプチャ領域を対話的に選びたい場合
  python kindle2pdf.py --calibrate
  # 表示された 'x,y,w,h' を --region に渡す
  python kindle2pdf.py -n 200 -o page.pdf --region 100,80,1200,1600
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    import img2pdf
except ImportError:
    sys.exit("img2pdf が未インストールです。`pip install img2pdf` を実行してください。")


KEY_CODES = {
    "right": 124,
    "left": 123,
    "down": 125,
    "up": 126,
    "space": 49,
    "return": 36,
    "pagedown": 121,
    "pageup": 116,
}


def press_key(key: str) -> None:
    code = KEY_CODES[key]
    subprocess.run(
        ["osascript", "-e", f'tell application "System Events" to key code {code}'],
        check=True,
    )


def capture(path: Path, region: str | None) -> None:
    cmd = ["screencapture", "-x"]
    if region:
        cmd += ["-R", region]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)


def calibrate() -> str:
    """ユーザーに矩形選択させ、screencapture 用の 'x,y,w,h' 文字列を返す。"""
    print("キャプチャしたい範囲をドラッグで選択してください (Escでキャンセル)...")
    with TemporaryDirectory(prefix="kindle2pdf_cal_") as tmp:
        probe = Path(tmp) / "probe.png"
        res = subprocess.run(
            ["screencapture", "-i", "-s", "-x", str(probe)],
            capture_output=True,
            text=True,
        )
        if not probe.exists() or probe.stat().st_size == 0:
            sys.exit("キャンセルされました。")
        sips = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(probe)],
            capture_output=True,
            text=True,
            check=True,
        )
    w = int(re.search(r"pixelWidth:\s*(\d+)", sips.stdout).group(1))
    h = int(re.search(r"pixelHeight:\s*(\d+)", sips.stdout).group(1))
    # Retina の場合 pixel は論理ポイントの2倍になる。screencapture -R は論理ポイント指定。
    backing = get_backing_scale()
    lw, lh = w // backing, h // backing
    print(
        f"\n選択領域サイズ: {lw}x{lh} (論理pt) / {w}x{h} (物理px, scale={backing})\n"
        "左上座標は手入力が必要です。画面左上を原点とした 'x,y' を入力してください。"
    )
    xy = input("x,y > ").strip()
    region = f"{xy},{lw},{lh}"
    print(f"--region に渡す値: {region}")
    return region


def get_backing_scale() -> int:
    """メインディスプレイのバックングスケール (1 or 2) を推定。"""
    try:
        out = subprocess.run(
            ["system_profiler", "SPDisplaysDataType"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return 2 if "Retina" in out else 1
    except Exception:
        return 2


def parse_region(s: str) -> str:
    parts = [p.strip() for p in s.split(",")]
    if len(parts) != 4 or not all(p.lstrip("-").isdigit() for p in parts):
        raise argparse.ArgumentTypeError("--region は 'x,y,w,h' 形式")
    return ",".join(parts)


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-n", "--pages", type=int, help="キャプチャするページ数")
    p.add_argument("-o", "--output", type=Path, help="出力PDFパス")
    p.add_argument("--region", type=parse_region, help="キャプチャ領域 'x,y,w,h' (論理pt)")
    p.add_argument("--delay", type=float, default=1.2, help="ページ送り後の待機秒 (default: 1.2)")
    p.add_argument("--key", default="right", choices=list(KEY_CODES),
                   help="ページ送りキー (default: right)")
    p.add_argument("--countdown", type=int, default=5,
                   help="開始までのカウントダウン秒 (default: 5)")
    p.add_argument("--keep-images", action="store_true",
                   help="中間PNGを出力PDFの隣のフォルダに残す")
    p.add_argument("--calibrate", action="store_true",
                   help="対話的にキャプチャ範囲を選び、--region 用の値を表示して終了")
    args = p.parse_args()

    if args.calibrate:
        calibrate()
        return 0

    if args.pages is None or args.output is None:
        p.error("--pages と --output は必須 (または --calibrate)")
    if args.pages < 1:
        p.error("--pages は 1 以上")

    args.output.parent.mkdir(parents=True, exist_ok=True)

    print(f"Kindleウィンドウを前面にしてください。{args.countdown}秒後に開始します。")
    for i in range(args.countdown, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)

    with TemporaryDirectory(prefix="kindle2pdf_") as tmp:
        img_dir = Path(tmp)
        image_paths: list[Path] = []
        try:
            for i in range(args.pages):
                img_path = img_dir / f"page_{i + 1:04d}.png"
                capture(img_path, args.region)
                image_paths.append(img_path)
                print(f"  [{i + 1}/{args.pages}] captured", flush=True)
                if i < args.pages - 1:
                    press_key(args.key)
                    time.sleep(args.delay)
        except KeyboardInterrupt:
            print("\n中断されました。ここまでの分でPDFを生成します。")

        if not image_paths:
            sys.exit("キャプチャ画像がありません。")

        print("PDFを生成中...")
        with args.output.open("wb") as f:
            f.write(img2pdf.convert([str(p) for p in image_paths]))

        if args.keep_images:
            out_dir = args.output.with_suffix("")
            out_dir.mkdir(exist_ok=True)
            for src in image_paths:
                (out_dir / src.name).write_bytes(src.read_bytes())
            print(f"画像を保存: {out_dir}")

    print(f"完成: {args.output} ({len(image_paths)} ページ)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
