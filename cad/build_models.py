# /// script
# requires-python = ">=3.11"
# dependencies = ["cad[build123d]"]
# ///
"""Build every model in cad/models into optodraw/assets/models: a GLB, a light GLB, and manifest.json.

    cad run cad/build_models.py            # every model
    cad run cad/build_models.py km100      # the models whose id contains a word given

optodraw reads only what this writes; it never imports build123d. Bounds and anchors are in mm in the CAD frame
(+Z up); the manifest's ``up`` and ``glb_units`` say how the GLB files hold them, as the exporter wrote
them (glTF: y up, metres).
"""

from __future__ import annotations

import importlib.util
import json
import struct
import sys
from pathlib import Path

import numpy as np
from cad import model

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "cad" / "models"
OUT = ROOT / "optodraw" / "assets" / "models"
FINE = {"tolerance": 0.05, "angle": 5}
LIGHT = {"tolerance": 0.5, "angle": 20}
sys.path.insert(0, str(SOURCE))


def _node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=float).reshape(4, 4).T
    x, y, z, w = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    out = np.eye(4)
    out[:3, :3] = turn * np.array(node.get("scale", [1.0, 1.0, 1.0]))
    out[:3, 3] = node.get("translation", [0.0, 0.0, 0.0])
    return out


def _triangles_and_extent(path: Path) -> tuple[int, np.ndarray]:
    """The triangle count and the x, y, z extent of a GLB, with its node transforms, from the accessor bounds.
    Shortcut until Task 2's reader replaces it."""

    data = path.read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + length])
    triangles, corners = 0, []

    def walk(index: int, parent: np.ndarray) -> None:
        nonlocal triangles
        node = gltf["nodes"][index]
        here = parent @ _node_matrix(node)
        for primitive in gltf["meshes"][node["mesh"]]["primitives"] if "mesh" in node else []:
            position = gltf["accessors"][primitive["attributes"]["POSITION"]]
            low, high = position["min"], position["max"]
            for k in range(8):
                point = [high[i] if k >> i & 1 else low[i] for i in range(3)] + [1.0]
                corners.append((here @ point)[:3])
            count = gltf["accessors"][primitive["indices"]]["count"] if "indices" in primitive else position["count"]
            triangles += count // 3
        for child in node.get("children", []):
            walk(child, here)

    for root in gltf["scenes"][gltf.get("scene", 0)]["nodes"]:
        walk(root, np.eye(4))
    corners = np.array(corners)
    return triangles, corners.max(axis=0) - corners.min(axis=0)


def _specs(words: list[str]):
    for path in sorted(SOURCE.glob("*.py")):
        if path.stem.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name, entry in module.MODELS.items():
            if not words or any(word in name for word in words):
                yield name, entry


def _frame(frame) -> dict:
    return {"origin": list(frame.origin), "x": list(frame.x), "z": list(frame.z)}


def build(words: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"version": 1, "units": "mm",
                                                                                      "models": {}}
    for name, spec in _specs(words):
        handle = spec.model()
        box = handle.shape.bounding_box()
        bounds = [box.min.X, box.min.Y, box.min.Z, box.max.X, box.max.Y, box.max.Z]
        fine, light = OUT / f"{name}.glb", OUT / f"{name}.lod.glb"
        model.export(handle, fine, **FINE)
        files = {"glb": fine.name}
        if spec.lod:
            model.export(handle, light, **LIGHT)
            files["lod"] = light.name
        triangles, extent = _triangles_and_extent(fine)
        size = np.array([box.max.X - box.min.X, box.max.Y - box.min.Y, box.max.Z - box.min.Z])
        frame = None
        for units, per_mm in (("m", 0.001), ("mm", 1.0)):
            for up, order in (("z", [0, 1, 2]), ("y", [0, 2, 1])):
                if np.allclose(extent, size[order] * per_mm, rtol=1e-3, atol=1e-6):
                    frame = (up, units)
        if frame is None:
            raise SystemExit(f"{name}: the GLB extent {extent} matches the part {size} mm in no frame")
        for key, value in zip(("up", "glb_units"), frame):
            if manifest.setdefault(key, value) != value:
                raise SystemExit(f"{name}: the GLB has {key} {value}, the manifest says {manifest[key]}")
        counts = {"glb": triangles}
        if spec.lod:
            counts["lod"] = _triangles_and_extent(light)[0]
        manifest["models"][name] = {
            "title": spec.title, "cls": spec.cls, **files,
            "bounds": [round(v, 4) for v in bounds], "triangles": counts,
            "bytes": sum((OUT / f).stat().st_size for f in files.values()),
            "anchors": {key: _frame(frame) for key, frame in spec.anchors.items()},
            "sources": list(spec.sources),
        }
        print(f"{name}: {counts} triangles, {manifest['models'][name]['bytes']} bytes, GLB {frame[0]}-up in {frame[1]}")
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    build(sys.argv[1:])
