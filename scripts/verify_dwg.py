"""Read-only source round trip in a temporary directory."""

import sys
import tempfile
from pathlib import Path

from autodesign.art import restore_source_blocks, roundtrip
from autodesign.io import cad, convert, digest, dump, require, summary

p = Path(sys.argv[1]).resolve()
original = digest(p)
with tempfile.TemporaryDirectory() as t:
    dxf = Path(t) / "base.dxf"
    dwg = Path(t) / "back.dwg"
    warnings = convert(p, dxf)
    doc, _ = cad(dxf)
    restore_source_blocks(doc, p)
    doc.saveas(dxf)
    warnings += roundtrip(dxf, dwg)
    require(original == digest(p), "输入变化")
    s = summary(cad(dxf)[0])
    print(
        dump(
            dict(
                original=original,
                reopened=digest(dwg),
                version=s["version"],
                units=s["units"],
                entities=s["entities"],
                layers=s["layers"],
                blocks=len(s["blocks"]),
                compared="模型空间类型、层、关键坐标及参数（原生单位五位小数）、块名及内部实体、布局名、字体、单位",
                result="匹配",
                warnings=[line for line in warnings.splitlines() if "Warning" in line][
                    :8
                ],
            )
        )
    )
