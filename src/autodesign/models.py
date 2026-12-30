from graphlib import TopologicalSorter
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    model_validator,
)

ID = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
Text = Annotated[str, Field(min_length=1)]
Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Origin = Literal["explicit", "inferred", "recommended", "user_override"]


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, str_strip_whitespace=True
    )


class Source(Model):
    file: Text
    sha256: Hash
    type: Text


class Requirement(Model):
    id: ID
    text: Text
    file: Text
    locator: Text
    quote: Text
    source: Origin = "explicit"
    confidence: float = Field(ge=0, le=1)
    required: bool = True
    uncertainty: str | None = None


class Quantity(Model):
    min: NonNegativeInt | None = None
    max: NonNegativeInt | None = None
    target: PositiveInt | None = Field(default=None, le=100)
    source: Origin = "explicit"

    @model_validator(mode="after")
    def bounds(self):
        seq = [x for x in (self.min, self.target, self.max) if x is not None]
        if seq != sorted(seq):
            raise ValueError("数量越界")
        return self


class Formats(Model):
    allowed: list[ID] = []
    target: ID | None = None
    source: Origin = "inferred"


class Item(Model):
    id: ID
    kind: Literal["drawing", "board", "file", "text", "process", "content"]
    subtype: ID
    name: Text
    required: bool = True
    quantity: Quantity
    target_source: Origin = "inferred"
    formats: Formats
    dimensions: str | None = None
    requirements: list[ID] = Field(min_length=1)
    validation_rule_ids: list[ID] = Field(min_length=1)
    pages: list[PositiveInt] = []
    views: list[
        Literal[
            "aerial",
            "entry",
            "court",
            "night",
            "season",
            "east",
            "south",
            "west",
            "north",
        ]
    ] = []
    min_chars: NonNegativeInt = 0
    filenames: list[Annotated[str, Field(pattern=r'^[^/\\:*?"<>|.]+\.[a-z0-9]+$')]] = []

    @model_validator(mode="after")
    def check(self):
        f = self.formats
        if f.allowed and f.target and f.target not in f.allowed:
            raise ValueError("格式不在可选项")
        for arr in [self.views, self.filenames]:
            if arr and (len(arr) != self.quantity.target or len(set(arr)) != len(arr)):
                raise ValueError("数量或重复")
        if any(not x.endswith("." + str(f.target)) for x in self.filenames):
            raise ValueError("文件后缀")
        return self


class Relation(Model):
    type: Literal["contains", "one_of", "depends_on", "may_share", "embedded_in"]
    parent: ID
    child: ID


class Rule(Model):
    id: ID
    requirement_id: ID
    method: Text
    expected: Text
    severity: Literal["required", "advisory"] = "required"


class Project(Model):
    domain: ID
    theme: Text
    area: float | None = None
    units: str | None = None
    constraints: list[str] = []


class Contract(Model):
    schema_version: Literal["1.0"]
    project_id: ID
    revision: PositiveInt
    sources: list[Source] = Field(min_length=1)
    project: Project
    requirements: list[Requirement] = Field(min_length=1)
    deliverables: list[Item] = Field(min_length=1)
    relations: list[Relation] = []
    assumptions: list[str] = []
    unresolved: list[str] = []
    acceptance_rules: list[Rule] = Field(min_length=1)
    totals: dict = {}

    @model_validator(mode="after")
    def refs(self):
        files = {s.file for s in self.sources}
        req = {x.id for x in self.requirements}
        items = {x.id: x for x in self.deliverables}
        rules = {x.id: x.requirement_id for x in self.acceptance_rules}
        if [len(x) for x in (files, req, items, rules)] != list(
            map(
                len,
                (
                    self.sources,
                    self.requirements,
                    self.deliverables,
                    self.acceptance_rules,
                ),
            )
        ):
            raise ValueError("重复 ID")
        if (
            any(r.file not in files for r in self.requirements)
            or set(rules.values()) != req
        ):
            raise ValueError("缺证据或规则")
        if len({k.casefold() for k in items}) != len(items):
            raise ValueError("ID 大小写冲突")
        graph = {k: set() for k in items}
        exclude = set()
        for r in self.relations:
            p, c = r.parent, r.child
            if p not in items or c not in items or p == c:
                raise ValueError("关系引用错误")
            if r.type in ("contains", "depends_on", "one_of"):
                graph[p].add(c)
            if r.type in ("contains", "one_of") and items[p].kind == items[c].kind:
                exclude.add(c)
                a, b = items[p].quantity, items[c].quantity
                if (a.target or a.max) is not None and (b.target or b.min or 0) > (
                    a.target or a.max
                ):
                    raise ValueError("子项数量越界")
        list(TopologicalSorter(graph).static_order())
        self.totals = {}
        for i in items.values():
            if (
                i.id in ("DESIGN", "SCENE", "REVIEW")
                or not set(i.validation_rule_ids) <= rules.keys()
                or set(i.requirements) != {rules[k] for k in i.validation_rule_ids}
            ):
                raise ValueError("交付引用错误")
            if i.id in exclude:
                continue
            t = self.totals.setdefault(
                i.kind, dict(min=0, max=0, target=0, unknown=[], exact=0)
            )
            q = i.quantity
            for k in ("min", "max", "target"):
                n = getattr(q, k)
                if k != "target" and (q.source != "explicit" or not i.required):
                    n = None
                t[k] = None if n is None or t[k] is None else t[k] + n
            if (
                q.min is None
                or q.min != q.max
                or q.source != "explicit"
                or not i.required
            ):
                t["unknown"].append(i.id)
                t["exact"] = None
            elif t["exact"] is not None:
                t["exact"] += q.min
        return self


Point = Annotated[list[float], Field(min_length=2, max_length=2)]


class Entity(Model):
    stable_id: ID
    type: Literal["path", "plant", "zone", "light", "seat", "structure", "paving"]
    geometry: list[Point] = Field(min_length=1)
    layer: ID
    properties: dict = {}
    material_id: ID
    source: Text
    status: Literal["existing", "proposed"] = "proposed"
    height: float = Field(default=0.1, gt=0)
    radius: float = Field(default=0.5, gt=0)


class Design(Model):
    schema_version: Literal["1.0"]
    project_id: ID
    revision: PositiveInt
    units: Literal["m"]
    coordinate_system: Literal["local"]
    north: float | None = None
    source_hash: Hash
    boundary_handle: Text
    site_boundary: list[Point] = Field(min_length=3)
    source_to_design_transform: float = Field(gt=0)
    existing_features: list[dict] = []
    elevations: list[dict] = []
    design_entities: list[Entity] = Field(min_length=1)
    materials: dict[ID, Annotated[str, Field(pattern="^#[a-fA-F0-9]{6}$")]]
    plant_specs: dict = {}
    views: dict = {}
    analysis_notes: dict[ID, list[Text]] = {}
    assumptions: list[str]
    provenance: Text
