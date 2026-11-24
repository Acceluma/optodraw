"""CAD models in the 3D views: the three.js page (viewer and studio) and the vector export."""

from __future__ import annotations

import json
import re

import pytest

from optodraw import Scene
from optodraw.core.component import Component
from optodraw.core.transform import Transform
from optodraw.renderers.capture3d import find_chrome, run_page
from optodraw.renderers.threejs_renderer import ThreeJsRenderer

needs_chrome = pytest.mark.skipif(not find_chrome(required=False), reason="needs Chrome, Chromium or Edge")


class _Cell(Component):
    """A part whose 3D look is the metric table hole cell."""

    def __init__(self, center=(0, 0)):
        self.transform = Transform.from_2d(center[0], center[1], 0)
        self._parent, self._id = None, ""

    def geometry_3d(self):
        # inside a group: the second part is a clone of the first's cached template, made before the model loads
        return {"shape": "group", "children": [{"shape": "model", "model": "table_cell_m6_25"}]}


def _two_cells() -> Scene:
    scene = Scene(title="cells", width=60, height=40, platform="free_space")
    scene.add(_Cell(center=(-10, 0)))
    scene.add(_Cell(center=(10, 0)))
    return scene


def test_a_model_used_twice_is_embedded_once_and_the_page_needs_no_server():
    html = _two_cells().render_threejs()
    assert html.count("data:model/gltf-binary;base64,") == 1
    assert "file:" not in html and not re.search(r"https?://[^\"']+\.glb", html)


@needs_chrome
def test_the_page_draws_both_copies_before_it_captures():
    capture = {"width": 320, "height": 200, "scale": 1, "background": "light", "engine": "viewer"}
    html = ThreeJsRenderer(_two_cells(), capture=capture).render()
    out = run_page(html, width=320, height=200, element="od-models", stage="od-stage")
    assert json.loads(out) == {"models": 2}


def test_a_model_draws_in_the_vector_export_from_its_lod_mesh(tmp_path):
    from optodraw.hardware import catalog

    svg = _two_cells().render_3d_svg(tmp_path / "cells.svg").read_text()
    paths = svg.count("<path")
    assert 0 < paths <= 2 * catalog.models()["table_cell_m6_25"].triangles["lod"]


def test_a_scene_over_the_face_limit_names_its_models(tmp_path):
    from optodraw.renderers.vector3d import Vector3DError

    with pytest.raises(Vector3DError, match="table_cell_m6_25"):
        _two_cells().render_3d_svg(tmp_path / "cells.svg", face_limit=10)


def test_an_obj_model_in_the_vector_export_names_the_way_out(tmp_path):
    from optodraw.renderers.vector3d import Vector3DError

    obj = tmp_path / "mount.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    part = _Cell(center=(0, 0))
    part.geometry_3d = lambda: {"shape": "model", "source": str(obj), "units": "mm", "up": "z"}
    scene = Scene(title="obj", width=40, height=40, platform="free_space")
    scene.add(part)
    with pytest.raises(Vector3DError, match="convert it to GLB"):
        scene.render_3d_svg(tmp_path / "obj.svg")
