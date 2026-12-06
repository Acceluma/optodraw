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
import sys
from pathlib import Path

import numpy as np
from cad import model

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "cad" / "models"
OUT = ROOT / "optodraw" / "assets" / "models"
FINE = {"tolerance": 0.05, "angle": 5}
LIGHT = {"tolerance": 1.0, "angle": 28.5}         # the vector export's mesh: coarse, as its face budget asks
sys.path.insert(0, str(SOURCE))


def _glb():
    """optodraw's own GLB module (the reader, the normals step), loaded by its path: it imports only numpy."""

    spec = importlib.util.spec_from_file_location("od_glb", ROOT / "optodraw" / "hardware" / "glb.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module             # @dataclass looks its module up there
    spec.loader.exec_module(module)
    return module


def _triangles_and_extent(path: Path) -> tuple[int, np.ndarray, list[str]]:
    mesh = _glb().read_glb(path)
    return len(mesh.faces), np.ptp(mesh.vertices, axis=0), sorted(set(mesh.face_looks) - {""})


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
        model.export(handle, fine, **(spec.fine or FINE))
        files = {"glb": fine.name}
        if spec.lod:
            model.export(spec.light() if spec.light else handle, light, **LIGHT)
            files["lod"] = light.name
        for f in files.values():
            _glb().quantize_normals(OUT / f)
        triangles, extent, looks = _triangles_and_extent(fine)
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
            "sources": list(spec.sources), "looks": looks,
            **({"optic": spec.optic} if spec.optic else {}),
        }
        print(f"{name}: {counts} triangles, {manifest['models'][name]['bytes']} bytes, GLB {frame[0]}-up in {frame[1]}")
    from _looks import LOOKS

    manifest["looks"] = sorted(LOOKS)
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    build(sys.argv[1:])
