"""Mounts and stacks: each optic on the smallest catalogue mount that holds it, stacks joined at their anchors."""

from __future__ import annotations

import pytest

from optodraw.hardware import catalog
from optodraw.hardware.stack import mount_for, tube_for


def test_each_optic_takes_the_smallest_mount_that_holds_it():
    assert mount_for("mirror", 10.0) == "mount_km100"     # 25.4 mm
    assert mount_for("mirror", 4.0) == "mount_km05"
    assert mount_for("lens", 16.0) == "mount_lmr2"
    assert mount_for("mirror", 25.0) is None               # past 2 in: the present look stays
    assert mount_for("cube", 5.0) == "cage_cube_16mm"      # 12.7 mm: the 20 mm cube of the 16 mm cage
    assert mount_for("rotation", 10.0) == "rotation_mount_1in"
    assert mount_for("rotation", 12.0) is None             # 30.5 mm: past the 1 in rotation mount
    assert mount_for("iris", 9.0) == "iris_post"           # a 22.9 mm opening: the 25 mm iris
    assert mount_for("iris", 10.5) is None                 # 26.7 mm: past its widest opening
    assert mount_for("filter", 8.0) == "filter_mount_1in"  # 20.3 mm: the 1 in filter plate
    assert mount_for("objective", 10.0) == "mount_lmr1_rms"     # 25.4 mm: an RMS objective, Ø24 mm
    assert mount_for("objective", 10.5) is None                 # 26.7 mm: past the RMS class
    assert mount_for("tube", 8.0) == "clamp_sm1tc"              # a tube up to Ø30.5 mm: the SM1 tube in its clamp
    assert mount_for("tube", 13.0) is None
    assert [tube_for(units) for units in (4.0, 10.0, 14.5, 40.0)] == ["tube_sm1l05", "tube_sm1l10", "tube_sm1l20",
                                                                      "tube_sm1l30"]   # the nearest length by ratio


def _part_alone(part):
    from optodraw import Scene
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = Scene(title="t", width=60, height=40, platform="free_space")
    scene.add(part)
    renderer = ThreeJsRenderer(scene)
    data = renderer._collect_scene_data()
    return next(i for i in data if i.get("stack")), renderer.page_constants(data).beam_plane


# Each replica part, its catalogue mount and the glass seated in it (None: the mount is the whole look).
REPLICAS = [("PBS", {}, "cage_cube_30mm", "glass_cube_1in"),
            ("PBS", {"aperture": 5.0}, "cage_cube_16mm", "glass_cube_20mm"),
            ("NonPolarizingBeamSplitter", {}, "cage_cube_30mm", "glass_cube_1in"),
            *[(name, {}, "rotation_mount_1in", "glass_waveplate_1in")
              for name in ("WavePlate", "HalfWavePlate", "QuarterWavePlate")],
            *[(name, {}, "rotation_mount_1in", "glass_polarizer_1in") for name in ("Polarizer", "Analyzer")],
            ("Laser", {}, "laser_module", None), ("Photodiode", {}, "photodiode_housing", None),
            ("Iris", {}, "iris_post", None), ("FiberCollimator", {}, "mount_km100", "fiber_collimator"),
            ("Filter", {}, "filter_mount_1in", "glass_filter_1in"), ("NDFilter", {}, "filter_mount_1in", "glass_nd_1in"),
            *[(name, {}, "camera_compact", None) for name in ("Camera", "CameraSensor", "CMOSCamera")],
            ("PowerMeter", {}, "power_head_round", None), ("Objective", {}, "mount_lmr1_rms", "objective_rms"),
            ("Objective", {"style": "mitutoyo"}, "mount_lmr1_w26", "objective_w26_10x"),
            ("BeamDump", {}, "beam_dump", None), ("LensTube", {}, "clamp_sm1tc", "tube_sm1l10"),
            ("LensTube", {"length": 20.0}, "clamp_sm1tc", "tube_sm1l20"),
            ("KinematicMount", {}, "mount_km200", None), ("KinematicMount", {"optic_diameter": 10.0}, "mount_km100", None)]
