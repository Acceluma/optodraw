"""A GDS part in the 3D page is one chip record that the chip engine (chip3d.js) draws: the page embeds each file's
pack once, and the part's meshes stand in the part's own frame at the stack's heights."""

from __future__ import annotations

import base64
import json
import re
import warnings

import pytest

from optodraw import GDSModel, Scene
from optodraw.gds.chip_pack import chip_packs, read_chip_pack
from optodraw.gds.chip_view import stack_json
from optodraw.renderers.capture3d import find_chrome, run_page
from optodraw.renderers.threejs_renderer import ThreeJsRenderer

from gds_layout_fixtures import docs_device_gds, mzi_mesh_gds

pytest.importorskip("gdsfactory")           # the parts' layer heights come from its generic PDK

needs_chrome = pytest.mark.skipif(not find_chrome(required=False), reason="needs Chrome, Chromium or Edge")


def walk(value):
    """Every dict in nested scene data, the outer ones first."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def chips_script(html: str) -> str:
    """The text of the page's od-chips block: a JSON object, chip key to base64 pack."""
    match = re.search(r'<script type="application/json" id="od-chips">(.*?)</script>', html, re.S)
    assert match, "the page holds no od-chips block"
    return match.group(1)


def _part(path, **kwargs) -> GDSModel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")       # the layers the generic PDK gives no style
        return GDSModel(str(path), **kwargs)


def test_a_gds_part_is_one_chip_record_and_its_file_is_embedded_once(tmp_path):
    gds = mzi_mesh_gds(tmp_path, modes=4)
    scene = Scene(title="chips", width=400, height=200, platform="free_space")
    scene.add(_part(gds, center=(-100, 0)))
    scene.add(_part(gds, center=(100, 0)))
    renderer = ThreeJsRenderer(scene, strict=True)      # strict: a shape the page does not draw in full raises
    data = renderer._collect_scene_data()
    records = [r for r in walk(data) if r.get("shape") == "chip"]
    assert len(records) == 2 and not [r for r in walk(data) if r.get("shape") == "extruded_polygon"]
    assert all("source" not in r and "cell" not in r and r["chip"] == records[0]["chip"] for r in records)
    packs = json.loads(chips_script(renderer.render()))
    assert len(packs) == 1 and read_chip_pack(base64.b64decode(packs[records[0]["chip"]]))["top"] == "top"

    plain = ThreeJsRenderer(Scene(title="plain", width=100, height=100, platform="free_space")).render()
    assert 'id="od-chips"' not in plain and "optodraw/chip3d" not in plain and 'id="od-chip-info"' not in plain

    assert _part(gds, process_context=True).chip_record_3d() is None
    layers = _part(gds, layer_stack={(47, 0): {"visible": False}}).chip_record_3d()["stack"]["layers"]
    assert layers["47/0"]["visible"] is False and layers["1/0"]["visible"] is True
    assert (layers["47/0"]["zmin"], layers["47/0"]["thickness"]) == pytest.approx((1.1, 0.75))   # keeps its height
    assert layers["99/0"]["zmin"] is None and layers["99/0"]["thickness"] is None                # no height


def test_a_part_whose_pack_fails_keeps_its_polygons(tmp_path, monkeypatch):
    import importlib

    chip_pack = importlib.import_module("optodraw.gds.chip_pack")   # the package's `chip_pack` name is the function

    def broken(*args, **kwargs):
        raise ValueError("the pack broke\nand this line is not in the warning")

    monkeypatch.setattr(chip_pack, "chip_packs", broken)
    scene = Scene(title="no pack", width=100, height=100, platform="free_space")
    scene.add(_part(docs_device_gds(tmp_path), label="pn"))
    renderer = ThreeJsRenderer(scene)
    with pytest.warns(RuntimeWarning, match=r"straight_pn\.gds: .*the pack broke$"):
        data = renderer._collect_scene_data()
        html = renderer.render()
    assert [r for r in walk(data) if r.get("shape") == "extruded_polygon"]
    assert not [r for r in walk(data) if r.get("shape") == "chip"] and 'id="od-chips"' not in html


@needs_chrome
def test_the_chip_record_draws_at_the_stack_heights_in_the_part_frame(tmp_path):
    gds = docs_device_gds(tmp_path)
    whole = _part(gds, center=(-30, 0), z_exaggeration=3)
    cropped = _part(gds, center=(30, 0), z_exaggeration=3, crop_region=(4, -6, 16, 6), label="cut")
    scene = Scene(title="chip frames", width=200, height=100, platform="free_space")
    scene.add(whole)
    scene.add(cropped)
    renderer = ThreeJsRenderer(scene)
    cut = [item for item in renderer._collect_scene_data() if item.get("label") == "cut"]
    assert cropped.chip_record_3d() is None and [r for r in walk(cut) if r.get("shape") == "extruded_polygon"]
    value = run_page(renderer.render(), width=640, height=400, element="od-chip-info", timeout=120)
    assert value, "the page wrote no od-chip-info"
    (first,) = json.loads(value)                          # one chip part: the cropped one draws its polygons
    assert first["look"] == "distinct" and first["error"] is None and first["overBudget"] is False
    assert first["depthWrite"] and all(first["depthWrite"])    # opacity 0.8: every layer hides what is behind it

    generic = stack_json("gdsfactory_generic")["layers"]
    drawn = {r["key"] for r in whole.layer_records()} - set(whole.layers_without_height())
    assert set(first["layers"]) == drawn
    for key, box in first["layers"].items():
        zmin, thickness = generic[key]["zmin"], generic[key]["thickness"]
        assert (box[2], box[5]) == pytest.approx((3 * zmin, 3 * (zmin + thickness)), abs=1e-4), key

    header = read_chip_pack(chip_packs(gds, cell=whole.layout_cell())["overview"])
    rings = next(layer["rings"] for layer in header["layers"] if layer["key"] == "1/0").reshape(-1, 2)
    (x0, y0), (x1, y1) = whole.file_to_local(*rings.min(axis=0)), whole.file_to_local(*rings.max(axis=0))
    assert [first["layers"]["1/0"][i] for i in (0, 1, 3, 4)] == pytest.approx([x0, y0, x1, y1], abs=1e-3)
