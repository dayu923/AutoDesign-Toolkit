import shutil
from pathlib import Path

import pymupdf
import pytest
from PIL import Image
from shapely.geometry import box
from autodesign.data import Building, Style, digest, read
from autodesign.geometry import base, facade, furnish
from autodesign.parse import inspect, parse
from autodesign.scene import compose
from autodesign.check import image_ok, model_ok
from autodesign.cli import keys, pending

demo = Path(__file__).resolve().parents[1] / "examples/demo/input"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "住宅 A"
    shutil.copytree(demo, root / "input")
    w = root / "workspace"
    return w, parse(root, w / "design")


@pytest.mark.parametrize(
    "case", ["units", "height", "holes", "floor", "opening", "wall", "id"]
)
def test_invalid(case):
    obj = read(demo / "building.json")
    f, g = obj["floors"]
    if case == "units":
        obj["units"] = "cm"
    if case == "height":
        obj["stairs"][0]["rise"] += 1
    if case == "holes":
        g["holes"] = []
    if case == "floor":
        g["elevation"] += 10
    if case == "opening":
        f["openings"][0][1] = 0
    if case == "wall":
        f["walls"][0][0][0] = 50
    if case == "id":
        g["id"] = f["id"]
    with pytest.raises(ValueError):
        Building.model_validate(obj)


def test_projection(project):
    w, b = project
    for fid, kind, _, x, y, z, X, Y, Z in base(b):
        assert x < X and y < Y and z < Z
        if fid == "L1" and kind == "slab":
            assert all(
                not box(x, y, X, Y).intersection(box(*hole)).area
                for hole in b.floors[1].holes
            )
        if fid == "L0" and kind.startswith("wall"):
            assert all(
                not box(x, y, X, Y).intersection(box(*o[1:])).area
                for o in b.floors[0].openings
            )


def test_contract(project):
    w, b = project
    j = compose(w, b)
    tasks = j["tasks"]
    assert len(tasks["house"]["views"]) == 6
    assert sum(len(v["views"]) for k, v in tasks.items() if k.startswith("V")) == 0
    assert all(v["build"][: len(base(b))] == base(b) for v in tasks.values())
    j2 = compose(w, b, "V01", "high", full=True)
    assert keys(j, "base") == keys(j2, "base") and keys(j, "house") != keys(j2, "house")
    assert j2["tasks"]["house"]["views"]["renders/front.png"]["size"] == [3840, 2560]
    assert j2["tasks"]["V01"]["views"]["candidates/V01_front.png"]["size"] == [960, 640]
    assert not model_ok(base(b), dict(blend={}, glb={}))


def test_material_and_furniture(project):
    w, b = project
    s = read(demo / "style.json")
    assert len({str(facade(b, v)) for v in Style.model_validate(s).variants}) == 3
    s["variants"][1]["mode"] = "bands"
    with pytest.raises(ValueError):
        Style.model_validate(s)
    layout = read(demo / "furniture.json")
    layout["bed"] *= 2
    with pytest.raises(ValueError):
        furnish(b, layout)


def test_pdf(project):
    w, b = project
    src = w.parent / "input/中文 图.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.draw_rect((10, 20, 200, 25), fill=(0, 0, 0))
        page.draw_rect((1, 1, 400, 600))
        page.insert_text((20, 120), "abc")
        doc.save(src)
    h = digest(src)
    data = inspect(src, w)["pages"][0]
    assert (
        len(data["candidates"]) == 1
        and data["text"].strip() == "abc"
        and digest(src) == h
    )


def test_repair(project):
    w, b = project
    j = compose(w, b)
    (w / "models").mkdir()
    file = w / "models/V01.blend"
    file.write_bytes(b"changed")
    state = {"V01": keys(j, "V01"), "V01.blend": "old"}
    assert pending(w, j, state, ["V01"])["tasks"]["V01"]["build"]
    p = w / "bad.png"
    Image.new("RGB", (100, 100)).save(p)
    p.with_suffix(".json").write_text("{}")
    assert not image_ok(p, {}, "hash")


def test_auto_layout(project):
    from autodesign.geometry import layout_rooms

    w, b = project
    placed, issues = layout_rooms(b, {})
    assert placed["living"] and placed["bed"]
    furnish(b, placed)


def test_camera(project):
    from autodesign.data import save

    w, b = project
    save(w.parent / "input/cameras.json", {"room_living": {"pos": [0.11, 0.11, 1.4]}})
    with pytest.raises(ValueError, match="camera"):
        compose(w, b)


def test_stair_and_projection(project):
    from autodesign.check import stair_conflicts, check_projection

    w, b = project
    parts = base(b)
    assert check_projection(b.model_dump(), parts)
    assert not check_projection(b.model_dump(), parts[1:])
    assert not stair_conflicts(parts)
    tread = next(p for p in parts if p[1] == "stair")
    assert stair_conflicts(parts + [[tread[0], "wall", *tread[2:]]])