# The port a window, a lens, a sensor or an objective's nose sits on.
WINDOW = {"Laser": "out", "Photodiode": "in", "FiberCollimator": "out", "Camera": "in", "CameraSensor": "in",
          "CMOSCamera": "in", "PowerMeter": "in", "Objective": "out", "BeamDump": "in", "KinematicMount": "in"}


@pytest.mark.parametrize("name, kwargs, mount, glass", REPLICAS)
def test_every_replica_part_stands_in_its_catalogue_mount_at_the_beam(name, kwargs, mount, glass):
    import optodraw
    from optodraw.hardware.stack import Placement, world_anchor

    part = getattr(optodraw, name)(center=(0, 0), **kwargs)
    item, beam = _part_alone(part)
    at = part.ports()[WINDOW[name]].center.x if name in WINDOW else 0.0
    models = [geo["model"] for geo in item["stack"]]
    assert models[:2 if glass else 1] == [mount, glass][:2 if glass else 1], models
    assert any(m.startswith("post_tr_") for m in models), models
    mount_geo = item["stack"][0]
    placed = Placement(mount_geo["model"], tuple(mount_geo["position"]), tuple(mount_geo["rotation"]))
    front = placed
    if glass:
        seated = item["stack"][1]
        held = Placement(seated["model"], tuple(seated["position"]), tuple(seated["rotation"]))
        assert world_anchor(held, "optic") == pytest.approx(world_anchor(placed, "optic"), abs=1e-6)   # seated
        front = held
    # on the beam point: the optic, or an objective's nose (its focus is one working distance beyond it)
    face = "nose" if glass and "nose" in catalog.models()[glass].anchors else "optic"
    assert world_anchor(front, face) == pytest.approx((at, beam, 0.0), abs=1e-6)
    if glass:
        if "fiber" in catalog.models()[glass].anchors:      # the fibre comes in behind the lens: the beam leaves +x
            assert world_anchor(held, "fiber")[0] < at - 5.0
    drawn = item["geometry"].get("children") or []                  # no drawn look left but an iris's own blades
    assert all(child.get("role") == "blades" for child in drawn), item["geometry"]
    if glass and glass.startswith("glass_cube_"):     # the coating on the diagonal x = y (CAD) that turns +x to +y
        import numpy as np

        from optodraw.hardware.glb import read_glb

        mesh = read_glb(catalog.models()[glass].path("glb"))                 # glTF: CAD y is -z, in metres
        coat = {v for face, look in zip(mesh.faces, mesh.face_looks) if look == "coating_dielectric" for v in face}
        assert coat and np.abs(mesh.vertices[sorted(coat)] @ (1.0, 0.0, 1.0)).max() < 1e-4


@pytest.mark.parametrize("style", ["rms", "mitutoyo"])
def test_an_objective_with_no_catalogue_model_of_its_power_keeps_its_drawn_look(style):
    """The catalogue holds the 10x of each style; a 20x on a post keeps the drawn objective, with its own colour ring,
    rather than wear the 10x model and its yellow ring."""
    import optodraw

    item, _ = _part_alone(optodraw.Objective(center=(0, 0), magnification=20, style=style))
    models = [geo["model"] for geo in item["stack"]]
    assert not any(m.startswith(("objective_", "mount_lmr1_")) for m in models), models
    assert {"band", "front_lens"} <= {child.get("role") for child in item["geometry"]["children"]}


def test_each_catalogue_lens_is_the_choice_for_its_own_focal_length():
    from optodraw.hardware.stack import glass_for

    lenses = {k: e for k, e in catalog.models().items() if e.optic and e.optic["kind"] == "lens"}
    assert len(lenses) >= 30
    for key, entry in lenses.items():
        optic = entry.optic
        form = "bi" if optic["form"] in ("bcx", "bcv") else "plano"
        assert glass_for("lens", optic["diameter"] / 2.54, form, optic["focal"] / 2.54) == key


