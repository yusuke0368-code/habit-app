#!/usr/bin/env python3
"""Kindleの書籍ページを自動でスクショしPDFにまとめる (macOS専用)。

事前準備:
  1) pip3 install img2pdf
  2) システム設定 > プライバシーとセキュリティ > アクセシビリティ
     で、実行するアプリ (Terminal.app または iTerm) を許可
     (System Events へのキー送信に必要)
  3) Kindleアプリで対象書籍の最初のページを開いておく

使用例:
  # ダブルクリック起動と同じネイティブダイアログモード
  python3 kindle2pdf.py --gui

  # CLIで200ページ、page.pdf に出力
  python3 kindle2pdf.py -n 200 -o page.pdf

  # キャプチャ領域を対話的に決める
  python3 kindle2pdf.py --calibrate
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


def osa(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True)


def osa_prompt(message: str, default: str = "") -> str:
    safe_msg = message.replace('"', '\\"')
    safe_def = default.replace('"', '\\"')
    res = osa(
        f'display dialog "{safe_msg}" default answer "{safe_def}" '
        'with title "Kindle2PDF" buttons {"キャンセル","OK"} default button "OK"'
    )
    if res.returncode != 0:
        sys.exit("キャンセルされました。")
    m = re.search(r"text returned:(.*)$", res.stdout.strip())
    return m.group(1) if m else ""


def osa_choose_save(default_name: str = "kindle.pdf") -> Path:
    res = osa(
        f'POSIX path of (choose file name with prompt "PDFの保存先を選んでください" '
        f'default name "{default_name}")'
    )
    if res.returncode != 0:
        sys.exit("キャンセルされました。")
    return Path(res.stdout.strip())


def osa_alert(message: str) -> None:
    safe = message.replace('"', '\\"')
    osa(
        f'display dialog "{safe}" with title "Kindle2PDF" '
        'buttons {"OK"} default button "OK"'
    )


def osa_notify(message: str) -> None:
    safe = message.replace('"', '\\"')
    osa(f'display notification "{safe}" with title "Kindle2PDF"')


def get_kindle_window_region() -> str | None:
    """Kindleウィンドウ位置と大きさを論理ptで返す ('x,y,w,h')。見つからなければ None。"""
    for proc in ("Kindle", "Amazon Kindle"):
        res = osa(
            'tell application "System Events" to tell process '
            f'"{proc}" to return (position of window 1) & (size of window 1)'
        )
        if res.returncode == 0 and res.stdout.strip():
            nums = [s.strip() for s in res.stdout.strip().split(",")]
            if len(nums) == 4 and all(n.lstrip("-").isdigit() for n in nums):
                return ",".join(nums)
    return None


def activate_kindle() -> bool:
    for app in ("Kindle", "Amazon Kindle"):
        res = osa(f'tell application "{app}" to activate')
        if res.returncode == 0:
            return True
    return False


def gui_main() -> int:
    pages_str = osa_prompt("キャプチャするページ数を入力してください", "100")
    try:
        pages = int(pages_str.strip())
    except ValueError:
        osa_alert("ページ数は数値で入力してください。")
        return 1
    if pages < 1:
        osa_alert("ページ数は1以上にしてください。")
        return 1

    output = osa_choose_save("kindle.pdf")
    if output.suffix.lower() != ".pdf":
        output = output.with_suffix(".pdf")

    region = get_kindle_window_region()
    if region is None:
        osa_alert(
            "Kindleアプリが起動していないか、書籍が開かれていません。\n"
            "Kindleで書籍を開いてから再実行してください。"
        )
        return 1

    osa_alert(
        f"{pages}ページをキャプチャし、{output.name} に保存します。\n\n"
        "OKを押すとKindleを最前面にして3秒後に開始します。\n"
        "途中で止めたい場合はターミナルでCtrl+Cを押してください。"
    )

    activate_kindle()
    time.sleep(3)

    return run_capture(
        pages=pages,
        output=output,
        region=region,
        delay=1.2,
        key="right",
        keep_images=False,
        notify=True,
    )


def run_capture(
    pages: int,
    output: Path,
    region: str | None,
    delay: float,
    key: str,
    keep_images: bool,
    notify: bool = False,
) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="kindle2pdf_") as tmp:
        img_dir = Path(tmp)
        image_paths: list[Path] = []
        try:
            for i in range(pages):
                img_path = img_dir / f"page_{i + 1:04d}.png"
                capture(img_path, region)
                image_paths.append(img_path)
                print(f"  [{i + 1}/{pages}] captured", flush=True)
                if i < pages - 1:
                    press_key(key)
                    time.sleep(delay)
        except KeyboardInterrupt:
            print("\n中断されました。ここまでの分でPDFを生成します。")

        if not image_paths:
            print("キャプチャ画像がありません。", file=sys.stderr)
            return 1

        print("PDFを生成中...")
        with output.open("wb") as f:
            f.write(img2pdf.convert([str(p) for p in image_paths]))

        if keep_images:
            out_dir = output.with_suffix("")
            out_dir.mkdir(exist_ok=True)
            for src in image_paths:
                (out_dir / src.name).write_bytes(src.read_bytes())
            print(f"画像を保存: {out_dir}")

    print(f"完成: {output} ({len(image_paths)} ページ)")
    if notify:
        osa_notify(f"{len(image_paths)}ページを {output.name} に保存しました")
    return 0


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
    p.add_argument("--gui", action="store_true",
                   help="ネイティブダイアログで対話的に実行 (ダブルクリック起動用)")
    args = p.parse_args()

    if args.calibrate:
        calibrate()
        return 0

    if args.gui:
        return gui_main()

    if args.pages is None or args.output is None:
        p.error("--pages と --output は必須 (または --gui / --calibrate)")
    if args.pages < 1:
        p.error("--pages は 1 以上")

    print(f"Kindleウィンドウを前面にしてください。{args.countdown}秒後に開始します。")
    for i in range(args.countdown, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)

    return run_capture(
        pages=args.pages,
        output=args.output,
        region=args.region,
        delay=args.delay,
        key=args.key,
        keep_images=args.keep_images,
    )


if __name__ == "__main__":
    sys.exit(main())
