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
    """A part whose 3D look is the metric table hole cell, on no post: these tests count models alone."""

    base_mount = "none"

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


@pytest.mark.parametrize("page", ["render_threejs", "render_interactive_html"])
def test_a_model_used_twice_is_embedded_once_and_the_page_needs_no_server(page):
    html = getattr(_two_cells(), page)()
    assert html.count("data:model/gltf-binary;base64,") == 1
    assert "file:" not in html and not re.search(r"https?://[^\"']+\.glb", html)


@needs_chrome
def test_the_page_draws_both_copies_before_it_captures():
    capture = {"width": 320, "height": 200, "scale": 1, "background": "light", "engine": "viewer"}
    html = ThreeJsRenderer(_two_cells(), capture=capture).render()
    out = run_page(html, width=320, height=200, element="od-models", stage="od-stage")
    assert json.loads(out)["models"] == 2


@needs_chrome
def test_the_page_draws_cad_glass_as_clear_glass():
    """A lens's catalogue glass reaches the page as glass: its GLB material, clear (transmission) and at the N-BK7
    index, not a flat colour."""

    from optodraw import Lens

    scene = Scene(title="lens", width=60, height=40, platform="free_space")
    scene.add(Lens(center=(0, 0), focal_length=40))
    capture = {"width": 320, "height": 200, "scale": 1, "background": "light", "engine": "viewer"}
    html = ThreeJsRenderer(scene, capture=capture).render()
    probe = ("models.value = JSON.stringify((() => { const out = []; scene.traverse((o) => { if (o.isMesh &&"
             " o.material && o.material.name === 'glass') out.push([o.material.transmission, o.material.ior]); });"
             " return out; })());")
    assert "models.value = JSON.stringify(odModelCount());" in html
    html = html.replace("models.value = JSON.stringify(odModelCount());", probe)
    glass = json.loads(run_page(html, width=320, height=200, element="od-models", stage="od-stage"))
    assert glass and all(t >= 0.9 and i == pytest.approx(1.5168, abs=1e-3) for t, i in glass)


@needs_chrome
def test_the_sidebar_page_selects_colours_and_hides_a_cad_mounted_part():
    """A mirror's look is all CAD now (mount, glass, post, holder): the sidebar page's row, colour and Visible act on
    those models, and on this mirror alone though both mirrors share the models' materials."""

    from test_chip_scene import page_script

    from optodraw import Mirror

    scene = Scene(title="two mirrors", width=80, height=40, platform="free_space")
    scene.add(Mirror(center=(-20, 0), label="one"))
    scene.add(Mirror(center=(20, 0), label="two"))
    seen = page_script(scene.render_interactive_html(), r"""
      await odModelsReady();
      const meshes = (id) => { const out = [];
        for (const o of componentHighlightSets[id]) o.traverse((c) => { if (c.isMesh) out.push(c); }); return out; };
      const rows = [...document.querySelectorAll('.component-row')];
      const [one, two] = ['one', 'two'].map((label) => rows.find((r) => r.textContent.includes(label)));
      const a = one.dataset.componentId, b = two.dataset.componentId;
      const glow = (id) => meshes(id).filter((m) => m.material.emissive && m.material.emissive.getHex() === 0x2563eb).length;
      const body = (id) => meshes(id).find((m) => m.material.name === 'anodized_black');
      const out = { drawn: [meshes(a).length, meshes(b).length], other: body(b).material.color.getHexString() };
      one.click();
      out.selected = [glow(a), glow(b)];
      const colour = document.getElementById('author-color');
      colour.value = '#10a0e0';
      colour.dispatchEvent(new Event('input'));
      applySelectionHighlight(null);
      out.coloured = [body(a).material.color.getHexString(), body(b).material.color.getHexString()];
      one.click();
      const visible = document.getElementById('author-visible');
      visible.checked = false;
      visible.dispatchEvent(new Event('change'));
      const shown = (id) => [...componentHighlightSets[id]].filter((o) => o.visible && o.children.length).length;
      out.shown = [shown(a), shown(b)];
      return out;""")
    assert min(seen["drawn"]) >= 4                                         # mount, glass, post, holder
    assert seen["selected"][0] > 0 and seen["selected"][1] == 0            # the row tints this mirror's models
    assert seen["coloured"] == ["10a0e0", seen["other"]]                   # a colour stays on this mirror
    assert seen["shown"][0] == 0 and seen["shown"][1] > 0                  # Visible hides its mount and post too


