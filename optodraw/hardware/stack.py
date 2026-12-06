"""Mounts and post stacks: the catalogue mount that holds an optic, and the parts under it, joined at their anchors.

Sizes in the catalogue are in mm (the CAD models); the 3D view works in units of 0.1 in (``MM_PER_UNIT``).
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass

import numpy as np

from optodraw.hardware import MM_PER_UNIT, catalog

# The optic diameter each mount class holds, in mm, smallest first (KM05/KM100/KM200, LMR05/LMR1/LMR2 drawings);
# a cage cube holds the side of its cube (CCM5 and CCM1 drawings); the rotation mount a 1 in optic (RSP1 drawing);
# an iris opens to its widest opening (ID25 drawing); the filter plate holds a 1 in filter (FMP1 drawing); the LMR1
# with its RMS adapter holds an RMS objective, Ø24 mm (RMS10X drawing), the 1 in class, and with its W26 adapter
# a W26 objective (SM1A27 drawing); the tube clamp holds an SM1 lens tube, Ø30.5 mm (SM1TC drawing).
MOUNTS = {
    "mirror": (("mount_km05", 12.7), ("mount_km100", 25.4), ("mount_km200", 50.8)),
    "lens": (("mount_lmr05", 12.7), ("mount_lmr1", 25.4), ("mount_lmr2", 50.8)),
    "cube": (("cage_cube_16mm", 20.0), ("cage_cube_30mm", 25.4)),
    "rotation": (("rotation_mount_1in", 25.4),),
    "iris": (("iris_post", 25.0),),
    "filter": (("filter_mount_1in", 25.4),),
    "objective": (("mount_lmr1_rms", 25.4),),
    "objective_w26": (("mount_lmr1_w26", 25.4),),
    "tube": (("clamp_sm1tc", 30.5),),
}
# The catalogue objective of each style and magnification: its mount's kind and its model (RMS10X and MY10X-803
# drawings). Any other keeps the drawn objective.
OBJECTIVES = {("rms", 10): ("objective", "objective_rms"), ("mitutoyo", 10): ("objective_w26", "objective_w26_10x")}
# The SM1 lens tubes by their depth in mm (SM1L05 to SM1L30 drawings).
TUBES = (("tube_sm1l05", 12.7), ("tube_sm1l10", 25.4), ("tube_sm1l20", 50.8), ("tube_sm1l30", 76.2))
FIT = 0.5               # mm: an optic this much larger than a class still takes it (catalogue optics run a hair over)


def mount_for(kind: str, aperture_units: float) -> str | None:
    """The smallest catalogue mount of ``kind`` (a key of ``MOUNTS``) that holds an optic of ``aperture_units``
    (the part's aperture in the view's units); None when the optic is larger than every class."""

    if kind not in MOUNTS:
        raise ValueError(f"kind is one of {', '.join(MOUNTS)}, got {kind!r}")
    size = float(aperture_units) * MM_PER_UNIT
    return next((name for name, holds in MOUNTS[kind] if size <= holds + FIT), None)


def tube_for(length_units: float) -> str:
    """The SM1 lens tube whose depth is nearest ``length_units`` (view units) by ratio."""

    size = max(float(length_units), 1e-9) * MM_PER_UNIT
    return min(TUBES, key=lambda tube: abs(math.log(tube[1] / size)))[0]


def _class_diameter(aperture_units: float, kind: str = "mirror") -> float | None:
    """The catalogue diameter (mm) of the smallest class of ``kind`` that holds an optic of ``aperture_units``."""

    size = float(aperture_units) * MM_PER_UNIT
    return next((holds for _, holds in MOUNTS[kind] if size <= holds + FIT), None)


def glass_for(kind: str, aperture_units: float, form: str = "flat", focal_units: float | None = None) -> str | None:
    """The catalogue glass the 3D view draws for an optic: ``kind`` "mirror" (``form`` "flat" or "concave"), "lens"
    (``form`` "bi" or "plano"; the sign of the focal length picks convex or concave), "plate" or "cube" (the side of
    the cube of the smallest cage cube that holds the aperture). The diameter is the
    class that holds the aperture; the focal length is the catalogue's nearest by ratio, and with none (None or 0)
    the item nearest twice the diameter. None when the catalogue has no such glass: the part keeps its drawn one."""

    if kind not in ("mirror", "lens", "plate", "cube"):
        raise ValueError(f"kind is mirror, lens, plate or cube, got {kind!r}")
    diameter = _class_diameter(aperture_units, "cube" if kind == "cube" else "mirror")
    if diameter is None:
        return None
    focal = float(focal_units or 0.0) * MM_PER_UNIT
    if kind == "lens":
        if form not in ("bi", "plano"):
            raise ValueError(f"a lens form is bi or plano, got {form!r}")
        want = ("b" if form == "bi" else "p") + ("cv" if focal < 0 else "cx")
    else:
        want = "flat" if kind in ("plate", "cube") else form
    found = [(key, e.optic) for key, e in catalog.models().items() if e.optic and e.optic["kind"] == kind
             and e.optic["form"] == want and abs(e.optic["diameter"] - diameter) < 1e-6]
    if not found:
        return None
    if all(optic["focal"] is None for _, optic in found):
        return found[0][0]
    target = abs(focal) or 2.0 * diameter
    return min(found, key=lambda item: abs(math.log(abs(item[1]["focal"]) / target)))[0]


# -- stacks ------------------------------------------------------------------------------------------------------
# The post holders of each standard, shortest first (PH20/M to PH100/M; PH1 to PH4).
HOLDERS = {"metric": ("holder_ph_m_20", "holder_ph_m_30", "holder_ph_m_40", "holder_ph_m_50", "holder_ph_m_75",
                      "holder_ph_m_100"),
           "imperial": ("holder_ph_1in", "holder_ph_1p5in", "holder_ph_2in", "holder_ph_3in", "holder_ph_4in")}
BASES = {"metric": "base_ba1s_m", "imperial": "base_ba1s"}


@dataclass(frozen=True)
class Placement:
    """One CAD model in the 3D view: its anchor-free origin at ``position`` (view units, y up), turned by
    ``rotation`` (Euler XYZ, as three.js) and scaled by ``scale`` (a post cut to length is scaled along y)."""

    model: str
    position: tuple[float, float, float]
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)


def _turn(rotation) -> np.ndarray:
    x, y, z = rotation
    rx = np.array([[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]])
    return rx @ ry @ rz                                        # three.js order "XYZ"


def _euler(m) -> tuple[float, float, float]:
    """The Euler XYZ angles (three.js order) of the rotation matrix ``m``: the inverse of ``_turn``."""

    y = math.asin(max(-1.0, min(1.0, m[0][2])))
    if abs(m[0][2]) < 1.0 - 1e-9:
        return math.atan2(-m[1][2], m[2][2]), y, math.atan2(-m[0][1], m[0][0])
    return math.atan2(m[2][1], m[1][1]), y, 0.0


def _view(point_mm) -> np.ndarray:
    """A point of a CAD model (mm, z up) in the model's view frame (units, y up): x, z, -y, as glTF turns it."""

    x, y, z = point_mm
    return np.array([x, z, -y], dtype=float) / MM_PER_UNIT


