import hashlib
import json
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator
from shapely.geometry import Polygon, box
from shapely.ops import unary_union


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False))


def read(path):
    return json.loads(path.read_text())


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Variant(Model):
    id: Literal["V01", "V02", "V03"]
    mode: Literal["bands", "fins", "portal"]
    depth: int = Field(ge=80, le=600)


class Style(Model):
    style_label: str
    interior: str
    source: str
    wall: str = Field(pattern="^[0-9A-Fa-f]{6}$")
    accent: str = Field(pattern="^[0-9A-Fa-f]{6}$")
    trim: str = Field(pattern="^[0-9A-Fa-f]{6}$")
    variants: list[Variant] = Field(min_length=3, max_length=3)
    selected: str
    reason: str

    @model_validator(mode="after")
    def check(self):
        if (
            len({v.id for v in self.variants}) != 3
            or len({v.mode for v in self.variants}) != 3
            or self.selected not in [v.id for v in self.variants]
        ):
            raise ValueError("variants")
        return self


class Opening(NamedTuple):
    kind: Literal["window", "door", "gate"]
    x: int
    y: int
    X: int
    Y: int


class Space(NamedTuple):
    id: str
    x: int
    y: int
    X: int
    Y: int


Rect = tuple[int, int, int, int]


class Floor(Model):
    id: str = Field(pattern="^[A-Za-z0-9_-]+$")
    size: tuple[PositiveInt, PositiveInt]
    height: int = Field(ge=2700, le=6000)
    elevation: int = 0
    rear: int | None = None
    openings: list[Opening]
    spaces: list[Space]
    holes: list[Rect] = []
    walls: list[list[tuple[int, int]]] = Field(min_length=1)

    @model_validator(mode="after")
    def check(self):
        shapes = [Polygon(w) for w in self.walls]
        if any(
            not p.is_valid
            or not p.area
            or any(
                a != c and b != d
                for (a, b), (c, d) in zip(
                    p.exterior.coords, list(p.exterior.coords)[1:]
                )
            )
            for p in shapes
        ):
            raise ValueError("invalid orthogonal wall")
        region = box(0, 0, *self.size)
        merged = unary_union(shapes)
        if merged.area != sum(s.area for s in shapes):
            raise ValueError("overlapping walls")
        if self.rear is not None and not 0 < self.rear <= self.size[1]:
            raise ValueError("rear")
        for o in self.openings:
            if min(o.X - o.x, o.Y - o.y) < 40 or max(o.X - o.x, o.Y - o.y) < 150:
                raise ValueError("opening size")
            if not merged.touches(box(*o[1:])):
                raise ValueError("opening host")
        if merged.bounds != region.bounds:
            raise ValueError("尺寸与墙体不一致")
        for x, y, X, Y in [*self.holes, *[r[1:] for r in self.openings + self.spaces]]:
            p = box(x, y, X, Y)
            if (
                x >= X
                or y >= Y
                or not region.covers(p)
                or any(s.intersection(p).area for s in shapes)
            ):
                raise ValueError(f"overlap or bounds {p}")
            shapes.append(p)
        return self


class Stair(Model):
    lower: str
    upper: str
    start: tuple[int, int]
    runs: tuple[PositiveInt, PositiveInt] | tuple[PositiveInt, PositiveInt, PositiveInt]
    rise: float = Field(gt=0, allow_inf_nan=False)
    going: PositiveInt
    width: PositiveInt
    extra: int = Field(ge=0)


class Building(Model):
    schema_version: Literal["1.0"] = "1.0"
    project_id: str
    units: Literal["mm"] = "mm"
    coordinate_system: Literal["front-left,+x right,+y rear"] = (
        "front-left,+x right,+y rear"
    )
    orientation: float | None = None
    floors: list[Floor] = Field(min_length=1)
    stairs: list[Stair] = []
    assumptions: list[str]
    evidence: list[dict] = []

    @model_validator(mode="after")
    def check(self):
        ids = set()
        z = 0
        for f in self.floors:
            if f.elevation != z:
                raise ValueError("elevation")
            z += f.height
            for name in [f.id, *[r.id for r in f.spaces]]:
                if name in ids or not name.isascii() or not name.isalnum():
                    raise ValueError("id")
                ids.add(name)
        floors = {f.id: f for f in self.floors}
        for s in self.stairs:
            if (
                s.lower not in floors
                or s.upper not in floors
                or not floors[s.upper].holes
                or abs(
                    floors[s.upper].elevation
                    - floors[s.lower].elevation
                    - sum(s.runs) * s.rise
                )
                > 1e-6
            ):
                raise ValueError("stair")
        return self
