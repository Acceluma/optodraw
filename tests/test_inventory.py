"""A lab's real items in a scene: the item a part stands for, kept by the scene file for every kind of part; the
height of a part above the table; Equipment, the box of real size for an item that has no part of its own; the item
list, the part for an item, and the items and connections a scene gives back; the model map, one part and one size for
every unit of a model; and the real size of an instrument."""

from __future__ import annotations

import csv
import itertools
import json
import re
import socket
import threading
import time

import numpy as np
import pytest

from optodraw import (Assembly, Beam, Equipment, Group, Inventory, Item, Laser, Mirror, Oscilloscope, PartLibrary,
                      Scene, define_part)
from optodraw.core.markup import text_width
from optodraw.core.routing import CABLE_COLOR, _route_color
from optodraw.inventory import InventoryError, load_models, needs_item
from optodraw.layout import _bounds_from_geometry
from optodraw.layout import estimate_component_bounds
from optodraw.registry import build_component
from optodraw.renderers.threejs_renderer import ThreeJsRenderer
from optodraw.renderers.vector3d_solids import tree_box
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
    # a "user:" part through its own save path (its definition in the file); its factory takes the item as a list's
    # record, a dict
    # mutant: in PartFactory.__call__ leave item in the values: "Unknown parameter(s): item"
    tap = define_part("user:example/Tap", platform="free_space", ports=_TAP_PORTS, symbol_2d=_TAP_SVG,
                      library=PartLibrary())
    item = Item(code="OPT-2", name="Tap", manufacturer="Acme", size_mm=(20.0, 10.0, 5.0))
    scene = Scene(title="t")
    scene.add(tap(center=(0, 0), item=item.to_dict()))
    path = tmp_path / "scene.json"
    save_scene(scene, path)
    entry = json.loads(path.read_text(encoding="utf-8"))["components"][0]
    assert "part_definition" in entry and entry["item"] == item.to_dict()
    assert load_scene(path).root.children[0].item == item


def test_a_group_and_a_use_of_an_assembly_keep_their_items():
    # mutant: in schema.py drop _emit_item from the group or the use record: its item is gone after a load
    # mutant: drop Group.__post_init__: the group keeps the dict, and items() gives the dict
    inner = Scene(title="rack")
    inner.add(build_component("Mirror", center=(0, 0), label="m"))
    scene = Scene(title="t")
    scene.add(Assembly(inner, name="rack", item={"code": "RACK-1"}))
    scene.add(Group(label="pair", item={"code": "PAIR-1"})).add(build_component("Mirror", center=(40, 0)))
    assert scene.items() == [Item(code="RACK-1"), Item(code="PAIR-1")]
    use, group = (node for node in scene_from_spec(scene.to_spec()).root.children)
    assert (use.item, group.item) == (Item(code="RACK-1"), Item(code="PAIR-1"))


def test_a_scene_from_before_saves_as_it_was():
    # a scene with no items (a part, a group and a use of an assembly) saves to the same JSON, with no "item" key
    inner = Scene(title="rack")
    inner.add(build_component("Mirror", center=(0, 0), label="m"))
    scene = Scene(title="old")
    scene.add(build_component("Lens", center=(-40, 0)))
    scene.add(Group(label="pair")).add(build_component("Mirror", center=(40, 0)))
    scene.add(Assembly(inner, name="rack", center=(0, 60)))
    text = json.dumps(scene.to_spec())
    assert '"item"' not in text and json.dumps(scene_from_spec(json.loads(text)).to_spec()) == text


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

    # the size and the ports as the inspector sends them, as text; a port kind in any case
    typed = Equipment(size_mm="200, 160, 60", ports="in:Fiber; out:fiber")
    assert (typed.size_mm, typed.port_kinds) == ((200.0, 160.0, 60.0), {"in": "fiber", "out": "fiber"})

    # an optical port is a beam port: a beam from a laser ends on it, as on a bench optic; a route with no kind between
    # two fibre ports is a fibre in the connections; the opacity is kept
    lab = Scene(title="t")
    laser = lab.add(Laser(center=(-150, 0)))
    box = lab.add(Equipment(ports=("in:optical", "out:fiber"), opacity=0.4))
    other = lab.add(Equipment(center=(200, 0), ports=("in:fiber",)))
    lab.add(Beam((laser, "out"), (box, "in")))
    lab.route((box, "out"), (other, "in"), backend="local")
    assert box.ports()["in"].kind == laser.ports()["out"].kind == "free_space"
    assert [(row["kind"], row["to"]["port"]) for row in lab.connections()] == [("free_space", "in"), ("fiber", "in")]
    assert scene_from_spec(lab.to_spec()).root.children[1].opacity == 0.4

    # its colour is kept, and its 1D box says the kind of its item, not the word "Equipment"
    supply = Equipment(ports=("out:electrical",), label="PSU 1", color="#334455",
                       item={"code": "E-1", "kind": "DC power supply"})
    bench = Scene(title="t")
    bench.add(supply)
    assert scene_from_spec(bench.to_spec()).root.children[0].color == "#334455"
    assert ">DC power supply<" in lookup(supply).svg and "Equipment" not in lookup(part).svg

    # in 2D it is its plan: the kind of its item in the middle (no item, no text) and a mark at each port, on the
    # front edge where the port is, in the colour of a fibre or of a bench cable; a box too small for the kind holds
    # no text
    # mutant: in _plan_2d leave out the text: the supply's plan has no "DC power supply"
    # mutant: in _plan_2d leave out the smallest size: the small supply's plan holds a text too small to read
    # mutant: in _plan_2d give every mark one colour: the fibre ports and the dc port look alike
    def plan(equipment):
        children = equipment.geometry_2d()["children"]
        return [n["text"] for n in children if n["type"] == "text"], [n for n in children if n["type"] == "circle"]

    assert plan(supply)[0] == ["DC power supply"] and plan(part)[0] == []
    marks = plan(part)[1]
    assert [mark["fill"] for mark in marks] == [_route_color("fiber")] * 2 + [CABLE_COLOR]
    assert all(np.hypot(mark["cx"] - port.center.x, mark["cy"] - port.center.y) <= mark["r"] + 1e-9
               for mark, port in zip(marks, part.ports().values()))
    small = Equipment(size_mm=(30, 20, 10), ports=("out:electrical",), item={"code": "E-2", "kind": "DC power supply"})
    assert plan(small)[0] == [] and len(plan(small)[1]) == 1


