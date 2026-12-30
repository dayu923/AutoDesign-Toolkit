"""Package only reviewed source paths. Never walk assignments or runtime environments."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from autodesign.io import ROOT, require

packed = (ROOT / "SKILL.md").is_file()
patterns = (
    "LICENSE",
    "docs/GPL-3.0.txt",
    "docs/NOTICE.md",
    "README.md",
    "pyproject.toml",
    "uv.lock",
    "requirements-blender.txt",
    "src/autodesign/*.py",
    *(("SKILL.md", "skills/*/GUIDE.md") if packed else ("skills/*/SKILL.md",)),
    "scripts/*.py",
    "scripts/*.c",
    "schemas/*.json",
    "capabilities/*.json",
    "docs/DEPENDENCIES.md",
    "tests/interior.json",
    "tests/test_tool.py",
)
target = ROOT / "auto-design-source.zip"
with TemporaryDirectory(dir=ROOT) as tmp:
    archive = Path(tmp) / target.name
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
        for pattern in patterns:
            paths = sorted(ROOT.glob(pattern))
            require(paths, pattern)
            for p in paths:
                require(p.resolve() == p and p.is_file(), "链接或文件异常")
                body = p.read_text("utf8")
                require(
                    str(Path.home()) + "/" not in body and str(ROOT) not in body,
                    "需去除本地数据 " + str(p),
                )
                name = p.relative_to(ROOT).as_posix()
                if name == "skills/auto-design/SKILL.md":
                    name = "SKILL.md"
                    body = body.replace("向上三级定位", "所在目录定位").replace(
                        "名称/SKILL.md", "名称/GUIDE.md"
                    )
                elif name.startswith("skills/") or name.startswith("capabilities/"):
                    name = name.replace("/SKILL.md", "/GUIDE.md")
                    body = body.replace("/SKILL.md", "/GUIDE.md")
                z.writestr(name, body)
    with ZipFile(archive) as z:
        names = z.namelist()
        require(
            z.testzip() is None
            and [n for n in names if Path(n).name.lower() == "skill.md"]
            == ["SKILL.md"],
            "仅允许根入口",
        )
        require(
            len(names) == len(set(names))
            and len([n for n in names if n.endswith("/GUIDE.md")]) == 10,
            "检查阶段指南",
        )
        sizes = [f.file_size for f in z.infolist()]
        require(
            max(sizes) <= 512000 and max(sum(sizes), archive.stat().st_size) <= 3000000,
            "超出 SkillPay 大小限制",
        )
        for n in names:
            if n.startswith("capabilities/"):
                for cap in json.loads(z.read(n)):
                    require(cap["skill_path"] in names, "缺失阶段指南")
        print(len(z.namelist()), target)
        require(
            {"LICENSE", "docs/GPL-3.0.txt", "docs/NOTICE.md", "scripts/setup_mac.py"}
            <= set(z.namelist()),
            "缺分发资料",
        )
        require(
            not any(
                n.startswith(("examples/", "交付成果/", ".trial/"))
                or n.endswith((".dwg", ".blend", ".pdf", ".png"))
                for n in z.namelist()
            ),
            "禁止分发案例",
        )
    archive.replace(target)
