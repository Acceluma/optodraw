"""A raw GDS in the browser's 3D chip view: GDS Lens's parse worker reads the file, and fromLensResult (chip3d.js)
turns its result into the same chip data a chip pack gives. The copied viewer (copy_viewer_files) loads a raw file
through the worker on a plain web page, Stop ends the read, and a chip over the triangle budget waits for an area."""

from __future__ import annotations

import base64
import json
import math
import re
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from optodraw.gds import copy_viewer_files
from optodraw.gds.chip_pack import chip_pack, read_chip_pack
from optodraw.gds.chip_view import _import_map, stack_json
from optodraw.renderers.capture3d import find_chrome
from optodraw.renderers.gds_lens import gds_lens_path, gds_lens_worker_source

from gds_layout_fixtures import dense_chip_gds, docs_device_gds, mzi_mesh_gds, placed_gds, serve_and_capture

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


# The page of load_page: a sized container, the capture input and one external module script, nothing inline.
_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Chip</title></head><body>
<div id="od-chip" style="width: 800px; height: 500px"></div>
<input type="hidden" id="od-capture" value="">
<script type="module" src="capture.js"></script>
</body></html>
"""

# capture.js: SCRIPT runs with `root`, `options` and `capture`; an error is captured as {ok: false, error}.
_CAPTURE = """import { mountChipView } from "./chip3d.js";

const capture = (value) => { document.getElementById("od-capture").value = JSON.stringify(value); };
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

_OVER_BUDGET = """  const view = mountChipView(root, options);
  let message = null;
  view.addEventListener("state", ({ detail }) => { message = detail.message; });
  const first = await view.ready;
  const firstMessage = message;
  await view.showBox(BOX);
  capture({ first, message: firstMessage, after: { state: view.state, meshes: view.info().meshes } });
"""


def load_page(tmp_path: Path, chip: Path, script: str, budget: int | None = None, stack: Any = None,
              extra: dict[str, bytes] | None = None) -> dict:
    """The capture of a served page that mounts the copied viewer (copy_viewer_files) on the file ``chip``, given as
    a URL: ``script`` is "normal", "stop" or the text of a script that mounts the view itself. ``extra`` files are
    served beside it."""
    site = tmp_path / "site"
    copy_viewer_files(site)
    shutil.copy(chip, site / chip.name)
    for name, data in (extra or {}).items():
        (site / name).write_bytes(data)
    options = {"source": chip.name, "stack": stack_json(stack)}
    if budget is not None:
        options["budget"] = budget
    (site / "page.html").write_text(_PAGE, encoding="utf-8")
    capture = _CAPTURE.replace("SCRIPT", _SCRIPTS.get(script, script), 1).replace("OPTIONS", json.dumps(options), 1)
    (site / "capture.js").write_text(capture, encoding="utf-8")
    raw = serve_and_capture(site)
    assert raw, "the page wrote no capture"
    out = json.loads(raw)
    assert "error" not in out, out.get("error")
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
    assert re.match(rf"^This chip needs [\d,]+ triangles; the limit is {budget:,}\. Use 2D and 3D of this area\.$",
                    out["message"])
    assert after["state"] == "ready" and after["meshes"] >= 1


def test_the_copied_viewer_has_only_relative_imports(tmp_path):
    paths = copy_viewer_files(tmp_path / "site")
    assert [path.name for path in paths] == [
        "chip3d.js", "three.module.js", "three.core.js", "OrbitControls.js", "RoomEnvironment.js", "gds-lens.js",
        "gds-lens-parse-worker.js", "LICENSE-three.txt", "LICENSE-gds-lens.md", "THIRD-PARTY-LICENSES-gds-lens.md",
        "NOTICE.txt"]
    assert all(path.is_file() for path in paths)
    bare = re.compile(r"from\s*[\"']three|import\s*[\"']three")
    for path in (tmp_path / "site").glob("*.js"):
        # without block comments: the three.js addons name their bare path in a JSDoc @three_import line
        code = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        assert not bare.search(code), f"{path.name} keeps a bare three import"
    lens = gds_lens_path().parent
    worker = (lens / "gds-lens-engine.js").read_bytes() + b"\n" + (lens / "gds-lens-worker.js").read_bytes()
    assert (tmp_path / "site" / "gds-lens-parse-worker.js").read_bytes() == worker   # the engine's NUL bytes too
    first = [path.read_bytes() for path in paths]
    assert copy_viewer_files(tmp_path / "site") == paths
    assert [path.read_bytes() for path in paths] == first