def test_glass_takes_the_next_class_up_and_skips_what_the_catalogue_lacks():
    from optodraw.hardware.stack import glass_for

    assert glass_for("mirror", 8.0) == "glass_mirror_flat_1in"                       # 20.3 mm: the Ø1 in class
    assert glass_for("mirror", 10.0, "concave", 100 / 2.54) == "glass_mirror_concave_1in_f100"
    assert glass_for("mirror", 10.0, "convex") is None
    assert glass_for("mirror", 25.0) is None                                         # past Ø2 in
    assert glass_for("lens", 10.0, "bi", None) == glass_for("lens", 10.0, "bi", 0) == "glass_lens_bcx_1in_f50"
    assert glass_for("lens", 20.0, "bi", -40.0) is None                              # no Ø2 in bi-concave
    assert glass_for("plate", 10.0) == "glass_plate_1in"
    assert glass_for("plate", 5.0) is None                                           # the plate is Ø1 in only
    assert glass_for("cube", 9.0) == "glass_cube_1in"                                # 22.9 mm: past the 20 mm cube
    assert glass_for("cube", 20.0) is None                                           # no 2 in cube in a cage cube


def test_a_plano_lens_keeps_its_form_through_save_and_load():
    from optodraw import Lens, Scene
    from optodraw.schema import scene_from_spec, scene_to_spec

    scene = Scene(title="t", width=60, height=40, platform="free_space")
    scene.add(Lens(center=(0, 0), form="plano"))
    spec = scene_to_spec(scene)
    lens = next(n for n in scene_from_spec(spec).walk() if getattr(n, "component_type", "") == "Lens")
    assert lens.form == "plano"
    spec["components"][0].pop("form")                                              # a scene saved before form
    lens = next(n for n in scene_from_spec(spec).walk() if getattr(n, "component_type", "") == "Lens")
    assert lens.form == "bi"
    with pytest.raises(ValueError, match="form"):
        Lens(form="meniscus")
    def outline(**kw):
        return Lens(**kw).geometry_2d()["children"][0]["d"]

    assert outline(form="plano").count(" Q ") == 1 and outline().count(" Q ") == 2   # one curved face, one flat
    assert " L " not in outline() and " L " in outline(focal_length=-30)             # a concave lens has a rim
    assert outline(focal_length=-30, form="plano").count(" Q ") == 1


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
    holder = next(p for p in parts if p.model.startswith("holder_ph_m_"))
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
        assert any(m.startswith("post_tr_m_") for m in models) and any(m.startswith("holder_ph_m_") for m in models), models


def test_a_post_top_stands_above_its_holder_or_no_holder_is_used():
    from optodraw.hardware.stack import choose_post

    assert choose_post(18.0) is None                       # a PH20/M, the shortest, would swallow the mount
    name, bottom, holder = choose_post(52.0)
    anchors = catalog.models()[holder].anchors
    assert bottom + catalog.models()[name].bounds[5] == pytest.approx(52.0)
    assert anchors["insert_max"].origin[2] <= bottom <= anchors["insert_min"].origin[2]
    assert anchors["bore_top"].origin[2] <= 52.0


def _roles(tree):
    if isinstance(tree, dict):
        if tree.get("role"):
            yield tree["role"]
        for value in tree.get("children") or []:
            yield from _roles(value)


def test_the_ligo_mirrors_hold_their_optics_in_km100_class_mounts_on_posts():
    from optodraw.hardware.stack import world_anchor, Placement
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    renderer = ThreeJsRenderer(_ligo())
    data = renderer._collect_scene_data()
    beam = renderer.page_constants(data).beam_plane
    mirrors = [i for i in data if i.get("sid", "").startswith(("mirror", "partialmirror"))]
    assert len(mirrors) == 6                                                  # 2 end mirrors, 4 partial mirrors
    for item in mirrors:
        models = [geo["model"] for geo in item["stack"]]
        assert models[0] == "mount_km100" and any(m.startswith("post_tr_m_") for m in models), models
        assert not {"plate", "knob", "glass", "coating"} & set(_roles(item["geometry"]))   # drawn mount, glass gone
        mount, glass = item["stack"][:2]
        placed = Placement(mount["model"], tuple(mount["position"]), tuple(mount["rotation"]))
        assert world_anchor(placed, "optic")[1] == pytest.approx(beam + (item.get("lift") or 0.0))   # at the beam
        assert glass["model"].startswith(("glass_mirror_", "glass_plate_")), models
        seated = Placement(glass["model"], tuple(glass["position"]), tuple(glass["rotation"]))
        assert world_anchor(seated, "optic") == pytest.approx(world_anchor(placed, "optic"), abs=1e-6)


