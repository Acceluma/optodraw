"""Your own hardware from parts and plain shapes: the plain shapes at their real size, in 2D, in 3D and in a saved
scene. Sizes are in mm; 10 view units are 1 in, so 25.4 mm is 10 units."""

from __future__ import annotations

import json
import re

import numpy as np
import pytest

from optodraw import Scene, Shape, check_part_3d
from optodraw.app.palette_groups import palette_place
from optodraw.catalog import component_catalog, describe_component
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
