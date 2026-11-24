"""Put the CAD models a 3D page uses into the page, each once, as a base64 data URI: the page needs no server.

A geometry dict ``{"shape": "model", "model": <catalogue id>}`` or ``{"shape": "model", "source": <file>,
"units": ..., "up": ...}`` gets its ``key``, ``units`` and ``up`` here, so the page has one way to place any model.
"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any, Iterator

from optodraw.hardware import catalog

URI_PREFIX = "data:model/gltf-binary;base64,"


def _geometries(tree: Any) -> Iterator[dict[str, Any]]:
    if isinstance(tree, dict):
        if tree.get("shape") in ("model", "hole_table"):
            yield tree
        for value in tree.values():
            yield from _geometries(value)
    elif isinstance(tree, list):
        for value in tree:
            yield from _geometries(value)


def _source_key(path: Path) -> str:
    return "src-" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def model_uris(keys: dict[str, Path]) -> dict[str, str]:
    """``{key: data URI}`` for ``{key: GLB file}``, one URI a key."""

    return {key: URI_PREFIX + base64.b64encode(Path(path).read_bytes()).decode("ascii")
            for key, path in sorted(keys.items())}


def prepare(scene_data: Any) -> dict[str, str]:
    """Give every model geometry in ``scene_data`` its ``key``, ``units`` and ``up``, in place, and return the
    data URIs of the models used, one a model however often it is used."""

    files: dict[str, Path] = {}
    for geo in _geometries(scene_data):
        if geo["shape"] == "hole_table":             # a table top: its CAD hole cell, repeated by the page
            entry = catalog.models()[geo["cell"]]
            geo.update(key=entry.id, units=catalog.glb_units(), up=catalog.up(), cell_mm=entry.bounds[3] - entry.bounds[0])
            files[entry.id] = entry.path("glb")
        elif "model" in geo:
            entry = catalog.models()[geo["model"]]
            geo.update(key=entry.id, units=catalog.glb_units(), up=catalog.up())
            files[entry.id] = entry.path("glb")
        else:
            path = Path(geo.pop("source")).expanduser()  # the page finds it by key: no path of the user's in the page
            key = _source_key(path)
            geo.update(key=key, units=geo.get("units", "mm"), up=geo.get("up", "z"))
            files[key] = path
    return model_uris(files)
