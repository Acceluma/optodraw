"""Your own hardware from parts and plain shapes: the plain shapes at their real size, in 2D, in 3D and in a saved
scene, and an assembly, a scene kept as one part. Sizes are in mm; 10 view units are 1 in, so 25.4 mm is 10 units."""

from __future__ import annotations

import json
import math
import re

import numpy as np
import pytest

from optodraw import Assembly, Beam, Group, Laser, Lens, Mirror, Scene, Shape, check_part_3d
from optodraw.app.palette_groups import palette_place
from optodraw.assembly import AssemblyDefinition
from optodraw.catalog import component_catalog, describe_component
from optodraw.core.component import LINK_TYPES
from optodraw.layout import estimate_component_bounds
from optodraw.renderers.vector3d_solids import tree_box
from optodraw.schema import scene_from_spec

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
    assert beam.resolve_points()[0] == pytest.approx((100.0, 71.2, 0.0))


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
