"""Your own hardware from parts and plain shapes: the plain shapes at their real size, in 2D, in 3D and in a saved
scene, and an assembly, a scene kept as one part. Sizes are in mm; 10 view units are 1 in, so 25.4 mm is 10 units."""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from optodraw import (Assembly, Beam, Breadboard, CageCube, CageRightAngleMirror, CageRods, Group, Laser, Lens,
                      Mirror, OpticalTable, Periscope, Scene, Shape, check_part_3d)
from optodraw.app.palette_groups import palette_place
from optodraw.app.session import EditorSession
from optodraw.assembly import AssemblyDefinition
from optodraw.catalog import component_catalog, describe_component
from optodraw.components.optics.cage import CUBE_HALF
from optodraw.core.component import LINK_TYPES
from optodraw.core.raytrace import trace_branched
from optodraw.layout import estimate_component_bounds
from optodraw.renderers.threejs_renderer import ThreeJsRenderer
from optodraw.renderers.vector3d_scene import scene_solids
from optodraw.renderers.vector3d_solids import tree_box
from optodraw.schema import scene_from_spec
from optodraw.symbols.schematic import build_schematic

# Each kind: its arguments, its plan box (x0, y0, x1, y1) and its 3D box in the viewer's frame (x, y up, z = -y of
# the plan), both in view units.
_SHAPES = {
    "box": ({"size_mm": (254.0, 127.0, 50.8)}, (-50, -25, 50, 25), ((-50, 0, -25), (50, 20, 25))),
    "cylinder": ({"size_mm": (50.8, 101.6)}, (-10, -10, 10, 10), ((-10, 0, -10), (10, 40, 10))),
    "plate": ({"size_mm": (304.8, 203.2, 12.7), "holes": [(-76.2, 25.4, 25.4)]}, (-60, -40, 60, 40),
              ((-60, 0, -40), (60, 5, 40))),
    "tube": ({"size_mm": (25.4,), "path": [(-127.0, 0.0, 76.2), (127.0, 0.0, 76.2)]}, (-55, -5, 55, 5),
             ((-50, 25, -5), (50, 35, 5))),
}


@pytest.mark.parametrize("kind", list(_SHAPES))
def test_a_shape_has_its_real_size_in_2d_and_3d(kind):
    # mutant: drop "/ MM_PER_UNIT" from the size in Shape.geometry_3d: every 3D box is 2.54 times too large
    arguments, plan, (low, high) = _SHAPES[kind]
    part = Shape(kind=kind, **arguments)
    assert estimate_component_bounds(part) == pytest.approx(plan)
    lowest, highest = tree_box(part.geometry_3d(), np.eye(4))        # the box the 3D viewer measures
    assert lowest.tolist() == pytest.approx(low, abs=1e-9)
    assert highest.tolist() == pytest.approx(high, abs=1e-9)
    assert check_part_3d(part) == []
    assert part.ports() == {}


def test_a_bent_tube_stays_on_its_legs_in_3d():
    """The viewers draw a smooth curve through a tube's points. A bare corner made the curve swing out past both
    legs (19 mm on 254 mm legs), outside the 2D path and the layout box."""

    from optodraw.renderers.vector3d_scene import scene_solids

    scene = Scene(width=300, height=300)
    scene.add(Shape(center=(0, 0), kind="tube", size_mm=(20.0,), path=[(0, 0, 50), (254, 0, 50), (254, 254, 50)]))
    points = np.vstack([np.asarray(face.ring) for face in scene_solids(scene).faces])
    reach = (254.0 + 10.0) / 2.54                               # the far leg and the tube's radius, in view units
    # mutant: in Shape.geometry_3d, give the viewers the bare path (held = list(path)): x reaches 111.3
    assert points[:, 0].max() <= reach + 0.1 and points[:, 2].min() >= -reach - 0.1


def test_a_plate_keeps_its_holes_through_a_saved_scene():
    # mutant: drop "holes" from the parameters of the Shape row in _BUILTIN_METADATA: the saved plate has no holes
    scene = Scene(width=200, height=120)
    scene.add(Shape(center=(10, -5), kind="plate", size_mm=(300.0, 200.0, 10.0),
                    holes=[(-100.0, 50.0, 20.0), (80.0, -40.0, 12.0)], color="#1b1e22", opacity=0.5))
    saved = json.loads(json.dumps(scene.to_spec()))           # tuples become lists, as in a scene file
    entry = next(item for item in saved["components"] if item["type"] == "Shape")
    assert entry["holes"] == [[-100.0, 50.0, 20.0], [80.0, -40.0, 12.0]]
    plate = next(node for node in scene_from_spec(saved).walk() if node.component_type == "Shape")
    assert (plate.kind, plate.size_mm) == ("plate", (300.0, 200.0, 10.0))
    assert plate.holes == ((-100.0, 50.0, 20.0), (80.0, -40.0, 12.0))
    assert len(plate.geometry_3d()["holes"]) == 2
    assert (plate.color, plate.opacity) == ("#1b1e22", 0.5)     # a cabinet built from shapes keeps its colours


