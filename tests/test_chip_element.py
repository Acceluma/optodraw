"""A raw GDS in the browser's 3D chip view: GDS Lens's parse worker reads the file, and fromLensResult (chip3d.js)
turns its result into the same chip data a chip pack gives."""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path

import numpy as np
import pytest

from optodraw.gds.chip_pack import chip_pack, read_chip_pack
from optodraw.gds.chip_view import _import_map
from optodraw.renderers.capture3d import find_chrome
from optodraw.renderers.gds_lens import gds_lens_worker_source

from gds_layout_fixtures import docs_device_gds, mzi_mesh_gds, placed_gds, serve_and_capture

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

try {
  const chips = JSON.parse(document.getElementById("od-chips").textContent);
  const device = await parse(chips.device);
  const deviceChip = fromLensResult(device.result);
  const placed = fromLensResult((await parse(chips.placed)).result);
  const mesh = await parse(chips.mesh);
  const meshChip = fromLensResult(mesh.result);
  capture({
    layerKeys: Object.keys(device.result.layers[0]), phases: device.phases,
    bbox: deviceChip.bbox, hierarchy: Boolean(device.result.hierarchy),
    fillTriangles: perKey(deviceChip, (l) => l.fill.length / 6),
    ringPoints: perKey(deviceChip, (l) => l.rings.length / 2),
    starts: Array.from(layer(deviceChip, "1/0").starts),
    placedGroups: placed.groups.length, placedRings: Array.from(layer(placed, "1/0").rings),
    groupKeys: Object.keys(mesh.result.instanceGroups[0]),
    meshGroups: meshChip.groups.map((g) => ({ cell: g.cell, bbox: g.bbox, placements: Array.from(g.placements) })),
    meshKeys: meshChip.layers.map((l) => l.key),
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
    out = json.loads(serve_and_capture(tmp_path))
    assert "error" not in out, out.get("error")

    assert {"layer", "datatype", "fillVertices", "outlineVertices", "outlineRanges"} <= set(out["layerKeys"])
    assert {"parsing", "triangulating"} <= set(out["phases"])
    assert out["bbox"] == pytest.approx([0, -11, 20, 11]) and out["hierarchy"]
    assert out["fillTriangles"] == pack_fill_triangles(device)
    assert out["ringPoints"] == pack_ring_points(device)
    assert out["starts"] == [0, 4]

    assert out["placedGroups"] == 0                                   # the worker flattens a light cell
    rings = out["placedRings"]
    assert {(96.0, 10.0), (20.0, 42.0)} <= {(round(x, 4), round(y, 4)) for x, y in zip(rings[::2], rings[1::2])}

    pack_group = read_chip_pack(chip_pack(mesh, tolerance_um=0.002))["groups"][0]
    assert {"cell", "bbox", "instances", "layers"} <= set(out["groupKeys"])
    [group] = out["meshGroups"]
    assert group["cell"] == "mzi" and len(group["placements"]) == 6 * 38
    np.testing.assert_allclose(_rows(group["placements"]), _rows(pack_group["placements"]), atol=1e-4)
    assert group["bbox"] == pytest.approx(pack_group["bbox"], abs=1e-3)
    assert out["meshKeys"] == ["99/0"]
