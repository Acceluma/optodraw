"""Mounts and stacks: each optic on the smallest catalogue mount that holds it, stacks joined at their anchors."""

from __future__ import annotations

import pytest

from optodraw.hardware import catalog
from optodraw.hardware.stack import mount_for


def test_each_optic_takes_the_smallest_mount_that_holds_it():
    assert mount_for("mirror", 10.0) == "mount_km100"     # 25.4 mm
    assert mount_for("mirror", 4.0) == "mount_km05"
    assert mount_for("lens", 16.0) == "mount_lmr2"
    assert mount_for("mirror", 25.0) is None               # past 2 in: the present look stays


def test_every_mount_has_its_optic_and_post_anchors():
    models = catalog.models()
    for key in ("mount_km05", "mount_km100", "mount_km200", "mount_lmr05", "mount_lmr1", "mount_lmr2"):
        assert {"optic", "post_top"} <= set(models[key].anchors), key
    assert models["mount_km100"].anchors["optic"].origin[2] == pytest.approx(25.4)       # the drawing's optic centre


def test_the_optic_centre_sits_at_the_beam_height_on_a_real_stack():
    from optodraw.hardware.stack import stack, world_anchor

    parts = stack("mount_km100", optic=(0.0, 30.0, 0.0), yaw=0.0, board_top=0.0)
    mount = next(p for p in parts if p.model == "mount_km100")
    assert world_anchor(mount, "optic") == pytest.approx((0.0, 30.0, 0.0), abs=1e-6)
    post = next(p for p in parts if p.model.startswith("post_tr_m_"))
    assert world_anchor(post, "top") == pytest.approx(world_anchor(mount, "post_top"), abs=1e-6)
    holder = next(p for p in parts if p.model == "holder_ph_m_50")
    bottom = world_anchor(post, "bottom")[1]                   # the post sits in the holder's travel
    assert world_anchor(holder, "insert_max")[1] - 1e-6 <= bottom <= world_anchor(holder, "insert_min")[1] + 1e-6
    assert world_anchor(holder, "bottom")[1] == pytest.approx(0.0)


def test_a_turned_stack_keeps_its_post_under_the_mount():
    from optodraw.hardware.stack import stack, world_anchor

    parts = stack("mount_km100", optic=(10.0, 30.0, -5.0), yaw=1.2, board_top=2.0, standard="imperial")
    mount = next(p for p in parts if p.model == "mount_km100")
    post = next(p for p in parts if p.model.startswith("post_tr_") and p.model.endswith("in"))
    assert world_anchor(post, "top") == pytest.approx(world_anchor(mount, "post_top"), abs=1e-6)
    assert world_anchor(mount, "optic") == pytest.approx((10.0, 30.0, -5.0), abs=1e-6)


def test_below_the_shortest_stack_a_cut_post_stands_alone():
    from optodraw.hardware.stack import stack, world_anchor

    parts = stack("mount_km100", optic=(0.0, 12.0, 0.0), yaw=0.0, board_top=0.0)    # the post top 5.1 mm up
    assert [p.model for p in parts] == ["mount_km100", "post_tr_m_20"]
    mount, post = parts
    assert world_anchor(post, "top") == pytest.approx(world_anchor(mount, "post_top"), abs=1e-6)
    assert world_anchor(post, "bottom")[1] == pytest.approx(0.0, abs=1e-6)


def _ligo():
    import runpy
    from pathlib import Path

    return runpy.run_path(str(Path(__file__).resolve().parents[1] / "docs/examples/get-started/01-ligo.py"))["scene"]


def test_every_optic_on_a_post_stands_on_a_catalogue_post_in_its_holder():
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    data = ThreeJsRenderer(_ligo())._collect_scene_data()
    posted = [i for i in data if i.get("beamPlane") and i.get("baseMount", "post") == "post"]
    assert len(posted) >= 8
    for item in posted:
        models = [geo["model"] for geo in item["stack"]]
        assert any(m.startswith("post_tr_m_") for m in models) and "holder_ph_m_50" in models, models


def test_a_post_top_stands_above_its_holder_or_no_holder_is_used():
    from optodraw.hardware.stack import choose_post

    assert choose_post(30.0) is None                       # a 50 mm holder would swallow the mount
    name, bottom = choose_post(52.0)
    assert bottom + 20.0 == pytest.approx(52.0) and name == "post_tr_m_20"