@pytest.mark.parametrize(("arguments", "named"), [
    ({"kind": "sphere"}, "'sphere'"),
    ({"kind": "box", "size_mm": (100, 0, 50)}, "(100, 0, 50)"),
    ({"kind": "cylinder", "size_mm": (-20, 50)}, "(-20, 50)"),
    ({"kind": "plate", "size_mm": (100, 100, 5), "holes": [(45, 0, 20)]}, "(45.0, 0.0, 20.0)"),
    ({"kind": "box", "size_mm": (100, float("nan"), 50)}, "nan"),
    ({"kind": "plate", "size_mm": (100, 100, 5), "holes": [(float("nan"), 0, 20)]}, "nan"),
    ({"kind": "tube", "size_mm": 10, "path": [(0, 0, 0), (float("inf"), 0, 0)]}, "inf"),
])
def test_a_shape_refuses_a_bad_kind_size_or_hole(arguments, named):
    # mutant: drop the hole test in Shape.__init__: a hole that crosses the plate's edge is cut without a word
    with pytest.raises(ValueError, match=re.escape(named)):
        Shape(**arguments)


def test_shapes_are_in_the_palette():
    # mutant: drop the "Shapes" group from FREE_SPACE_GROUPS: a shape lands in "Other free-space parts"
    category = str(component_catalog()["Shape"]["category"])
    assert palette_place("Shape", category) == ("Free-space optics", "Shapes")
    assert describe_component("Shape")["param_meta"]["kind"]["choices"] == ["box", "cylinder", "plate", "tube"]


def _bench() -> Scene:
    """A made-up bench: a laser that shines into a lens, and a mirror on its own."""

    bench = Scene(title="source")
    laser = bench.add(Laser(center=(0, 0), label="laser"))
    lens = bench.add(Lens(center=(20, 0), label="lens"))
    bench.add(Mirror(center=(40, 0), label="mirror"))
    bench.add(Beam((laser, "out"), (lens, "in")))
    return bench


def _inner(use: Assembly, label: str):
    """The copy of the bench part ``label`` inside ``use``."""

    return next(part for part in use.children if part.label == label)


def test_a_scene_becomes_a_part_with_its_free_ports():
    # mutant: in Assembly.ports drop ".transformed(place)": the shown lens port stays at x = 1.2, not 21.2
    scene = Scene(width=200, height=200)
    use = scene.add(Assembly(_bench(), name="source", center=(100, 50), angle=90, label="source"))
    fold = scene.add(Mirror(center=(100, 120), angle=-90, label="fold"))
    scene.add(Beam((use, "lens.out"), (fold, "io")))

    assert use.definition == _bench().as_part("source").definition
    assert sorted(use.ports()) == ["laser.e1", "lens.out", "mirror.io"]      # laser.out and lens.in carry the beam
    assert use.ports()["lens.out"].center.as_tuple() == pytest.approx((21.2, 0.0, 0.0))
    port = use.world_port("lens.out")
    assert port.center.as_tuple() == pytest.approx((100.0, 71.2, 0.0))
    assert port.orientation_deg == pytest.approx(90.0)
    assert port.center.as_tuple() == pytest.approx(_inner(use, "lens").world_port("out").center.as_tuple())

    saved = json.loads(json.dumps(scene.to_spec()))
    assert saved["beams"][0]["path"] == [["source", "lens.out"], ["fold", "io"]]
    loaded = scene_from_spec(saved)
    beam = next(node for node in loaded.root.children
                if node.component_type == "Beam" and getattr(node, "owner", None) is None)
    # a beam on a shown port is drawn as on the bare part: it meets a lens at its middle, not at the port
    assert beam.resolve_points()[0] == pytest.approx((100.0, 70.0, 0.0))
    assert beam.resolve_points()[0] == pytest.approx(Beam((_inner(use, "lens"), "out"), (fold, "io")).resolve_points()[0])
    # the light between two parts of one use is in the open: both spans are drawn
    assert len(Beam((use, "lens.out"), (use, "mirror.io"), (fold, "io")).legs()) == 2


