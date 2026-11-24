"""The editor snaps a part's post to the nearest hole of the table under it."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from optodraw.app.server import create_app  # noqa: E402
from optodraw.hardware.stack import post_offset  # noqa: E402
from optodraw.schema import component_from_spec  # noqa: E402


def _bench(post) -> tuple[str, dict]:
    """A metric table and a mirror at 30 degrees off its holes; the table's id and the payload of the mirror's add."""

    post("/api/scene/new", {})
    table = post("/api/component", {"name": "OpticalTable", "params": {"center": [0, 0], "length": 100, "width": 60,
                                                                      "holes": "metric"}})["id"]
    return table, post("/api/component", {"name": "Mirror", "params": {"center": [3.3, -4.1], "angle": 30}})


def test_the_payload_carries_the_tables_and_each_post_offset():
    client = TestClient(create_app())
    table, payload = _bench(lambda path, body: client.post(path, json=body).json())
    mirror, hardware = payload["id"], payload["hardware"]
    grid = next(t for t in hardware["tables"] if t["id"] == table)
    entries = {c["id"]: c for c in payload["spec"]["components"]}
    board = component_from_spec(entries[table])
    assert (grid["columns"], grid["rows"]) == (board.columns, board.rows) == (10, 6)
    assert grid["origin"] == pytest.approx(board.hole(0, 0)) and grid["pitch"] == pytest.approx(25 / 2.54)
    entry = entries[mirror]
    assert hardware["postOffsets"][mirror] == pytest.approx(post_offset(component_from_spec(entry)), abs=1e-6)


# -- the real editor page ------------------------------------------------------ #

from test_editor_layout_view import editor, needs_chrome  # noqa: E402, F401  (the module-scoped editor fixture)


@needs_chrome
def test_dragging_a_mirror_over_the_table_puts_its_post_on_a_hole(editor):
    table, mirror = _bench(lambda path, body: editor.api("POST", path, body))
    mirror = mirror["id"]
    shape = f"document.querySelector('[data-component-id=\"{mirror}\"]')"
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"!!{shape}")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    x, y = editor.js(f"(() => {{ const r = {shape}.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()")
    events = [("mousePressed", x, y)] + [("mouseMoved", x + 7.3 * k, y + 4.9 * k) for k in range(1, 6)]
    for kind, px, py in events + [("mouseReleased", x + 36.5, y + 24.5)]:
        editor.pipe.call("Input.dispatchMouseEvent", {"type": kind, "x": px, "y": py, "button": "left",
                                                      "buttons": 0 if kind == "mouseReleased" else 1,
                                                      "clickCount": 1}, editor.session)
    status = editor.wait("(() => { const t = document.getElementById('status').textContent;"
                         " return /hole \\d+, \\d+/.test(t) ? t : null; })()")
    spec = editor.api("GET", "/api/scene/download")
    entries = {c["id"]: c for c in spec["components"]}
    assert entries[mirror]["center"] != [3.3, -4.1]                      # it moved
    part, board = component_from_spec(entries[mirror]), component_from_spec(entries[table])
    dx, dy = post_offset(part)
    post = (part.transform.position.x + dx, part.transform.position.y + dy)
    col, row = board.nearest_hole(post)
    assert post == pytest.approx(board.hole(col, row), abs=1e-6)
    assert re.search(rf"hole {col}, {row}", status)
