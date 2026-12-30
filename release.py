"""Build the local, source-only Skill ZIP without scanning customer projects."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import tomllib

ROOT = Path(__file__).resolve().parent
FILES = """
start.sh start.ps1 start.py uv.lock LICENSE README.md pyproject.toml third_party/dependencies.lock.yaml
schemas/Concept.json examples/concepts.json
schemas/Building.json schemas/Interior.json schemas/Style.json schemas/Variant.json
examples/demo/input/building.json examples/demo/input/furniture.json examples/demo/input/style.json
""".split()
MODULES = "__init__ appearance backend check cli concepts data delivery geometry live movie parse results runtime scene studio viewport"


def build(root):
    paths = {name: name for name in FILES}
    for module in MODULES.split():
        name = f"autodesign/{module}.py"
        paths[name] = name
    for name in ["SKILL.md", "agents/openai.yaml"]:
        paths[name] = "skills/auto-design/" + name
    contents = {}
    for name, source in paths.items():
        path = root / source
        if path.resolve(strict=True) != path:
            raise ValueError(f"symlink: {source}")
        data = path.read_text(encoding="utf-8")
        if any(
            token in data for token in ("/Users/", "private/v02", "BEGIN PRIVATE KEY")
        ):
            raise ValueError(f"review private data: {source}")
        contents[name] = data.encode()
    version = tomllib.loads(contents["pyproject.toml"].decode())["project"]["version"]
    target = root / f"auto-design-v{version}.zip"

    with NamedTemporaryFile(dir=root, delete=False) as tmp:
        with ZipFile(tmp, "w") as z:
            for name, data in sorted(contents.items()):
                info = ZipInfo(name)
                info.external_attr = 0o100644 << 16
                z.writestr(info, data, compress_type=ZIP_DEFLATED)
    Path(tmp.name).replace(target)
    return target


if __name__ == "__main__":
    print(build(ROOT))
