import pytest

from autodesign.studio import lanes, motion, world_point, SURFACES
from autodesign.movie import crop_viewport, validate_take
from autodesign.check import model_ok


@pytest.mark.parametrize("total", [1, 5, 8, 30, 59, 87, 99, 125, 413])
def test_cursor_continuity(total):
    n = lanes(total)
    assert 1 <= n <= 15
    for i in range(total):
        lane = i % n
        start, end, u, arc, _ = motion(i, total, lane)
        assert start == i and i <= end < total and u == arc == 0
        if i >= n:
            s, e, u, arc, _ = motion(i - 0.001, total, lane)
            assert s == i - n and e == i and u == 1 and abs(arc) < 1e-9
    assert motion(0, total, 1) is None


def test_material_response():
    assert SURFACES["metal"][1] > 0.7
    assert SURFACES["linen"][0] > SURFACES["ceramic"][0] > SURFACES["glass"][0]


def test_live_frames_separate_from_component_count():
    info = dict(state="complete", total=2, samples=3)
    steps = [[i, "part", [], [[12, 34]]] for i in range(1, 4)]
    validate_take(info, steps)
    with pytest.raises(ValueError):
        validate_take(info, steps[:2])
    with pytest.raises(ValueError):
        validate_take(info, [[i, "part", [], []] for i in range(1, 4)])
    x, y, w, h = crop_viewport((3360, 1866), (0, 184, 2773, 1629))
    assert w * 9 == h * 16 and x + w < 2773 and y + h < 1866 - 184
    with pytest.raises(ValueError):
        crop_viewport((100, 100), (0, 0, 110, 100))


def test_asymmetric_plan_world_coordinates():
    point = (8, 12, 3)
    assert world_point({}, point) == point
    assert world_point(dict(paper_y_down=True), point) == (8, -12, 3)
    part = ["A", "wall0", "wall", 6, 9, 0, 10, 15, 6]
    result = {
        fmt: {"0000_A_wall0": [8, -12, 3, 4, 6, 6, 1]} for fmt in ["blend", "glb"]
    }
    assert model_ok([part], result, True)
    assert not model_ok([part], result)


def test_sun_faces_entrance_in_both_coordinate_systems():
    from autodesign.studio import sun_direction

    x, y, z = sun_direction({})
    assert y > 0 and z < 0
    assert sun_direction({"paper_y_down": True}) == (x, -y, z)


def test_grass_is_separate_from_foliage_and_preview_uses_scene():
    from types import SimpleNamespace
    from autodesign.studio import surface_key, material_preview

    garden = {"domain": "landscape"}
    assert surface_key(garden, "box_slab", "green") == "lawn"
    assert surface_key(garden, "sphere_tree", "green") == "green"
    assert surface_key({}, "box_slab", "green") == "green"
    space = SimpleNamespace(shading=SimpleNamespace())
    material_preview(space)
    assert space.shading.type == "MATERIAL"
    assert space.shading.use_scene_world and space.shading.use_scene_lights


def test_cursor_has_dark_body_white_edge_and_handle(tmp_path):
    from autodesign.appearance import prepare
    from PIL import Image

    prepare(tmp_path)
    with Image.open(tmp_path / "pointer.png") as im:
        assert im.getpixel((0, 0))[3] < 10
        assert im.getpixel((7, 36))[0] > 200
        for xy in [(18, 35), (43, 78)]:
            r, g, b, a = im.getpixel(xy)
            assert r == g == b < 40 and a > 240