def test_two_uses_of_one_assembly_are_saved_once_and_drawn_twice():
    # mutant: in Assembly._name_parts drop the "<use id>/" prefix: both uses' parts load as laser, lens and mirror
    scene = Scene(width=300, height=200)
    first = scene.add(Assembly(_bench(), name="source", center=(0, 0)))
    second = scene.add(Assembly(first.definition, center=(100, 0), angle=90, z=12, rotation_y=10))
    scene.add(Beam((first, "lens.out"), (second, "mirror.io")))
    scene.route((first, "mirror.io"), (second, "lens.out"), kind="fiber", path_type="straight")
    saved = json.loads(json.dumps(scene.to_spec()))

    assert list(saved["assemblies"]) == [first.definition.digest]
    uses = [entry for entry in saved["components"] if entry["type"] == "Assembly"]
    assert [entry["assembly"] for entry in uses] == [first.definition.digest] * 2
    assert (uses[1]["z"], uses[1]["rotation_y"]) == (12.0, 10.0)
    loaded = scene_from_spec(saved)
    ids = sorted(node._id for node in loaded.walk() if node.component_type not in LINK_TYPES)
    assert ids == ["assembly", "assembly/laser", "assembly/lens", "assembly/mirror",
                   "assembly_1", "assembly_1/laser", "assembly_1/lens", "assembly_1/mirror"]
    left, right = (node for node in loaded.root.children if node.component_type == "Assembly")
    assert _inner(left, "lens").world_position.as_tuple() == pytest.approx((20.0, 0.0, 0.0))
    tilt = math.radians(10.0)
    assert _inner(right, "lens").world_position.as_tuple() == pytest.approx(
        (100.0, 20.0 * math.cos(tilt), 12.0 - 20.0 * math.sin(tilt)))
    assert sum(node.component_type == "Beam" for node in loaded.walk()) == 3      # one in each use, one outside
    assert scene_from_spec(scene.to_spec()).to_spec() == scene.to_spec()
    def as_a_browser_writes(text: str) -> float:              # JSON.stringify gives 20 for 20.0
        return int(float(text)) if float(text).is_integer() else float(text)

    through_a_browser = json.loads(json.dumps(saved), parse_float=as_a_browser_writes)
    assert list(scene_from_spec(through_a_browser).to_spec()["assemblies"]) == list(saved["assemblies"])


def test_the_inner_beams_are_drawn_once_and_saved_only_in_the_definition():
    # mutant: drop the "owner" test in scene_to_spec: the inner beam is saved again as a beam of the outer scene
    scene = Scene(width=200, height=120)
    use = scene.add(Assembly(_bench(), name="source", center=(0, 30)))
    beams = [node for node in scene.walk() if node.component_type == "Beam"]
    assert len(beams) == 1 and beams[0].owner is use
    (laser, out), (lens, entry) = beams[0].anchors
    assert laser is _inner(use, "laser") and lens is _inner(use, "lens") and (out, entry) == ("out", "in")

    saved = json.loads(json.dumps(scene.to_spec()))
    assert saved["beams"] == []
    assert len(saved["assemblies"][use.definition.digest]["spec"]["beams"]) == 1
    loaded = scene_from_spec(saved)
    beams = [node for node in loaded.walk() if node.component_type == "Beam"]
    assert len(beams) == 1 and beams[0].owner is loaded.root.children[0]
    assert sum(node.component_type == "Beam" for node in use.scene.walk()) == 1    # the definition keeps it
    scene.remove(use)
    assert list(scene.walk()) == []
    assert "assemblies" not in scene.to_spec()


def _rack() -> dict:
    """A saved scene with one use, "rack", of the bench, which shows two ports: the lens's out and the mirror."""

    scene = Scene()
    scene.add(Assembly(_bench(), name="rack", ports={"out": ("lens", "out"), "io": ("mirror", "io")}, label="rack"))
    return json.loads(json.dumps(scene.to_spec()))


def _redefined(saved: dict, change) -> None:
    """Change the one definition in ``saved`` and file it under its new digest, as the optodraw that wrote it would."""

    record = next(iter(saved["assemblies"].values()))
    change(record)
    definition = AssemblyDefinition.from_dict(record)
    saved["assemblies"] = {definition.digest: definition.to_dict()}
    saved["components"][0]["assembly"] = definition.digest


_FUTURE_PART = {"type": "FutureMount", "id": "mount", "center": [0, 0], "angle": 0}

# Each broken file: how it breaks a saved rack, and what the error names besides the rack.
_BROKEN = {
    "a part type this optodraw does not have": (
        lambda saved: _redefined(saved, lambda record: record["spec"]["components"].append(_FUTURE_PART)),
        "FutureMount"),
    "a shown port that does not exist": (
        lambda saved: _redefined(saved, lambda record: record["ports"].update(back=["lens", "back"])), r"lens\.back"),
    "an outer beam on a port the rack does not show": (
        lambda saved: saved["beams"].append({"path": [["rack/laser", "e1"], [80, 0]]}), r"'laser\.e1'"),
    "an outer route on a port the rack does not show": (
        lambda saved: saved["routes"].append({"from": ["rack/lens", "in"], "to": ["rack", "io"], "kind": "fiber"}),
        r"'lens\.in'"),
    "a use whose definition is not in the file": (
        lambda saved: saved["components"][0].update(assembly="0" * 16), "'0{16}'"),
}


