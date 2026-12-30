"""Run the installed Skill without adding the buyer's project to sys.path."""

import os
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from autodesign.cli import main

    for name in [
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/msyh.ttc",
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    ]:
        if name.is_absolute() and name.is_file():
            os.environ.setdefault("AUTODESIGN_FONT", str(name))
            break
    if sys.argv[1:2] == ["movie"]:
        from autodesign.movie import encode

        encode(Path(sys.argv[2]).resolve())
    else:
        if len(sys.argv) == 1:
            sys.argv.append("doctor")
        sys.exit(main())