def test_a_lens_sits_in_an_lmr_class_mount_and_a_flip_mirror_keeps_its_look():
    from optodraw import FlipMirror, Lens, Scene
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = Scene(title="t", width=100, height=60, platform="free_space")
    scene.add(Lens(center=(-20, 0), focal_length=50))
    scene.add(FlipMirror(center=(20, 0)))
    data = {i["sid"]: i for i in ThreeJsRenderer(scene)._collect_scene_data() if i.get("sid")}
    assert data["lens1"]["stack"][0]["model"] == "mount_lmr1"
    assert not any(geo["model"].startswith("mount_") for geo in data["flipmirror1"]["stack"])
    assert "plate" in set(_roles(data["flipmirror1"]["geometry"]))


def test_automatic_spacing_makes_room_for_the_real_mounts():
    from optodraw import Mirror, Scene
    from optodraw.core.view_layout import automatic_spacing
    from optodraw.hardware.stack import footprint_radius

    scene = Scene(title="t", width=100, height=60, platform="free_space")
    scene.add(Mirror(center=(0, 0)))
    scene.add(Mirror(center=(10, 0)))
    radius = footprint_radius(Mirror())
    assert radius > 9.0                                       # a KM100-class mount is 49.9 mm across
    assert automatic_spacing(scene, 0.0) == pytest.approx(2 * radius / 10.0)


def test_a_table_scene_keeps_spacing_1_and_warns():
    from optodraw import Mirror, OpticalTable, Scene
    from optodraw.core.view_layout import display_scene

    scene = Scene(title="t", width=200, height=200, platform="free_space")
    scene.add(OpticalTable(center=(0, 0), length=150, width=100))
    scene.add(Mirror(center=(0, 0)))
    scene.add(Mirror(center=(20, 0)))
    scene.set_view_layout({"3d": {"spacing": "auto"}})
    with pytest.warns(UserWarning, match="table"):
        assert display_scene(scene, "3d") is scene