@pytest.mark.parametrize("case", list(_BROKEN))
def test_an_assembly_names_itself_in_its_errors(case):
    # mutant: drop refuse_hidden_ports in _add_beam_from_spec: the beam onto the hidden laser port loads without a word
    edit, named = _BROKEN[case]
    saved = _rack()
    edit(saved)
    with pytest.raises(ValueError, match=f"'rack'.*{named}"):
        scene_from_spec(saved)


def test_a_scene_from_before_has_no_assemblies_key():
    # mutant: in scene_to_spec write payload["assemblies"] when it is empty: every scene file gains an empty table
    scene = Scene(width=120, height=60)
    scene.add(Group(label="pair")).add(Lens(center=(10, 0)))
    scene.add(Laser(center=(-20, 0), label="laser"))
    saved = json.loads(json.dumps(scene.to_spec()))
    assert "assemblies" not in saved
    assert json.loads(json.dumps(scene_from_spec(saved).to_spec())) == saved


def test_a_click_on_an_inner_part_selects_the_assembly():
    # mutant: make selected_as return the node itself: each inner part carries its own id ("source/lens") in 3D and
    # in 2D, and a click selects that one part
    scene = Scene(width=200, height=200)
    use = scene.add(Assembly(_bench(), name="source", center=(100, 50), label="source"))
    fold = scene.add(Mirror(center=(100, 120), angle=-90, label="fold"))
    scene.add(Beam((use, "lens.out"), (fold, "io")))
    loaded = scene_from_spec(json.loads(json.dumps(scene.to_spec())))
    use, fold = (next(node for node in loaded.root.children if node.label == label) for label in ("source", "fold"))
    ids = {id(node): node._id for node in loaded.walk() if node._id}       # as the editor's component_id_map
    assert use._id and fold._id

    items = ThreeJsRenderer(loaded, editable=True, component_ids=ids)._collect_scene_data()
    held = [item for item in items if item.get("componentId") == use._id]
    assert sorted(item["type"] for item in held) == ["beam", "mesh", "mesh", "mesh", "pivot"]   # its parts and beam
    parts = [item for item in held if item["type"] == "mesh"]
    assert [item["label"] for item in parts if item["label"]] == ["source"]       # one name, the assembly's
    assert all(item["sid"] for item in parts) and len({item["sid"] for item in parts}) == 3     # each its own sid
    assert all(item["inner"] for item in parts) and any(item.get("stack") for item in parts)  # the CAD stacks too
    pivot = next(item for item in held if item["type"] == "pivot")
    assert pivot["position"] == pytest.approx([100.0, 0.0, -50.0])     # the gizmo takes the assembly, not a part
    alone = next(item for item in items if item.get("label") == "fold")
    assert alone["componentId"] == fold._id and "inner" not in alone

    svg = loaded.render_svg(editable=True, component_ids=ids).as_svg()
    tagged = re.findall(r'data-component-id="([^"]*)"', svg)
    assert tagged.count(use._id) == 1 and fold._id in tagged
    assert not [tag for tag in tagged if tag.startswith(f"{use._id}/")]
    inner = re.findall(r'data-part-id="([^"]*)"', svg)        # the 2D animation finds a part inside by this id
    assert len(set(inner)) == len(inner) >= 3 and all(tag.startswith(f"{use._id}/") for tag in inner)
    group = next(node for node in ET.fromstring(svg.encode("utf-8")).iter() if node.get("data-component-id") == use._id)
    texts = [node.text for node in group.iter() if node.tag.endswith("text")]
    assert texts.count("source") == 1 and {"laser", "lens", "mirror"}.isdisjoint(texts)    # its name, in its group

    # mutant: in SvgRenderer._render_node sort the direct carriers only: the group with the board draws after the
    # laser that stands on the board, and covers it
    bench = Scene(width=200, height=200)
    laser = bench.add(Laser(center=(0, 0), label="laser"))
    rig = bench.add(Group(label="rig"))                     # a group made after the laser, with the board in it
    rig.add(Breadboard(center=(0, 0)))
    rig.add(Lens(center=(20, 0), label="lens"))
    drawn = bench.render_svg(editable=True, component_ids={id(laser): "laser", id(rig): "rig"}).as_svg()
    order = re.findall(r'data-component-id="([^"]*)"', drawn)
    assert order.index("rig") < order.index("laser")       # the board first, then the laser on it


