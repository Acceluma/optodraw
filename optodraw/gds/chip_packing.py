"""The chip pack: a GDS or OASIS chip as instanced, thinned, triangulated data for the browser 3D viewer.

A pack (``*.odchip``, version 1, little-endian) is ``PACK_MAGIC``, a uint32 header length, a UTF-8 JSON header
padded with spaces so that the body starts on a 4-byte boundary, and the body: float32 and uint32 arrays that the
header names as ``[byte_offset, count, "f32" | "u32"]``. A cell with polygons that the top places two or more times
is a group: its own polygons in its own frame, and one ``[a, b, c, d, tx, ty]`` placement per copy. A cell placed
once is flattened into the top-level layers. Every ring keeps the file's polygon order inside its (cell or top
level, layer) set, so the i-th ring of a layer at one tolerance is the i-th ring of that layer at any other. Rings
are stored counter-clockwise in their cell's frame (the top-level frame for a flattened cell), and no ring repeats
its first point at its end.
"""

from __future__ import annotations

import functools
import json
import math
import struct
import tempfile
import time
import warnings
from os import PathLike
from pathlib import Path
from typing import Any, Union

import numpy as np

from optodraw.gds.layout import _select_gds_cell

PACK_MAGIC = b"ODCHIP01"
TOLERANCES_UM = (0.002, 0.01, 0.05, 0.2, 1.0)
DETAIL_TOLERANCE_UM = 0.002
TRIANGLE_BUDGET = 8_000_000

_OASIS_MAGIC = b"%SEMI-OASIS"
_DTYPES = {"f32": "<f4", "u32": "<u4"}

Source = Union[str, PathLike, bytes]
# One (cell or top level, layer) set: every ring's points in order, closing point not repeated, and each ring's
# point count.
_Rings = tuple[np.ndarray, np.ndarray]
# A source set as _prepare leaves it: the counter-clockwise points, the counts, the rings as closed shapely lines,
# and for each ring if it is simple (a ring with a seam is not).
_Source = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]


def chip_pack(source: Source, *, tolerance_um: float, cell: str | None = None) -> bytes:
    """One pack of ``source`` (a GDS or OASIS path, or the file's bytes) thinned at ``tolerance_um``."""
    start = time.perf_counter()
    scene = _read_scene(source, cell)
    return _pack(scene, _thin_scene(scene, tolerance_um), tolerance_um, False, start)


def chip_packs(source: Source, *, cell: str | None = None, budget: int = TRIANGLE_BUDGET) -> dict[str, bytes]:
    """The packs a viewer loads: ``"overview"`` at the finest ladder level whose drawn triangles fit ``budget`` (or
    at 1.0 um with ``over_budget`` set when none fits), and ``"detail"`` at 0.002 um when the overview is coarser.
    The file is read once for every level. A level is accepted on an upper bound of its drawn triangles (4n - 4 for
    a ring of n points), so a refused level is never triangulated; the header's ``drawn`` is the exact count.
    Nothing is kept after the call: a server that packs each upload holds no pack in memory."""
    return _chip_packs(source, cell, budget)


def overview_pack(source: str | Path, *, cell: str | None = None, budget: int = TRIANGLE_BUDGET) -> bytes:
    """The overview pack of the file ``source``, as ``chip_packs`` makes it, kept for the last 4 files on the
    resolved path, the mtime and the size: for a page that is rendered again after every edit, such as the editor's
    3D page. The detail level is not packed."""
    path = Path(source).expanduser().resolve()
    stat = path.stat()
    return _cached_overview(path.as_posix(), stat.st_mtime_ns, stat.st_size, cell, budget)


def read_chip_pack(data: bytes) -> dict[str, Any]:
    """The header of a pack, with each array ref replaced by its numpy array (a read-only view of ``data``)."""
    if data[:8] != PACK_MAGIC:
        raise ValueError("not an optodraw chip pack: the first 8 bytes are not ODCHIP01")
    (length,) = struct.unpack_from("<I", data, 8)
    header = json.loads(data[12:12 + length].decode("utf-8"))
    body = 12 + length

    def array(ref: list[Any]) -> np.ndarray:
        offset, count, kind = ref
        if kind not in _DTYPES:
            raise ValueError(f"unknown array kind {kind!r} in the chip pack (known: f32, u32)")
        return np.frombuffer(data, dtype=_DTYPES[kind], count=count, offset=body + offset)

    for group in header["groups"]:
        group["placements"] = array(group["placements"])
    for layer in header["layers"] + [layer for group in header["groups"] for layer in group["layers"]]:
        for name in ("fill", "rings", "starts"):
            layer[name] = array(layer[name])
    return header


