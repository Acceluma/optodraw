"""A raw GDS in the browser's 3D chip view: GDS Lens's parse worker reads the file, and fromLensResult (chip3d.js)
turns its result into the same chip data a chip pack gives. The copied viewer (copy_viewer_files) loads a raw file
through the worker on a plain web page, Stop ends the read, and a chip over the triangle budget waits for an area.
The <optodraw-chip> element's controls change the view, only one element holds a live view, and "Detail here"
builds the area from the detail pack. The chip_view command writes the viewer and the packs, and the markup of the
docs page "Embed the chip viewer" works under a strict Content Security Policy."""

from __future__ import annotations

import base64
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from optodraw.gds import copy_viewer_files
from optodraw.gds.chip_packing import TRIANGLE_BUDGET, chip_pack, chip_packs, read_chip_pack
from optodraw.gds.chip_view import _import_map, main, stack_json
from optodraw.renderers.capture3d import find_chrome
from optodraw.renderers.gds_lens import gds_lens_path, gds_lens_worker_source

from gds_layout_fixtures import array_gds, dense_chip_gds, docs_device_gds, mzi_mesh_gds, placed_gds, serve_and_capture

needs_chrome = pytest.mark.skipif(not find_chrome(required=False), reason="needs Chrome, Chromium or Edge")

# One worker per chip, in turn; one capture: the worker's own field names and progress phases, and what
# fromLensResult makes of each result.
_WORKER_PAGE = """
import { fromLensResult } from "optodraw/chip3d";

const capture = (value) => { document.getElementById("od-capture").value = JSON.stringify(value); };

function parse(base64) {
  const fileData = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0)).buffer;
  const worker = new Worker("w.js");
  const phases = [];
  return new Promise((resolve, reject) => {
    worker.onerror = (event) => reject(new Error(`the worker failed: ${event.message}`));
    worker.onmessage = ({ data }) => {
      if (data.type === "gdsProgress" && !phases.includes(data.phase)) phases.push(data.phase);
      if (data.type === "gdsResult") resolve({ result: data, phases });
    };
    worker.postMessage({ type: "parse", fileData, root: null }, [fileData]);
  }).finally(() => worker.terminate());
}

const layer = (chip, key) => chip.layers.find((l) => l.key === key);
const perKey = (chip, count) => Object.fromEntries(chip.layers.map((l) => [l.key, count(l)]));

// a result made by hand: point i is (i, 10 + i); rings out of order, overlapping rings, a text-only layer (left
// out), a fill-only layer, and no instanceGroups field
const points = (n) => Float32Array.from({ length: 2 * n }, (_, i) => (i % 2 ? 10 : 0) + (i >> 1));
const outline = (number, ranges, count) => ({
  layer: number, datatype: 0, fillVertices: new Float32Array(0), outlineVertices: points(count),
  outlineRanges: Uint32Array.from(ranges),
});
const HAND = {
  ok: true, bbox: { minX: 0, maxX: 5, minY: 10, maxY: 15 }, topCells: ["t"], root: null,
  layers: [outline(1, [4, 2, 0, 4], 6), outline(2, [0, 3, 1, 3], 4),
           { ...outline(3, [], 0), textChars: Uint8Array.from([104, 105]), textLengths: Uint32Array.from([2]) },
           { ...outline(4, [], 0), fillVertices: Float32Array.from([0, 0, 1, 0, 0, 1]) }],
};

try {
  const chips = JSON.parse(document.getElementById("od-chips").textContent);
  const device = await parse(chips.device);
  // the worker's own field names, read before fromLensResult sees a result
  const resultKeys = Object.keys(device.result), layerKeys = Object.keys(device.result.layers[0]);
  const deviceChip = fromLensResult(device.result);
  const placed = fromLensResult((await parse(chips.placed)).result);
  const mesh = await parse(chips.mesh);
  const groupKeys = Object.keys(mesh.result.instanceGroups[0]);
  const meshChip = fromLensResult(mesh.result);
  const hand = fromLensResult(HAND);
  capture({
    resultKeys, layerKeys, phases: device.phases,
    bbox: deviceChip.bbox, hierarchy: Boolean(device.result.hierarchy),
    fillTriangles: perKey(deviceChip, (l) => l.fill.length / 6),
    ringPoints: perKey(deviceChip, (l) => l.rings.length / 2),
    starts: Array.from(layer(deviceChip, "1/0").starts),
    placedGroups: placed.groups.length, placedRings: Array.from(layer(placed, "1/0").rings),
    groupKeys,
    meshGroups: meshChip.groups.map((g) => ({
      cell: g.cell, bbox: g.bbox, placements: Array.from(g.placements),
      layers: g.layers.map((l) => [l.key, l.fill.length / 6, l.rings.length / 2]),
    })),
    meshKeys: meshChip.layers.map((l) => l.key),
    hand: {
      top: hand.top, groups: hand.groups,
      layers: hand.layers.map((l) => ({ key: l.key, rings: Array.from(l.rings), starts: Array.from(l.starts) })),
    },
  });
} catch (error) {
  capture({ error: String((error && error.stack) || error) });
}
"""


