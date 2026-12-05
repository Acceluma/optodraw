"""What every model script declares: its models, each with a title, a class name, its anchors and its sources.

Plain data with no CAD import, so the build script and the tests read it without a CAD kernel. Lengths are in mm,
in the CAD frame: +Z up.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class Frame:
    """A named point on a part, with its x and z axes: where another part joins it."""

    origin: tuple[float, float, float]
    x: tuple[float, float, float] = (1.0, 0.0, 0.0)
    z: tuple[float, float, float] = (0.0, 0.0, 1.0)


@dataclass(frozen=True)
class Spec:
    """One model: the ``@model`` function that builds it and what the manifest says about it."""

    model: Callable
    title: str
    cls: str                                    # the catalogue class it replicates, e.g. "KM100-class"
    anchors: dict[str, Frame]
    sources: list[str] = field(default_factory=list)     # keys of rows in SOURCES.md
    lod: bool = True                            # also write a light mesh for the vector export
    light: Callable | None = None               # a simpler @model for that light mesh (no small holes or chamfers)
    fine: dict | None = None                    # the 3D view's mesh setting, when the default is too dense
    optic: dict | None = None                   # a glass optic: kind, form, diameter, focal, thickness (mm)


# The cube sizes the glass script and the cage cube housings share (mm).
CUBE_1IN = 25.4                 # src: cube-1in
CUBE_20MM = 20.0                # src: cube-20mm