def test_equipment_refuses_a_port_with_no_kind():
    with pytest.raises(ValueError, match="name:kind"):
        Equipment(ports=("in",))


ITEMS = [
    {"code": "OPT-1", "name": "Mirror 1in", "manufacturer": "Acme", "model_number": "AM-1", "kind": "Mirror"},
    {"code": "OPT-2", "name": "Splitter 1x2", "manufacturer": "Acme", "model_number": "AS-12",
     "kind": "Fiber Splitter"},
    {"code": "OPT-3", "name": "Laser 1550", "manufacturer": "Acme", "model_number": "AL-1550", "kind": "Laser",
     "width_mm": 110, "depth_mm": 160, "height_mm": 60},
]


def test_a_list_loads_from_dicts_json_and_csv(tmp_path):
    # a column optodraw does not know; a size cell it cannot read; a look beside the list; and in the CSV, a last row
    # of empty cells, as a spreadsheet saves it
    rows = [dict(row, shelf="B2") for row in ITEMS] + [{"code": "OPT-4", "width_mm": "110 mm", "depth_mm": 160,
                                                         "height_mm": 60}]
    rows[0]["look"] = "mirror.glb"
    (tmp_path / "items.json").write_text(json.dumps({"items": rows}), encoding="utf-8")
    with open(tmp_path / "items.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
        writer.writeheader()
        writer.writerows(rows)
        writer.writerow({})
    by_dicts = Inventory.load(rows)
    by_json, by_csv = Inventory.load(tmp_path / "items.json"), Inventory.load(str(tmp_path / "items.csv"))
    assert list(by_json) == list(by_csv) == list(by_dicts)
    assert [item.code for item in by_dicts] == ["OPT-1", "OPT-2", "OPT-3", "OPT-4"] and len(by_csv) == 4
    assert by_csv["OPT-3"].size_mm == (110.0, 160.0, 60.0) and "OPT-9" not in by_csv
    assert by_csv["OPT-4"].size_mm is None and len(by_csv.warnings) == 1 and by_csv.warnings[0].startswith("row 4: ")
    assert by_json.source == str(tmp_path / "items.json")
    assert by_json.row("OPT-1")["look"] == by_csv.row("OPT-1")["look"] == str(tmp_path / "mirror.glb")


@pytest.mark.parametrize("rows, fault", [
    ([ITEMS[0], {"name": "No code", "shelf": "B2"}, ITEMS[1]], "row 2 has no code"),
    ([ITEMS[0], ITEMS[1], dict(ITEMS[0], name="Again")], "code OPT-1 is in rows 1 and 3"),
])
def test_a_list_names_its_faulty_row(rows, fault):
    # Review Focus 2
    with pytest.raises(InventoryError, match=f"^{re.escape(fault)}$"):
        Inventory.load(rows)


def test_a_url_that_does_not_answer_gives_one_clear_error(monkeypatch):
    # Review Focus 3; no proxy of the machine is asked, so the request stays on this computer
    monkeypatch.setenv("no_proxy", "*")
    with socket.socket() as probe:                                   # a local port that nothing listens on
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}/items.json"
    with pytest.raises(InventoryError, match=f"^could not read {re.escape(url)}: "):
        Inventory.load(url, timeout=1)

    # a local server that takes the request and says nothing, and one that sends its answer a byte at a time: the load
    # stops after its timeout, for one wait and for the whole answer
    # mutant: in _get open with no timeout: the load waits until the silent server closes, after 5 s
    # mutant: in _get drop the deadline: the slow answer keeps the load until the server stops, after 5 s
    def late(drip: bool) -> float:
        """The time a load with a 1 s limit takes on such a server; it must raise."""

        server, done = socket.socket(), threading.Event()

        def serve() -> None:
            try:
                connection = server.accept()[0]
            except OSError:                                          # no request came, or the test closed the server
                return
            with connection:
                if drip:
                    connection.sendall(b"HTTP/1.0 200 OK\r\n\r\n[")
                    for _ in range(16):                              # for 5 s at most, then the server gives up
                        if done.wait(0.3):
                            return
                        try:
                            connection.sendall(b" ")
                        except OSError:
                            return
                else:
                    done.wait(5)

        thread = threading.Thread(target=serve, daemon=True)
        try:
            server.settimeout(5)
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            thread.start()
            url = f"http://127.0.0.1:{server.getsockname()[1]}/items.json"
            start = time.monotonic()
            with pytest.raises(InventoryError, match=f"^could not read {re.escape(url)}: "):
                Inventory.load(url, timeout=1)
            return time.monotonic() - start
        finally:
            done.set()
            server.close()
            if thread.is_alive():
                thread.join(6)

    assert late(drip=False) < 3 and late(drip=True) < 3

    # a URL with a user name or a password is refused before any request, and the error does not show them
    with pytest.raises(InventoryError, match="no user name or password") as refused:
        Inventory.load("http://reader:secret@127.0.0.1/items.json", timeout=1)
    assert "secret" not in str(refused.value) and "reader" not in str(refused.value)


