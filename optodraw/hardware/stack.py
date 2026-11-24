"""Mounts and post stacks: the catalogue mount that holds an optic, and the parts under it, joined at their anchors.

Sizes in the catalogue are in mm (the CAD models); the 3D view works in units of 0.1 in (``MM_PER_UNIT``).
"""

from __future__ import annotations

from optodraw.hardware import MM_PER_UNIT

# The optic diameter each mount class holds, in mm, smallest first (KM05/KM100/KM200, LMR05/LMR1/LMR2 drawings).
MOUNTS = {
    "mirror": (("mount_km05", 12.7), ("mount_km100", 25.4), ("mount_km200", 50.8)),
    "lens": (("mount_lmr05", 12.7), ("mount_lmr1", 25.4), ("mount_lmr2", 50.8)),
}
FIT = 0.5               # mm: an optic this much larger than a class still takes it (catalogue optics run a hair over)


def mount_for(kind: str, aperture_units: float) -> str | None:
    """The smallest catalogue mount of ``kind`` ("mirror" or "lens") that holds an optic of ``aperture_units``
    (the part's aperture in the view's units); None when the optic is larger than every class."""

    if kind not in MOUNTS:
        raise ValueError(f"kind is one of {', '.join(MOUNTS)}, got {kind!r}")
    size = float(aperture_units) * MM_PER_UNIT
    return next((name for name, holds in MOUNTS[kind] if size <= holds + FIT), None)