def pack_fill_triangles(path: Path) -> dict[str, int]:
    """Fill triangles per top-level layer of the 0.002 um chip pack of ``path``."""
    layers = read_chip_pack(chip_pack(path, tolerance_um=0.002))["layers"]
    return {layer["key"]: len(layer["fill"]) // 6 for layer in layers}


def pack_ring_points(path: Path) -> dict[str, int]:
    """Ring points per top-level layer of the 0.002 um chip pack of ``path``."""
    layers = read_chip_pack(chip_pack(path, tolerance_um=0.002))["layers"]
    return {layer["key"]: len(layer["rings"]) // 2 for layer in layers}


def _special_mesh_gds(folder: Path) -> Path:
    """The 9-mode MZI mesh with two more references to ``mzi``: one at (1000, 0) turned 90 degrees, one at (0, 500)
    reflected about the x axis and magnified 2."""
    import gdstk

    lib = gdstk.read_gds(str(mzi_mesh_gds(folder / "m", modes=9)))
    cells = {cell.name: cell for cell in lib.cells}
    cells["top"].add(gdstk.Reference(cells["mzi"], (1000, 0), rotation=math.pi / 2),
                     gdstk.Reference(cells["mzi"], (0, 500), magnification=2, x_reflection=True))
    path = folder / "mesh.gds"
    lib.write_gds(str(path), max_points=0)
    return path


def _rows(placements) -> list[list[float]]:
    return sorted(np.round(np.reshape(placements, (-1, 6)), 4).tolist())


@needs_chrome
def test_the_parse_worker_contract(tmp_path):
    device, placed, mesh = docs_device_gds(tmp_path), placed_gds(tmp_path), _special_mesh_gds(tmp_path)
    chips = {name: base64.b64encode(path.read_bytes()).decode("ascii")
             for name, path in (("device", device), ("placed", placed), ("mesh", mesh))}
    (tmp_path / "w.js").write_text(gds_lens_worker_source(), encoding="utf-8")
    (tmp_path / "page.html").write_text(
        '<!doctype html>\n<html><head><meta charset="utf-8">'
        f'<script type="importmap">{_import_map()}</script></head><body>\n'
        '<input type="hidden" id="od-capture" value="">\n'
        f'<script type="application/json" id="od-chips">{json.dumps(chips)}</script>\n'
        f'<script type="module">{_WORKER_PAGE}</script>\n</body></html>\n', encoding="utf-8")
    raw = serve_and_capture(tmp_path)
    assert raw, "the page wrote no capture"
    out = json.loads(raw)
    assert "error" not in out, out.get("error")

    assert {"ok", "layers", "instanceGroups", "bbox", "topCells", "root"} <= set(out["resultKeys"])
    assert {"layer", "datatype", "fillVertices", "outlineVertices", "outlineRanges"} <= set(out["layerKeys"])
    assert {"parsing", "triangulating"} <= set(out["phases"])
    assert out["bbox"] == pytest.approx([0, -11, 20, 11]) and out["hierarchy"]
    assert out["fillTriangles"] == pack_fill_triangles(device)
    assert out["ringPoints"] == pack_ring_points(device)
    assert out["starts"] == [0, 4]

    assert out["placedGroups"] == 0                                   # the worker flattens a light cell
    rings = out["placedRings"]
    assert {(96.0, 10.0), (20.0, 42.0)} <= {(round(x, 4), round(y, 4)) for x, y in zip(rings[::2], rings[1::2])}

    pack_group = read_chip_pack(chip_pack(mesh, tolerance_um=0.0))["groups"][0]
    assert {"cell", "bbox", "instances", "layers"} <= set(out["groupKeys"])
    [group] = out["meshGroups"]
    assert group["cell"] == "mzi" and len(group["placements"]) == 6 * 38
    np.testing.assert_allclose(_rows(group["placements"]), _rows(pack_group["placements"]), atol=1e-4)
    assert group["bbox"] == pytest.approx(pack_group["bbox"], abs=1e-3)
    # The worker keeps every point of the file; the pack drops the points that lie on a straight line even at
    # tolerance 0. So the rectangles agree exactly, and the arms hold at least the pack's points.
    lens = {key: (triangles, points) for key, triangles, points in group["layers"]}
    packed = {layer["key"]: (len(layer["fill"]) // 6, len(layer["rings"]) // 2) for layer in pack_group["layers"]}
    assert lens.keys() == packed.keys() == {"1/0", "47/0", "49/0"}
    assert lens["47/0"] == packed["47/0"] and lens["49/0"] == packed["49/0"]
    assert lens["1/0"][1] == 2 * 3934 and lens["1/0"][1] >= packed["1/0"][1] > 0     # two arms of 3934 file points
    assert out["meshKeys"] == ["99/0"]

    hand = out["hand"]
    assert [layer["key"] for layer in hand["layers"]] == ["1/0", "2/0", "4/0"]      # the text-only 3/0 is left out
    reordered, overlapping, fill_only = hand["layers"]
    assert reordered["rings"] == [4, 14, 5, 15, 0, 10, 1, 11, 2, 12, 3, 13] and reordered["starts"] == [0, 2, 6]
    assert overlapping["rings"] == [0, 10, 1, 11, 2, 12, 1, 11, 2, 12, 3, 13] and overlapping["starts"] == [0, 3, 6]
    assert fill_only["starts"] == [0] and hand["top"] == "t" and hand["groups"] == []


# The page of load_page: the policy violation recorder, BODY (by default a sized container for the view), the capture
# input and one external module script, nothing inline.
_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Chip</title><script src="violations.js"></script></head><body>
BODY
<input type="hidden" id="od-capture" value="">
<script type="module" src="capture.js"></script>
</body></html>
"""
_VIEW_BODY = '<div id="od-chip" style="width: 800px; height: 500px"></div>'
# a site's strict policy: no inline script or style, scripts and workers only from the page's own origin
_STRICT_CSP = {"Content-Security-Policy": "default-src 'self'; script-src 'self'; worker-src 'self'"}

# violations.js, a classic script in the head: it runs before any module of the page, so it hears every policy
# violation, also one in the element's module, which runs before capture.js.
_VIOLATIONS = """window.odViolations = [];
document.addEventListener("securitypolicyviolation", (event) => {
  window.odViolations.push({ directive: event.violatedDirective, blocked: event.blockedURI });
});
"""

# capture.js: SCRIPT runs with `root`, `options` and `capture`; an error is captured as {ok: false, error}. Every
# capture carries the page's policy violations.
_CAPTURE = """import { mountChipView } from "./chip3d.js";

const capture = (value) => {
  document.getElementById("od-capture").value = JSON.stringify({ ...value, violations: window.odViolations });
};
const root = document.getElementById("od-chip");
const options = OPTIONS;
try {
SCRIPT} catch (error) {
  capture({ ok: false, error: String((error && error.stack) || error) });
}
"""

_SCRIPTS = {
    "normal": """  const view = mountChipView(root, options);
  capture(await view.ready);
""",
    # Stop inside the worker's first step: the worker runs then, and its result cannot come before stop() returns.
    # A build or a result that Stop did not end would add meshes or a "ready" in the 1.5 s after it.
    "stop": """  let terminated = 0;
  window.Worker = class extends Worker {
    terminate() {
      terminated++;
      super.terminate();
    }
  };
  const view = mountChipView(root, options);
  let readyEvents = 0, atStop = null;
  view.addEventListener("state", ({ detail }) => { if (detail.state === "ready") readyEvents++; });
  const stopOnRead = ({ detail }) => {
    if (!detail.phase) return;
    view.removeEventListener("progress", stopOnRead);
    view.stop();
    atStop = terminated;                     // the worker ends inside stop(), not when its result comes
  };
  view.addEventListener("progress", stopOnRead);
  const settled = await view.ready;
  await new Promise((resolve) => setTimeout(resolve, 1500));
  capture({ ...settled, later: view.info().meshes, readyEvents, workerTerminated: atStop > 0 });
""",
}

_AREA_HINT = "Ask for one pad."
# the view over the budget, then the box BOX; `lines` counts the scene's lines (the chip's outline)
_OVER_BUDGET = """  const view = mountChipView(root, { ...options, areaHint: "HINT" });
  let message = null;
  view.addEventListener("state", ({ detail }) => { message = detail.message; });
  const lines = () => view.scene.children.filter((object) => object.isLine).length;
  const first = await view.ready;
  const firstMessage = message, firstLines = lines();
  await view.showBox(BOX);
  capture({ first, message: firstMessage, lines: firstLines,
            after: { state: view.state, meshes: view.info().meshes, lines: lines() } });
""".replace("HINT", _AREA_HINT)

# An element over the budget: its state, status and "Detail here" at the start, after a press on the whole chip in
# view, and after a press on a view down on one corner of the chip, about 15 um across.
_OVER_BUDGET_ELEMENT = """  const el = document.querySelector("optodraw-chip");
  const part = (name) => el.shadowRoot.querySelector(`[part~="${name}"]`);
  const seen = () => ({ state: el.view.state, status: part("status").textContent,
                        enabled: !part("detail-here").disabled, triangles: el.view.info().triangles,
                        detail: el.view.info().detail });
  await el.settled;
  const first = seen();
  part("detail-here").click();
  await el.settled;
  const whole = seen();
  el.view.controls.target.set(5, 0, -5);                 // three z is -y
  el.view.camera.position.set(5, 12, -4);
  el.view.controls.update();
  part("stage").dispatchEvent(new Event("pointerup"));   // the end of a drag: the toolbar reads the new area
  part("detail-here").click();
  await el.settled;
  capture({ first, whole, zoomed: seen() });
"""


def load_page(tmp_path: Path, chip: Path, script: str, budget: int | None = None, stack: Any = None,
              extra: dict[str, bytes] | None = None, packs: int | None = None, body: str | None = None,
              headers: dict[str, str] | None = None, blocked: bool = False) -> dict:
    """The capture of a served page that mounts the copied viewer (copy_viewer_files) on the file ``chip``, given as
    a URL: ``script`` is "normal", "stop" or the text of a script that mounts the view itself. ``extra`` files are
    served beside it, and a ``stack`` as ``stack.json`` too. With ``packs`` (a triangle budget), the chip_packs of
    ``chip`` are served as ``<stem>.odchip`` and, when there is one, ``<stem>.detail.odchip``. With ``body``, the
    page holds that HTML and the element's module (optodraw-chip.js) in place of the view's container, and comes
    with a strict Content Security Policy. ``headers`` replace the response headers of either page. A page served
    with a policy must record no violation of it, unless ``blocked`` says that the policy blocks something on
    purpose."""
    site = tmp_path / "site"
    copy_viewer_files(site)
    shutil.copy(chip, site / chip.name)
    for name, data in (extra or {}).items():
        (site / name).write_bytes(data)
    if packs is not None:
        for kind, data in chip_packs(chip, budget=packs).items():
            (site / f"{chip.stem}{'' if kind == 'overview' else '.' + kind}.odchip").write_bytes(data)
    options = {"source": chip.name, "stack": stack_json(stack)}
    if stack is not None:
        (site / "stack.json").write_text(json.dumps(options["stack"]), encoding="utf-8")
    if budget is not None:
        options["budget"] = budget
    page = _VIEW_BODY if body is None else f'{body}\n<script type="module" src="optodraw-chip.js"></script>'
    (site / "page.html").write_text(_PAGE.replace("BODY", page, 1), encoding="utf-8")
    capture = _CAPTURE.replace("SCRIPT", _SCRIPTS.get(script, script), 1).replace("OPTIONS", json.dumps(options), 1)
    (site / "capture.js").write_text(capture, encoding="utf-8")
    (site / "violations.js").write_text(_VIOLATIONS, encoding="utf-8")
    served = (None if body is None else _STRICT_CSP) if headers is None else headers
    raw = serve_and_capture(site, headers=served)
    assert raw, "the page wrote no capture"
    out = json.loads(raw)
    assert "error" not in out, out.get("error")
    if "Content-Security-Policy" in (served or {}) and not blocked:
        assert out.get("violations") == [], out.get("violations")
    return out


# the chip, then two more views on a file that is no layout and on a layout with no shapes
_RAW_AND_ODD_FILES = """  const view = mountChipView(root, options);
  view.setColor("1/0", "#ff0000");
  const out = await view.ready;
  const more = (source) => {
    const box = document.body.appendChild(document.createElement("div"));
    box.style.cssText = "width: 200px; height: 150px";
    const other = mountChipView(box, { source });
    const seen = {};
    other.addEventListener("state", ({ detail }) => Object.assign(seen, detail));
    return [other, seen];
  };
  const [bad] = more("bad.bin"), [empty, emptySeen] = more("empty.gds");
  const badError = await bad.ready.then(() => "", (err) => String((err && err.message) || err));
  const emptyInfo = await empty.ready;
  capture({ ...out, badError, badState: bad.state, emptyState: empty.state, emptyMeshes: emptyInfo.meshes,
            emptyMessage: emptySeen.message, color: view.info().colors["1/0"] });
"""


@needs_chrome
def test_a_raw_gds_loads_through_the_worker(tmp_path):
    import gdstk

    lib = gdstk.Library()
    lib.new_cell("empty")
    lib.write_gds(str(tmp_path / "empty.gds"))
    extra = {"empty.gds": (tmp_path / "empty.gds").read_bytes(), "bad.bin": b"this is no layout file at all"}
    out = load_page(tmp_path, mzi_mesh_gds(tmp_path, modes=9), _RAW_AND_ODD_FILES, extra=extra)
    assert out["ok"] and out["instancedMeshes"] >= 1 and out["tolerance"] is None and out["guessed"]   # a heavy cell
    assert out["badState"] == "error" and "GDS Lens could not read this file" in out["badError"]
    assert (out["emptyState"], out["emptyMeshes"], out["emptyMessage"]) == ("ready", 0, "This file holds no shapes.")
    assert out["color"] == "#ff0000"                                   # a colour set while the file loads holds


@needs_chrome
def test_stop_ends_the_read_and_the_worker(tmp_path):
    out = load_page(tmp_path, dense_chip_gds(tmp_path), "stop")
    assert out["stopped"] and out["meshes"] == 0 and out["later"] == 0
    assert out["readyEvents"] == 0 and out["workerTerminated"]


def _count(layers) -> int:
    """The contract's triangle count of ring sets: 2 f + 2 n each (f fill triangles, n ring points)."""
    return sum(2 * (len(layer["fill"]) // 6) + 2 * (len(layer["rings"]) // 2) for layer in layers)


@needs_chrome
def test_over_budget_builds_nothing(tmp_path):
    gds = mzi_mesh_gds(tmp_path, modes=9)
    pack = read_chip_pack(chip_pack(gds, tolerance_um=0.0))                  # unthinned, as the worker sends it
    [group] = pack["groups"]
    pads = next(layer for layer in group["layers"] if layer["key"] == "49/0")
    a, b, c, d, tx, ty = map(float, group["placements"][:6])
    pad = pads["rings"].reshape(-1, 2)[pads["starts"][0]:pads["starts"][1]] @ np.array([[a, b], [c, d]]) + (tx, ty)
    box = [*(pad.min(axis=0) - 1).tolist(), *(pad.max(axis=0) + 1).tolist()]  # the first pad of the first copy
    # The view's box test keeps a placement whose placed cell box meets the box; count those placements.
    p = group["placements"].reshape(-1, 6).astype(float)
    x0, y0, x1, y1 = group["bbox"]
    cx, cy = np.array([x0, x1, x0, x1]), np.array([y0, y0, y1, y1])          # the cell box's corners
    xs, ys = p[:, [0]] * cx + p[:, [2]] * cy + p[:, [4]], p[:, [1]] * cx + p[:, [3]] * cy + p[:, [5]]
    kept = int(((xs.min(1) <= box[2]) & (xs.max(1) >= box[0]) & (ys.min(1) <= box[3]) & (ys.max(1) >= box[1])).sum())
    # The budget: every top-level triangle (the 99/0 die, with no stack a cover layer under everything, meets every
    # box) plus the kept copies of the cell, twice over, so that a small difference between the worker's
    # triangulation and the pack's cannot cross it; the whole chip needs many times more.
    top, per_copy = _count(pack["layers"]), _count(group["layers"])
    budget = 2 * (top + kept * per_copy)
    assert kept == 1 and 8 * budget < top + len(p) * per_copy

    out = load_page(tmp_path, gds, _OVER_BUDGET.replace("BOX", json.dumps(box)), budget=budget)
    first, after = out["first"], out["after"]
    assert first["overBudget"] and first["ok"] is False and first["state"] == "over-budget" and first["meshes"] == 0
    assert "stopped" not in first                                            # waiting for an area is not a Stop
    assert re.match(rf"^This chip needs [\d,]+ triangles; the limit is {budget:,}\. {re.escape(_AREA_HINT)}$",
                    out["message"])
    # the gate frames the chip as the start view does, with its outline to aim at, so the user can zoom in
    assert first["fill"] == pytest.approx(0.85, abs=0.01) and out["lines"] == 1
    assert after["state"] == "ready" and after["meshes"] >= 1 and after["lines"] == 0   # the outline goes

    # The element: an array of 10,000 squares (120,000 triangles) under a budget of 50,000, from its packs
    array = array_gds(tmp_path / "array", columns=100, rows=100)
    body = '<optodraw-chip src="array.odchip" detail="array.detail.odchip" budget="50000"></optodraw-chip>'
    out = load_page(tmp_path, array, _OVER_BUDGET_ELEMENT, packs=50_000, body=body)
    first, whole, zoomed = out["first"], out["whole"], out["zoomed"]
    # the element's own way forward, with no 2D advice (no raw file), and "Detail here" ready for it
    assert first["state"] == "over-budget" and first["enabled"]
    assert re.match(r"^This chip needs [\d,]+ triangles; the limit is 50,000\. Zoom in and press Detail here\.$",
                    first["status"]), first["status"]
    assert whole["state"] == "over-budget" and whole["enabled"]           # the whole chip as an area is still over
    assert whole["status"].startswith("This area needs") and "Zoom in more" in whole["status"]
    assert zoomed["state"] == "ready" and zoomed["detail"] and 0 < zoomed["triangles"] <= 50_000


def _bare_imports(folder: Path) -> list[str]:
    """The .js files in ``folder`` that keep a bare three.js import outside their block comments (the three.js addons
    name their bare path in a JSDoc @three_import line)."""
    bare = re.compile(r"from\s*[\"']three|import\s*[\"']three")
    return [path.name for path in sorted(folder.glob("*.js"))
            if bare.search(re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S))]


def test_the_copied_viewer_has_only_relative_imports(tmp_path):
    paths = copy_viewer_files(tmp_path / "site")
    assert [path.name for path in paths] == [
        "chip3d.js", "optodraw-chip.js", "three.module.js", "three.core.js", "OrbitControls.js", "RoomEnvironment.js",
        "gds-lens.js", "gds-lens-host.js", "gds-lens-parse-worker.js", "LICENSE-three.txt", "LICENSE-gds-lens.md",
        "THIRD-PARTY-LICENSES-gds-lens.md", "NOTICE.txt"]
    assert all(path.is_file() for path in paths)
    assert _bare_imports(tmp_path / "site") == []
    lens = gds_lens_path().parent
    worker = (lens / "gds-lens-engine.js").read_bytes() + b"\n" + (lens / "gds-lens-worker.js").read_bytes()
    assert (tmp_path / "site" / "gds-lens-parse-worker.js").read_bytes() == worker   # the engine's NUL bytes too
    first = [path.read_bytes() for path in paths]
    assert copy_viewer_files(tmp_path / "site") == paths
    assert [path.read_bytes() for path in paths] == first


_ROOT = Path(__file__).resolve().parents[1]


def _chip_view(*args: str) -> subprocess.CompletedProcess:
    """``python -m optodraw.gds.chip_view ARGS`` run from the repository root, so that this tree's optodraw runs."""
    return subprocess.run([sys.executable, "-m", "optodraw.gds.chip_view", *args], capture_output=True, text=True,
                          cwd=_ROOT)


def test_the_commands_write_the_viewer_and_the_packs(tmp_path, capsys):
    site = tmp_path / "site"
    copied = _chip_view("copy", str(site))
    assert copied.returncode == 0, copied.stderr
    assert (site / "optodraw-chip.js").is_file() and _bare_imports(site) == []
    stale = site / "mzi_mesh.detail.odchip"
    stale.write_bytes(b"the detail pack of an older chip")
    gds = mzi_mesh_gds(tmp_path, modes=4)
    packed = _chip_view("pack", str(gds), "-o", str(site), "--stack", "gdsfactory_generic")
    assert packed.returncode == 0, packed.stderr
    assert sorted(path.name for path in site.glob("mzi_mesh.*")) == ["mzi_mesh.odchip", "mzi_mesh.stack.json"]
    assert not stale.exists() and "mzi_mesh.detail.odchip: removed" in packed.stdout   # the new packs have no detail
    assert read_chip_pack((site / "mzi_mesh.odchip").read_bytes())["groups"]
    stack = json.loads((site / "mzi_mesh.stack.json").read_text(encoding="utf-8"))
    assert stack["heights"] == "stack" and stack["bodies"]
    assert "mzi_mesh.odchip" in packed.stdout
    missing = _chip_view("pack", str(tmp_path / "no_such_chip.gds"))
    assert missing.returncode == 2 and "Traceback" not in missing.stderr
    assert len(missing.stderr.splitlines()) == 1, missing.stderr       # one line: no runpy warning either
    (tmp_path / "bad.yaml").write_text("layers: {1/0: [\n", encoding="utf-8")   # a YAML syntax error
    capsys.readouterr()
    assert main(["pack", str(gds), "--stack", str(tmp_path / "bad.yaml")]) == 2
    error = capsys.readouterr().err
    assert len(error.splitlines()) == 1 and "Traceback" not in error and "--stack: could not load" in error, error


def _rgb(color: str) -> str:
    """A "#rrggbb" colour as getComputedStyle writes it."""
    return "rgb({}, {}, {})".format(*bytes.fromhex(color[1:]))


# One element: each control pressed through the shadow DOM, the view's info() after each, and the rows and the stage
# background read on the way; then the user's state (1/0 hidden, a colour picked for 47/0) and a change of theme,
# which makes a new view that must keep it.
_CONTROLS = """  const el = document.querySelector("optodraw-chip");
  await el.settled;
  const shadow = el.shadowRoot;
  const part = (name, from = shadow) => from.querySelector(`[part~="${name}"]`);
  const row = (key) => shadow.querySelector(`[part~="row"][data-key="${key}"]`);
  const keys = (group) => [...part(group).querySelectorAll('[part~="row"]')].map((r) => r.dataset.key);
  const press = async (control) => {
    control.click();
    await el.settled;
    return el.view.info();
  };
  const first = el.view.info();
  const lyp = { names: { "47/0": row("47/0").querySelector(".name").textContent,
                         "99/0": row("99/0").querySelector(".name").textContent },
                stack: el.stack, source: part("stack-source").textContent };
  const swatches = {};
  for (const swatch of shadow.querySelectorAll('[part~="color"]')) {
    swatches[swatch.closest('[part~="row"]').dataset.key] = swatch.value;
  }
  const stackRows = keys("group-stack"), noHeightBefore = keys("group-no-height");
  const afterHide = await press(part("show", row("1/0")));
  const afterSolo = await press(part("solo", row("47/0")));
  const afterShowAll = await press(part("show-all"));
  const slider = part("height-scale");
  slider.value = "5";
  slider.dispatchEvent(new Event("input", { bubbles: true }));
  await el.settled;
  const afterScale5 = el.view.info();
  el.view.setLayer("1/0", { thickness: 0.3 });
  await el.view.setLayer("1/0", { thickness: 0.4 });          // a second edit while the first one builds
  const twoEdits = el.view.info().bbox["1/0"];
  // the fields of a layer's open row: the values, then one change event
  const changes = [];
  el.addEventListener("stack-change", ({ detail }) => changes.push(detail));
  const typeIn = async (key, values) => {
    const form = part("layer-form", row(key));
    for (const [name, value] of Object.entries(values)) part(`layer-${name}`, form).value = value;
    part(`layer-${Object.keys(values).pop()}`, form).dispatchEvent(new Event("change", { bubbles: true }));
    await el.settled;
    return el.view.info();
  };
  part("edit", row("99/0")).click();
  await typeIn("99/0", { zmin: "1.5" });
  const oneNumber = keys("group-no-height");
  const afterGuess = await press(part("guess", row("99/0")));
  const noHeightAfter = keys("group-no-height"), background = getComputedStyle(part("stage")).backgroundColor;
  part("edit", row("1/0")).click();
  const typedInfo = await typeIn("1/0", { name: "Core", zmin: "0.1", material: "copper", thickness: "0.5" });
  const typed = { info: typedInfo, stack: el.stack, row: row("1/0").querySelector(".name").textContent,
                  changes: changes.length, last: changes[changes.length - 1] };
  const click = HTMLAnchorElement.prototype.click, createObjectURL = URL.createObjectURL;
  let yaml = null, saved = null;
  HTMLAnchorElement.prototype.click = function () { saved = this.download; }; // no real download from a test
  URL.createObjectURL = (blob) => { yaml = blob.text(); return createObjectURL.call(URL, blob); };
  part("download-stack").click();
  HTMLAnchorElement.prototype.click = click;
  URL.createObjectURL = createObjectURL;
  typed.yaml = await yaml;
  typed.saved = saved;
  const canvasToken = getComputedStyle(el).getPropertyValue("--od-canvas").trim();
  await press(part("show", row("1/0")));
  const swatch = part("color", row("47/0"));
  swatch.value = "#123456";
  swatch.dispatchEvent(new Event("input", { bubbles: true }));
  const lightView = el.view;
  el.setAttribute("theme", "dark");
  await el.settled;
  const afterTheme = el.view.info(), darkView = el.view, keptTyped = el.stack.layers["1/0"];
  const afterLook = await press(part("look-materials"));
  const swatchesAfterLook = {};
  for (const swatch of shadow.querySelectorAll('[part~="color"]')) {
    swatchesAfterLook[swatch.closest('[part~="row"]').dataset.key] = swatch.value;
  }
  const lookGroup = part("look");
  const look = { attribute: el.getAttribute("look"), sameView: el.view === darkView, info: afterLook,
                 swatches: swatchesAfterLook, pressed: part("look-materials").getAttribute("aria-pressed"),
                 group: [lookGroup.getAttribute("role"), lookGroup.getAttribute("aria-label"),
                         lookGroup.classList.contains("only3d")] };
  const keptRows = { show10: part("show", row("1/0")).checked, color47: part("color", row("47/0")).value };
  await el.view.setLook("distinct");                    // a page's own call: the attribute follows the view
  const pageCall = { attribute: el.getAttribute("look"), pressed: part("look-distinct").getAttribute("aria-pressed") };
  pageCall.afterPress = (await press(part("look-materials"))).look;
  capture({ first, swatches, stackRows, noHeightBefore, afterHide, afterSolo, afterShowAll, afterScale5,
            heightScale: el.getAttribute("height-scale"), afterGuess, noHeightAfter, background, canvasToken,
            lyp, oneNumber, twoEdits, typed, keptTyped, afterTheme, newView: darkView !== lightView, keptRows,
            darkBackground: getComputedStyle(part("stage")).backgroundColor,
            darkToken: getComputedStyle(el).getPropertyValue("--od-canvas").trim(), look, pageCall });
"""


# A .lyp beside the stack: a name for 47/0, a colour for 49/0, a name for 99/0 (no height in the stack)
_NAMES_LYP = ("<?xml version='1.0'?><layer-properties>"
              "<properties><name>Heater (lyp)</name><source>47/0@1</source></properties>"
              "<properties><fill-color>#AA5500</fill-color><source>49/0@1</source></properties>"
              "<properties><name>Die</name><frame-color>#336699</frame-color><source>99/0@1</source></properties>"
              "</layer-properties>").encode()


@needs_chrome
def test_the_element_controls_change_the_view(tmp_path):
    body = '<optodraw-chip src="mzi_mesh.odchip" stack="stack.json" lyp="names.lyp" theme="light"></optodraw-chip>'
    out = load_page(tmp_path, mzi_mesh_gds(tmp_path, modes=4), _CONTROLS, stack="gdsfactory_generic",
                    packs=TRIANGLE_BUDGET, body=body, extra={"names.lyp": _NAMES_LYP})
    lyp, given = out["lyp"], stack_json("gdsfactory_generic")     # the .lyp's names and colours, the stack's heights
    assert lyp["names"] == {"47/0": "Heater (lyp)", "99/0": "Die"} and lyp["source"].endswith("from names.lyp")
    layer49 = lyp["stack"]["layers"]["49/0"]
    assert layer49["color"] == "#aa5500" and layer49["name"] == given["layers"]["49/0"]["name"]
    assert (layer49["zmin"], layer49["thickness"]) == (given["layers"]["49/0"]["zmin"], given["layers"]["49/0"]["thickness"])
    first = out["first"]
    assert first["ok"] and out["swatches"] == first["colors"]           # a swatch per layer and body, in its colour
    assert out["stackRows"] == ["substrate", "box", "cladding"] == first["bodies"]
    assert "1/0" in first["layers"] and "1/0" not in out["afterHide"]["layers"]
    assert out["afterSolo"]["layers"] == ["47/0"] and out["afterSolo"]["bodies"] == []   # solo hides the bodies too
    assert out["afterShowAll"]["layers"] == first["layers"] and out["afterShowAll"]["bodies"] == first["bodies"]
    assert out["afterScale5"]["bbox"]["1/0"][4] == pytest.approx(1.1, abs=1e-3) and out["heightScale"] == "5"
    assert out["noHeightBefore"] == ["99/0"] and "99/0" not in first["layers"]
    assert out["twoEdits"][4] - out["twoEdits"][1] == pytest.approx(5 * 0.4, abs=1e-3)   # the last edit is drawn
    assert out["oneNumber"] == ["99/0"]                                 # a bottom alone is no height yet
    assert "99/0" in out["afterGuess"]["layers"] and out["noHeightAfter"] == []
    typed = out["typed"]                     # a name, a height and a material typed for 1/0 redraw it at once
    assert typed["info"]["bbox"]["1/0"][1] == pytest.approx(0.5, abs=1e-3)              # at the height scale 5
    assert typed["info"]["bbox"]["1/0"][4] == pytest.approx(3.0, abs=1e-3) and typed["row"] == "Core"
    core = typed["stack"]["layers"]["1/0"]
    assert {k: core[k] for k in ("name", "zmin", "thickness", "material")} == {
        "name": "Core", "zmin": 0.1, "thickness": 0.5, "material": "copper"} and "guessed" not in core
    assert typed["stack"]["layers"]["99/0"]["guessed"] is True
    assert typed["changes"] == 3 and typed["last"] == typed["stack"]    # the bottom, the guess, the typed row
    # "Download stack" reads back as the stack the view drew: through stack_json, as the stack attribute would
    (tmp_path / "back.yaml").write_text(typed["yaml"], encoding="utf-8")
    back = stack_json(tmp_path / "back.yaml")
    heights = lambda layer: (layer["zmin"], layer["thickness"])                          # noqa: E731
    assert typed["saved"].endswith(".yaml") and back["layers"]["1/0"]["name"] == "Core"
    assert heights(back["layers"]["1/0"]) == (0.1, 0.5) and back["layers"]["1/0"]["material"] == "copper"
    assert heights(back["layers"]["99/0"]) == heights(typed["stack"]["layers"]["99/0"])
    assert heights(back["layers"]["47/0"]) == heights(given["layers"]["47/0"])
    assert [heights(body) for body in back["bodies"]] == [heights(body) for body in given["bodies"]]
    assert out["keptTyped"] == core                                     # a new view keeps what was typed
    assert out["canvasToken"] == "#f5f7fb" and out["background"] == _rgb(out["canvasToken"])   # the editor's canvas
    dark = out["afterTheme"]                                            # a new view, with the user's state kept
    assert out["newView"] and dark["ok"] and "1/0" not in dark["layers"] and "99/0" in dark["layers"]
    assert dark["bbox"]["99/0"] == pytest.approx(out["afterGuess"]["bbox"]["99/0"], abs=1e-3)   # the guess, not 1.5
    assert dark["colors"]["47/0"] == "#123456" and out["keptRows"] == {"show10": False, "color47": "#123456"}
    assert dark["bbox"]["47/0"][4] == pytest.approx(5 * first["bbox"]["47/0"][4], abs=1e-3)   # the scale 5 holds
    assert out["darkToken"] == "#13171c" and out["darkBackground"] == _rgb(out["darkToken"])
    look = out["look"]                    # Materials: the same view takes the look in place, and keeps what it hid
    assert look["attribute"] == "materials" and look["sameView"] and look["pressed"] == "true"
    info = look["info"]
    assert info["look"] == "materials" and info["shading"] == "lit" and "1/0" not in info["layers"]
    assert look["group"] == ["group", "View", True]                   # beside 2D/3D, hidden in 2D
    colors = info["colors"]                                             # the swatches show the look's colours
    assert colors["47/0"] == "#123456" and colors != dark["colors"]
    assert {key: value for key, value in look["swatches"].items() if key in colors} == colors
    # the page's own view.setLook("distinct"): the attribute follows, so a press on Materials acts again
    assert out["pageCall"] == {"attribute": "distinct", "pressed": "true", "afterPress": "materials"}


# Two elements on one page: what each stage holds before and after "Show in 3D" on the second.
_ONE_LIVE_VIEW = """  const [first, second] = document.querySelectorAll("optodraw-chip");
  await Promise.all([first.settled, second.settled]);
  const holds = (el) => {
    const stage = el.shadowRoot.querySelector('[part~="stage"]');
    const button = stage.querySelector('[part~="show-3d"]');
    return [stage.querySelector("canvas") && "canvas", button && button.checkVisibility() && "button"]
      .filter(Boolean).join("+") || "nothing";
  };
  const before = { first: holds(first), second: holds(second) };
  const gl = first.shadowRoot.querySelector('[part~="stage"] canvas').getContext("webgl2");
  second.shadowRoot.querySelector('[part~="show-3d"]').click();
  await second.settled;
  capture({ before, after: { first: holds(first), second: holds(second) }, firstContextLost: gl.isContextLost(),
            firstViewGone: first.view === null, secondState: second.view && second.view.state });
"""


@needs_chrome
def test_only_one_element_holds_a_live_view(tmp_path):
    chip = '<optodraw-chip src="mzi_mesh.odchip"></optodraw-chip>\n'
    out = load_page(tmp_path, mzi_mesh_gds(tmp_path, modes=4), _ONE_LIVE_VIEW, packs=TRIANGLE_BUDGET, body=2 * chip)
    assert out["before"] == {"first": "canvas", "second": "button"}
    assert out["after"] == {"first": "button", "second": "canvas"}
    assert out["firstContextLost"] and out["firstViewGone"] and out["secondState"] == "ready"


def _placed_box(group: dict, i: int) -> list[float]:
    """The box [x0, y0, x1, y1] of the cell bbox of ``group`` under its placement ``i``, summed as the view's
    placementKept sums it (the range of a x + c y + tx is the sum of the two terms' ranges)."""
    a, b, c, d, tx, ty = map(float, group["placements"][6 * i:6 * i + 6])
    x0, y0, x1, y1 = group["bbox"]
    return [min(a * x0, a * x1) + min(c * y0, c * y1) + tx, min(b * x0, b * x1) + min(d * y0, d * y1) + ty,
            max(a * x0, a * x1) + max(c * y0, c * y1) + tx, max(b * x0, b * x1) + max(d * y0, d * y1) + ty]


def _meets(box: list[float], xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """The view's spanMeets over the last axis: the bounding box of those points meets ``box``, edges included."""
    return (xs.min(-1) <= box[2]) & (xs.max(-1) >= box[0]) & (ys.min(-1) <= box[3]) & (ys.max(-1) >= box[1])


def _box_triangles(pack: dict, box: list[float]) -> int:
    """The view's triangleCount of ``pack`` in ``box`` with every layer drawn: 2 per top-level fill triangle and
    2 per wall edge whose bounding box meets the box, and a cell's 2 f + 2 n once per placement whose placed bbox
    meets it."""
    total = 0
    for layer in pack["layers"]:
        fill = layer["fill"].astype(float).reshape(-1, 3, 2)
        points = layer["rings"].astype(float).reshape(-1, 2)
        starts = layer["starts"].astype(int)
        ends = [np.r_[np.arange(s + 1, e), s] for s, e in zip(starts[:-1], starts[1:]) if e > s]
        a = np.arange(starts[-1])                                       # each edge runs from point a to point b
        b = np.concatenate(ends) if ends else np.zeros(0, dtype=int)
        edges = _meets(box, np.c_[points[a, 0], points[b, 0]], np.c_[points[a, 1], points[b, 1]])
        total += 2 * int(_meets(box, fill[..., 0], fill[..., 1]).sum()) + 2 * int(edges.sum())
    for group in pack["groups"]:
        placed = np.array([_placed_box(group, i) for i in range(len(group["placements"]) // 6)])
        kept = int(_meets(box, placed[:, [0, 2]], placed[:, [1, 3]]).sum())
        total += kept * _count(group["layers"])
    return total


# One element with an overview and a detail pack: info() of the whole chip, of one copy's area (built from the detail
# pack; built() counts the meshes' own triangles), and of the whole chip again after "Whole chip"; then the same area
# from the overview, the ground area the camera sees there, and "Detail here" on it.
_DETAIL_HERE = """  const el = document.querySelector("optodraw-chip");
  const part = (name) => el.shadowRoot.querySelector(`[part~="${name}"]`);
  await el.settled;
  const whole = el.view.info();
  await el.view.showBox(BOX);
  const box = el.view.info(), built = el.view.built();
  const wholeEnabled = !part("whole-chip").disabled;
  part("whole-chip").click();
  await el.settled;
  const back = el.view.info();
  await el.view.showBox(BOX, { detail: false });
  const ground = el.view.groundArea(), hereEnabled = !part("detail-here").disabled;
  part("detail-here").click();
  await el.settled;
  const here = { detail: el.view.info().detail, box: el.view.box };
  // 2D, then 3D: the 2D view shows the whole chip (the 3D area stays), then BOX (the 3D view shows that area)
  part("mode-2d").click();
  await el.settled;
  const canvas = el.lens.shadowRoot.getElementById("glCanvas");
  const [bx0, by0, bx1, by1] = BOX, size = [canvas.clientWidth, canvas.clientHeight];
  const look2d = async (zoom, panX, panY) => {
    await el.lens.setCamera({ zoom, panX, panY });
    part("mode-3d").click();
    await el.settled;
    return { box: el.view.box, detail: el.view.info().detail };
  };
  const [cx0, cy0, cx1, cy1] = el.view.chip.bbox;
  const wide = await look2d(Math.min(size[0] / (cx1 - cx0), size[1] / (cy1 - cy0)) / 2, (cx0 + cx1) / 2, (cy0 + cy1) / 2);
  part("mode-2d").click();
  await el.settled;
  const zoom = Math.min(size[0] / (bx1 - bx0), size[1] / (by1 - by0));
  const close = await look2d(zoom, (bx0 + bx1) / 2, (by0 + by1) / 2);
  const shown = [(bx0 + bx1) / 2 - size[0] / (2 * zoom), (by0 + by1) / 2 - size[1] / (2 * zoom),
                 (bx0 + bx1) / 2 + size[0] / (2 * zoom), (by0 + by1) / 2 + size[1] / (2 * zoom)];
  capture({ whole, box, built, wholeEnabled, back, ground, hereEnabled, here, wide, close, shown,
            areaButton: Boolean(part("area-3d")) });
"""


@needs_chrome
def test_detail_here_builds_only_the_area(tmp_path):
    gds = dense_chip_gds(tmp_path)
    packs = chip_packs(gds, budget=200_000)
    overview, detail = read_chip_pack(packs["overview"]), read_chip_pack(packs["detail"])
    # the first copy of the highest cell: its centre lies far from y = 0 and from the chip's y centre, so an area
    # with y mirrored either way misses it
    placed = _placed_box(max(detail["groups"], key=lambda group: _placed_box(group, 0)[1]), 0)
    box = [placed[0] - 1, placed[1] - 1, placed[2] + 1, placed[3] + 1]
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    x0, y0, x1, y1 = overview["bbox"]
    assert abs(cy - (y0 + y1) / 2) > (y1 - y0) / 4 and abs(cy) > (y1 - y0) / 4
    body = '<optodraw-chip src="dense_chip.odchip" detail="dense_chip.detail.odchip" gds="dense_chip.gds"></optodraw-chip>'
    # no policy: the 2D view (GDS Lens) needs more than the strict one allows
    out = load_page(tmp_path, gds, _DETAIL_HERE.replace("BOX", json.dumps(box)), packs=200_000, body=body, headers={})
    whole, inside, back = out["whole"], out["box"], out["back"]
    assert whole["ok"] and whole["detail"] is False and whole["tolerance"] == overview["tolerance_um"] > 0.002
    assert inside["ok"] and inside["detail"] is True and inside["tolerance"] == 0.002
    # The plan asked for inside["triangles"] < whole["triangles"]; it is not asserted, because the detail level
    # holds more points per shape, so one area can need more triangles than the whole overview.
    # built() counts the meshes; the overview would give another count for the same box, so a box built from the
    # overview chip fails here although info() reads the detail chip.
    assert inside["clippingPlanes"] == 4
    built, planned = out["built"]["triangles"], _box_triangles(detail, box)
    assert built == inside["triangles"] == planned != _box_triangles(overview, box) and planned > 0
    assert out["wholeEnabled"] and back["detail"] is False and back["tolerance"] == whole["tolerance"]
    assert back["clippingPlanes"] == 0

    ground = out["ground"]                                    # the area the camera sees, framed on the box
    assert ground[0] <= cx <= ground[2] and ground[1] <= cy <= ground[3]
    assert x0 <= ground[0] < ground[2] <= x1 and y0 <= ground[1] < ground[3] <= y1   # clamped to the chip
    assert out["hereEnabled"] and out["here"]["detail"] is True
    assert out["here"]["box"] == pytest.approx(ground, abs=1e-3)           # "Detail here" shows that area
    # 3D after 2D: a 2D view of the whole chip leaves the 3D area as it was; one of less than half shows its area
    assert out["wide"] == out["here"] and not out["areaButton"]
    assert out["close"]["box"] == pytest.approx(out["shown"], abs=1e-3) and out["close"]["detail"] is True


_DOCS_PAGE = _ROOT / "docs" / "content" / "guides" / "embed-chip-viewer.md"


# capture.js of the documented site. It imports nothing: it waits (30 s at most) for the element that the docs
# block's own script tag defines, then captures the view's info(), the HTTP status of each URL the block names, and
# the page's failed loads.
_DOCUMENTED = """const capture = (value) => {
  document.getElementById("od-capture").value = JSON.stringify({ ...value, violations: window.odViolations });
};
try {
  const defined = await Promise.race([customElements.whenDefined("optodraw-chip").then(() => true),
                                      new Promise((resolve) => setTimeout(resolve, 30000, false))]);
  if (!defined) throw new Error("no <optodraw-chip> was defined: the documented script tag did not run");
  const el = document.querySelector("optodraw-chip");
  await el.settled;
  const urls = [document.querySelector("script[src*='optodraw-chip']").getAttribute("src"),
                ...["src", "detail", "gds", "stack"].map((name) => el.getAttribute(name))];
  const statuses = {};
  for (const url of urls) statuses[url] = (await fetch(url, { method: "HEAD" })).status;
  const failed = performance.getEntriesByType("resource").filter((e) => e.responseStatus >= 400).map((e) => e.name);
  capture({ ...el.view.info(), statuses, failed });
} catch (error) {
  capture({ ok: false, error: String((error && error.stack) || error) });
}
"""


# One element, once it is idle: its view's info() and the element's status text.
_ELEMENT_STATE = """  const el = document.querySelector("optodraw-chip");
  await el.settled;
  capture({ ...el.view.info(), status: el.shadowRoot.querySelector('[part~="status"]').textContent });
"""


@needs_chrome
def test_the_viewer_works_under_a_strict_policy(tmp_path):
    policy = _STRICT_CSP["Content-Security-Policy"]
    docs = _DOCS_PAGE.read_text(encoding="utf-8")
    assert f"Content-Security-Policy: {policy}\n" in docs                      # the documented policy
    # The site as the docs page lays it out, and its html block, unchanged, as the page's body.
    site = tmp_path / "docs-site"
    chips = site / "static" / "chips"
    copy_viewer_files(site / "static" / "optodraw-chip")
    chips.mkdir(parents=True)
    shutil.copy(dense_chip_gds(tmp_path), chips / "chip.gds")
    # a budget under the detail level's count, so that the overview is coarser and the pack writes a detail pack
    assert main(["pack", str(chips / "chip.gds"), "-o", str(chips), "--stack", "gdsfactory_generic",
                 "--budget", "200000"]) == 0
    assert sorted(path.name for path in chips.iterdir()) == [
        "chip.detail.odchip", "chip.gds", "chip.odchip", "chip.stack.json"]
    block = re.search(r"^```html\n(.*?)^```", docs, flags=re.S | re.M).group(1)
    (site / "page.html").write_text(_PAGE.replace("BODY", block, 1), encoding="utf-8")
    (site / "capture.js").write_text(_DOCUMENTED, encoding="utf-8")
    (site / "violations.js").write_text(_VIOLATIONS, encoding="utf-8")
    captured = serve_and_capture(site, headers=_STRICT_CSP)
    assert captured, "the page wrote no capture"
    documented = json.loads(captured)
    assert "error" not in documented, documented.get("error")
    assert documented["ok"] and documented["state"] == "ready" and documented["instancedMeshes"] >= 1
    assert not documented["guessed"] and documented["violations"] == []
    # the browser asks for a favicon by itself; every file the page names must load
    assert [url for url in documented["failed"] if not url.endswith("/favicon.ico")] == []
    assert len(documented["statuses"]) == 5 and set(documented["statuses"].values()) == {200}, documented["statuses"]

    gds = mzi_mesh_gds(tmp_path, modes=9)
    raw = '<optodraw-chip src="mzi_mesh.gds"></optodraw-chip>'
    blocked = load_page(tmp_path, gds, _ELEMENT_STATE, body=raw, blocked=True)
    assert blocked["state"] == "error" and "blocks WebAssembly" in blocked["status"], blocked["status"]
    assert policy.count("script-src 'self';") == 1
    wasm = {"Content-Security-Policy": policy.replace("script-src 'self';", "script-src 'self' 'wasm-unsafe-eval';")}
    allowed = load_page(tmp_path, gds, _ELEMENT_STATE, body=raw, headers=wasm)
    assert allowed["ok"] and allowed["instancedMeshes"] >= 1