def _fold() -> Scene:
    """A made-up fold: a mirror that turns light running along x up the plan, into a lens 20 units on."""

    fold = Scene(title="fold")
    mirror = fold.add(Mirror(center=(0, 0), angle=-45, label="mirror"))
    lens = fold.add(Lens(center=(0, 20), angle=90, label="lens"))
    fold.add(Beam((mirror, "io"), (lens, "in")))
    return fold


def test_light_goes_through_an_assembly():
    # mutant: in _free_space_optics_from_scene walk scene.root.children, not scene.walk(): the ray misses the inner
    # mirror and lens and runs straight on along x
    scene = Scene(width=200, height=120)
    laser = scene.add(Laser(center=(0, 0), label="laser"))
    use = scene.add(Assembly(_fold(), name="fold", ports={"in": ("mirror", "io"), "out": ("lens", "out")},
                             center=(40, 0)))
    scene.add(Beam((laser, "out"), (use, "in")))

    (ray,) = trace_branched(scene, (laser, "out"), mode="physical")
    start = laser.world_port("out").center.as_2d()
    assert np.array([point.as_2d() for point in ray.points]) == pytest.approx(
        np.array([start, (40.0, 0.0), (40.0, 20.0), (40.0, 40.0)]))           # off the mirror, through the lens
    out = use.world_port("out")
    assert out.center.x == pytest.approx(40.0) and 20.0 < out.center.y < 40.0      # on the last leg
    assert ray.direction_deg % 360.0 == pytest.approx(out.orientation_deg % 360.0)   # and it leaves by that port

    renderer = ThreeJsRenderer(scene)               # the light player reads which part each beam joins
    items = renderer._collect_scene_data()
    mirror = renderer._sids[id(_inner(use, "mirror"))]
    assert [renderer._sids[id(laser)], mirror] in [item["anchorSids"] for item in items if item["type"] == "beam"]

    schematic = build_schematic(scene)              # the 1D view: the inner chain, not the assembly as a box
    names = [item.component.label for item in schematic.items]
    assert sorted(names) == ["laser", "lens", "mirror"]
    assert {frozenset((names[link.start], names[link.end])) for link in schematic.links} == {
        frozenset(("laser", "mirror")), frozenset(("mirror", "lens"))}


def test_a_tilted_assembly_draws_no_inner_posts():
    # mutant: drop the _in_tilted_group test in ThreeJsRenderer._walk: each optic of the tilted use stands on a
    # post of its own
    scene = Scene(width=300, height=200)
    flat = scene.add(Assembly(_bench(), name="source", center=(0, 0)))
    tilted = scene.add(Assembly(flat.definition, center=(100, 0), rotation_y=-30))
    renderer = ThreeJsRenderer(scene)
    items = {item["sid"]: item for item in renderer._collect_scene_data() if item.get("sid")}

    def optic(use: Assembly, label: str) -> dict:
        return items[renderer._sids[id(_inner(use, label))]]

    for label in ("lens", "mirror"):
        upright, turned = optic(flat, label), optic(tilted, label)
        assert upright["baseMount"] == "post" and any(part["model"].startswith("post_") for part in upright["stack"])
        assert turned["baseMount"] == "none" and not any(part["model"].startswith("post_") for part in turned["stack"])
        assert turned["tilted"] and turned["stack"][0]["rotation"] == pytest.approx(turned["rotation"])  # mount turns

    grouped = Scene(width=300, height=200)                    # a plain group is one rigid body too
    rig = grouped.add(Group(label="rig"))
    rig.rotation_y = -30
    lens = rig.add(Lens(center=(20, 0), label="lens"))
    renderer = ThreeJsRenderer(grouped)
    item = next(item for item in renderer._collect_scene_data() if item.get("sid") == renderer._sids[id(lens)])
    assert item["baseMount"] == "none" and not any(part["model"].startswith("post_") for part in item["stack"])


def _tower() -> Scene:
    """A made-up cage tower, built along x: a cage cube, 12 units of rods into it and a right-angle cage mirror on
    them. A use turned by ``rotation_y=-90`` stands it up."""

    tower = Scene(title="tower")
    tower.add(CageCube(center=(0, 0), label="cube"))
    tower.add(CageRods(center=(CUBE_HALF + 6.0, 0), length=12.0, end_plates=False, label="rods"))
    tower.add(CageRightAngleMirror(center=(2 * CUBE_HALF + 12.0, 0), label="fold"))
    return tower