def test_a_flipped_mirror_turns_its_mount_with_its_glass():
    """The editor's Flip puts the coated face on the other side: the mount goes behind it, turned (a mirrored KM
    mount does not exist)."""

    import math

    from optodraw import Mirror, Scene
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    from optodraw import Lens

    def stack(part, flip: bool, vertical: bool = False) -> list[dict]:
        scene = Scene(title="t", width=80, height=60, platform="free_space")
        placed = scene.add(part)
        placed.flip_horizontal, placed.flip_vertical = flip, vertical
        item = next(i for i in ThreeJsRenderer(scene)._collect_scene_data() if i.get("sid") == part.component_type.lower() + "1")
        return item["stack"]

    plain, flipped = stack(Mirror(center=(0, 0)), False), stack(Mirror(center=(0, 0)), True)
    assert plain[0]["model"] == flipped[0]["model"] == "mount_km100"
    assert flipped[0]["position"][0] == pytest.approx(-plain[0]["position"][0])
    assert flipped[0]["position"][2] == pytest.approx(-plain[0]["position"][2])
    for a, b in ((plain[0], flipped[0]), (plain[1], flipped[1])):               # the coated face turns round too
        assert math.cos(b["rotation"][1] - a["rotation"][1]) == pytest.approx(-1.0)
    # a tilted mirror, flipped: the mount and the glass make the same half turn about the part's own vertical
    import numpy as np

    from optodraw.hardware.stack import _turn

    tilted, back = stack(Mirror(center=(0, 0), rotation_y=30.0), False), stack(Mirror(center=(0, 0), rotation_y=30.0), True)
    for a, b in zip(tilted[:2], back[:2]):
        assert np.allclose(_turn(b["rotation"]), _turn(a["rotation"]) @ _turn((0.0, math.pi, 0.0)))
    lens, turned = stack(Lens(center=(0, 0), form="plano"), False), stack(Lens(center=(0, 0), form="plano"), True)
    assert lens[1]["model"].startswith("glass_lens_pcx_")
    assert math.cos(turned[1]["rotation"][1] - lens[1]["rotation"][1]) == pytest.approx(-1.0)   # the curve faces back
    from optodraw import PBS

    # a cube's mirror image puts its coated diagonal on the other diagonal: a quarter turn; two flips cancel
    plain, tilted = (stack(PBS(center=(0, 0), **kw), False) for kw in ({}, {"rotation_y": 30.0}))
    assert math.sin(plain[1]["rotation"][1]) == pytest.approx(0.0, abs=1e-9)    # unflipped: the glass's own diagonal
    for flips in ((True, False), (False, True)):
        cube, back = stack(PBS(center=(0, 0)), *flips), stack(PBS(center=(0, 0), rotation_y=30.0), *flips)
        assert math.cos(cube[1]["rotation"][1] - plain[1]["rotation"][1]) == pytest.approx(0.0, abs=1e-9)
        assert np.allclose(_turn(back[1]["rotation"]) @ _turn((0.0, math.pi / 2, 0.0)), _turn(tilted[1]["rotation"])) \
            or np.allclose(_turn(back[1]["rotation"]), _turn(tilted[1]["rotation"]) @ _turn((0.0, math.pi / 2, 0.0)))
    both = stack(PBS(center=(0, 0)), True, True)
    assert math.sin(both[1]["rotation"][1] - plain[1]["rotation"][1]) == pytest.approx(0.0, abs=1e-9)


def _stack_of(part) -> tuple[dict, list[dict]]:
    from optodraw import Scene
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = Scene(title="t", width=80, height=60, platform="free_space")
    scene.add(part)
    item = next(i for i in ThreeJsRenderer(scene)._collect_scene_data() if i.get("stack"))
    return item, item["stack"]


def test_a_raised_mirror_lifts_its_mount_and_glass_and_takes_a_longer_post():
    """``z`` raises a part above the beam plane: its CAD mount and glass rise with it, and the post reaches up."""

    from optodraw import Mirror

    _, level = _stack_of(Mirror(center=(0, 0)))
    _, raised = _stack_of(Mirror(center=(0, 0), z=12.0))
    for a, b in zip(level[:2], raised[:2]):                                    # the mount and its glass
        assert b["position"][1] - a["position"][1] == pytest.approx(12.0)
    post = lambda stack: next(p["model"] for p in stack if p["model"].startswith("post_tr_m_"))   # noqa: E731
    assert int(post(raised).rsplit("_", 1)[1]) > int(post(level).rsplit("_", 1)[1])               # a longer post, in mm


@pytest.mark.parametrize("angle", [135.0, 180.0, -120.0])
def test_a_mirror_turned_past_a_right_angle_keeps_its_mount_behind_it(angle):
    """A part with no tilt is turned about the vertical only: its rotation is (0, yaw, 0) at every angle, and the
    CAD mount, the glass and the post take that yaw. (Another Euler triple of the same turn would put a number
    that is not the yaw in the middle.)"""

    import math

    from optodraw import Mirror

    item, stack = _stack_of(Mirror(center=(0, 0), angle=angle))
    assert item["rotation"] == pytest.approx([0.0, math.radians(angle), 0.0])
    assert "tilted" not in item
    for placed in stack:
        assert placed["rotation"] == pytest.approx([0.0, math.radians(angle), 0.0])