def test_mcp_control_offline(tmp_path):
    from autodesign.live import control

    assert control(tmp_path, "status") == {"state": "offline"}
    with pytest.raises(RuntimeError):
        control(tmp_path, "replay")
    with pytest.raises(ValueError):
        control(tmp_path, "start")


def test_three_levels_and_scopes(project):
    from autodesign.delivery import Brief, choose

    w, b = project
    third = b.floors[-1].model_copy(deep=True)
    third.id = "L2"
    third.spaces = []
    b.floors.append(third)
    views = {
        name: {}
        for name in [
            "plan_L0",
            "axon_L0",
            "plan_L1",
            "axon_L1",
            "plan_L2",
            "axon_L2",
            "approach",
            "room_living",
            "rear",
        ]
    }
    assert len([v for v in choose(b, views, Brief()) if v.startswith("plan_")]) == 3
    assert list(choose(b, views, Brief(rooms=["living"]))) == ["room_living"]
    assert list(choose(b, views, Brief(domain="facade"))) == ["approach", "rear"]
    assert list(choose(b, views, Brief(views=["plan_L0", "plan_L0"]))) == ["plan_L0"]
    with pytest.raises(ValueError, match="上限"):
        choose(b, views, Brief(limit=3))
    with pytest.raises(ValueError):
        Brief(domain="landscape")
    with pytest.raises(ValueError):
        choose(b, views, Brief(floors=["missing"]))


def test_curated_sheets(project):
    from autodesign.delivery import sheet
    from autodesign.data import save

    w, b = project
    save(w.parent / "brief.json", dict(views=["plan_L0"]))
    views = compose(w, b)["tasks"]["house"]["views"]
    assert list(views) == ["renders/plan_L0.png"]
    file, v = next(iter(views.items()))
    (w / "renders").mkdir()
    Image.new("RGBA", tuple(v["size"])).save(w / file)
    result = sheet(w, file, v, b.model_dump())
    assert result.mode == "RGB" and len(result.getcolors(100000)) > 10


def test_block_before_blender(project, monkeypatch):
    from autodesign import cli
    from autodesign.data import save

    w, b = project
    root = w.parent
    src = root / "input/building.json"
    obj = read(src)
    obj["floors"][0]["walls"].append(
        [[5000, 3000], [5100, 3000], [5100, 4000], [5000, 4000]]
    )
    save(src, obj)
    monkeypatch.setattr(
        cli, "execute", lambda *a: pytest.fail("must not launch Blender")
    )
    for cmd in ["check", "plan", "run", "build", "package", "repair", "resume"]:
        monkeypatch.setattr("sys.argv", ["autodesign", cmd, "--project", str(root)])
        assert cli.main() == 2
        assert read(root / "reports/preflight.json")["conflicts"][0]["riser"] == 1
        assert not (w / "planned.json").exists()
    save(src, b.model_dump())
    monkeypatch.setattr("sys.argv", ["autodesign", "check", "--project", str(root)])
    assert cli.main() == 0


def test_two_flights(project):
    from autodesign.check import check_projection, stair_conflicts

    w, original = project
    data = original.model_dump()
    data["stairs"][0].update(runs=[8, 9], rise=3200 / 17)
    data["floors"][1]["holes"] = [[5000, 3000, 7700, 4000], [6700, 4000, 7700, 6080]]
    b = Building.model_validate(data)
    parts = base(b)
    steps = [p for p in parts if p[1] == "stair"]
    assert len(steps) == 16
    assert steps[7][3:5] == [6700, 3000]
    assert steps[-1][6:8] == [7700, 6080]
    assert steps[-1][-1] + b.stairs[0].rise == pytest.approx(3200)
    assert check_projection(b.model_dump(), parts) and not stair_conflicts(parts)
    assert all(
        t["build"][: len(parts)] == parts for t in compose(w, b)["tasks"].values()
    )


def test_check_requires_input(tmp_path, monkeypatch, capsys):
    from autodesign.cli import main

    monkeypatch.setattr("sys.argv", ["autodesign", "check", "--project", str(tmp_path)])
    assert main() == 2
    assert "input/building.json" in capsys.readouterr().err
    assert not (tmp_path / "workspace").exists()


