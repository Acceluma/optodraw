"""Tables know their holes: metric (M6 on 25 mm) and imperial (1/4-20 on 1 in), in the 3D view's 10 units = 1 in."""

from __future__ import annotations

import pytest

from optodraw import Beam, Laser, Mirror, OpticalTable, Scene


def test_a_metric_table_has_25_mm_holes_and_finds_the_nearest():
    t = OpticalTable(center=(0, 0), length=100, width=60, holes="metric")
    assert t.hole_pitch == pytest.approx(25 / 2.54)
    x0, y0 = t.hole(0, 0)
    assert t.hole(1, 0) == pytest.approx((x0 + 25 / 2.54, y0))
    assert t.nearest_hole((x0 + 4.0, y0 - 4.0)) == (0, 0)


def test_holes_follow_a_turned_table():
    t = OpticalTable(center=(50, 20), angle=90, length=100, width=60)
    x0, y0 = t.hole(0, 0)
    assert t.hole(1, 0) == pytest.approx((x0, y0 + 10.0))        # turned 90 degrees, columns run up
    assert t.nearest_hole(t.hole(3, 2)) == (3, 2)


def test_an_old_table_keeps_its_imperial_pitch():
    assert OpticalTable(center=(0, 0)).hole_pitch == 10.0
    scene = Scene(title="t", width=200, height=200, platform="free_space")
    scene.add(OpticalTable(center=(0, 0)))
    loaded = Scene.from_spec(scene.to_spec())
    assert next(n for n in loaded.walk() if isinstance(n, OpticalTable)).holes == "imperial"
    scene.add(OpticalTable(center=(0, 200), holes="metric"))
    tables = [n for n in Scene.from_spec(scene.to_spec()).walk() if isinstance(n, OpticalTable)]
    assert [t.holes for t in tables] == ["imperial", "metric"]


def test_a_solid_plate_is_one_colour_and_a_table_has_its_dark_side():
    from optodraw import Breadboard

    board = Breadboard(center=(0, 0), length=60, width=40)
    body, top = board.geometry_3d()["children"]
    assert body["material"]["color"] == top["material"]["color"] == board.color       # one block of aluminium
    table = OpticalTable(center=(0, 0), length=60, width=40, thickness=10)
    body, top = table.geometry_3d()["children"]
    assert body["material"]["color"] == table._side_color() != top["material"]["color"]   # a steel skin on its core


def test_a_300_mm_metric_breadboard_has_12_by_12_holes_half_a_pitch_from_its_edges():
    from optodraw import Breadboard

    board = Breadboard(center=(0, 0), length=300 / 2.54, width=300 / 2.54, holes="metric")   # MB3030/M
    assert (board.columns, board.rows) == (12, 12)
    x0, y0 = board.hole(0, 0)
    assert (x0 + board.length / 2) * 2.54 == pytest.approx(12.5)


@pytest.mark.parametrize("make", [lambda: Mirror(center=(0, 0)), lambda: Mirror(center=(0, 0), angle=30),
                                  lambda: Laser(center=(0, 0), angle=30)], ids=["mirror", "mirror-30", "laser-30"])
def test_on_a_hole_the_post_axis_is_on_the_hole(make):                     # Review Focus 5
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = Scene(title="t", width=120, height=80, platform="free_space")
    table = scene.add(OpticalTable(center=(0, 0), length=100, width=60, holes="metric"))
    scene.add(make(), on=(table, 3, 2))
    posts = [geo for item in ThreeJsRenderer(scene)._collect_scene_data() for geo in item.get("stack") or []
             if geo.get("model", "").startswith("post_tr_")]
    assert len(posts) == 1
    x, _, z = posts[0]["position"]
    assert (x, -z) == pytest.approx(table.hole(3, 2), abs=1e-6)             # the view's z is the scene's -y


def test_on_a_hole_that_does_not_exist_names_the_table_size():
    scene = Scene(title="t", width=120, height=80, platform="free_space")
    table = scene.add(OpticalTable(center=(0, 0), length=100, width=60))
    with pytest.raises(ValueError, match="columns"):
        scene.add(Mirror(center=(0, 0)), on=(table, 99, 0))


def test_the_lab_bench_has_150_parts_on_holes():
    from bench_scenes import lab_bench_150

    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = lab_bench_150()
    table = next(n for n in scene.walk() if isinstance(n, OpticalTable))
    parts = [n for n in scene.walk() if not isinstance(n, (Beam, OpticalTable))]
    posts = [geo["position"] for item in ThreeJsRenderer(scene)._collect_scene_data() for geo in item.get("stack") or []
             if geo.get("model", "").startswith("post_tr_")]
    assert len(parts) == 150 and len(posts) == 150
    for x, _, z in posts:
        assert (x, -z) == pytest.approx(table.hole(*table.nearest_hole((x, -z))), abs=1e-6)


@pytest.mark.parametrize("mm, holes", [(450, 18), (175, 7), (1350, 54), (675, 27)])
def test_a_metric_board_has_one_hole_every_25_mm(mm, holes):
    board = OpticalTable(center=(0, 0), length=mm / 2.54, width=375 / 2.54, holes="metric")
    assert (board.columns, board.rows) == (holes, 15)


def test_the_vector_grid_draws_every_hole_the_table_has():
    from optodraw.renderers.vector3d_solids import hole_grid, nodes

    import numpy as np

    table = OpticalTable(center=(0, 0), length=675 / 2.54, width=375 / 2.54, holes="metric")
    grids = [hole_grid(geo) for geo, _ in nodes(table.geometry_3d(), np.eye(4)) if hole_grid(geo) is not None]
    assert [len(centres) for centres, _ in grids] == [table.columns * table.rows]


def test_a_table_saved_before_tables_knew_their_holes_keeps_its_holes():
    scene = Scene(title="t", width=160, height=100, platform="free_space")
    scene.add(OpticalTable(center=(0, 0)))
    spec = scene.to_spec()
    for entry in spec["components"]:
        entry.pop("holes", None)                                           # as a scene saved before this branch
    loaded = next(n for n in Scene.from_spec(spec).walk() if isinstance(n, OpticalTable))
    assert loaded.hole_pitch == 10.0 and loaded.hole(0, 0)[0] == pytest.approx(-50.0)
