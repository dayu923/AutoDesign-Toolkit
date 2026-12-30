from pathlib import Path
import json

import pytest

from autodesign import cli
from autodesign.concepts import Concept, geometry, DOMAINS
from autodesign.data import read, save
from autodesign.scene import concept_scene

EXAMPLES = read(Path(__file__).resolve().parents[1] / "examples/concepts.json")


@pytest.mark.parametrize("spec", EXAMPLES, ids=[e["domain"] for e in EXAMPLES])
def test_plan_without_residential_files(tmp_path, spec, monkeypatch, capsys):
    save(tmp_path / "brief.json", spec)
    monkeypatch.setattr(
        cli, "execute", lambda *_: pytest.fail("plan should not render")
    )
    for cmd in ("check", "plan"):
        monkeypatch.setattr("sys.argv", ["autodesign", cmd, "--project", str(tmp_path)])
        assert cli.main() == 0
        result = json.loads(capsys.readouterr().out)
        if cmd == "check":
            assert result["domain"] == spec["domain"]
    views = read(tmp_path / "workspace/design/render_plan.json")
    assert result["totals"]["final"] == len(views)
    assert all(
        v["caption"] in file
        for v, file in zip(views.values(), result["deliverables"], strict=True)
    )
    assert not (tmp_path / "input").exists()
    assert set(views) == set(spec.get("views", views))
    c = Concept.model_validate(spec)
    job = concept_scene(tmp_path / "workspace", c, "standard")
    base = job["tasks"]["base"]["build"]
    house = job["tasks"]["house"]["build"]
    assert base and house[: len(base)] == base
    assert all(max(v["size"]) == 2560 for v in job["tasks"]["house"]["views"].values())
    assert not any(part[1] == "roof" for part in house)
    for _, _, material, x, y, z, X, Y, Z in house:
        assert material in job["palette"]
        assert (
            0 <= x < X <= spec["size"][0]
            and 0 <= y < Y <= spec["size"][1]
            and -120 <= z < Z <= spec["size"][2]
        )


@pytest.mark.parametrize(
    "domain,kind",
    [
        (d, k)
        for d, ks in [
            ("product", ["speaker", "lamp", "bottle"]),
            ("furniture", ["table", "chair", "cabinet"]),
        ]
        for k in ks
    ],
)
def test_independent_models(domain, kind):
    c = Concept(domain=domain, project_id="单体", size=[450, 420, 870], kind=kind)
    parts, zones, _ = geometry(c)
    assert not zones and len(parts) >= 4
    for i, bound in enumerate(c.size):
        assert min(p[3 + i] for p in parts) == 0
        assert max(p[6 + i] for p in parts) == bound


def test_mixed_units_clearance(tmp_path, monkeypatch, capsys):
    spec = EXAMPLES[-1].copy()
    spec["modules"] = [
        {"kind": "desk", "center": [2000, 1800]},
        {"kind": "bench", "center": [2200, 1800]},
    ]
    save(tmp_path / "brief.json", spec)
    monkeypatch.setattr(
        cli, "execute", lambda *_: pytest.fail("should block before Blender")
    )
    monkeypatch.setattr("sys.argv", ["autodesign", "run", "--project", str(tmp_path)])
    assert cli.main() == 2
    assert "冲突" in capsys.readouterr().err
    assert not (tmp_path / "workspace/planned.json").exists()


def test_no_silent_truncation(tmp_path):
    assert {e["domain"] for e in EXAMPLES} == set(DOMAINS)
    with pytest.raises(ValueError, match="放不下"):
        geometry(Concept.model_validate(dict(EXAMPLES[0], count=60)))
    with pytest.raises(ValueError, match="上限"):
        concept_scene(
            tmp_path, Concept.model_validate(dict(EXAMPLES[-1], limit=1)), "preview"
        )
    c = Concept.model_validate(dict(EXAMPLES[5], limit=2))
    assert len(concept_scene(tmp_path, c, "preview")["tasks"]["house"]["views"]) == 2
    assert (
        "renders/side.png"
        not in concept_scene(tmp_path, Concept.model_validate(EXAMPLES[5]), "preview")[
            "tasks"
        ]["house"]["views"]
    )


def test_custom_geometry_and_camera(tmp_path):
    data = dict(
        domain="product",
        project_id="组合",
        size=[200, 200, 300],
        kind="custom",
        components=[
            dict(
                name="foot",
                shape="cylinder",
                material="metal",
                bounds=[0, 0, 0, 200, 200, 40],
            ),
            dict(
                name="body",
                shape="sphere",
                material="accent",
                bounds=[10, 10, 40, 190, 190, 300],
            ),
        ],
        views=["detail"],
        focus=[100, 100, 50, 180],
        accent="FF0000",
    )
    job = concept_scene(tmp_path, Concept.model_validate(data), "preview")
    assert job["palette"]["accent"] == "FF0000"
    assert job["tasks"]["house"]["views"]["renders/detail.png"]["target"] == [
        0.1,
        0.1,
        0.05,
    ]
    data["components"][1]["bounds"][-1] = 320
    with pytest.raises(ValueError, match="超出"):
        geometry(Concept.model_validate(data))
