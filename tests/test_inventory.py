"""A lab's real items in a scene: the item a part stands for, kept by the scene file for every kind of part; the
height of a part above the table; and Equipment, the box of real size for an item that has no part of its own."""

from __future__ import annotations

import json

import pytest

from optodraw import Assembly, Equipment, Group, Item, Oscilloscope, PartLibrary, Scene, UserPart, define_part
from optodraw.registry import build_component
from optodraw.renderers.threejs_renderer import ThreeJsRenderer
from optodraw.schema import load_scene, save_scene, scene_from_spec
from optodraw.symbols import lookup

PARTS = ["Mirror", "Oscilloscope", "FiberAmplifier", "OpticalTable"]


@pytest.mark.parametrize("name", PARTS)
def test_a_part_keeps_its_item_through_save_and_load(name):
    item = Item(code="OPT-1", ref="17", name="Thing", manufacturer="Acme", model_number="A-1", kind="Mirror")
    scene = Scene(title="t")
    scene.add(build_component(name, center=(0, 0), item=item))
    spec = scene.to_spec()
    assert spec["components"][0]["item"] == {"code": "OPT-1", "ref": "17", "name": "Thing", "manufacturer": "Acme",
                                             "model_number": "A-1", "kind": "Mirror"}
    assert scene_from_spec(spec).root.children[0].item == item


_TAP_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-10 -5 20 10">'
            '<rect x="-10" y="-5" width="20" height="10"/></svg>')
_TAP_PORTS = [{"name": "in", "center": [-10, 0], "orientation_deg": 180, "width": 0.5},
              {"name": "out", "center": [10, 0], "orientation_deg": 0, "width": 0.5}]


def test_a_user_part_keeps_its_item(tmp_path):
    # a "user:" part through its own save path (its definition in the file); the part takes its item as a list's
    # record, a dict
    tap = define_part("user:example/Tap", platform="free_space", ports=_TAP_PORTS, symbol_2d=_TAP_SVG,
                      library=PartLibrary())
    item = Item(code="OPT-2", name="Tap", manufacturer="Acme", size_mm=(20.0, 10.0, 5.0))
    scene = Scene(title="t")
    scene.add(UserPart(tap.definition, center=(0, 0), item=item.to_dict()))
    path = tmp_path / "scene.json"
    save_scene(scene, path)
    entry = json.loads(path.read_text(encoding="utf-8"))["components"][0]
    assert "part_definition" in entry and entry["item"] == item.to_dict()
    assert load_scene(path).root.children[0].item == item


def test_a_group_and_a_use_of_an_assembly_keep_their_items():
    # mutant: in schema.py drop _emit_item from the group or the use record: its item is gone after a load
    inner = Scene(title="rack")
    inner.add(build_component("Mirror", center=(0, 0), label="m"))
    scene = Scene(title="t")
    scene.add(Assembly(inner, name="rack", item={"code": "RACK-1"}))
    scene.add(Group(label="pair", item={"code": "PAIR-1"})).add(build_component("Mirror", center=(40, 0)))
    use, group = (node for node in scene_from_spec(scene.to_spec()).root.children)
    assert (use.item, group.item) == (Item(code="RACK-1"), Item(code="PAIR-1"))


def test_a_scene_from_before_saves_as_it_was():
    spec = Scene(title="old").to_spec() | {"components": [{"type": "Mirror", "id": "m", "center": [0, 0]}]}
    assert "item" not in scene_from_spec(spec).to_spec()["components"][0]


def test_z_lifts_a_table_part_and_survives_save_and_an_editor_move():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from optodraw.app.server import create_app

    def placed(z=None):
        scene = Scene(title="t")
        scene.add(Oscilloscope(center=(0, 0), z=z))
        data = ThreeJsRenderer(scene)._collect_scene_data()
        return scene, next(item for item in data if item.get("label") == "Oscilloscope")

    scene, high = placed(z=20)
    low = placed()[1]
    assert "beamPlane" not in high                      # it stands on the table, not on a post at the beam
    assert high["position"][1] - low["position"][1] == pytest.approx(20.0)
    spec = scene.to_spec()
    assert spec["components"][0]["z"] == 20
    client = TestClient(create_app())
    loaded = client.post("/api/scene", json={"spec": spec})
    assert loaded.status_code == 200, loaded.text
    part_id = loaded.json()["spec"]["components"][0]["id"]
    assert client.post(f"/api/component/{part_id}/move", json={"center": [30.0, 10.0]}).status_code == 200
    moved = client.get("/api/scene").json()["components"][0]
    assert moved["center"] == [30.0, 10.0] and moved["z"] == 20


def test_equipment_is_a_box_of_its_real_size_with_its_ports():
    part = Equipment(size_mm=(254.0, 127.0, 50.8), ports=("in:fiber", "out:fiber", "dc:electrical"), label="EDFA")
    box = part.geometry_3d()["children"][0]
    assert (box["width"], box["depth"], box["height"]) == pytest.approx((100.0, 50.0, 20.0))
    ports = part.ports()
    assert list(ports) == ["in", "out", "dc"] and ports["dc"].kind == "electrical"
    scene = Scene(title="t")
    a = scene.add(part)
    b = scene.add(Equipment(center=(200, 0), ports=("in:fiber",)))
    scene.route((a, "out"), (b, "in"), kind="fiber")
    assert scene_from_spec(scene.to_spec()).root.children[0].size_mm == (254.0, 127.0, 50.8)

    # its colour is kept, and its 1D box says the kind of its item, not the word "Equipment"
    supply = Equipment(ports=("out:electrical",), label="PSU 1", color="#334455",
                       item={"code": "E-1", "kind": "DC power supply"})
    bench = Scene(title="t")
    bench.add(supply)
    assert scene_from_spec(bench.to_spec()).root.children[0].color == "#334455"
    assert ">DC power supply<" in lookup(supply).svg and "Equipment" not in lookup(part).svg


def test_equipment_refuses_a_port_with_no_kind():
    with pytest.raises(ValueError, match="name:kind"):
        Equipment(ports=("in",))