@needs_chrome
def test_a_chip_on_a_bench_with_a_table_sits_on_its_die_and_the_die_on_the_table():
    """Bench parts, a table and a chip part: the page draws a die and a carrier under the chip. The carrier stands
    on the table top, not inside the table, and the chip's parts sit on the die, not above it."""

    from test_chip_scene import page_script

    from optodraw import Laser, OpticalTable, VerticalGratingCoupler

    scene = Scene(title="chip on a table", width=200, height=120)
    scene.add(OpticalTable(center=(0, 0), length=160, width=100))
    scene.add(Laser(center=(-50, 0)))
    scene.add(VerticalGratingCoupler(center=(20, 0)))
    seen = page_script(ThreeJsRenderer(scene).render(), r"""
      await odModelsReady(); await frames(3);
      const box = (m) => new THREE.Box3().setFromObject(m);
      const [die, carrier] = _onChipBase.map(box);
      return { mixed: MIXED, table: BOARD_TOP, die: die.max.y, carrier: carrier.min.y, chip: window.__odChipBox.min.y };""")
    assert seen["mixed"] and seen["table"] > 0
    assert seen["carrier"] == pytest.approx(seen["table"], abs=0.01)
    assert seen["chip"] == pytest.approx(seen["die"], abs=0.3)


@needs_chrome
def test_a_still_page_stops_drawing_and_a_wake_draws_again():
    """The 3D page draws only when something changes: a still view draws about one frame a second, and
    ``odWake()`` (what an input, a message, a model or a chip that comes in calls) makes it draw each frame."""

    from test_chip_scene import page_script

    seen = page_script(ThreeJsRenderer(_two_cells()).render(), r"""
      await odModelsReady();
      const wait = (ms) => new Promise((r) => setTimeout(r, ms));
      const drawn = async (ms) => { const from = renderer.info.render.frame; await wait(ms); return renderer.info.render.frame - from; };
      await wait(1500);                       // past the wake of the load
      const still = await drawn(600);
      odWake(600);
      return { still, woke: await drawn(600) };""")
    assert seen["woke"] > 4 * max(seen["still"], 1), seen


def test_a_model_draws_in_the_vector_export_from_its_lod_mesh(tmp_path):
    from optodraw.hardware import catalog

    svg = _two_cells().render_3d_svg(tmp_path / "cells.svg").read_text()
    paths = svg.count("<path")
    assert 0 < paths <= 2 * catalog.models()["table_cell_m6_25"].triangles["lod"]


def test_cad_glass_is_clear_in_the_vector_export(tmp_path):
    """A lens's catalogue glass draws see-through in the vector export, as the page draws it."""

    from optodraw import Lens

    scene = Scene(title="lens", width=60, height=40, platform="free_space")
    scene.add(Lens(center=(0, 0), focal_length=40))
    svg = scene.render_3d_svg(tmp_path / "lens.svg").read_text()
    assert 'fill-opacity="0.5"' in svg                              # a clear solid's fill (vector3d.clear)


def test_the_ligo_vector_export_stays_under_the_face_limit(tmp_path):
    """The LIGO example's mirrors and partial mirrors bring their catalogue glass; its vector export still runs."""

    import runpy
    from pathlib import Path

    scene = runpy.run_path(str(Path(__file__).resolve().parents[1] / "docs/examples/get-started/01-ligo.py"))["scene"]
    assert scene.render_3d_svg(tmp_path / "ligo.svg").stat().st_size > 0


def test_a_scene_over_the_face_limit_names_its_models(tmp_path):
    from optodraw.renderers.vector3d import Vector3DError

    with pytest.raises(Vector3DError, match="table_cell_m6_25") as error:
        _two_cells().render_3d_svg(tmp_path / "cells.svg", face_limit=10)
    assert "View3D.chip(" in str(error.value)          # region= crops a chip view, not a bench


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


def _breadboard() -> Scene:
    from optodraw import Breadboard

    scene = Scene(title="breadboard", width=140, height=100, platform="free_space")
    scene.add(Breadboard(center=(0, 0), length=104, width=64, holes="metric"))      # 10 x 6 holes on 25 mm
    return scene


def _hole_tables(tree):
    if isinstance(tree, dict):
        if tree.get("shape") == "hole_table":
            yield tree
        for value in tree.values():
            yield from _hole_tables(value)
    elif isinstance(tree, list):
        for value in tree:
            yield from _hole_tables(value)


@needs_chrome
def test_a_table_draws_its_holes_as_one_instanced_cell():
    (top,) = list(_hole_tables(ThreeJsRenderer(_breadboard())._collect_scene_data()))
    assert top["columns"] * top["rows"] == 60 and top["cell"] == "table_cell_m6_25"
    capture = {"width": 320, "height": 200, "scale": 1, "background": "light", "engine": "viewer"}
    out = run_page(ThreeJsRenderer(_breadboard(), capture=capture).render(), width=320, height=200,
                   element="od-models", stage="od-stage")
    assert json.loads(out)["instances"] == 60
    assert json.loads(out)["cellShadows"] == 0       # a cell's rim shades only its own bore: 2 shadow passes saved


def test_the_vector_export_of_a_table_keeps_one_ellipse_per_hole():
    from optodraw.renderers.vector3d_scene import scene_solids

    (grid,) = scene_solids(_breadboard()).hole_grids
    assert len(grid.centres) == 60