def test_a_tilted_mirror_tilts_its_mount_and_glass_and_its_post_stays_upright():
    """A turn out of the table plane (``rotation_y``) turns the CAD mount and the glass with the part; the post
    under them stands upright, with its top under the tilted mount."""

    from optodraw import Mirror

    item, tilted = _stack_of(Mirror(center=(0, 0), rotation_y=30.0))
    assert item["tilted"]
    for placed in tilted[:2]:
        assert placed["rotation"] == pytest.approx(item["rotation"])
    for placed in tilted[2:]:
        assert placed["rotation"][0] == pytest.approx(0.0) and placed["rotation"][2] == pytest.approx(0.0)
    _, level = _stack_of(Mirror(center=(0, 0)))
    assert tilted[0]["position"] != pytest.approx(level[0]["position"])        # the mount turned about the optic


@pytest.mark.parametrize("standard", ["metric", "imperial"])
def test_a_post_is_cut_shorter_but_never_stretched(standard):
    import numpy as np

    from optodraw.hardware.stack import post_stack

    for rise in np.arange(2.0, 300.0, 0.5):                               # mm from the board to the post top
        for part in post_stack((0.0, rise / 2.54, 0.0), 0.0, 0.0, standard):
            assert part.scale[1] <= 1.0 + 1e-9, (rise, part)


@pytest.mark.parametrize("standard", ["metric", "imperial"])
def test_every_rise_in_the_catalogue_range_stands_in_a_holder(standard):
    """PH holders from 20 mm (1 in) to 100 mm (4 in) with the TR posts reach every rise from 30 to 230 mm."""

    import numpy as np

    from optodraw.hardware.stack import post_stack

    for rise in np.arange(30.0, 230.0, 0.5):
        parts = post_stack((0.0, rise / 2.54, 0.0), 0.0, 0.0, standard)
        assert any(p.model.startswith("holder_ph_") for p in parts), (rise, [p.model for p in parts])
        assert all(p.scale == (1.0, 1.0, 1.0) for p in parts), (rise, parts)


def test_kin_of_a_replica_part_keeps_its_drawn_look():
    import optodraw

    for name in ("Pinhole", "ApertureStop"):                # kin of the iris, but a plate in a holder, not an iris
        assert getattr(optodraw, name)(center=(0, 0)).hardware() is None, name
    # cameras, but a cooled one and an array, not compact ones; a wave plate, but in a cage plate, not on a post
    for name in ("EMCCD", "SPADArray", "CageWavePlate"):
        part = getattr(optodraw, name)(center=(0, 0))
        assert part.hardware() is None and part.geometry_3d()["children"], name


def test_an_iris_on_its_cad_ring_closes_its_blades_to_its_opening():
    from optodraw import Iris

    blades = Iris(center=(0, 0), aperture_diameter=3.0).geometry_3d()["children"][0]
    assert blades["role"] == "blades" and min(p[0] for p in blades["points"]) == pytest.approx(1.5)


def test_a_fibre_into_a_cad_collimator_ends_at_its_receptacle():
    """The fibre meets the FC receptacle of the CAD collimator, not the part's port in the air behind it."""

    import optodraw
    from optodraw.hardware.stack import Placement, world_anchor
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = optodraw.Scene(title="t", width=120, height=40, platform="free_space")
    collimator = scene.add(optodraw.FiberCollimator(center=(0, 0)))
    spool = scene.add(optodraw.FiberSpool(center=(-40, 10)))
    scene.route((spool, "in"), (collimator, "in"), kind="fiber")
    data = ThreeJsRenderer(scene)._collect_scene_data()
    fibre = next(i for i in data if i.get("cable"))
    geo = next(g for i in data for g in i.get("stack", []) if g.get("model") == "fiber_collimator")
    plug = world_anchor(Placement(geo["model"], tuple(geo["position"]), tuple(geo["rotation"])), "fiber")
    assert (fibre["points"][-1][0], fibre["points"][-1][2]) == pytest.approx((plug[0], plug[2]), abs=1e-6)
