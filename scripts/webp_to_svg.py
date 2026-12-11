#!/usr/bin/env python3
"""WebP画像をbase64埋め込みSVG（テキストファイル）に変換する。

GitHub connectorのsnapshot-pushはUTF-8テキスト専用でバイナリをpushできないため、
フライヤー等の画像はこの形式でリポジトリに置く。表示は通常の<img>でそのまま使える。

使い方:
  webp_to_svg.py input.webp output.svg --width 800 --height 1000
"""
import argparse, base64
from pathlib import Path


def webp_bytes_to_svg(image: bytes, width: int, height: int) -> str:
    if image[:4] != b"RIFF" or image[8:12] != b"WEBP":
        raise ValueError("WebPファイルではありません")
    if min(width, height) < 1:
        raise ValueError("画像寸法は正の整数で指定してください")
    b64 = base64.b64encode(image).decode("ascii")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        f'<image width="{width}" height="{height}" '
        f'href="data:image/webp;base64,{b64}"/></svg>\n'
    )


def convert(src: Path, dst: Path, width: int, height: int) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(webp_bytes_to_svg(src.read_bytes(), width, height), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--width", required=True, type=int)
    ap.add_argument("--height", required=True, type=int)
    a = ap.parse_args()
    convert(a.src, a.dst, a.width, a.height)
    print(f"{a.src} -> {a.dst} ({a.dst.stat().st_size} bytes)")