def test_a_list_from_a_url_names_no_file_of_this_computer(monkeypatch, tmp_path):
    # the list of a site cannot make optodraw read a file of the reader's computer: not as a look, not as the file a
    # part draws (``source``)
    # mutant: in Inventory.load keep the look of a URL list: the scene names the local file
    # mutant: in Inventory.load keep the source of a URL list: the scene names the local file
    import optodraw.inventory as module

    local = tmp_path / "private.glb"
    local.write_bytes(b"glTF")
    rows = [{"code": "C-1", "name": "Chip", "part": "CustomModel", "params": {"source": str(local)}},
            {"code": "M-1", "name": "Mount", "kind": "Mirror", "look": str(local)}]
    monkeypatch.setattr(module, "_get", lambda url, timeout: json.dumps(rows).encode())
    inventory = Inventory.load("https://site.example/items.json")
    scene = Scene.from_items(inventory, ["C-1", "M-1"])
    assert str(local) not in json.dumps(scene.to_spec())
    assert [code for code in ("C-1", "M-1") for line in inventory.warnings
            if code in line and "no file on this computer" in line] == ["C-1", "M-1"]


def test_search_matches_every_word():
    assert [item.code for item in Inventory.load(ITEMS).search("acme 1x2")] == ["OPT-2"]


@pytest.mark.parametrize("kind, part_type", [
    ("Mirror", "Mirror"), ("EDFA", "FiberAmplifier"), ("Fiber Splitter", "FiberCoupler"),
    ("DC Power Supply", "DCPowerSupply"), ("Intensity Modulator", "FiberModulator"), ("Phase modulator", "FiberModulator"), ("LED", "Lamp"),
    ("Projector", "Equipment"), ("Power Supply Cable", "Equipment"),
    # a holder is not the optic or instrument it names; the British and the two-word spellings are one kind
    ("Mirror Mount", "KinematicMount"), ("Lens Tube", "LensTube"), ("Oscilloscope Probe", "Equipment"),
    ("Beam Splitter", "BeamSplitter"), ("Half-Wave Plate", "WavePlate"), ("Fibre Amplifier", "FiberAmplifier"),
])
def test_an_item_becomes_the_part_of_its_kind(kind, part_type):
    inventory = Inventory.load([{"code": "OPT-7", "name": "Thing 7", "kind": kind}])
    part = inventory.part("OPT-7")
    assert (part.component_type, part.item, part.label) == (part_type, inventory["OPT-7"], "Thing 7")
    assert inventory.warnings == []


def test_a_model_number_that_optodraw_knows_gives_the_vendor_part():
    # an item whose model number is a vendor part of optodraw is that part, at its true size, whatever its kind says;
    # the metric version of a part ("/M") has the drawing of the part; a part that the row names wins
    # mutant: in Inventory.part leave out the vendor match: the lens tube is the box of its kind
    inventory = Inventory.load([{"code": "T-1", "kind": "Holder", "model_number": "sm1l10"},
                                {"code": "T-2", "kind": "Cage Plate", "model_number": "CP33/M"},
                                {"code": "T-3", "kind": "Lens", "model_number": "SM1L10", "part": "Lens"},
                                {"code": "T-4", "kind": "Lens", "model_number": "XX-1"}])
    parts = [inventory.part(code) for code in ("T-1", "T-2", "T-3", "T-4")]
    assert [(part.component_type, getattr(part, "part", None)) for part in parts] == [
        ("CatalogLensTube", "SM1L10"), ("CatalogCageMount", "CP33"), ("Lens", None), ("Lens", None)]
    assert inventory.warnings == []


def test_an_item_with_a_size_and_no_part_is_a_box_of_that_size():
    inventory = Inventory.load([{"code": "PS-1", "kind": "Projector", "width_mm": 110, "depth_mm": 160,
                                 "height_mm": 260},
                                {"code": "PS-2", "kind": "DC Power Supply", "width_mm": 110, "depth_mm": 160,
                                 "height_mm": 260}])
    part, supply = inventory.part("PS-1"), inventory.part("PS-2")
    assert (part.component_type, part.size_mm, part.label) == ("Equipment", (110.0, 160.0, 260.0), "PS-1")
    assert (supply.component_type, supply.size_mm) == ("DCPowerSupply", (110.0, 160.0, 260.0))   # its own part

    # a fibre amplifier is a symbol with its two leads: with a real size it is a box of that size with the same ports
    inventory = Inventory.load([{"code": "FA-1", "kind": "EDFA"},
                                {"code": "FA-2", "kind": "EDFA", "width_mm": 300, "depth_mm": 250, "height_mm": 90}])
    symbol, box = inventory.part("FA-1"), inventory.part("FA-2")
    assert (symbol.component_type, box.component_type, box.size_mm) == ("FiberAmplifier", "Equipment",
                                                                        (300.0, 250.0, 90.0))
    assert list(box.ports()) == list(symbol.ports()) and {port.kind for port in box.ports().values()} == {"fiber"}

    # a laser (the registry category devices) with a size is a box too, and its beam port is an optical port; a mirror
    # with a size stays a mirror, and one warning says the size is left out
    # mutant: in Inventory.part box only the parts of BOXED: the laser stays a Laser
    # mutant: in Inventory.part leave out the warning of a size the part does not take: no warning for the mirror
    inventory = Inventory.load([{"code": "LS-1", "kind": "Laser", "width_mm": 400, "depth_mm": 300, "height_mm": 150},
                                {"code": "M-1", "kind": "Mirror", "width_mm": 25, "depth_mm": 10, "height_mm": 25}])
    laser, mirror = inventory.part("LS-1"), inventory.part("M-1")
    assert (laser.component_type, laser.size_mm, laser.port_kinds["out"]) == ("Equipment", (400.0, 300.0, 150.0),
                                                                              "optical")
    assert mirror.component_type == "Mirror" and len(inventory.warnings) == 1
    assert "M-1" in inventory.warnings[0] and "Mirror" in inventory.warnings[0]

    # a sized EDFA row with params: the values are checked against the box that is built, so the colour is kept and
    # the gain is left out with a warning that names Equipment
    # mutant: in Inventory.part check the values before the switch to Equipment: the colour is lost
    inventory = Inventory.load([{"code": "FA-3", "kind": "EDFA", "width_mm": 300, "depth_mm": 250, "height_mm": 90,
                                 "params": {"gain_db": 20, "color": "#ff0000"}}])
    amplifier = inventory.part("FA-3")
    assert (amplifier.component_type, amplifier.color) == ("Equipment", "#ff0000")
    assert len(inventory.warnings) == 1 and "Equipment" in inventory.warnings[0]
    assert "'gain_db'" in inventory.warnings[0]