@functools.lru_cache(maxsize=4)
def _cached_overview(path: str, mtime_ns: int, size: int, cell: str | None, budget: int) -> bytes:
    # mtime_ns and size are only part of the cache key
    return _chip_packs(path, cell, budget, with_detail=False)["overview"]


def _chip_packs(source: Source, cell: str | None, budget: int, with_detail: bool = True) -> dict[str, bytes]:
    start = time.perf_counter()
    scene = _read_scene(source, cell)
    detail = _thin_scene(scene, DETAIL_TOLERANCE_UM)
    for tolerance in TOLERANCES_UM:
        thin = detail if tolerance == DETAIL_TOLERANCE_UM else _thin_scene(scene, tolerance)
        fits = _drawn_bound(scene, thin) <= budget
        if fits:
            break
    packs = {"overview": _pack(scene, thin, tolerance, not fits, start)}
    if with_detail and tolerance > DETAIL_TOLERANCE_UM:
        # the budget turned the detail level down, so the whole detail pack is over it
        packs["detail"] = _pack(scene, detail, DETAIL_TOLERANCE_UM, True, start)
    return packs


def _read_library(source: Source, gdstk: Any) -> tuple[Any, str]:
    """The library of a GDS or OASIS file (or its bytes) in microns, and a name for messages."""
    if isinstance(source, (bytes, bytearray)):
        data = bytes(source)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ("chip.oas" if data.startswith(_OASIS_MAGIC) else "chip.gds")
            path.write_bytes(data)
            return _read_library(path, gdstk)[0], "the chip bytes"
    path = Path(source).expanduser()
    if not path.is_file():              # gdstk reports a missing file as a plain OSError with no name
        raise FileNotFoundError(f"no such file: {path}")
    read = gdstk.read_oas if path.suffix.lower() in (".oas", ".oasis") else gdstk.read_gds
    with warnings.catch_warnings():
        # gdstk's "Missing reference." names no cell; _world_placements warns with the names
        warnings.filterwarnings("ignore", "Missing reference", RuntimeWarning)
        return read(path.as_posix(), unit=1e-6), path.name


def _read_scene(source: Source, cell_name: str | None) -> dict[str, Any]:
    """Read the file once and walk its hierarchy: the top-level ring sets, and one group per cell placed twice or
    more, each with its placements as an (n, 6) array."""
    import gdstk

    library, name = _read_library(source, gdstk)
    top = _select_gds_cell(library, cell_name)
    if top is None:
        names = ", ".join(cell.name for cell in library.cells) or "none"
        raise ValueError(f"{name} has no cell {cell_name!r} (its cells: {names})")
    box = top.bounding_box()
    flat: dict[tuple[int, int], list[_Rings]] = {}
    groups = []
    for cell, world in _world_placements(top, gdstk):
        polygons: dict[tuple[int, int], list[np.ndarray]] = {}
        for polygon in cell.get_polygons(depth=0):
            points = polygon.points
            if len(points) >= 3:
                polygons.setdefault((polygon.layer, polygon.datatype), []).append(points)
        sets = {}
        for key, rings in polygons.items():
            points, counts = _open_rings(np.concatenate(rings), np.array([len(r) for r in rings]))
            if len(counts):
                sets[key] = (points, counts)
        if not sets:
            continue
        if len(world) == 1:
            matrix = world[0]
            for key, (points, counts) in sets.items():
                flat.setdefault(key, []).append((points @ matrix[:2, :2].T + matrix[:2, 2], counts))
            continue
        groups.append({
            "cell": cell.name,
            "bbox": [*np.min([points.min(axis=0) for points, _ in sets.values()], axis=0).tolist(),
                     *np.max([points.max(axis=0) for points, _ in sets.values()], axis=0).tolist()],
            "placements": world[:, [0, 1, 0, 1, 0, 1], [0, 0, 1, 1, 2, 2]],
            # thinning in the cell frame: a magnified copy magnifies the error too
            "scale": float(np.sqrt(np.abs(np.linalg.det(world[:, :2, :2]))).max()),
            "layers": {key: _prepare(*rings) for key, rings in sets.items()},
        })
    layers = {key: _prepare(np.concatenate([p for p, _ in parts]), np.concatenate([c for _, c in parts]))
              for key, parts in flat.items()}
    bbox = [*box[0], *box[1]] if box is not None else [0.0, 0.0, 0.0, 0.0]
    return {"top": top.name, "bbox": [float(value) for value in bbox], "layers": layers, "groups": groups}


