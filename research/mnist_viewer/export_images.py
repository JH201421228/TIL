"""MNIST 원본 픽셀을 PNG로 저장하고 이미지 번호와 정답 라벨을 함께 보여 준다."""

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent
DATA_DIR = HERE.parent / "data"


@dataclass
class Config:
    split: str = "test"  # 학습 이미지를 보려면 "train"
    start: int = 0       # 데이터셋 안의 번호는 0부터 시작한다.
    count: int = 20


def save_grayscale_png(path, pixels):
    """추가 이미지 라이브러리 없이 8비트 회색조 PNG 한 장을 저장한다."""
    def chunk(kind, data):
        length = struct.pack(">I", len(data))
        checksum = struct.pack(">I", zlib.crc32(kind + data))
        return length + kind + data + checksum

    height, width = pixels.shape
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    # 각 줄의 첫 바이트 0은 PNG 필터를 적용하지 않은 원본 밝기라는 뜻이다.
    rows = b"".join(b"\x00" + row.tobytes() for row in pixels)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def main():
    config = Config()
    if config.split not in ("train", "test"):
        raise ValueError("split은 train 또는 test여야 합니다.")
    images = np.load(DATA_DIR / f"{config.split}_images.npy", mmap_mode="r")
    labels = np.load(DATA_DIR / f"{config.split}_labels.npy", mmap_mode="r")
    stop = config.start + config.count
    if not (0 <= config.start < stop <= len(images)):
        raise ValueError(f"start와 count로 지정한 범위가 0~{len(images) - 1} 안에 있어야 합니다.")

    folder = HERE / "output" / f"{config.split}_{config.start:05d}-{stop - 1:05d}"
    folder.mkdir(parents=True, exist_ok=True)
    cards = []
    for index in range(config.start, stop):
        # 이미지와 라벨의 같은 인덱스가 하나의 샘플이다.
        label = int(labels[index])
        filename = f"{config.split}_{index:05d}_label_{label}.png"
        save_grayscale_png(folder / filename, images[index])
        caption = f"#{index} · 정답 {label}"
        cards.append(f'<figure><img src="{filename}" alt="{caption}">'
                     f'<figcaption>{caption}</figcaption></figure>')

    title = f"MNIST {config.split} · {config.start}–{stop - 1}"
    gallery = folder / "index.html"
    gallery.write_text(
        f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>{title}</title>'
        '<style>body{font-family:sans-serif}main{display:flex;flex-wrap:wrap;gap:1rem}'
        'figure{margin:0}img{width:112px;height:112px;image-rendering:pixelated}</style>'
        f'<h1>{title}</h1><main>' + "\n".join(cards) + '</main></html>',
        encoding="utf-8",
    )
    print(gallery)


if __name__ == "__main__":
    main()