@pytest.mark.parametrize("part_type", ["OtherLineLens", "user:acme/Lens", "Grid", "CustomModel"])
def test_an_unknown_part_type_is_a_box_and_a_warning(part_type):
    # Review Focus 5: a part type of another optodraw line, or a user's part with no part library here; the item's
    # kind has a part, but the list asked for this type. The grid is no part; a CustomModel cannot be made from the
    # row, as it needs its file
    inventory = Inventory.load([{"code": "L-1", "kind": "Lens", "part": part_type, "width_mm": 30, "depth_mm": 10,
                                 "height_mm": 30}])
    part = inventory.part("L-1")
    inventory.part("L-1")
    assert (part.component_type, part.size_mm) == ("Equipment", (30.0, 10.0, 30.0))
    assert len(inventory.warnings) == 1 and repr(part_type) in inventory.warnings[0]


@pytest.mark.parametrize("name, needed", [("OpticalTable", False), ("OpticalPost", False), ("KinematicMount", False),
                                          ("Shape", False), ("Mirror", True), ("Oscilloscope", True),
                                          ("Equipment", True), ("SignalArrow", False), ("Resistor", False),
                                          ("MMI1x2", False), ("Amplifier", True), ("BiasTee", True)])
def test_hardware_needs_no_item(name, needed):
    assert needs_item(build_component(name)) is needed


# A fibre link of made-up items: a laser, two polarization controllers, a modulator and a supply as boxes of their
# size, an amplifier, a splitter, a detector and an oscilloscope of a given size
LINK = [
    {"code": "OPT-1", "name": "Tunable laser", "manufacturer": "Acme", "kind": "Tunable Laser"},
    {"code": "OPT-2", "name": "Polarization controller A", "manufacturer": "Acme", "kind": "Polarization Controller"},
    {"code": "OPT-3", "name": "Modulator", "manufacturer": "Acme", "kind": "Intensity Modulator", "width_mm": 90,
     "depth_mm": 20, "height_mm": 12, "ports": ["in:fiber", "out:fiber", "rf:electrical", "dc:electrical"]},
    {"code": "OPT-4", "name": "Amplifier", "manufacturer": "Acme", "kind": "EDFA"},
    {"code": "OPT-5", "name": "Splitter", "manufacturer": "Acme", "kind": "Fiber Splitter"},
    {"code": "OPT-6", "name": "Polarization controller B", "manufacturer": "Acme", "kind": "Polarization Controller"},
    {"code": "OPT-7", "name": "Detector", "manufacturer": "Acme", "kind": "Photodetector"},
    {"code": "OPT-8", "name": "Oscilloscope", "manufacturer": "Acme", "kind": "Oscilloscope", "width_mm": 400,
     "depth_mm": 150, "height_mm": 200},
    {"code": "OPT-9", "name": "DC supply", "manufacturer": "Acme", "kind": "DC Power Supply", "width_mm": 210,
     "depth_mm": 260, "height_mm": 90, "ports": ["out:electrical"]},
]