def test_an_assembly_has_no_two_looks_on_one_plane_of_its_own():
    """The check of test_coplanar_colours.py on the parts of a standing tower together: a face that one inner part
    shares with another flickers as a face inside one part does, and the check of each part alone does not see it."""

    # mutant: in kcb1 (cage.py) make the rod bores size.rod_r wide, not 1.08 times: each rod shares its facets with
    # the bore of the mirror it runs into
    pytest.importorskip("shapely")
    pytest.importorskip("PIL")                      # viewer_flat reads its images with Pillow
    import viewer_flat

    scene = Scene(width=200, height=200)
    scene.add(Assembly(_tower(), name="tower", rotation_y=-90))
    built = scene_solids(scene)
    solids = built.solids

    def look(solid) -> str:
        return f"{solid.look.preset or '?'} {solid.look.color} {solid.look.opacity:.2f}"

    pairs = sorted({f"{look(solids[a])} / {look(solids[b])}" for a, b in viewer_flat.coplanar(built, range(len(solids)))
                    if solids[a].look.color.lower() != solids[b].look.color.lower()
                    or abs(solids[a].look.opacity - solids[b].look.opacity) > 1e-6})
    assert not pairs, f"two looks on one plane, which the viewer z-fights: {pairs}"


def test_a_route_to_a_shown_port_is_as_short_as_to_the_bare_part():
    # mutant: in route_ports give _obstacle_boxes start_component and end_component again: the inner lens the route
    # ends on stands in its way, and the route steps round it
    holder = Scene(title="holder")
    holder.add(Lens(center=(0, 0), label="lens"))
    holder.add(Mirror(center=(0, 40), label="mirror"))
    routes = []
    for wrapped in (True, False):
        scene = Scene(width=200, height=120)
        laser = scene.add(Laser(center=(-60, 0), label="laser"))
        if wrapped:
            end = (scene.add(Assembly(holder, name="holder")), "lens.in")
        else:
            end = (scene.add(Lens(center=(0, 0), label="lens")), "in")
            scene.add(Mirror(center=(0, 40), label="mirror"))
        route = scene.route((laser, "out"), end, kind="fiber")
        routes.append(np.array([point.as_tuple() for point in route.points]))
    inside, bare = routes
    assert np.allclose(bare[:, 1], 0.0)                     # the bare lens: one straight run along the axis
    assert inside.shape == bare.shape and np.allclose(inside, bare)


def test_a_tube_counts_its_heights_from_the_table_top():
    # mutant: drop "base_y" from the tube in Shape.geometry_3d: on the table the tube stays where it was, 4 units low
    lowest = []
    for table in (False, True):
        scene = Scene(width=300, height=300)
        if table:
            scene.add(OpticalTable(center=(0, 0), thickness=4.0))
        scene.add(Shape(center=(0, 0), kind="tube", size_mm=(20.0,), path=[(0, 0, 50), (100, 0, 100)]))
        built = scene_solids(scene)
        tube = {solid.id for solid in built.solids if solid.kind == "tube_path"}
        lowest.append(min(float(face.ring[:, 1].min()) for face in built.faces if face.solid in tube))
    assert lowest[1] - lowest[0] == pytest.approx(4.0)


def test_removing_a_use_takes_the_outer_links_on_it_and_the_file_still_loads():
    # mutant: in Scene.remove keep the links that end on a removed node: the saved beam names a part that is gone
    scene = Scene(width=200, height=200)
    use = scene.add(Assembly(_bench(), name="source", center=(100, 50), label="source"))
    fold = scene.add(Mirror(center=(100, 120), angle=-90, label="fold"))
    scene.add(Beam((use, "lens.out"), (fold, "io")))
    scene.remove(use)
    saved = json.loads(json.dumps(scene.to_spec()))
    assert not saved.get("beams") and "assemblies" not in saved
    assert [node.label for node in scene_from_spec(saved).root.children] == ["fold"]


def test_an_assembly_added_to_a_group_brings_its_inner_beam_at_once():
    # mutant: bring an assembly's links only in Scene.add: a use put into a scene's group draws no inner beam until
    # the scene is saved and loaded
    scene = Scene(width=200, height=200)
    rig = scene.add(Group(label="rig"))
    rig.add(Assembly(_bench(), name="source", label="source"))
    owned = [node for node in scene.root.children if getattr(node, "owner", None) is not None]
    assert len(owned) == len(scene_from_spec(scene.to_spec()).root.children) - 1 > 0


def test_the_inner_links_of_two_uses_have_ids_of_their_own():
    # mutant: give an owned link with no inner id the id "": the editor's retained scene files both uses' inner beam
    # under one key, draws one twice and loses the other
    scene = Scene(width=300, height=200)
    scene.add(Assembly(_bench(), name="source", center=(0, 0), label="one"))
    scene.add(Assembly(_bench(), name="source", center=(150, 0), label="two"))
    loaded = scene_from_spec(scene.to_spec())
    ids = [node._id for node in loaded.root.children if getattr(node, "owner", None) is not None]
    assert ids and all(ids) and len(set(ids)) == len(ids)
    assert all(link_id.startswith(("one/", "two/")) for link_id in ids)


