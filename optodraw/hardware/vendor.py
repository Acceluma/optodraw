"""A part's 3D look from the user's own CAD file: ``look=`` with a GLB, STL or STEP file and where its optic sits.

A part with a catalogue mount (a mirror, a beam splitter, a lens) keeps its optic and takes the file in place of the
mount, with the post stack under it. Any other part takes the file in place of its whole drawn 3D look. Its ports,
its light and its 1D and 2D symbols do not change.

Both renderers read GLB: an STL file is written once as a GLB, and a STEP file is converted once with ``cascadio``
(the extra ``optodraw[cad]``). Both land in the cache folder, named by the file's hash. The scene file keeps the
path and the frame, never the file.
"""

from __future__ import annotations

import hashlib
import os
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from optodraw.hardware import MM_PER_UNIT
from optodraw.hardware.glb import fill_materials, read_glb, read_stl, write_glb

UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}           # mm in one file unit
AXES = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}
# Each format's own convention: glTF is metres with y up; STL and STEP come from CAD tools in mm with z up.
FORMATS = {".glb": ("m", "+y"), ".stl": ("mm", "+z"), ".step": ("mm", "+z"), ".stp": ("mm", "+z")}
INSTALL = "pip install optodraw[cad]"


def _point(value: Any, name: str) -> tuple[float, float, float] | None:
    if value is None:
        return None
    point = tuple(float(v) for v in value)
    if len(point) != 3:
        raise ValueError(f"{name} is three numbers (x, y, z) in the file's frame, got {value!r}")
    return point


@dataclass(frozen=True)
class VendorModel:
    """The user's CAD file for a part's 3D look, and its frame.

    ``units`` is the unit of the file's numbers and of ``optic`` and ``post_top`` ("mm", "cm", "m" or "in"; by
    default metres for GLB, mm for STL and STEP; a STEP file states its own unit for its shape). ``optic`` is where
    the optic centre sits in the file (default: the middle of the file's box); ``axis`` is the file direction of the
    part's optical axis (from a mirror's face into its mount) and ``up`` the file's up (default "+y" for GLB, "+z"
    for STL and STEP). ``post_top`` is where a post joins the part (default: the bottom of the box under the optic);
    ``stack=False`` draws no post, for a file that holds its own.
    """

    path: str
    units: str | None = None
    optic: tuple[float, float, float] | None = None
    axis: str = "+x"
    up: str | None = None
    post_top: tuple[float, float, float] | None = None
    stack: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", str(self.path))
        object.__setattr__(self, "optic", _point(self.optic, "optic"))
        object.__setattr__(self, "post_top", _point(self.post_top, "post_top"))
        suffix = Path(self.path).suffix.lower()
        if suffix == ".obj":
            raise ValueError(f"{self.path}: OBJ files are not read; convert it to GLB (Blender: File > Export > glTF)")
        if suffix not in FORMATS:
            raise ValueError(f"{self.path}: look= takes a GLB, STL or STEP file")
        if self.units is not None and self.units not in UNITS:
            raise ValueError(f"units is one of {', '.join(UNITS)}, got {self.units!r}")
        for name in ("axis", "up"):
            if getattr(self, name) is not None and getattr(self, name) not in AXES:
                raise ValueError(f"{name} is one of {', '.join(AXES)}, got {getattr(self, name)!r}")
        if not np.cross(AXES[self.axis], AXES[self.file_up]).any():
            raise ValueError(f"axis {self.axis} and up {self.file_up} are parallel; they must be at a right angle")

    @property
    def is_step(self) -> bool:
        return Path(self.path).suffix.lower() in (".step", ".stp")

    @property
    def file_units(self) -> str:
        return self.units or FORMATS[Path(self.path).suffix.lower()][0]

    @property
    def file_up(self) -> str:
        return self.up or FORMATS[Path(self.path).suffix.lower()][1]

    def to_dict(self) -> dict[str, Any]:
        """The path and the frame as the scene file keeps them: the fields that differ from the defaults."""

        data: dict[str, Any] = {"path": self.path}
        for name, default in (("units", None), ("optic", None), ("axis", "+x"), ("up", None), ("post_top", None),
                              ("stack", True)):
            value = getattr(self, name)
            if value != default:
                data[name] = list(value) if isinstance(value, tuple) else value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VendorModel:
        unknown = set(data) - {"path", "units", "optic", "axis", "up", "post_top", "stack"}
        if unknown or "path" not in data:
            raise ValueError(f"model is a path and its frame (path, units, optic, axis, up, post_top, stack), got {data!r}")
        return cls(**data)


def as_vendor(value: Any) -> VendorModel:
    """``value`` as a ``VendorModel``: a path, a scene file's dict, or one already."""

    if isinstance(value, VendorModel):
        return value
    if isinstance(value, (str, os.PathLike)):
        return VendorModel(value)
    if isinstance(value, dict):
        return VendorModel.from_dict(value)
    raise TypeError(f"look= takes a file path or a VendorModel, got {type(value).__name__}")