def test_a_scene_from_items_holds_each_item_once_on_a_table():
    inventory = Inventory.load(ITEMS + [{"code": "PS-1", "kind": "DC Power Supply", "width_mm": 110, "depth_mm": 160,
                                         "height_mm": 260}])
    scene = Scene.from_items(inventory, ["OPT-1", "PS-1", "OPT-2", "OPT-1", "OPT-3"])
    table, *parts = scene.root.children
    assert table.component_type == "OpticalTable"
    assert [entry["id"] for entry in scene.to_spec()["components"][1:]] == ["OPT-1", "PS-1", "OPT-2", "OPT-3"]
    assert scene.items() == [inventory[code] for code in ("OPT-1", "PS-1", "OPT-2", "OPT-3")]
    assert Scene.from_items(inventory, "OPT-1").items() == [inventory["OPT-1"]]          # a text is one code
    x0, y0, x1, y1 = table.drawn_box()
    boxes = [part.drawn_box() for part in parts]
    assert all(x0 <= b[0] and b[2] <= x1 and y0 <= b[1] and b[3] <= y1 for b in boxes)             # on the table
    assert all(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]                         # apart
               for a, b in itertools.combinations(boxes, 2))
    assert scene.connections() == []

    # one large instrument and four lenses: each part is on the made table, and the lenses stand closer together than
    # the instrument is wide (a shelf is as deep as its own deepest part; no cell is as large as the largest part)
    # mutant: in shelves step every part by the widest part: the lenses stand an instrument's width apart
    # a long name is cut for the label (the item keeps it whole), and two neighbours stand a label apart: no label
    # runs into the next one
    # mutant: in scene_from_items lay out the drawn boxes alone: the lenses' labels overlap
    # mutant: in Inventory.part give the whole name as the label: the label is 49 letters long
    long = "Plano-convex lens, f = 100 mm, 1 in, AR coated, N"
    bench = Inventory.load([{"code": "PC-1", "kind": "Desktop PC", "size_mm": [550, 350, 450]}]
                           + [{"code": f"L-{i}", "kind": "Lens", "name": f"{long}{i}"} for i in range(4)])
    scene = Scene.from_items(bench, ["PC-1", "L-0", "L-1", "L-2", "L-3"])
    table, computer, *lenses = scene.root.children
    x0, y0, x1, y1 = table.drawn_box()
    boxes = [part.drawn_box() for part in (computer, *lenses)]
    assert all(x0 <= b[0] and b[2] <= x1 and y0 <= b[1] and b[3] <= y1 for b in boxes)
    wide = boxes[0][2] - boxes[0][0]
    centres = [(lens.world_position.x, lens.world_position.y) for lens in lenses]
    assert all(np.hypot(a[0] - b[0], a[1] - b[1]) < wide for a, b in itertools.combinations(centres, 2))
    assert (lenses[0].label, lenses[0].item.name) == ("Plano-convex lens, f = 100…", long + "0")
    letters = text_width(lenses[0].label, 3.0)                              # a 2D label's letters are 3 units high
    assert all(abs(a[0] - b[0]) >= letters for a, b in itertools.combinations(centres, 2) if a[1] == b[1])
    # a rotation mount holds one optic: it is no larger than the mount of a mirror is deep
    mount, mirror = (Inventory.load([{"code": "R-1", "kind": kind}]).part("R-1").drawn_box()
                     for kind in ("Rotation Mount", "Kinematic Mount"))
    assert mount[3] - mount[1] <= 1.5 * (mirror[3] - mirror[1])

    # the nine items of a fibre link: the two boxes 80 mm tall or more (the oscilloscope and the supply) stand behind
    # every other part, so the 3D view from the front sees each part, on a made table and on a
    # table given; the scene keeps the order given; the made table is near 3 by 2
    # mutant: in scene_from_items lay out the parts in the order given: the oscilloscope stands in front of the laser
    # mutant: in scene_from_items keep the first shelf width: the made table is deeper than wide
    # each part stands with its first port over a hole of the table (a part with no port: its middle), so a fibre or
    # a beam between two parts runs along a row of holes, which the editor's grid shows; a made table has its holes
    # on the editor's grid
    # mutant: in shelves leave out the step to the grid: the ports stand between the holes
    # mutant: in scene_from_items make the table as long as the parts need: its holes are off the editor's grid
    link = Inventory.load(LINK)
    codes = [row["code"] for row in LINK]
    for given in (None, build_component("OpticalTable", length=400, width=300),
                  build_component("OpticalTable", center=(3, 4), length=450, width=350, holes="metric")):
        table, *parts = Scene.from_items(link, codes, table=given).root.children
        assert [part.item.code for part in parts] == codes
        _, _, hole_x, hole_y, _ = table._hole_grid()
        hole_x, hole_y = hole_x + table.world_position.x, hole_y + table.world_position.y
        for part in parts:
            port = next(iter(part.world_ports().values()), None)
            at = port.center if port else part.world_position
            off = [abs((v - hole + table.hole_pitch / 2) % table.hole_pitch - table.hole_pitch / 2)
                   for v, hole in ((at.x, hole_x), (at.y, hole_y))]
            assert max(off) < 1e-6, (part.item.code, off)
        if given is None:
            assert abs(hole_x % 10.0) < 1e-9 and abs(hole_y % 10.0) < 1e-9
        tall = [part.drawn_box() for part in parts[7:]]                           # the oscilloscope and the supply
        assert min(box[1] for box in tall) > max(part.drawn_box()[3] for part in parts[:7])
        if given is None:
            x0, y0, x1, y1 = table.drawn_box()
            assert 1.2 <= (x1 - x0) / (y1 - y0) <= 1.9


def test_connections_name_the_items_at_both_ends():
    # Review Focus 4: a code with a slash and a space keeps its code and gets a safe id
    inventory = Inventory.load([{"code": "A/1 x", "name": "Amplifier", "kind": "EDFA"},
                                {"code": "OPT-2", "name": "Splitter", "kind": "Fiber Splitter"},
                                {"code": "OPT-3", "name": "Laser", "kind": "Laser"}])
    scene = Scene.from_items(inventory, ["A/1 x", "OPT-2", "OPT-3"])
    amplifier, splitter, laser = scene.root.children[1:]
    mirror = scene.add(Mirror(center=(0, 80)))                                  # a part with no item
    scene.route((amplifier, "out"), (splitter, "in1"), kind="fiber")
    scene.add(Beam((laser, "out"), (mirror, "io"), (40.0, 120.0)))             # two hops, the last to a bare point
    ray = scene.add(Beam((laser, "out"), (60.0, 5.0), (80.0, 9.0)))            # a ray that Trace drew: no row
    ray.traced_from = "OPT-3"
    laser_end = {"item": "OPT-3", "part": "OPT-3", "type": "Laser", "port": "out"}
    mirror_end = {"item": None, "part": "mirror", "type": "Mirror", "port": "io"}
    assert scene.connections() == [
        {"kind": "fiber", "label": "",
         "from": {"item": "A/1 x", "part": "A_1_x", "type": "FiberAmplifier", "port": "out"},
         "to": {"item": "OPT-2", "part": "OPT-2", "type": "FiberCoupler", "port": "in1"}},
        {"kind": "free_space", "label": "", "from": laser_end, "to": mirror_end},
        {"kind": "free_space", "label": "", "from": mirror_end,
         "to": {"item": None, "part": None, "type": None, "port": None, "point": [40.0, 120.0]}},
    ]