def test_runtime_rejects_corrupt_download(tmp_path, monkeypatch):
    from io import BytesIO
    from autodesign import runtime

    monkeypatch.setattr(runtime.platform, "system", lambda: "Linux")
    monkeypatch.setattr(runtime.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(
        runtime.urllib.request, "urlopen", lambda *a, **kw: BytesIO(b"truncated")
    )
    monkeypatch.setattr(runtime, "unpack", lambda *_: pytest.fail("unverified archive"))
    with pytest.raises(RuntimeError, match="校验失败"):
        runtime.install(tmp_path, tmp_path / "blender-4.5.3", "blender")
    assert not list(tmp_path.iterdir())


def test_runtime_explicit_blender(tmp_path, monkeypatch):
    from autodesign import runtime
    import sys

    monkeypatch.setenv("BLENDER", sys.executable)
    assert Path(runtime.resolve_blender(tmp_path)).samefile(sys.executable)
    monkeypatch.setenv("BLENDER", str(tmp_path / "missing"))
    with pytest.raises(RuntimeError, match="BLENDER"):
        runtime.resolve_blender(tmp_path / "new")


def test_runtime_check_skips_blender(tmp_path, monkeypatch):
    from autodesign import cli, runtime

    monkeypatch.setenv("AUTODESIGN_HOME", str(tmp_path / "runtime"))
    monkeypatch.setattr(
        runtime, "resolve_blender", lambda *_: pytest.fail("started Blender")
    )
    shutil.copytree(demo, tmp_path / "input")
    monkeypatch.setattr("sys.argv", ["autodesign", "check", "--project", str(tmp_path)])
    assert cli.main() == 0
    assert not (tmp_path / "runtime").exists()


def test_portable_results(tmp_path, monkeypatch):
    from autodesign.results import begin, collect
    from autodesign.data import save

    monkeypatch.setenv("AUTODESIGN_HOME", str(tmp_path / "app"))
    root = Path(begin()["project"])
    w = root / "workspace"
    save(w / "design/building.json", {"project_id": "新居"})
    (w / "精选").mkdir()
    photo = w / "精选/01.jpg"
    photo.write_bytes(b"one")
    job = {"sheets": {"render": "精选/01.jpg"}, "preset": "standard"}
    base = tmp_path / "作品"
    first = collect(root, job, base, keep=True)
    assert not first["cleaned"] and photo.exists()
    with pytest.raises(ValueError):
        collect(root, job, w)
    with pytest.raises(FileNotFoundError):
        collect(root, dict(job, pdf=True), base)
    assert photo.exists() and len(list(base.iterdir())) == 1
    photo.write_bytes(b"two")
    second = collect(root, job, base)
    assert second["cleaned"] and not root.exists()
    assert (base / "新居 - 概念稿/01.jpg").read_bytes() == b"one"
    assert (base / "新居 - 概念稿 (2)/01.jpg").read_bytes() == b"two"


def test_results_preserve_existing_project(tmp_path, monkeypatch):
    from autodesign.results import collect
    from autodesign.data import save
    from autodesign import movie

    root = tmp_path / "existing"
    save(root / "workspace/design/building.json", {"project_id": "住宅"})
    photo = root / "workspace/精选/01.jpg"
    photo.parent.mkdir()
    photo.write_bytes(b"sample")

    def encode(project):
        (project / "video").mkdir()
        for name in ("Blender-MCP.mp4", "AutoDesign-20s.mp4"):
            (project / "video" / name).write_bytes(b"sample")

    monkeypatch.setattr(movie, "encode", encode)
    result = collect(
        root, {"sheets": {"a": "精选/01.jpg"}}, tmp_path / "output", video=True
    )
    assert len(result["files"]) == 3 and not result["cleaned"] and photo.exists()


def test_pdf_coordinates_are_preserved_across_variants(project):
    w, b = project
    original = compose(w, b)
    b.evidence = [dict(origin_pt=[40, 60], mm_per_pt=26)]
    mapped = compose(w, b)
    assert mapped["paper_y_down"] and not original["paper_y_down"]
    assert keys(mapped, "base") != keys(original, "base")
    for name, task in mapped["tasks"].items():
        assert task["build"] == original["tasks"][name]["build"]
    for v in mapped["tasks"]["house"]["views"].values():
        if v.get("mode") in ("plan", "axon"):
            assert v["paper_y_down"] and v["pos"][1] > v["target"][1]


def test_rotated_pdf_uses_visible_sheet_coordinates(tmp_path):
    path = tmp_path / "rotated.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=300, height=500)
        page.draw_rect((10, 20, 50, 30), fill=(0, 0, 0))
        page.set_rotation(90)
        doc.save(path)
    wall = inspect(path, tmp_path)["pages"][0]["candidates"][0]
    assert set(wall) == {(480, 10), (480, 50), (470, 50), (470, 10)}


@pytest.mark.parametrize("pdf", [False, True])
def test_plan_direction_guard(project, pdf):
    from autodesign.check import check_orientation
    from autodesign.data import save

    w, b = project
    if pdf:
        b.evidence = [dict(origin_pt=[30, 60], mm_per_pt=23)]
    job = compose(w, b)
    view = job["default"]
    assert (view["pos"][1] > view["target"][1]) == pdf
    job["paper_y_down"] = not pdf
    with pytest.raises(ValueError, match="图纸来源"):
        check_orientation(job, b.model_dump())
    for mode in ("plan", "axon"):
        key = mode + "_" + b.floors[0].id
        save(
            w.parent / "input/cameras.json", {key: {"pos": [1, -20 if pdf else 20, 30]}}
        )
        with pytest.raises(ValueError, match="相机方向"):
            compose(w, b)
