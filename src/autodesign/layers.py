"""A0 pixel layers. Keep the vector PDF and live source drawings alongside."""

from pathlib import Path
from struct import pack

import pymupdf as pdf
from PIL import Image

from .art import A0
from .io import read, require


def resolution():
    return pack(">IHHIHH", 144 << 16, 1, 2, 144 << 16, 1, 2)


def write_psd(path, image, cells):
    base = image.copy()
    boxes = [("Paper", (0, 0, *image.size)), *cells]
    records = bytearray(pack(">h", len(boxes)))
    size = 0
    for idx, (name, (x, y, r, b)) in enumerate(boxes):
        length = (r - x) * (b - y) + 2
        require(length % 2 == 0 and length > 2, "图层尺寸错误")
        records.extend(pack(">4iH", y, x, b, r, 3))
        for channel in range(3):
            records.extend(pack(">hI", channel, length))
            size += length
        title = name.encode("ascii")[:63]
        extra = bytes(8) + bytes([len(title)]) + title
        extra += bytes(-len(extra) % 4)
        records.extend(
            b"8BIMnorm" + bytes([255, 0, 0, 0]) + pack(">I", len(extra)) + extra
        )
        if idx:
            base.paste((250, 248, 243), (x, y, r, b))
    resources = b"8BIM" + pack(">HHI", 1005, 0, 16) + resolution()
    length = len(records) + size
    with path.open("xb") as out:
        out.write(
            pack(">4sH6xHIIHHI", b"8BPS", 1, 3, image.height, image.width, 8, 3, 0)
        )
        out.write(pack(">I", len(resources)) + resources)
        out.write(pack(">II", length + 8, length))
        out.write(records)
        for i, (_, box) in enumerate(boxes):
            tile = image.crop(box) if i else base
            for band in "RGB":
                out.write(bytes(2))
                out.write(tile.getchannel(band).tobytes())
        out.write(bytes(6))
        for band in "RGB":
            out.write(image.getchannel(band).tobytes())
    check_psd(path, image, boxes)


def check_psd(path, image, boxes):
    with Image.open(path) as psd:
        require(
            psd.format == "PSD" and psd.size == image.size and psd.mode == "RGB",
            "PSD 画布错误",
        )
        require((1005, b"", resolution()) in psd.resources, "PSD 分辨率错误")
        require(
            [(n, b) for n, m, b, _ in psd.layers if m == "RGB"] == boxes, "PSD 分层错误"
        )
        require(psd.tobytes() == image.tobytes(), "PSD 合成图错误")
        with path.open("rb") as src:
            for i, (_, _, box, tiles) in enumerate(psd.layers):
                tile = image.crop(box)
                if i == 0:
                    for _, rect in boxes[1:]:
                        tile.paste((250, 248, 243), rect)
                require(len(tiles) == 3, "图层通道缺失")
                for channel in tiles:
                    src.seek(channel.offset)
                    require(
                        src.read(tile.width * tile.height)
                        == tile.getchannel(channel.args).tobytes(),
                        "PSD 图层损坏",
                    )


def export_psd(source, target):
    rows = read(source.with_suffix(".layout.json"))
    with pdf.open(source) as doc:
        require(
            len(doc) == 1
            and rows
            and all(abs(a - b) < 0.5 for a, b in zip(doc[0].rect[2:], A0)),
            "仅支持单页竖向 A0",
        )
        pix = doc[0].get_pixmap(dpi=144)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        cells = [
            ("Masthead", (0, 0, image.width, 420)),
            ("Footer", (0, image.height - 140, image.width, image.height)),
        ]
        for i, row in enumerate(rows, 1):
            rect = pdf.Rect(row["rect"])
            require(
                row["page"] == 1 and doc[0].rect.contains(rect) and not rect.is_empty,
                "无效图框",
            )
            x, y, r, b = (round(a) * 2 for a in rect)
            ref = Path(row["file"])
            cells.append((f"{i:02} {ref.parent.name}-{ref.stem}", (x, y, r, b)))
        write_psd(target, image, cells)
