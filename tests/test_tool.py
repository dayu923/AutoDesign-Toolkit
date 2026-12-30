import shutil
from pathlib import Path
from zipfile import ZipFile

import ezdxf
import pymupdf as pdf
import pytest

from autodesign.art import check_pdf
from autodesign.cli import begin, finish, prepare
from autodesign.io import ROOT, B, W, digest, geometry, inspect, inventory, read, write
from autodesign.models import Contract, Design
from autodesign.plan import plan
from autodesign.runner import execute


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    prepare(Path("."))
    write("input/要求.md", "庭院总平面、绿化图、两张A0、源文件")
    return tmp_path


def fixture(shape=0, fmt="dxf"):
    pts = (
        [[0, 0], [20, 0], [20, 15], [0, 15]]
        if not shape
        else [[0, 0], [30, 0], [18, 16], [0, 12]]
    )
    d = ezdxf.new("R2018", units=6)
    d.layers.add("红线")
    line = d.modelspace().add_lwpolyline(pts, close=True, dxfattribs={"layer": "红线"})
    block = d.blocks.new("test")
    block.add_arc((0, 0), 2, 0, 90)
    d.modelspace().add_blockref("test", (3, 3))
    d.modelspace().add_text("庭院")
    d.saveas("input/base.dxf")
    ir = dict(
        schema_version="1.0",
        project_id="garden",
        revision=1,
        units="m",
        coordinate_system="local",
        north=0.0,
        source_hash=digest(Path("input/base.dxf")),
        boundary_handle=line.dxf.handle,
        site_boundary=pts,
        source_to_design_transform=1.0,
        design_entities=[
            dict(
                stable_id="tree",
                geometry=[[4, 5]],
                type="plant",
                layer="AD-PLANT",
                material_id="leaf",
                height=3.0,
                radius=1.2,
                source="概念",
            ),
            dict(
                stable_id="walk",
                geometry=[[1, 1], [12, 1], [12, 3], [1, 3]],
                type="path",
                layer="AD-PATH",
                material_id="stone",
                source="概念",
            ),
        ],
        materials={"leaf": "#6b9959", "stone": "#957446"},
        assumptions=["合成场地"],
        provenance="test",
    )
    write(W / "draft.json", ir)

    def item(k, kind, sub, ext, n=1, **kw):
        return dict(
            id=k,
            kind=kind,
            subtype=sub,
            name=k,
            formats=dict(target=ext),
            quantity=dict(target=n),
            requirements=["r"],
            validation_rule_ids=["v"],
            **kw,
        )

    return Contract(
        schema_version="1.0",
        project_id="garden",
        revision=1,
        sources=inventory(),
        project=dict(domain="landscape", theme="庭院"),
        requirements=[
            dict(
                id="r",
                text="图",
                file="input/要求.md",
                quote="庭院",
                locator="1",
                confidence=1.0,
            )
        ],
        acceptance_rules=[
            dict(id="v", requirement_id="r", method="review", expected="核对")
        ],
        deliverables=[
            item("base", "file", "cad", fmt, filenames=["庭院." + fmt]),
            item("map", "drawing", "plan", "svg", pages=[1]),
            item("green", "drawing", "traffic" if shape else "green", "svg", pages=[2]),
            item("pages", "board", "board", None, 2, dimensions="A0"),
            item("pdf", "file", "board_pdf", "pdf", filenames=["展板.pdf"]),
        ],
    )


def record(c):
    return execute(c, "record", "DESIGN", W / "draft.json")


@pytest.mark.parametrize("shape", [0, 1])
def test_project(project, shape):
    c = fixture(shape)
    record(c)
    data = execute(c, "run")
    assert data["status"] == "NEEDS_REVIEW", data["tasks"]
    folder = Path(finish(c)["delivery"])
    assert Path(finish(c)["delivery"]) == folder
    assert (folder / "待复核文件/展板.pdf").is_file()
    assert not (folder / "提交文件").exists()
    assert folder.name.startswith("待复核-") and (folder / "验收报告.md").is_file()
    assert not (folder / "input").exists() and not (folder / "workspace").exists()
    assert not any(Path("output").iterdir())
    write(
        W / "review.json",
        dict(
            fingerprint=data["fingerprint"],
            reviewer="fixture",
            evidence={"v": "synthetic test"},
        ),
    )
    assert execute(c, "package")["status"] == "PASS"
    assert len(list(Path("output").rglob("*.pdf"))) == 1
    formal = Path(finish(c)["delivery"])
    assert formal.name.startswith("正式交付-") and list(
        (formal / "提交文件").glob("*.pdf")
    )
    cad = W / "results/base/1.dxf"
    stamp = cad.stat().st_mtime_ns
    c.deliverables[-1].name = "新标题"
    assert execute(c, "resume")["status"] == "NEEDS_REVIEW"
    assert cad.stat().st_mtime_ns == stamp
    (W / "results/pdf/1.pdf").write_bytes(b"bad")
    assert execute(c, "validate")["status"] == "PARTIAL"
    with pytest.raises(ValueError, match="未完成任务"):
        finish(c)
    assert execute(c, "repair")["status"] == "NEEDS_REVIEW"
    draft = read(W / "draft.json")
    draft["design_entities"][0]["geometry"] = [[6, 6]]
    write(W / "draft.json", draft)
    record(c)
    assert execute(c, "resume")["status"] == "NEEDS_REVIEW"
    assert cad.stat().st_mtime_ns != stamp


