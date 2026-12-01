"""A lab's item list in the real editor page: the palette's Inventory group, Add items and the Item section."""

from __future__ import annotations

import copy
import json

import pytest

pytest.importorskip("fastapi")

from optodraw.renderers.threejs_renderer import ThreeJsRenderer  # noqa: E402
from optodraw.schema import scene_from_spec  # noqa: E402

from test_editor_assembly import _entry, _poll, _saved  # noqa: E402
from test_editor_layout_view import editor, needs_chrome  # noqa: E402, F401  (the module-scoped editor fixture)

# a made-up list of a made-up maker
_ITEMS = [
    {"code": "OPT-1", "name": "Mirror 1in", "manufacturer": "Acme", "model_number": "AM-1", "kind": "Mirror"},
    {"code": "OPT-2", "name": "Scope 4ch", "manufacturer": "Acme", "model_number": "AS-400", "kind": "Oscilloscope"},
    {"code": "OPT-3", "name": "Supply 30V", "manufacturer": "Acme", "model_number": "AP-30", "kind": "DC Power Supply"},
]

ROWS = "document.querySelectorAll('#palette-list .inv-row')"


def _open(editor, monkeypatch, folder) -> None:
    """The editor page on a new scene, with the made-up list as the editor's item list, once its rows are drawn."""

    path = folder / "items.json"
    path.write_text(json.dumps(_ITEMS), encoding="utf-8")
    monkeypatch.setenv("OPTODRAW_INVENTORY", str(path))
    editor.api("POST", "/api/scene/new", {})
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"{ROWS}.length === 3")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")


def _holding(spec: dict, code: str) -> list[dict]:
    return [entry for entry in spec["components"] if (entry.get("item") or {}).get("code") == code]


@needs_chrome
def test_the_palette_finds_an_item_by_its_model_number_and_adds_it_once(editor, tmp_path, monkeypatch):
    """The Inventory group stands above the other groups. The search finds an item by its model number; a click on
    its row adds its part with the item and selects it; the row then shows its mark, and a second click selects the
    part and adds none."""

    _open(editor, monkeypatch, tmp_path)
    assert editor.js("document.getElementById('palette-list').firstElementChild.textContent").startswith("Inventory")
    editor.js("(() => { const search = document.getElementById('palette-search'); search.value = 'AS-400';"
              " search.dispatchEvent(new Event('input')); })()")
    editor.wait(f"{ROWS}.length === 1 && {ROWS}[0].dataset.code === 'OPT-2'")

    editor.js(f"{ROWS}[0].click()")
    spec = _poll(editor, lambda spec: _holding(spec, "OPT-2"))
    held = _holding(spec, "OPT-2")
    assert [entry["type"] for entry in held] == ["Oscilloscope"]
    part = held[0]["id"]
    editor.wait(f"{ROWS}.length === 1 && {ROWS}[0].dataset.placed === {json.dumps(part)}")
    assert editor.js("window.__odCanvas.selectedIds") == [part]

    editor.js("window.__odCanvas.select(null)")
    editor.js(f"{ROWS}[0].click()")
    editor.wait(f"JSON.stringify(window.__odCanvas.selectedIds) === {json.dumps(json.dumps([part]))}")
    assert len(_holding(_saved(editor), "OPT-2")) == 1


@needs_chrome
def test_add_items_and_the_item_section(editor, tmp_path, monkeypatch):
    """Add items (in the workspace menu) takes codes one per line or with commas: the parts of the known codes
    arrive, and the status line names the unknown code. The Item section of a new part shows its code and model
    number, and its Height above table, which names its unit, lifts the part by that many units in the 3D data. A
    reference grid has no such field."""

    # mutant: in properties.js label the field "Height above table" again: the test finds no field with its unit
    # mutant: in properties.js leave out the Grid in the field's condition: the grid's Inspector shows the field

    _open(editor, monkeypatch, tmp_path)
    entry = "[...document.querySelectorAll('#ws-menu .ws-menu-item')].find(e => e.textContent === 'Add items…')"
    editor.js("document.getElementById('btn-workspace').click()")
    editor.wait(f"!!{entry}")
    editor.js(f"{entry}.click()")
    editor.wait("!!document.getElementById('od-item-codes')")
    editor.js("(() => { document.getElementById('od-item-codes').value = 'OPT-2\\nNOPE-9, OPT-3';"
              " [...document.querySelectorAll('.od-modal .od-btn')].find(b => b.textContent === 'Add').click(); })()")
    spec = _poll(editor, lambda spec: _holding(spec, "OPT-2") and _holding(spec, "OPT-3"))
    assert sorted(entry["item"]["code"] for entry in spec["components"] if entry.get("item")) == ["OPT-2", "OPT-3"]
    editor.wait("document.getElementById('status').textContent.includes('unknown: NOPE-9')")   # the page took it

    grid = editor.api("POST", "/api/component", {"name": "Grid"})            # a mark: it does not stand on the table
    editor.commit(grid)                                                       # the page takes the answer as its own
    editor.js(f"window.__odCanvas.select({json.dumps(grid['id'])})")
    editor.wait("document.querySelector('#props-form .ptype')?.textContent === 'Grid'")
    assert not editor.js("[...document.querySelectorAll('#props-form .field label')]"
                         ".some(l => l.textContent.startsWith('Height above table'))")

    supply = _holding(spec, "OPT-3")[0]["id"]
    editor.js(f"window.__odCanvas.select({json.dumps(supply)})")
    section = ("[...document.querySelectorAll('#props-form .insp-sec')]"
               ".find(s => s.querySelector('.insp-sec-name').textContent === 'Item')")
    editor.wait(f"!!{section}")
    shown = editor.js(f"[...{section}.querySelectorAll('input')].map(input => input.value)")
    assert "OPT-3" in shown and "AP-30" in shown

    label = "Height above table (10 units = 1 in)"         # z is in scene units: 10 = 1 in, as in the 3D view
    lift = ("[...document.querySelectorAll('#props-form .field')]"
            f".find(f => f.querySelector('label')?.textContent === '{label}').querySelector('input')")
    editor.js(f"(() => {{ const input = {lift}; input.value = '20'; input.dispatchEvent(new Event('change')); }})()")
    spec = _poll(editor, lambda spec: _entry(spec, supply).get("z") == 20)
    assert _entry(spec, supply)["z"] == 20

    def height(lifted: bool) -> float:
        scene = copy.deepcopy(spec)
        if not lifted:
            _entry(scene, supply).pop("z")
        data = ThreeJsRenderer(scene_from_spec(scene))._collect_scene_data()
        return next(item["position"][1] for item in data if item.get("label") == "Supply 30V")

    assert height(True) - height(False) == pytest.approx(20.0)
