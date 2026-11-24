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
