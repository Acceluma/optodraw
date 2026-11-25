"""The CAD models optodraw ships, read from ``optodraw/assets/models/manifest.json``.

``cad/build_models.py`` writes the manifest. Bounds and anchors are in mm in the CAD frame (+Z up); the GLB files
hold the same parts as glTF does, ``up()`` axis up in ``glb_units()``.
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Frame:
    """A named point on a part with its x and z axes, in mm in the CAD frame: where another part joins it."""

    origin: tuple[float, float, float]
    x: tuple[float, float, float] = (1.0, 0.0, 0.0)
    z: tuple[float, float, float] = (0.0, 0.0, 1.0)


@dataclass(frozen=True)
class ModelEntry:
    id: str
    title: str
    cls: str
    bounds: tuple[float, float, float, float, float, float]
    triangles: dict[str, int]
    bytes: int
    anchors: dict[str, Frame]
    sources: tuple[str, ...]
    files: dict[str, str]
    looks: tuple[str, ...] = ()                 # the named looks its GLB holds (glass, anodized_black, ...)
    optic: dict[str, Any] | None = None         # a glass optic: kind, form, diameter, focal, thickness (mm)

    def path(self, kind: str) -> Path:
        """The file of ``kind``: "glb" (the fine mesh) or "lod" (the light one, for the vector export)."""

        if kind not in self.files:
            raise KeyError(f"{self.id} has no {kind!r} file; it has {sorted(self.files)}")
        return folder() / self.files[kind]


class _Models(dict):
    def __missing__(self, key: str) -> ModelEntry:
        close = difflib.get_close_matches(str(key), list(self), n=3, cutoff=0.0)
        raise KeyError(f"no model {key!r}; the closest are {', '.join(close)}")


def folder() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "models"


@lru_cache(maxsize=1)
def _manifest() -> dict[str, Any]:
    return json.loads((folder() / "manifest.json").read_text(encoding="utf-8"))


def _entry(key: str, raw: dict[str, Any]) -> ModelEntry:
    anchors = {name: Frame(tuple(a["origin"]), tuple(a["x"]), tuple(a["z"])) for name, a in raw["anchors"].items()}
    files = {kind: raw[kind] for kind in ("glb", "lod") if kind in raw}
    return ModelEntry(key, raw["title"], raw["cls"], tuple(raw["bounds"]), dict(raw["triangles"]), int(raw["bytes"]),
                      anchors, tuple(raw["sources"]), files, tuple(raw.get("looks", ())), raw.get("optic"))


@lru_cache(maxsize=1)
def models() -> dict[str, ModelEntry]:
    """Every shipped model by id. An unknown id raises a ``KeyError`` that names the closest ones."""

    return _Models({key: _entry(key, raw) for key, raw in _manifest()["models"].items()})


def looks() -> tuple[str, ...]:
    """Every look a model's body can wear (``cad/models/_looks.py``), by name: the GLB material names."""

    return tuple(_manifest().get("looks", ()))


def up() -> str:
    """The up axis of the GLB files: "y" (glTF's own) or "z"."""

    return _manifest()["up"]


def glb_units() -> str:
    """The length unit of the GLB files: "m" (glTF's own) or "mm"."""

    return _manifest()["glb_units"]
