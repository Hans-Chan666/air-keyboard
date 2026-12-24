"""生成 launcher.ico：显式写 BMP(DIB) 条目，避免 Pillow 默认全 PNG 条目导致托盘空白。

用法：python tools/make_icon.py
"""
import os
import struct

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "launcher.ico")
SIZES = [16, 20, 24, 32, 48, 64, 128, 256]


def base_image():
    S = 256
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([10, 10, S - 10, S - 10], radius=44, fill=(22, 24, 29, 255))
    key = (232, 234, 237, 255)
    # 三行键帽 + 空格条，16px 下仍是清晰的白点阵
    for x in (40, 80, 120, 160, 200):
        d.rounded_rectangle([x, 84, x + 28, 116], radius=6, fill=key)
    for x in (40, 80, 120):
        d.rounded_rectangle([x, 128, x + 28, 160], radius=6, fill=key)
    d.rounded_rectangle([160, 128, 216, 160], radius=6, fill=key)
    d.rounded_rectangle([40, 172, 68, 204], radius=6, fill=key)
    d.rounded_rectangle([80, 172, 176, 204], radius=6, fill=key)
    d.rounded_rectangle([188, 172, 216, 204], radius=6, fill=key)
    # 顶部无线弧线，暗示“无线键盘”
    for i, r in enumerate((26, 44, 62)):
        d.arc([S // 2 - r, 34 - r + 40, S // 2 + r, 34 + r + 40], start=220, end=320, fill=key, width=8)
    return im


def bmp_entry(im):
    """32bpp DIB：XOR(BGRA 自下而上) + 全零 AND 掩码。"""
    w, h = im.size
    pix = im.tobytes("raw", "BGRA")
    rows = [pix[y * w * 4:(y + 1) * w * 4] for y in range(h - 1, -1, -1)]
    mask_row = ((w + 31) // 32) * 4
    hdr = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    return hdr + b"".join(rows) + b"\x00" * (mask_row * h)


def main():
    base = base_image()
    blobs = []
    entries = []
    offset = 6 + 16 * len(SIZES)
    for s in SIZES:
        im = base.resize((s, s), Image.LANCZOS)
        blob = bmp_entry(im)
        blobs.append(blob)
        entries.append((0 if s == 256 else s, 0 if s == 256 else s, len(blob), offset))
        offset += len(blob)
    data = struct.pack("<HHH", 0, 1, len(SIZES))
    for w, h, sz, off in entries:
        data += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, sz, off)
    data += b"".join(blobs)
    with open(OUT, "wb") as f:
        f.write(data)
    print("wrote", os.path.normpath(OUT), len(data), "bytes,", len(SIZES), "entries")


if __name__ == "__main__":
    main()