def world_anchor(placement: Placement, name: str) -> tuple[float, float, float]:
    """Where anchor ``name`` of a placed model lands in the view."""

    origin = catalog.models()[placement.model].anchors[name].origin
    local = _view(origin) * np.array(placement.scale)
    return tuple(_turn(placement.rotation) @ local + np.array(placement.position))


def _length(model: str) -> float:
    x0, y0, z0, x1, y1, z1 = catalog.models()[model].bounds
    return z1 - z0


def _posts(standard: str) -> list[tuple[float, str]]:
    metric = standard == "metric"
    names = [k for k in catalog.models() if k.startswith("post_tr_") and (k.startswith("post_tr_m_") == metric)]
    return sorted((_length(name), name) for name in names)


def choose_post(rise_mm: float, standard: str = "metric") -> tuple[str, float, str] | None:
    """The shortest catalogue holder and post whose post top is ``rise_mm`` above the holder's bottom, with the post's
    bottom in the holder's travel and the post top clear of the holder: (post, height of its bottom, holder). None
    when no pair reaches."""

    for holder in HOLDERS[standard]:
        anchors = catalog.models()[holder].anchors
        deepest, shallowest = anchors["insert_max"].origin[2], anchors["insert_min"].origin[2]
        if rise_mm < anchors["bore_top"].origin[2]:      # the mount would sit inside the holder
            continue
        for length, name in _posts(standard):
            bottom = rise_mm - length
            if deepest - 1e-9 <= bottom <= shallowest + 1e-9:
                return name, bottom, holder
    return None


