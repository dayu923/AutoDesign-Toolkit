"""Run explicitly after installing LibreDWG headers and a C compiler."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
prefix = Path(
    os.environ.get(
        "LIBREDWG_PREFIX",
        "/opt/homebrew/opt/libredwg" if sys.platform == "darwin" else "/usr",
    )
)
cmd = [
    "cc",
    "-Wall",
    "-O2",
    f"-I{prefix}/include",
    str(root / "scripts/dwg_dimensions.c"),
    f"-L{prefix}/lib",
    "-lredwg",
    "-o",
    str(root / ".venv/bin/autodesign-dwg"),
]
if sys.platform == "darwin" and os.environ.get("SDKROOT"):
    cmd.extend(["-isysroot", os.environ["SDKROOT"]])
try:
    subprocess.run(cmd, check=True, timeout=60, stderr=subprocess.PIPE, text=True)
except subprocess.CalledProcessError as error:
    sdk = Path("/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk")
    if (
        sys.platform != "darwin"
        or os.environ.get("SDKROOT")
        or "unknown architecture" not in error.stderr
        or not sdk.is_dir()
    ):
        print(error.stderr, file=sys.stderr)
        raise
    print("默认 SDK 与链接器不匹配，使用", sdk, file=sys.stderr)
    subprocess.run([*cmd, "-isysroot", str(sdk)], check=True, timeout=60)