def test_the_light_players_graph_follows_a_beam_into_an_assembly():
    # mutant: in animation_engine/graph.py name a link's end by the assembly, not by the inner part that carries the
    # shown port: the light of an outer laser stops at the assembly
    from optodraw.animation_engine.graph import build_graph

    scene = Scene(width=200, height=200)
    laser = scene.add(Laser(center=(-80, 0), label="pump"))
    use = scene.add(Assembly(_fold(), name="fold", center=(0, 0), label="fold"))
    scene.add(Beam((laser, "out"), (use, sorted(use.ports())[0])))
    graph = build_graph(scene)
    outer = [link for link in graph.links if "laser" in link.a[0] or "laser" in link.b[0]]
    assert len(outer) == 1                                   # the laser's beam is a link, and it ends on the lens
    assert {outer[0].a[0].rstrip("0123456789"), outer[0].b[0].rstrip("0123456789")} == {"laser", "lens"}


def test_the_editor_turns_lifts_and_moves_an_assembly():
    # mutant: in EditorSession.update drop "_assemblies=read_assemblies(self._spec)": the check of the changed use finds
    # no definition, and the turn and the lift raise
    scene = Scene(width=200, height=120)
    scene.add(Assembly(_bench(), name="source", label="source"))
    session = EditorSession(json.loads(json.dumps(scene.to_spec())))
    use_id = session.spec["components"][0]["id"]
    session.update(use_id, {"angle": 30, "z": 5, "rotation_y": 10})
    session.move_component(use_id, center=[15.0, -5.0])
    entry = session.spec["components"][0]
    assert (entry["center"], entry["angle"], entry["z"], entry["rotation_y"]) == ([15.0, -5.0], 30, 5, 10)
    use = session.scene().root.children[0]
    assert use.world_position.as_tuple() == pytest.approx((15.0, -5.0, 5.0))
    assert (use.transform.rotation_deg.z, use.rotation_y) == pytest.approx((30.0, 10.0))


def test_the_editor_draws_each_inner_beam_once_after_an_edit():
    """Counted in the session's retained scene, which an edit of one part updates in place."""

    # mutant: in EditorSession._tag_links drop the skip of a node with an owner: the inner beam of the first use takes
    # the outer beam's id, and after the fold moves the retained scene holds the outer beam twice and loses that beam
    scene = Scene(width=300, height=200)
    pump = scene.add(Laser(center=(-60, 60), label="pump"))
    fold = scene.add(Mirror(center=(100, 60), angle=45, label="fold"))
    one = scene.add(Assembly(_bench(), name="source", center=(0, 0), label="one"))
    scene.add(Assembly(one.definition, center=(0, -60), label="two"))
    scene.add(Beam((pump, "out"), (fold, "io")))
    session = EditorSession(json.loads(json.dumps(scene.to_spec())))
    before = session.scene()
    fold_id = next(entry["id"] for entry in session.spec["components"] if entry.get("label") == "fold")
    session.move_component(fold_id, center=[110.0, 60.0])
    after = session.scene()
    assert after is before                                   # the retained update, not a new build
    beams = [node for node in after.root.children if node.component_type == "Beam"]
    assert sorted(getattr(getattr(node, "owner", None), "label", "") for node in beams) == ["", "one", "two"]
    assert len({id(node) for node in beams}) == 3


def _towers() -> Scene:
    """Two uses of the bench, named tower A and tower B; tower B is turned 180 degrees."""

    scene = Scene(width=300, height=200)
    scene.add(Assembly(_bench(), name="source", center=(0, 0), label="tower A"))
    scene.add(Assembly(_bench(), name="source", center=(120, 0), angle=180, label="tower B"))
    return scene


def test_a_turned_assembly_is_named_once_and_upright_in_2d():
    # mutant: in SvgRenderer._render_node drop "selected_as(node) is node" from the label test of a part: laser, lens
    # and mirror are named again in each use, upside down in tower B
    root = ET.fromstring(_towers().render_svg().as_svg().encode("utf-8"))
    parents = {child: parent for parent in root.iter() for child in parent}
    turns: dict[str, list[float]] = {}
    for node in root.iter():
        if node.tag.endswith("text") and node.text:
            turn, up = 0.0, node
            while up is not None:                              # the sum of the turns of the text and its groups
                turn += sum(float(a) for a in re.findall(r"rotate\(([-+\d.eE]+)", up.get("transform", "")))
                up = parents.get(up)
            turns.setdefault(node.text, []).append(turn)
    assert {"laser", "lens", "mirror"}.isdisjoint(turns)
    assert len(turns["tower A"]) == len(turns["tower B"]) == 1
    assert math.cos(math.radians(turns["tower B"][0])) == pytest.approx(1.0)     # upright, as tower A
    assert math.cos(math.radians(turns["tower A"][0])) == pytest.approx(1.0)