def cache_folder() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "optodraw" / "models"


def resolve(model: VendorModel | str | os.PathLike) -> Path:
    """The GLB file the renderers read for ``model``: a GLB as it is; an STL or a STEP file converted once into the
    cache folder, reused while the file is unchanged. A STEP file needs the extra ``optodraw[cad]``."""

    vendor = as_vendor(model)
    path = Path(vendor.path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"{vendor.path}: no such file")
    if path.suffix.lower() == ".glb":
        return path
    data = path.read_bytes()
    target = cache_folder() / f"{hashlib.sha256(data).hexdigest()}.glb"
    if target.is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(f".{os.getpid()}.part")
    if vendor.is_step:
        try:
            import cascadio
        except ImportError:
            raise ImportError(f"{path.name}: reading a STEP file needs the CAD extra: {INSTALL}") from None
        cascadio.step_to_glb(str(path), str(partial))
        if not partial.is_file():                       # cascadio reports a failed transfer on stdout and raises nothing
            raise ValueError(f"{path.name}: the STEP file could not be read (no shape in it, or not STEP)")
        fill_materials(partial)                 # a STEP with no colours: matte grey, as an STL
    else:
        write_glb(read_stl(data), partial)
    os.replace(partial, target)
    return target


def _euler(matrix: np.ndarray) -> tuple[float, float, float]:
    """The Euler angles (XYZ, as three.js) of a rotation matrix: the inverse of ``stack._turn``."""

    m = np.asarray(matrix, dtype=float)
    y = float(np.arcsin(np.clip(m[0, 2], -1.0, 1.0)))
    if abs(m[0, 2]) < 0.9999999:
        return float(np.arctan2(-m[1, 2], m[2, 2])), y, float(np.arctan2(-m[0, 1], m[0, 0]))
    return float(np.arctan2(m[2, 1], m[1, 1])), y, 0.0


@dataclass(frozen=True, eq=False)
class Look:
    """A vendor file ready to place: its GLB, the turn from the file's axes to the view's (axis to +x, up to +y), and
    its optic and post top in view units in that turned frame."""

    source: str
    units: str                     # the GLB's units
    turn: np.ndarray
    optic: np.ndarray
    post_top: np.ndarray
    stack: bool

    def node(self, at=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)) -> dict[str, Any]:
        """The model as a geometry node with its optic at ``at``, turned with its part by ``rotation`` (Euler XYZ)."""

        from optodraw.hardware.stack import _turn

        part = _turn(rotation)
        return {"shape": "model", "source": self.source, "units": self.units, "up": "y",
                "position": (np.asarray(at, dtype=float) - part @ self.optic).tolist(),
                "rotation": list(_euler(part @ self.turn)), "scale": [1.0, 1.0, 1.0]}

    def post_at(self, at=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)) -> tuple[float, float, float]:
        """Where the post joins the model placed by ``node(at, rotation)``."""

        from optodraw.hardware.stack import _turn

        return tuple(np.asarray(at, dtype=float) + _turn(rotation) @ (self.post_top - self.optic))


def look(model: VendorModel | str | os.PathLike) -> Look | None:
    """``model`` ready to place; None, with a warning, when its file is gone (the part keeps its own look)."""

    vendor = as_vendor(model)
    if not Path(vendor.path).expanduser().is_file():
        warnings.warn(f"{vendor.path}: no such file; the part keeps its own 3D look", UserWarning, stacklevel=2)
        return None
    source = resolve(vendor)
    units = "m" if vendor.is_step else vendor.file_units          # cascadio writes metres
    mesh = read_glb(source)
    if not len(mesh.faces):
        raise ValueError(f"{vendor.path}: the file holds no triangles")
    points = mesh.vertices * (UNITS[units] / UNITS[vendor.file_units])   # in the frame's units
    lo, hi = points.min(axis=0), points.max(axis=0)
    axis, up = np.array(AXES[vendor.axis], dtype=float), np.array(AXES[vendor.file_up], dtype=float)
    optic = np.array(vendor.optic) if vendor.optic is not None else (lo + hi) / 2
    post = np.array(vendor.post_top) if vendor.post_top is not None else optic.copy()
    if vendor.post_top is None:                                    # the bottom of the box, under the optic
        i = int(np.argmax(np.abs(up)))
        post[i] = lo[i] if up[i] > 0 else hi[i]
    turn = np.array([axis, up, np.cross(axis, up)])
    scale = UNITS[vendor.file_units] / MM_PER_UNIT                 # view units in one frame unit
    return Look(str(source), units, turn, turn @ optic * scale, turn @ post * scale, vendor.stack)
