"""stack_json: one form of a layer stack for the browser chip viewer, from every stack source."""

from __future__ import annotations

import pytest

from optodraw.gds.chip_view import stack_json
from optodraw.gds.lyp import stack_to_lyp
from optodraw.gds.parsers import BUNDLED_STACKS, load_layer_stack
from optodraw.materials import material_catalog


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