def test_park(project):
    raw = fixture().model_dump()
    for item in raw["deliverables"]:
        if item["kind"] == "board":
            item["quantity"] = dict(min=2, max=2, target=2)
        if item["id"] == "pdf":
            item["quantity"]["target"] = 2
            item["filenames"] = ["一.pdf", "二.pdf"]
    for i in range(15):
        raw["deliverables"].append(dict(raw["deliverables"][1], id=f"map{i}"))
    for k, sub, views in [
        ("views", "perspective", ["entry", "aerial", "night", "season", "court"]),
        ("front", "elevation", ["east", "south", "west"]),
    ]:
        raw["deliverables"].append(
            dict(
                raw["deliverables"][1],
                id=k,
                subtype=sub,
                views=views,
                formats=dict(target="png"),
                quantity=dict(target=len(views)),
            )
        )
    c = Contract.model_validate(raw)
    assert c.totals["drawing"]["target"] == 25 and c.totals["drawing"]["exact"] is None
    assert c.totals["board"]["exact"] == 2 and c.totals["file"]["target"] == 3
    assert plan(c)["views"]["dependencies"] == ["SCENE"]


def test_recover_dimension_block():
    from autodesign.art import restore_dimensions

    doc = ezdxf.new()
    layer = int(doc.layers.get("0").dxf.handle, 16)
    header = dict(entity="BLOCK", name="*D42", ownerhandle=[88])
    point = dict(
        entity="POINT", ownerhandle=[88], layer=[layer], handle=[4096], x=1, y=2, z=3
    )
    restore_dimensions(doc, [header, point])
    restore_dimensions(doc, [header, point])
    assert len(doc.blocks.get("*D42")) == 1
    assert doc.entitydb["1000"].dxf.location == (1, 2, 3)
    with pytest.raises(ValueError, match="不支持"):
        restore_dimensions(
            doc, [dict(header, name="*D43"), dict(point, entity="UNKNOWN")]
        )


def test_contract(project):
    raw = fixture().model_dump()
    raw["relations"] = [dict(type="contains", parent="map", child="green")]
    assert Contract.model_validate(raw).totals["drawing"]["target"] == 1
    raw["relations"].append(dict(type="depends_on", parent="green", child="map"))
    with pytest.raises(ValueError):
        Contract.model_validate(raw)
    raw["relations"] = []
    raw["deliverables"][0]["formats"]["allowed"] = ["dwg", "ai"]
    with pytest.raises(ValueError):
        Contract.model_validate(raw)
    raw["deliverables"][0]["formats"]["allowed"] = []
    raw["deliverables"][0]["quantity"]["min"] = 2
    with pytest.raises(ValueError):
        Contract.model_validate(raw)


def test_bounds(project):
    fixture()
    ir = Design.model_validate(read(W / "draft.json"))
    ir.design_entities[0].geometry = [[120.0, 0.0]]
    with pytest.raises(ValueError):
        geometry(ir, Path("input/base.dxf"))
    ir.source_to_design_transform = 0.001
    with pytest.raises(ValueError):
        geometry(ir, Path("input/base.dxf"))


def test_unknown(project):
    c = fixture()
    c.project.domain = "mechanical"
    assert execute(c, "run")["status"] == "BLOCKED"


def test_inspect(project):
    with ZipFile("input/室内.docx", "w") as z:
        z.writestr(
            "word/document.xml", "<doc><tbl><p><t>卧室图至少两张</t></p></tbl></doc>"
        )
    with pdf.open() as d:
        d.new_page().insert_text((70, 80), "Architecture")
        d.save("input/building.pdf")
    Path("input/bad.dwg").write_text("fake")
    rows = inspect()
    assert any(r["error"] for r in rows if r["type"] == "dwg")
    for r in rows:
        if r["type"] in ["docx", "pdf"]:
            assert ("卧室" if r["type"] == "docx" else "Architecture") in (
                Path(r["evidence"]) / "data.json"
            ).read_text()
    with pytest.raises(ValueError):
        check_pdf(Path("input/building.pdf"), 1, W)
    Path("workspace/link").symlink_to(Path.cwd() / "input")
    with pytest.raises(ValueError):
        prepare(Path("."))


@pytest.mark.skipif(not shutil.which("dxf2dwg"), reason="LibreDWG unavailable")
def test_dwg(project):
    c = fixture(fmt="dwg")
    record(c)
    s = execute(c, "run")["tasks"]["base"]
    assert s["status"] == "PASSED", s