def test_the_check_finds_a_double_an_unknown_a_retired_and_a_part_with_no_item():
    inventory = Inventory.load(ITEMS + [{"code": "OPT-4", "name": "Old lens", "kind": "Lens", "status": "Retired"}])
    scene = Scene.from_items(inventory, ["OPT-1", "OPT-4"])
    scene.add(build_component("Mirror", center=(0, 100), item={"code": "OPT-1"}))       # the same item twice
    scene.add(build_component("Lens", center=(20, 100), item={"code": "GONE-1"}))       # not in the list
    scene.add(build_component("Oscilloscope", center=(40, 100)))                         # needs an item, has none
    scene.add(build_component("OpticalPost", center=(60, 100)))                          # hardware: needs none
    found = scene.check_items(inventory)
    assert found == ["item OPT-1 is on 2 parts: OPT-1, mirror", "item OPT-4 has the status Retired",
                     "item GONE-1 is not in the item list", "part Oscilloscope (Oscilloscope) has no item"]
    assert set(scene.check_items(inventory, codes=["OPT-1", "GONE-1"])) - set(found) == {
        "item OPT-4 is not one of the setup's items"}


def test_refresh_takes_a_new_name_and_status():
    # mutant: in refresh_scene_items replace a size only when the part has one: the scope stays a symbol
    old = Inventory.load([{"code": "OPT-1", "name": "Mirror 1in", "kind": "Mirror", "status": "available"},
                          {"code": "OPT-2", "name": "Lens", "kind": "Lens"},
                          {"code": "PS-1", "size_mm": [100, 100, 50]},
                          {"code": "SC-1", "kind": "Oscilloscope"}])
    scene = Scene.from_items(old, ["OPT-1", "OPT-2", "PS-1", "SC-1"])
    new = Inventory.load([{"code": "OPT-1", "name": "Mirror 25 mm", "kind": "Mirror", "status": "in repair"},
                          {"code": "OPT-2", "name": "Lens", "kind": "Lens"},
                          {"code": "PS-1", "size_mm": [200, 100, 50]},
                          {"code": "SC-1", "kind": "Oscilloscope", "size_mm": [300, 120, 160]}])
    assert scene.refresh_items(new) == 3
    mirror = scene.root.children[1]
    assert (mirror.item, mirror.label) == (new["OPT-1"], "Mirror 25 mm")
    assert scene.root.children[3].size_mm == (200.0, 100.0, 50.0)          # the box of the old size takes the new
    assert scene.root.children[4].size_mm == (300.0, 120.0, 160.0)         # a symbol takes the size its item now has
    assert scene.refresh_items(new) == 0


def test_the_model_map_gives_the_part_the_look_and_the_size(tmp_path):
    # every unit of a model takes the part, the values, the size, the ports and the look of the model's row; a
    # relative look is a file in the map's folder; an item's own size wins over its model's
    # mutant: in Inventory.part leave out the model: the supplies are boxes of the default size with no ports
    # mutant: in load_models leave a relative look as it is: the look is not the file in the map's folder
    from optodraw.hardware import catalog

    folder = tmp_path / "lab"
    (folder / "models").mkdir(parents=True)
    (folder / "models" / "supply.glb").write_bytes(catalog.models()["table_cell_m6_25"].path("glb").read_bytes())
    # mutant: in _part_row leave out the values set after the build: the map with flip_horizontal does not load
    (folder / "models.json").write_text(json.dumps({
        "AP-30": {"part": "Equipment", "size_mm": [110, 160, 260], "ports": ["out+:electrical", "out-:electrical"],
                  "look": "models/supply.glb"},
        "AM-2": {"part": "Mirror", "params": {"aperture": 20.0}},
        "AQ-1": {"part": "OSA"},
        "AM-3": {"part": "Mirror", "params": {"flip_horizontal": True, "beam_height": 30.0}},
    }), encoding="utf-8")
    rows = [{"code": "PS-1", "model_number": "AP-30", "kind": "DC Power Supply"},
            {"code": "PS-2", "model_number": "AP-30", "width_mm": 100, "depth_mm": 150, "height_mm": 50},
            {"code": "OPT-5", "model_number": "AM-2", "kind": "Lens"},
            {"code": "OSA-1", "model_number": "AQ-1", "kind": "Optical Spectrum Analyzer"},
            {"code": "OPT-6", "model_number": "AM-3", "kind": "Mirror"}]
    inventory = Inventory.load(rows, models=folder / "models.json")
    first, second, mirror, osa, flipped = (inventory.part(code) for code in ("PS-1", "PS-2", "OPT-5", "OSA-1", "OPT-6"))
    assert (first.component_type, first.size_mm, first.port_kinds) == (
        "Equipment", (110.0, 160.0, 260.0), {"out+": "electrical", "out-": "electrical"})
    assert first.look.path == second.look.path == str(folder / "models" / "supply.glb")
    assert second.size_mm == (100.0, 150.0, 50.0)                               # the item's own size
    assert (mirror.component_type, mirror.aperture) == ("Mirror", 20.0)          # the model's part, not the kind's
    # no size in the list: an instrument is its symbol, and an item with no part is a small box, never a made-up size
    # mutant: in KINDS give the OSA row a size again: an instrument with no size in the list fills the bench
    assert (osa.component_type, osa.size_mm) == ("OSA", None)
    box, symbol = Inventory.load([{"code": "X-1", "kind": "Clamp"}]).part("X-1").drawn_box(), osa.drawn_box()
    assert box[2] - box[0] <= symbol[2] - symbol[0] and box[3] - box[1] <= symbol[3] - symbol[1]   # under a symbol
    assert (flipped.flip_horizontal, flipped.beam_height) == (True, 30.0)       # as the scene file keeps them
    bench = Scene(title="t")                                # and a flip of a bench part is there after a save and a load
    bench.add(flipped)
    assert scene_from_spec(bench.to_spec()).root.children[0].flip_horizontal is True
    assert inventory.warnings == []

    # a scene from before the model had a look takes the look at its next refresh, though no item changed
    # mutant: in refresh_scene_items pass a part whose item did not change: the supply keeps its box look
    saved = Scene.from_items(Inventory.load(rows), ["PS-1", "OPT-5"])
    assert saved.root.children[1].look is None and saved.refresh_items(inventory) == 1
    assert saved.root.children[1].look.path == first.look.path and saved.refresh_items(inventory) == 0


