"""The browser chip viewer: stack_json, one form of a layer stack from every stack source, and chip_html, the chip
in 3D in one file (chip3d.js, three.js, the packs and the stack)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import optodraw
from optodraw.gds.chip_pack import chip_packs
from optodraw.gds.chip_view import chip_html, stack_json
from optodraw.gds.lyp import stack_to_lyp
from optodraw.gds.parsers import BUNDLED_STACKS, load_layer_stack
from optodraw.gds.styles import GDS_LAYER_PALETTE
from optodraw.materials import material_catalog
from optodraw.renderers.capture3d import find_chrome, run_page

from gds_layout_fixtures import mzi_mesh_gds, placed_gds

needs_chrome = pytest.mark.skipif(not find_chrome(required=False), reason="needs Chrome, Chromium or Edge")


def _shape(stack):
    return {k: (v["zmin"], v["thickness"], v["material"]) for k, v in stack_json(stack)["layers"].items()}


def _assert_same_on_shared_layers(first, other):
    shared = first.keys() & other.keys()
    assert shared and all(first[k] == pytest.approx(other[k]) for k in shared)


def test_every_stack_source_gives_the_same_heights_and_materials():
    yaml = BUNDLED_STACKS / "gdsfactory_generic.yaml"
    first = _shape("gdsfactory_generic")
    assert first["1/0"] == pytest.approx((0.0, 0.22, "silicon"))
    for other in (yaml, str(yaml), load_layer_stack("gdsfactory_generic")):
        _assert_same_on_shared_layers(first, _shape(other))
    assert stack_json(None) is None


def test_a_gdsfactory_layer_stack_gives_the_same_heights_and_materials():
    pytest.importorskip("gdsfactory")
    from gdsfactory.gpdk import LAYER_STACK

    _assert_same_on_shared_layers(_shape("gdsfactory_generic"), _shape(LAYER_STACK))
    assert not {"22/0", "23/0", "26/0"} & set(_shape(LAYER_STACK))     # no slab layers the stack does not hold


def test_an_object_that_is_no_stack_is_refused():
    class NoStack:
        layers = {}

    with pytest.raises(TypeError, match="NoStack"):
        stack_json(NoStack())


def test_a_lyp_gives_colours_and_guessed_heights(tmp_path):
    styles = load_layer_stack("gdsfactory_generic").styles
    text = stack_to_lyp(styles)
    assert text.count("<visible>true</visible>") > 1
    (tmp_path / "s.lyp").write_text(text.replace("<visible>true</visible>", "<visible>false</visible>", 1))
    out = stack_json(tmp_path / "s.lyp")
    assert out["heights"] == "guessed"
    assert all(v["zmin"] is None and v["thickness"] is None for v in out["layers"].values())
    assert [v["visible"] for v in out["layers"].values()].count(False) == 1      # a hidden layer stays listed
    assert out["layers"]["1/0"]["color"].lower() == styles[(1, 0)]["color"].lower()


def test_a_layer_without_height_stays_null_and_materials_come_from_the_catalogue():
    out = stack_json({"1/0": {"zmin": 0.0, "thickness": 0.22, "material_preset": "silicon"}, "99/0": {"name": "die"},
                      "41/0": {"zmin": 1.0, "thickness": 0.5, "material": "Aluminum"}, (49, 0): {"name": "M1"}})
    assert out["heights"] == "stack" and out["layers"]["99/0"]["thickness"] is None
    assert [out["layers"][k]["material"] for k in ("41/0", "49/0", "99/0")] == ["aluminum", "aluminum", None]
    assert out["materials"].keys() == {"silicon", "aluminum"} and out["layers"]["99/0"]["opacity"] == 1.0
    cat = material_catalog()["silicon"]
    assert out["materials"]["silicon"] == {k: cat[k] for k in ("color", "metalness", "roughness") if k in cat} | {
        k: cat[k] for k in ("opacity", "transmission", "ior") if k in cat}


def _capture(html: str) -> dict:
    return json.loads(run_page(html, width=640, height=400, element="od-capture"))


def test_the_chip_page_is_one_file_and_fetches_nothing(tmp_path):
    gds = mzi_mesh_gds(tmp_path, modes=4)
    html = chip_html(gds, {"1/0": {"name": "</script><b>", "zmin": 0, "thickness": 0.22}}, title="a</script>b")
    assert html.count('<script type="importmap">') == 1 and "<link" not in html
    assert not re.search(r'(src|href)="https?:', html) and "</script><b>" not in html
    assert len(html) <= 1.37 * sum(map(len, chip_packs(gds).values())) + 3_300_000
    chip3d_text = (Path(optodraw.__file__).parent / "renderers" / "js" / "chip3d.js").read_text(encoding="utf-8")
    assert all(c in chip3d_text for c in GDS_LAYER_PALETTE)


@needs_chrome
def test_the_mesh_chip_draws_in_layers_and_instances(tmp_path):
    out = _capture(chip_html(mzi_mesh_gds(tmp_path, modes=4), "gdsfactory_generic"))
    assert out["ok"] and out["instancedMeshes"] >= 1 and out["noHeight"] == ["99/0"] and not out["guessed"]
    assert out["drawCalls"] <= len(out["layers"]) * 2                    # one group: the mzi cell
    assert 0.7 <= out["fill"] <= 0.95                                    # the start view frames the chip
    assert (out["bbox"]["1/0"][1], out["bbox"]["1/0"][4]) == pytest.approx((0.0, 0.22), abs=1e-4)
    stack = stack_json("gdsfactory_generic")["layers"]
    for key in ("47/0", "49/0"):
        zmin, thickness = stack[key]["zmin"], stack[key]["thickness"]
        assert (out["bbox"][key][1], out["bbox"][key][4]) == pytest.approx((zmin, zmin + thickness), abs=1e-4)


@needs_chrome
def test_with_no_stack_every_layer_draws_at_a_guessed_height(tmp_path):
    out = _capture(chip_html(mzi_mesh_gds(tmp_path, modes=4)))
    assert out["guessed"] and out["noHeight"] == [] and "99/0" in out["layers"]


@needs_chrome
def test_stop_ends_the_build(tmp_path):
    html = chip_html(mzi_mesh_gds(tmp_path, modes=4))
    lines = "const view = mountChipView(root, options);\n  capture(await view.ready);\n"
    assert html.count(lines) == 1
    # a build that Stop did not end would add its meshes in the 400 ms after it
    out = _capture(html.replace(lines, "const view = mountChipView(root, options);\n  view.stop();\n"
                                "  const stopped = await view.ready;\n  await new Promise((r) => setTimeout(r, 400));\n"
                                "  capture({ ...stopped, later: view.info().meshes });\n"))
    assert out["ok"] is False and out["stopped"] is True and out["meshes"] == 0 and out["later"] == 0


@needs_chrome
def test_mirrored_placements_draw_both_faces(tmp_path):
    out = _capture(chip_html(placed_gds(tmp_path)))
    xmin, _, zmin, xmax, _, zmax = out["bbox"]["1/0"]
    # the L (10 x 12) turned 90 degrees at (100, 0) and mirrored, doubled at (0, 50): x 0..100, y 0..50; three z is -y
    assert (xmin, zmin, xmax, zmax) == pytest.approx((0, -50, 100, 0), abs=1e-3)
    assert set(out["sides"]) == {2}                                    # THREE.DoubleSide
