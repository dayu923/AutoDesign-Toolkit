"""Revalidate, then bundle review copies without touching output/ or copying input/."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from filelock import FileLock

from autodesign.cli import prepare
from autodesign.io import W, digest, read, require
from autodesign.plan import contract
from autodesign.runner import execute

prepare(Path(sys.argv[1]))
with FileLock(str(W / ".project.lock.tmp"), timeout=1):
    c = contract()
    report = execute(c, "validate")
    require(
        all(t["status"] == "PASSED" for t in report["tasks"].values()),
        "先解决生成失败和缺失任务",
    )
    items = {i.id: i for i in c.deliverables}
    entries = {}
    drawings = set()
    placed = set()
    for k, files in report["artifacts"].items():
        for j, row in enumerate(files, 1):
            p = Path(row["path"])
            require(digest(p) == row["sha256"], "文件已变更")
            if k in items and items[k].kind == "drawing":
                drawings.add(row["sha256"])
            if p.suffix == ".pdf":
                placed.update(r["sha256"] for r in read(p.with_suffix(".layout.json")))
            group = "待复核" if k in items and items[k].kind == "file" else "过程"
            entries[p] = f"{group}/{k}-{j:02}{p.suffix}"
    require(not placed or drawings <= placed, "展板未覆盖图件")
    for name in ("验收报告.md", "交付清单.md", "validation.json"):
        entries[Path("reports") / name] = "审查/" + name
    target = W / ("待复核-" + report["fingerprint"][:12] + ".zip")
    with TemporaryDirectory(dir=W) as tmp:
        temp = Path(tmp) / "draft.zip"
        with ZipFile(temp, "w", compression=ZIP_DEFLATED) as z:
            for p, name in entries.items():
                z.write(p, name)
        with ZipFile(temp) as z:
            require(
                z.testzip() is None and len(z.namelist()) == len(entries),
                "压缩包校验异常",
            )
        if target.exists():
            with ZipFile(target) as old, ZipFile(temp) as new:
                require(
                    old.namelist() == new.namelist()
                    and all(old.read(n) == new.read(n) for n in old.namelist()),
                    "同名草稿已存在，保留原件",
                )
        else:
            temp.rename(target)
    print(target, len(drawings), len(placed), report["status"])