def test_a_look_given_as_a_text_path_goes_into_the_model_map(tmp_path):
    # the map and the file can both be text paths, as a script gives them
    from optodraw.hardware import catalog
    from optodraw.inventory import save_model_look

    glb = catalog.models()["table_cell_m6_25"].path("glb")
    models = tmp_path / "models.json"
    models.write_text(json.dumps({"AM-1": {"part": "Mirror"}}), encoding="utf-8")
    assert save_model_look(str(models), "AM-1", str(glb)) == {"part": "Mirror", "look": "models/AM-1.glb"}
    assert (tmp_path / "models" / "AM-1.glb").read_bytes() == glb.read_bytes()


def test_the_model_map_names_a_parameter_the_part_does_not_have(tmp_path):
    # many parts take an unknown keyword and do nothing with it: the map does not load, and says which model and key
    # mutant: in _part_row take every key: the map loads, and the list row's lens has no warning
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"AL-50": {"part": "Lens", "params": {"focal_length": 50.0, "diameter": 25.4}}}),
                    encoding="utf-8")
    with pytest.raises(InventoryError, match=r"^model AL-50: .*'diameter'"):
        load_models(path)

    # a link is no part
    path.write_text(json.dumps({"AB-1": {"part": "Beam"}}), encoding="utf-8")
    with pytest.raises(InventoryError, match=r"^model AB-1: 'Beam' is not a part type"):
        Inventory.load(ITEMS, models=path)

    # ports given as a count are no "name:kind" texts: the fault names the model, as any fault of the map
    # mutant: in parse_ports take any value as a list: a TypeError, which the editor answers with a 500
    path.write_text(json.dumps({"AM-5": {"part": "Mirror", "ports": 5}}), encoding="utf-8")
    with pytest.raises(InventoryError, match=r"^model AM-5 ports are .*, not 5$"):
        load_models(path)

    # a row of the list cannot stop the load: the value its part does not take is left out, with one warning
    inventory = Inventory.load([{"code": "L-1", "kind": "Lens", "params": {"focal_length": 50.0, "diameter": 25.4}}])
    lens = inventory.part("L-1")
    assert (lens.component_type, lens.focal_length) == ("Lens", 50.0)
    assert len(inventory.warnings) == 1 and "L-1" in inventory.warnings[0] and "'diameter'" in inventory.warnings[0]
    # nor can params or ports of the wrong form: the item is in the list without them, with one warning each
    # mutant: in Inventory raise for params that are no record: one row of a site stops the whole list
    inventory = Inventory.load([ITEMS[0], {"code": "L-2", "kind": "Lens", "params": "f=50", "ports": "out:optical"}])
    assert inventory.part("L-2").component_type == "Lens" and ITEMS[0]["code"] in inventory
    assert [line.split(" is ")[0] for line in inventory.warnings] == ["row 2: params", "row 2: ports"]


SIZED = {"Computer": "Computer", "Oscilloscope": "Oscilloscope", "SMU": "SMU", "FPGABoard": "FPGA Board", "OSA": "OSA",
         "OpticalPowerMeter": "Optical Power Meter", "WaveformGenerator": "Waveform Generator",
         "LaserDriver": "Laser Driver", "DAQ": "DAQ", "VNA": "VNA", "LockInAmplifier": "Lock-in amplifier",
         "VacuumPump": "Vacuum Pump", "RFSpectrumAnalyzer": "RF spectrum analyser",
         "DCPowerSupply": "DC Power Supply"}                                               # the words on each plan