@pytest.mark.skipif(
    not B.exists() and not shutil.which("blender"), reason="Blender unavailable"
)
def test_scene(project):
    c = fixture()
    item = c.deliverables[1]
    item.subtype = "perspective"
    item.formats.target = "png"
    item.views = ["aerial", "night", "season", "east", "south", "west"]
    item.quantity.target = len(item.views)
    item.pages = [1, 1, 1, 2, 2, 2]
    c.deliverables[-1].quantity.target = 2
    c.deliverables[-1].filenames = ["展板1.pdf", "展板2.pdf"]
    record(c)
    s = execute(c, "stage", "render")["tasks"]
    assert s["map"]["status"] == "PASSED", s
    assert len({v for k, v in s["map"]["outputs"].items() if k.endswith(".png")}) == 6
    outcome = execute(c, "resume")
    assert outcome["status"] == "NEEDS_REVIEW", outcome["tasks"]
    assert len(outcome["files"]) == 3
    with pdf.open(W / "results/pdf/2.pdf") as doc:
        assert "02" in doc[0].get_text()
        assert read(W / "results/pdf/2.layout.json")[0]["board"] == 2

    from PIL import Image

    with Image.open(W / "results/map/1.png") as im:
        assert any(
            g > r + 12 and g > b + 12
            for r, g, b in im.convert("RGB").get_flattened_data()
        )


def test_interior():
    c = Contract.model_validate(read(ROOT / "tests/interior.json"))
    tasks = plan(c)
    assert "night" not in tasks
    assert "night" in tasks["perspective"]["deliverable_ids"]
    assert c.totals["drawing"]["min"] == 2 and c.totals["file"]["exact"] == 1


def test_retry(project, monkeypatch):
    from autodesign import runner

    c = fixture()
    record(c)
    original = runner.vector
    attempts = []

    def flaky(ir, item, p):
        attempts.append(item.id)
        if len(attempts) < 3:
            raise OSError("transient")
        original(ir, item, p)

    monkeypatch.setattr(runner, "vector", flaky)
    assert execute(c, "stage", "map")["tasks"]["map"]["status"] == "PASSED"
    assert attempts == ["map"] * 3


def test_review_guard(project):
    c = fixture()
    record(c)
    data = execute(c, "run")
    write(W / "review.json", {"status": "PASS", "fingerprint": data["fingerprint"]})
    assert execute(c, "package")["status"] == "NEEDS_REVIEW"
    assert not any(Path("output").iterdir())
    Path("input/要求.md").write_text("更新")
    with pytest.raises(ValueError):
        execute(c, "resume")


def test_block_and_default_scale(project):
    from autodesign.art import signature

    fixture()
    d = ezdxf.readfile("input/base.dxf")
    before = signature(d)
    ref = d.modelspace().query("INSERT").first
    ref.dxf.xscale = 1.0
    assert signature(d) == before
    ref.dxf.xscale = 1.2
    assert signature(d) != before
    ref.dxf.xscale = 1.0
    d.blocks.get("test")[0].dxf.radius = 5
    assert signature(d) != before


def test_analysis_requires_evidence(project):
    from autodesign.analysis import vector

    c = fixture()
    ir = Design.model_validate(read(W / "draft.json"))
    item = c.deliverables[1]
    item.subtype = "sight"
    with pytest.raises(ValueError):
        vector(ir, item, W / "rays.svg")
    item.subtype = "elevation_data"
    with pytest.raises(ValueError):
        vector(ir, item, W / "levels.svg")
    ir.elevations = [dict(point=[1, 1], z=0), dict(point=[11, 1], z=0.12)]
    vector(ir, item, W / "levels.svg")
    assert "1.20%" in (W / "levels.svg").read_text()


def test_layout_overlap(project):
    from autodesign.art import board

    txt = W / "caption.txt"
    write(txt, "庭院测试")
    p = W / "board.pdf"
    board("展板", [[("标题", txt)]], p)
    layout = p.with_suffix(".layout.json")
    write(layout, read(layout) * 2)
    with pytest.raises(ValueError, match="重叠"):
        check_pdf(p, 1, W)


def test_separate_projects(tmp_path):
    assert begin(tmp_path) != begin(tmp_path)
    with pytest.raises(ValueError, match="工具目录外"):
        prepare(ROOT)
    with pytest.raises(ValueError, match="工具目录外"):
        begin(ROOT)


def test_layer_export(tmp_path):
    from PIL import Image

    from autodesign.layers import check_psd, write_psd

    p = tmp_path / "图.psd"
    image = Image.new("RGB", (64, 48), "red")
    cells = [("Plan", (10, 6, 32, 42))]
    write_psd(p, image, cells)
    boxes = [("Paper", (0, 0, 64, 48)), *cells]
    with Image.open(p) as f:
        offset = f.layers[1][3][0].offset
    with p.open("r+b") as f:
        f.seek(offset)
        f.write(bytes(1))
    with pytest.raises(ValueError, match="图层损坏"):
        check_psd(p, image, boxes)
    p.write_bytes(b"fake")
    with pytest.raises(OSError):
        check_psd(p, image, boxes)