def test_an_assembly_is_named_once_in_3d_and_in_1d():
    # mutant: in ThreeJsRenderer._walk give each part its own label again: the 3D data names laser, lens and mirror in
    # each use (in 1D, drop the loop after "labels =" in schematic._build: the 1D view names them too)
    scene = _towers()
    items = ThreeJsRenderer(scene)._collect_scene_data()
    named = {item["label"]: item for item in items if item.get("label")}
    assert sorted(named) == ["tower A", "tower B"] and sum(bool(item.get("label")) for item in items) == 2
    assert named["tower B"]["labelAt"] == pytest.approx([120.0, 0.0, 0.0])        # over the assembly's place
    assert sorted(item.label for item in build_schematic(scene).items if item.label) == ["tower A", "tower B"]


def test_the_box_of_an_assembly_is_the_union_of_its_parts():
    # mutant: drop the Assembly test in layout._estimate_component_bounds: a use gets the guessed box (-12, -12, 12, 12)
    use = Assembly(_bench(), name="source", center=(50, 20), angle=90)
    boxes = [np.add(estimate_component_bounds(part), [part.transform.position.x, part.transform.position.y] * 2)
             for part in use.children]                        # the bench's parts are not turned
    assert estimate_component_bounds(use) == pytest.approx((min(b[0] for b in boxes), min(b[1] for b in boxes),
                                                            max(b[2] for b in boxes), max(b[3] for b in boxes)))
    pair = Group(label="pair")
    pair.add(Lens(center=(30, 0)))
    assert estimate_component_bounds(pair) == (-12.0, -12.0, 12.0, 12.0)         # a plain group keeps its old box


def test_a_tilted_assembly_is_one_rigid_body():
    # mutant: in ThreeJsRenderer._walk drop the tilt step from the position of a part on the beam plane: stood up,
    # the plate turns about the assembly's base while the lens stays at the beam height straight above it
    stand = Scene(title="stand")
    stand.add(Shape(center=(0, 0), kind="plate", size_mm=(304.8, 203.2, 12.7), label="plate"))
    stand.add(Lens(center=(0, 0), label="lens", base_mount="none"))     # no post, flat or turned: the same pieces
    gaps = []
    for tilt in (0.0, 90.0):
        scene = Scene(width=300, height=300)
        scene.add(Assembly(stand, name="stand", rotation_x=tilt))
        built = scene_solids(scene)

        def centre(parts: set[str]) -> np.ndarray:
            ids = {solid.id for solid in built.solids if solid.part in parts}
            points = np.vstack([face.ring for face in built.faces if face.solid in ids])
            return (points.min(axis=0) + points.max(axis=0)) / 2.0

        gaps.append(float(np.linalg.norm(centre({"lens1", "mount:lens1"}) - centre({"shape1"}))))
    assert gaps[0] > 10.0                                     # flat: the lens rides the beam height over the plate
    assert gaps[1] == pytest.approx(gaps[0])


def test_a_periscope_inside_an_assembly_keeps_the_beam_at_its_height():
    # mutant: in beam_heights._owner take the assembly for an anchor on a port it shows: the run after the periscope
    # is not raised, and the beam slopes from the top mirror back down to the lens on the bench
    drawn = []
    for wrapped in (False, True):
        scene = Scene(width=200, height=120)
        parts = Scene(title="lift") if wrapped else scene      # the laser and the periscope: one assembly, or bare
        laser = parts.add(Laser(center=(-60, 0), label="laser"))
        periscope = parts.add(Periscope(center=(-20, 0), label="periscope"))
        stops = [(laser, "out"), (periscope, "in"), (periscope, "out")]
        if wrapped:
            use = scene.add(Assembly(parts, name="lift"))
            stops = [(use, f"{part.label}.{port}") for part, port in stops]      # the ports the assembly shows
        lens = scene.add(Lens(center=(30, 0), label="lens"))
        scene.add(Beam(*stops, (lens, "in")))
        (beam,) = [item for item in ThreeJsRenderer(scene)._collect_scene_data() if item.get("type") == "beam"]
        drawn.append(np.array(beam["points"]))                 # (x, height, -y)
    bare, inside = drawn
    assert bare[-1][1] > bare[0][1] + 1.0                       # the bare periscope lifts the beam to the lens
    assert inside == pytest.approx(bare)