def _world_placements(top: Any, gdstk: Any) -> list[tuple[Any, np.ndarray]]:
    """Every cell under ``top`` (``top`` first, each parent before its children) with its world placements as an
    (n, 3, 3) array. A reference to a cell the file does not hold is skipped with one warning."""
    order, references, missing = [], {}, set()

    def visit(cell: Any) -> None:
        references[cell.name] = cell.references
        for reference in references[cell.name]:
            if not isinstance(reference.cell, gdstk.Cell):
                missing.add(reference.cell_name)
            elif reference.cell.name not in references:
                visit(reference.cell)
        order.append(cell)

    visit(top)
    if missing:
        warnings.warn(f"the chip pack skips references to cells not in the file: {', '.join(sorted(missing))}",
                      stacklevel=2)
    world: dict[str, list[np.ndarray]] = {top.name: [np.eye(3)[None]]}
    placed = []
    for cell in reversed(order):
        matrices = np.concatenate(world.pop(cell.name))
        placed.append((cell, matrices))
        for reference in references[cell.name]:
            if isinstance(reference.cell, gdstk.Cell):
                product = matrices[:, None] @ _local_placements(reference)[None]
                world.setdefault(reference.cell.name, []).append(product.reshape(-1, 3, 3))
    return placed


def _local_placements(reference: Any) -> np.ndarray:
    """A reference's placements in its parent's frame, one 3x3 matrix per repetition offset. GDSII order: reflect
    across x, magnify, rotate, translate."""
    m, r = reference.magnification, -1.0 if reference.x_reflection else 1.0
    c, s = math.cos(reference.rotation), math.sin(reference.rotation)
    offsets = reference.repetition.get_offsets()
    local = np.tile([[m * c, -m * s * r, 0.0], [m * s, m * c * r, 0.0], [0.0, 0.0, 1.0]], (max(len(offsets), 1), 1, 1))
    local[:, :2, 2] = np.add(reference.origin, offsets) if len(offsets) else reference.origin
    return local


def _thin_scene(scene: dict[str, Any], tolerance: float) -> dict[str, Any]:
    return {"layers": {key: _thin(rings, tolerance) for key, rings in scene["layers"].items()},
            "groups": [{key: _thin(rings, tolerance / group["scale"], 1 / group["scale"])
                        for key, rings in group["layers"].items()}
                       for group in scene["groups"]]}


def _open_rings(points: np.ndarray, counts: np.ndarray) -> _Rings:
    """Drop each ring's last point where it repeats the first (gdstk keeps such a point from the file), then every
    ring left with fewer than 3 points."""
    ends = np.cumsum(counts) - 1
    closed = (points[ends] == points[ends - counts + 1]).all(axis=1)
    if not closed.any():
        return points, counts
    keep = np.repeat(counts - closed >= 3, counts)
    keep[ends[closed]] = False
    counts = counts - closed
    return points[keep], counts[counts >= 3]


def _prepare(points: np.ndarray, counts: np.ndarray) -> _Source:
    """A source set as every ladder level thins it: each clockwise ring reversed, and the rings as closed shapely
    lines made once. A line, not a polygon or a ring: Douglas-Peucker keeps a line's end points, so every thinned
    point stays within the tolerance. On a polygon, GEOS repairs a self-crossing result into a shell that can lie far
    off, and it drops a ring's start point without checking the points that point stood for."""
    import shapely

    starts = np.cumsum(counts) - counts
    closed = np.insert(points, starts + counts, points[starts], axis=0)
    lines = shapely.linestrings(closed, indices=np.repeat(np.arange(len(counts)), counts + 1))
    clockwise = ~shapely.is_ccw(lines)
    if clockwise.any():
        ring = np.repeat(np.arange(len(counts)), counts)
        index = np.arange(len(points))
        flip = clockwise[ring]
        index[flip] = (2 * starts + counts - 1)[ring[flip]] - index[flip]
        points = points[index]
        lines[clockwise] = shapely.reverse(lines[clockwise])
    return points, counts, lines, shapely.is_simple(lines)


