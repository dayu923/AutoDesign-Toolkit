"""Encode the selected Blender take. Run with python -m autodesign.movie PROJECT."""

import json
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageOps
from .data import read


def crop_viewport(size, viewport):
    """Convert Blender's lower-left region coordinates to an inset 16:9 crop."""
    width, height = size
    x, y, w, h = viewport or (
        0,
        round(height * 0.10),
        round(width * 0.82),
        round(height * 0.84),
    )
    if min(x, y) < 0 or x + w > width or y + h > height or min(w, h) < 64:
        raise ValueError("invalid viewport")
    # Leave the Blender tool header outside the shot.
    unit = int(min(w * 0.96 / 16, h * 0.85 / 9))
    left = x + (w - 16 * unit) // 2
    top = height - y - h + (h - 9 * unit) // 2
    return (left, top, 16 * unit, 9 * unit)


def validate_take(state, steps):
    n = state.get("samples", state["total"])
    if (
        not steps
        or state["state"] != "complete"
        or len(steps) != n
        or any(row[0] != i for i, row in enumerate(steps, 1))
        or not any(row[3] for row in steps)
    ):
        raise ValueError("incomplete take or missing real-time pointers")


def encode(root: Path):
    from imageio_ffmpeg import get_ffmpeg_exe
    import uuid

    w = root / "workspace"
    live = w / "live"
    source = live / "takes" / uuid.UUID((live / "active-take").read_text()).hex
    if (
        not source.resolve().is_relative_to(root.resolve())
        or (root / "video").is_symlink()
    ):
        raise ValueError("video path")
    steps = [
        json.loads(row) for row in (source / "cursor.jsonl").read_text().splitlines()
    ]
    n = len(steps)
    state = read(source / "status.json")
    validate_take(state, steps)
    with Image.open(source / "0001.png") as first:
        x, y, width, height = crop_viewport(first.size, state.get("viewport"))
    out = root / "video"
    out.mkdir(exist_ok=True)
    if any(p.is_symlink() for p in out.iterdir()):
        raise ValueError("video symlink")
    cmd = [get_ffmpeg_exe(), "-loglevel", "error", "-y"]
    codec = [
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "4",
        "-crf",
        "15",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    subprocess.run(
        cmd
        + [
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            str(source / "%04d.png"),
            "-vf",
            "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1",
            "-frames:v",
            str(n),
            *codec,
            str(out / "Blender-MCP.mp4"),
        ],
        check=True,
    )
    job = read(w / "planned.json")
    # Both videos use Blender screenshots verbatim for all pointers.
    views = job["tasks"]["house"]["views"]
    keys = sorted(views, key=lambda k: Path(k).stem not in ("approach", "hero"))
    last = next(
        (
            w / k
            for k in keys
            if (w / k).resolve().is_relative_to(w.resolve()) and (w / k).is_file()
        ),
        None,
    )
    if not last:
        raise ValueError("missing render")
    with Image.open(last) as im:
        photo = im.convert("RGBA")
        card = Image.new("RGB", (1920, 1080), "#25292e")
        if photo.getextrema()[3][0] == 255 and photo.width / photo.height >= 1.46:
            card = ImageOps.fit(
                photo.convert("RGB"), card.size, Image.Resampling.LANCZOS
            )
        else:
            photo = ImageOps.contain(photo, card.size, Image.Resampling.LANCZOS)
            card.paste(
                photo, ((1920 - photo.width) // 2, (1080 - photo.height) // 2), photo
            )
    axons = [
        w / k
        for k in keys
        if Path(k).stem.startswith("axon_")
        and (w / k).resolve().is_relative_to(w.resolve())
        and (w / k).is_file()
    ]
    pair = None
    if len(axons) == 2 and last not in axons:
        pair = Image.new("RGB", card.size, "#24292e")
        for i, path in enumerate(axons):
            with Image.open(path) as raw:
                tile = ImageOps.contain(
                    raw.convert("RGBA"), (960, 1040), Image.Resampling.LANCZOS
                )
                pair.paste(
                    tile,
                    (i * 960 + (960 - tile.width) // 2, (1080 - tile.height) // 2),
                    tile,
                )
    # Scale the recorded timeline to 16 seconds and hold the selected result for four.
    tail = (
        "[1:v]split=2[plansrc][herosrc];[herosrc]trim=start_frame=1,setpts=PTS-STARTPTS[intro];[plansrc]trim=end_frame=1,setsar=1,format=yuv420p,loop=loop=39:size=1:start=0,setpts=N/(24*TB)[plans];"
        if pair
        else ""
    )
    offset = "intro" if pair else "1:v"
    count = 56 if pair else 96
    tail += (
        f"[{offset}]setsar=1,scale=3840:2160,zoompan=z='1+0.038*on/{count}':"
        f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={count}:s=1920x1080:fps=24,setsar=1,format=yuv420p[end];"
    )
    tail += (
        "[build][plans][end]concat=n=3:v=1:a=0[v]"
        if pair
        else "[build][end]concat=n=2:v=1:a=0[v]"
    )
    vf = (
        f"[0:v]crop={width}:{height}:{x}:{y},scale=1920:1080:flags=lanczos,setsar=1,"
        "fps=24,tpad=stop_mode=clone:stop=2,trim=end_frame=384,setpts=PTS-STARTPTS,format=yuv420p[build];"
        + tail
    )
    subprocess.run(
        cmd
        + [
            "-framerate",
            f"{n}/16",
            "-start_number",
            "1",
            "-i",
            str(source / "%04d.png"),
            "-f",
            "rawvideo",
            "-s",
            "1920x1080",
            "-pix_fmt",
            "rgb24",
            "-r",
            "24",
            "-i",
            "-",
            "-filter_complex",
            vf,
            "-map",
            "[v]",
            "-frames:v",
            "480",
            *codec,
            str(out / "AutoDesign-20s.mp4"),
        ],
        input=(pair.tobytes() if pair else b"") + card.tobytes(),
        check=True,
    )


if __name__ == "__main__":
    encode(Path(sys.argv[1]))