def _turn_of(yaw: float, rotation) -> tuple[float, float, float]:
    """The turn of a mount or its glass: about the vertical by ``yaw``, or the part's whole ``rotation`` (Euler XYZ)
    when it is turned out of the table plane."""

    return (0.0, float(yaw), 0.0) if rotation is None else tuple(float(v) for v in rotation)


def glass_at(glass: str, optic, yaw: float, rotation=None) -> Placement:
    """The catalogue glass ``glass`` with its own optic anchor (a coated face, a lens's middle) at ``optic`` (view
    units), turned by ``yaw`` about the vertical, or by ``rotation`` with its part."""

    turn = _turn_of(yaw, rotation)
    anchor = _turn(turn) @ _view(catalog.models()[glass].anchors["optic"].origin)
    return Placement(glass, tuple(np.array(optic, dtype=float) - anchor), turn)


def _rest_point(placed: Placement) -> tuple[float, float, float]:
    """Where the upright post holds a mount turned out of the table plane: its post anchor while that stays in the
    lower third of the turned mount, else the mount's lowest corner (the rule of the drawn parts)."""

    x0, y0, z0, x1, y1, z1 = catalog.models()[placed.model].bounds
    turn, at = _turn(placed.rotation), np.array(placed.position)
    corners = [turn @ _view((x, y, z)) + at for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    low = min(corners, key=lambda c: c[1])
    span = max(c[1] for c in corners) - low[1]
    held = np.array(world_anchor(placed, "post_top"))
    return tuple(held if held[1] <= low[1] + 0.35 * span else low)


def stack(mount: str, optic, yaw: float, board_top: float, standard: str = "metric",
          base: str | None = None, glass: str | None = None, rotation=None) -> list[Placement]:
    """The mount with its optic anchor at ``optic`` (view units), turned by ``yaw`` about the vertical, its
    catalogue ``glass`` seated at the same point, and under it the post in its holder on the board (on a slotted
    base or in a clamping fork, by ``base``: "BA1" or "fork"). When no holder fits under the mount, a post cut to
    length stands alone on the board. ``rotation`` (Euler XYZ) turns the mount and its glass out of the table plane
    with their part; the post stays upright under them."""

    if standard not in HOLDERS:
        raise ValueError(f"standard is one of {', '.join(HOLDERS)}, got {standard!r}")
    if base not in (None, "BA1", "fork"):
        raise ValueError(f"base is None, 'BA1' or 'fork', got {base!r}")
    turn = _turn_of(yaw, rotation)
    anchor = _turn(turn) @ _view(catalog.models()[mount].anchors["optic"].origin)
    placed = Placement(mount, tuple(np.array(optic, dtype=float) - anchor), turn)
    seated = [glass_at(glass, optic, yaw, rotation)] if glass else []
    top = world_anchor(placed, "post_top") if rotation is None else _rest_point(placed)
    return [placed, *seated, *post_stack(top, yaw, board_top, standard, base)]


def post_stack(top, yaw: float, board_top: float, standard: str = "metric", base: str | None = None) -> list[Placement]:
    """The post whose top is at ``top`` (view units), in its holder on the board, turned by ``yaw``; on a slotted
    base or in a clamping fork by ``base``. When no holder fits, a post cut to length stands alone on the board."""

    if standard not in HOLDERS:
        raise ValueError(f"standard is one of {', '.join(HOLDERS)}, got {standard!r}")
    turn = (0.0, float(yaw), 0.0)
    top = np.array(top, dtype=float)
    parts = []
    floor = board_top
    if base == "BA1":
        floor += catalog.models()[BASES[standard]].anchors["top"].origin[2] / MM_PER_UNIT
    chosen = choose_post((top[1] - floor) * MM_PER_UNIT, standard)
    if chosen is None:
        rise = (top[1] - board_top) * MM_PER_UNIT
        posts = _posts(standard)
        if rise > posts[-1][0]:                                # above every pair: the tallest stack, short of the top
            warnings.warn(f"a post top {rise:.0f} mm above the board is above the tallest post in its holder; the "
                          "stack stops short of the mount", UserWarning, stacklevel=2)
            holder = catalog.models()[HOLDERS[standard][-1]].anchors
            length, name = posts[-1]
            parts.append(Placement(name, (top[0], floor + holder["insert_min"].origin[2] / MM_PER_UNIT, top[2]), turn))
            parts.append(Placement(HOLDERS[standard][-1], (top[0], floor, top[2]), turn))
        elif rise > 1e-6:                                      # too low for a holder: a post cut to length, never longer
            length, name = next(p for p in posts if p[0] >= rise)
            parts.append(Placement(name, (top[0], board_top, top[2]), turn, (1.0, rise / length, 1.0)))
        return parts
    name, bottom, holder = chosen
    parts.append(Placement(name, (top[0], floor + bottom / MM_PER_UNIT, top[2]), turn))
    parts.append(Placement(holder, (top[0], floor, top[2]), turn))
    if base == "BA1":
        parts.append(Placement(BASES[standard], (top[0], board_top, top[2]), turn))
    elif base == "fork":
        parts.append(Placement("fork_cf125", (top[0], board_top, top[2]), turn))
    return parts


def _plan_radius(model: str, at=(0.0, 0.0)) -> float:
    """The largest distance in plan (CAD x, y, mm) from ``at`` to a corner of a model's box."""

    x0, y0, _, x1, y1, _ = catalog.models()[model].bounds
    return max(math.hypot(x - at[0], y - at[1]) for x in (x0, x1) for y in (y0, y1))


def footprint_radius(part) -> float:
    """The room a part on a post takes on the table, in view units: its holder with the thumbscrew, or its CAD
    mount round the optic, whichever reaches further."""

    radius = _plan_radius(HOLDERS["metric"][0])             # every PH holder has the one footprint
    hardware = part.hardware() if callable(getattr(part, "hardware", None)) else None
    if hardware:
        optic = catalog.models()[hardware["mount"]].anchors["optic"].origin
        radius = max(radius, _plan_radius(hardware["mount"], optic[:2]))
    return radius / MM_PER_UNIT


def post_offset(part) -> tuple[float, float] | None:
    """The scene-plane offset (x, y) from a part's centre to the axis of its post, at the part's angle: where the 3D
    view puts the post. The part is placed alone at the origin and the renderer's own stack is read, so the offset
    follows every mount, vendor file and drawn shape. None for a part with no post."""

    from optodraw.core.scene import Scene
    from optodraw.core.transform import Vec3
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    parent, position = part._parent, part.transform.position
    probe = Scene(platform="free_space")
    try:
        part.transform.position = Vec3(0.0, 0.0, position.z)
        probe.root.add(part)
        items = ThreeJsRenderer(probe)._collect_scene_data()
    finally:
        probe.root.children.remove(part)
        part._parent, part.transform.position = parent, position
    for item in items:
        for geo in item.get("stack") or []:
            if str(geo.get("model", "")).startswith("post_tr_"):
                return float(geo["position"][0]), -float(geo["position"][2])      # the view's z is the scene's -y
    return None
