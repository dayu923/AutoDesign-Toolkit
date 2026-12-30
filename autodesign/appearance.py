"""Raster assets for the Blender viewport. Generated locally for each session."""

from PIL import Image, ImageDraw, ImageFilter
import numpy as np


def prepare(folder):
    points = [
        (20, 20),
        (20, 175),
        (61, 136),
        (91, 203),
        (121, 190),
        (91, 124),
        (151, 124),
    ]
    mask = Image.new("L", (224, 224))
    draw = ImageDraw.Draw(mask)
    draw.polygon(points, 255)
    draw.line(points + [points[0]], 255, 16, joint="curve")
    for x, y in points:
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), 255)
    shadow = Image.new("RGBA", mask.size)
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(6)).point(lambda n: n * 0.38))
    img = Image.new("RGBA", mask.size)
    img.alpha_composite(shadow, (2, 5))
    img.paste("white", mask=mask)
    ImageDraw.Draw(img).polygon(points, "#101010")
    img.resize((96, 96), Image.Resampling.LANCZOS).save(folder / "pointer.png")
    rng = np.random.default_rng(9)
    y, x = np.indices((1024, 1024))
    for key, base in [
        ("floor", [223, 193, 163]),
        ("oak", [198, 152, 110]),
        ("stone", [207, 204, 196]),
    ]:
        if key == "stone":
            lum = rng.normal(0, 2, x.shape) - ((x % 256 < 2) | (y % 256 < 2)) * 31
        else:
            seam = (y + ((x // 80) % 3) * 190) % 512
            lum = (
                rng.normal(0, 2, x.shape)
                + rng.normal(0, 5, 1024)[x]
                + 4 * np.sin(x * 0.65 + np.sin(y * 0.018))
                + rng.normal(0, 6, (13, 4))[x // 80, y // 512]
            )
            if key == "floor":
                lum -= ((x % 80 < 2) | (seam < 2)) * 27
        Image.fromarray(np.clip(lum[:, :, None] + base, 0, 255).astype("uint8")).save(
            folder / f"{key}.png"
        )