@pytest.mark.parametrize("name", SIZED)
def test_an_instrument_takes_its_real_size_and_its_ports_follow(name):
    # the 3D box is the size (x the width, y the height, z the depth), with its bottom where the class has it; the 2D
    # drawing is the plan of that box, and each port inside it keeps its place on it, so a port on the front edge stays
    # on the front edge, while a port outside it keeps its distance from the edge; with no size the part is as its
    # class draws it
    # mutant: in real_size leave out the stretch of the ports: a port leaves its place on the drawing
    # mutant: in real_size stretch the 3D look by the plan's stretch: the 3D box is not the size
    # mutant: in real_size stretch a port outside the drawing too: the SMU's HI stands far in front of its box
    # mutant: in real_size leave out the position of the stretched 3D look: the power meter floats above the table
    size = (200.0, 160.0, 60.0)
    plain, sized = build_component(name), build_component(name, size_mm=size)
    low, high = tree_box(sized.geometry_3d(), np.eye(4))                      # the box the 3D viewer measures
    assert (high - low).tolist() == pytest.approx([size[0] / 2.54, size[2] / 2.54, size[1] / 2.54])
    assert low[1] == pytest.approx(tree_box(plain.geometry_3d(), np.eye(4))[0][1])     # it neither floats nor sinks
    x0, y0, x1, y1 = _bounds_from_geometry(sized.geometry_2d())
    assert (x1 - x0, y1 - y0) == pytest.approx((size[0] / 2.54, size[1] / 2.54))
    x0, y0, x1, y1 = estimate_component_bounds(sized)       # what the 2D view draws and the layout measures: the plan
    assert (x1 - x0, y1 - y0) == pytest.approx((size[0] / 2.54, size[1] / 2.54))

    def places(part):
        """The names and facings of the ports, and the place of each along the drawing's width and depth: the share
        of the box at the nearest place inside it, and the distance past its edge (0 inside it)."""

        a0, b0, a1, b1 = _bounds_from_geometry(part.geometry_2d())
        ports = part.ports()
        found = []
        for port in ports.values():
            for value, low_end, high_end in ((port.center.x, a0, a1), (port.center.y, b0, b1)):
                inside = min(max(value, low_end), high_end)
                found += [(inside - low_end) / (high_end - low_end), value - inside]
        return list(ports), [p.orientation_deg for p in ports.values()], found

    names, facings, shares = places(plain)
    assert places(sized)[:2] == (names, facings) and places(sized)[2] == pytest.approx(shares)
    if name == "SMU":           # its HI jack stands 4.5 units in front of its drawing, with a size as with none
        assert shares[3] == pytest.approx(-4.5)

    # the 2D drawing is the plan alone, as an Equipment's: the box, the type in words (as the palette names it) in the
    # middle and a mark on the box at each port, touching the place of the box nearest the port; nothing of the
    # class's front panel (its screen, its knobs and jacks, which a stretch drew as ellipses) is in it
    # mutant: in real_size stretch the class's drawing into the plan again: the plan holds the screen and ellipses
    # mutant: in _plan_2d leave out the marks: a port has no mark
    # mutant: in _type_words leave out the display names: the ESA's text is "RF Spectrum Analyzer"
    plan, text, *marks = drawing = sized.geometry_2d()["children"]
    assert [node["type"] for node in drawing] == ["rect", "text", *["circle"] * len(sized.ports())]
    assert (plan["w"], plan["h"]) == pytest.approx((size[0] / 2.54, size[1] / 2.54))
    assert text["text"] == SIZED[name]
    x0, y0, x1, y1 = _bounds_from_geometry(sized.geometry_2d())
    for port, mark in zip(sized.ports().values(), marks):
        nearest = (min(max(port.center.x, x0), x1), min(max(port.center.y, y0), y1))
        assert np.hypot(mark["cx"] - nearest[0], mark["cy"] - nearest[1]) <= mark["r"] + 1e-9

    cls = type(plain)
    assert plain.size_mm is None and plain.ports() == cls.ports.__wrapped__(plain)
    assert plain.geometry_2d() == cls.geometry_2d.__wrapped__(plain)
    assert plain.geometry_3d() == cls.geometry_3d.__wrapped__(plain)

    if name == "Oscilloscope":
        # a scene with no size saves no size_mm, as before; a size is saved; the inspector's text is the same size
        scene = Scene(title="t")
        scene.add(plain)
        spec = scene.to_spec()
        assert "size_mm" not in spec["components"][0] and scene_from_spec(spec).to_spec() == spec
        bench = Scene(title="t")
        bench.add(sized)
        assert scene_from_spec(bench.to_spec()).root.children[0].size_mm == size
        typed = build_component(name, size_mm="200, 160, 60")
        assert (typed.size_mm, typed.geometry_2d(), typed.geometry_3d(), typed.ports()) == (
            size, sized.geometry_2d(), sized.geometry_3d(), sized.ports())


def test_a_link_has_room_between_two_shelves():
    """The labels of a shelf closed the lane over it: a fibre from the end of one shelf to the start of the next ran
    under the next shelf, across the links of that shelf."""

    # mutant: in scene_from_items leave the label out of a part's cell: the fibre goes under the splitter
    kinds = ["Polarization Controller", "Polarization Controller", "EDFA", "Fiber Splitter", "EDFA"]
    bench = Inventory.load([{"code": f"F-{i}", "kind": kind, "name": kind} for i, kind in enumerate(kinds)])
    scene = Scene.from_items(bench, [f"F-{i}" for i in range(len(kinds))])
    _, _, controller, _, splitter, _ = scene.root.children
    assert controller.world_position.y > splitter.world_position.y + 10.0       # the splitter is on the next shelf
    fibre = scene.route((controller, "out"), (splitter, "in1"), kind="fiber")
    assert min(float(p.y) for p in fibre.points) > splitter.drawn_box()[1]

    # a cable to a pin that a fibre closes in goes round the bench, not over the fibre: the bias pin of a modulator at
    # the end of a shelf, whose output fibre turns down to the next shelf
    # mutant: in routing give CABLE_CROSS the value 30: the supply's cable crosses the modulator's output fibre
    kinds = ["Tunable Laser", "Polarization Controller", "Intensity Modulator", "EDFA", "Fiber Splitter",
             "Polarization Controller", "Photodetector", "Oscilloscope", "DC Power Supply"]
    bench = Inventory.load([{"code": f"F-{i}", "kind": kind, "name": kind} for i, kind in enumerate(kinds)])
    scene = Scene.from_items(bench, [f"F-{i}" for i in range(len(kinds))])
    _, laser, first, modulator, amplifier, splitter, second, detector, _, supply = scene.root.children
    ends = [((laser, "out"), (first, "in")), ((first, "out"), (modulator, "in")), ((modulator, "out"), (amplifier, "in")),
            ((amplifier, "out"), (splitter, "in1")), ((splitter, "out1"), (second, "in")),
            ((second, "out"), (detector, "in"))]
    fibres = [scene.route(a, b, kind="fiber", path_type="smooth") for a, b in ends]
    cable = scene.route((supply, "out"), (modulator, "dc"), kind="electrical")

    def runs(link):
        points = [(float(point.x), float(point.y)) for point in link.points]
        return list(zip(points, points[1:]))

    def side(a, b, c) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    assert not any(side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0
                   for a, b in runs(cable) for fibre in fibres for c, d in runs(fibre))