def _thin(source: _Source, tolerance: float, unit: float = 1.0) -> _Rings:
    """Douglas-Peucker thinning of one ring set, each try one shapely call; ``unit`` is the ring set's length for
    1 um (a cell placed at twice its size has 0.5). A thinned ring is refused when it has fewer than 3 points, when
    it is clockwise, or when thinning made it cross or touch itself. A refused ring is tried again at each finer
    level of the ladder, then at a fifth of the finest, and then keeps its source points. A ring so gets exactly
    what a finer level gives it, and Douglas-Peucker results nest, so a coarser level of the ladder never holds more
    points than a finer one.

    A ring whose source already touches itself is never refused for that: a shape with a hole (a ring resonator, a
    spiral) is stored as one outline with a seam, and such outlines hold most of the points of a real chip. Its
    points stay within the tolerance, but past about half the width of the shape its two walls can cross, and the
    fill then overlaps or gaps there by up to the tolerance."""
    import shapely

    _, _, lines, simple = source
    levels = [tolerance, *(level * unit for level in reversed(TOLERANCES_UM) if level * unit < tolerance * (1 - 1e-9))]
    chosen = lines.copy()
    pending = np.arange(len(lines))
    for level in (*levels, levels[-1] / 5):
        if not len(pending):
            break
        thinned = shapely.simplify(lines[pending], level, preserve_topology=False)
        good = ((shapely.get_num_coordinates(thinned) > 3) & shapely.is_ccw(thinned)
                & (shapely.is_simple(thinned) | ~simple[pending]))
        chosen[pending[good]] = thinned[good]
        pending = pending[~good]
    counts = shapely.get_num_coordinates(chosen) - 1          # a closed line repeats its first point at its end
    return np.delete(shapely.get_coordinates(chosen), np.cumsum(counts + 1) - 1, axis=0), counts


def _drawn_bound(scene: dict[str, Any], thin: dict[str, Any]) -> int:
    """An upper bound of the drawn triangles: earcut gives at most n - 2 triangles for a ring of n points, so a ring
    draws at most 2 * (n - 2) + 2 * n triangles. It spares the triangulation of every level the budget turns down."""

    def bound(sets: dict[tuple[int, int], _Rings]) -> int:
        return sum(4 * len(points) - 4 * len(counts) for points, counts in sets.values())

    return bound(thin["layers"]) + sum(bound(sets) * len(group["placements"])
                                       for group, sets in zip(scene["groups"], thin["groups"]))


def _triangles(points: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """The point indices of every ring's fill triangles, 3 per triangle, one earcut call per ring."""
    import mapbox_earcut

    ends = counts.astype(np.uint32)
    starts = np.concatenate([[0], np.cumsum(counts)]).tolist()
    pieces = [mapbox_earcut.triangulate_float64(points[a:b], ends[i:i + 1]) + a
              for i, (a, b) in enumerate(zip(starts, starts[1:]))]
    return np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.uint32)


def _pack(scene: dict[str, Any], thin: dict[str, Any], tolerance: float, over_budget: bool, start: float) -> bytes:
    chunks: list[bytes] = []
    size = 0
    stats = {"polygons": 0, "points_in": 0, "points_out": 0}

    def ref(values: np.ndarray, kind: str) -> list[Any]:
        nonlocal size
        array = np.ascontiguousarray(values, dtype=_DTYPES[kind]).ravel()
        chunks.append(array.tobytes())
        size += array.nbytes
        return [size - array.nbytes, int(array.size), kind]

    def layers(source: dict[tuple[int, int], _Source], thinned: dict[tuple[int, int], _Rings]) -> tuple[list, int]:
        out, stored = [], 0
        for key in sorted(source):
            points, counts = thinned[key]
            points32 = points.astype(np.float32)
            fill = points32[_triangles(points, counts)]
            stored += 2 * (len(fill) // 3) + 2 * len(points)
            stats["polygons"] += len(counts)
            stats["points_in"] += len(source[key][0])
            stats["points_out"] += len(points)
            out.append({"key": f"{key[0]}/{key[1]}", "fill": ref(fill, "f32"), "rings": ref(points32, "f32"),
                        "starts": ref(np.concatenate([[0], np.cumsum(counts)]), "u32")})
        return out, stored

    top_layers, stored = layers(scene["layers"], thin["layers"])
    drawn = stored
    groups = []
    for group, thinned in zip(scene["groups"], thin["groups"]):
        group_layers, group_stored = layers(group["layers"], thinned)
        stored += group_stored
        drawn += group_stored * len(group["placements"])
        groups.append({"cell": group["cell"], "bbox": group["bbox"], "placements": ref(group["placements"], "f32"),
                       "layers": group_layers})
    header = {"format": "optodraw-chip", "version": 1, "units": "um", "top": scene["top"], "bbox": scene["bbox"],
              "tolerance_um": tolerance, "over_budget": over_budget,
              "triangles": {"stored": stored, "drawn": drawn},
              "stats": {**stats, "seconds": round(time.perf_counter() - start, 3)},
              "layers": top_layers, "groups": groups}
    text = json.dumps(header, separators=(",", ":")).encode("utf-8")
    text += b" " * (-(12 + len(text)) % 4)
    return b"".join([PACK_MAGIC, struct.pack("<I", len(text)), text, *chunks])
