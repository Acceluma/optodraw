"""The chip pack: a GDS or OASIS chip as instanced, thinned, triangulated data for the 3D viewer."""

from __future__ import annotations

import re

import gdstk
import numpy as np
import pytest
import shapely

from optodraw.gds import chip_pack, chip_packs, load_gds_cell, read_chip_pack

from gds_layout_fixtures import array_gds, dense_chip_gds, docs_device_gds, mzi_mesh_gds, placed_gds, two_tops_gds


def test_a_rectangle_packs_to_two_triangles_and_one_ring(tmp_path):
    pack = chip_pack(docs_device_gds(tmp_path), tolerance_um=0.002)
    head = read_chip_pack(pack)
    assert (12 + int.from_bytes(pack[8:12], "little")) % 4 == 0
    assert (head["format"], head["version"], head["units"]) == ("optodraw-chip", 1, "um")
    wg = next(l for l in head["layers"] if l["key"] == "1/0")
    assert len(wg["fill"]) == 12 and len(wg["rings"]) == 8 and list(wg["starts"]) == [0, 4]
    assert head["bbox"] == pytest.approx([0, -11, 20, 11])


def test_placements_map_a_known_point(tmp_path):
    (group,) = read_chip_pack(chip_pack(placed_gds(tmp_path), tolerance_um=0.002))["groups"]
    a, b, c, d, tx, ty = np.asarray(group["placements"]).reshape(-1, 6).T
    tips = sorted(zip(np.round(a * 10 + c * 4 + tx, 4), np.round(b * 10 + d * 4 + ty, 4)))
    assert tips == [(20.0, 42.0), (96.0, 10.0)]


def test_nested_mirrored_and_arrayed_placements_land_where_gdstk_puts_them(tmp_path):
    lib = gdstk.Library()
    leaf = lib.new_cell("leaf").add(gdstk.Polygon([(0, 0), (3, 0), (3, 1), (1, 1), (1, 2), (0, 2)], layer=1))
    mid = lib.new_cell("mid").add(gdstk.Reference(leaf, (5, 1), rotation=0.5, x_reflection=True),
                                  gdstk.Reference(leaf, (0, 9), columns=2, rows=2, spacing=(7, 4)))
    lib.new_cell("top").add(gdstk.Reference(mid, (40, 0), rotation=np.pi / 2, magnification=1.5),
                            gdstk.Reference(mid, (0, 30), x_reflection=True))
    lib.write_gds(str(tmp_path / "nested.gds"))
    head = read_chip_pack(chip_pack(tmp_path / "nested.gds", tolerance_um=0.002))
    assert head["bbox"] == pytest.approx([*lib["top"].bounding_box()[0], *lib["top"].bounding_box()[1]], abs=1e-6)
    (group,) = head["groups"]
    ring = np.asarray(group["layers"][0]["rings"], dtype=float).reshape(-1, 2)
    placed = [ring @ np.array([[a, b], [c, d]]) + (tx, ty) for a, b, c, d, tx, ty in group["placements"].reshape(-1, 6)]
    want = [polygon.points for polygon in lib["top"].get_polygons()]

    def key(points):
        return tuple(np.round(points.mean(axis=0), 3))

    assert len(placed) == len(want) == 10
    for got, expected in zip(sorted(placed, key=key), sorted(want, key=key)):
        assert np.allclose(got, expected, atol=1e-4)


def test_a_cell_used_once_is_flat_and_a_cell_used_many_times_is_instanced(tmp_path):
    head = read_chip_pack(chip_pack(mzi_mesh_gds(tmp_path, modes=4), tolerance_um=0.002))
    (mzi,) = head["groups"]
    assert mzi["cell"] == "mzi" and len(mzi["placements"]) == 6 * 6
    assert "99/0" in {l["key"] for l in head["layers"]}


def test_thinning_keeps_the_outline_within_the_tolerance(tmp_path):
    path = dense_chip_gds(tmp_path, cells=1, copies=2, tapers_per_cell=2)
    fine, thin = (read_chip_pack(chip_pack(path, tolerance_um=t)) for t in (0.002, 0.01))
    assert thin["stats"]["points_out"] * 10 <= thin["stats"]["points_in"]
    (group,) = thin["groups"]
    (layer,) = group["layers"]
    assert layer["key"] == "1/0" and len(layer["starts"]) == len(fine["groups"][0]["layers"][0]["starts"])
    cell = next(c for c in gdstk.read_gds(str(path)).cells if c.name == group["cell"])
    sources = [polygon.points for polygon in cell.get_polygons(depth=0)]
    rings, starts = np.asarray(layer["rings"], dtype=float).reshape(-1, 2), layer["starts"]
    assert len(starts) == len(sources) + 1
    for i, source in enumerate(sources):
        ring = rings[starts[i]:starts[i + 1]]
        # 1e-5: the pack stores float32
        assert shapely.hausdorff_distance(shapely.LinearRing(ring), shapely.LinearRing(source)) <= 0.01 + 1e-5
    (tiny,) = thin["layers"]
    assert tiny["key"] == "1/0" and list(tiny["starts"]) == [0, 4]

    # clockwise thin noisy arcs. Seed 23 at 1 um: polygon thinning makes GEOS repair arcs 0 and 1 into shells 4.6 um
    # off, and drop a ring start point without checking the points it stood for (1.1 um off)
    rng, arcs = np.random.default_rng(23), []
    for _ in range(6):
        t = np.linspace(0, np.pi * rng.uniform(0.5, 1.8), 60)
        r, w = rng.uniform(1, 6), rng.uniform(0.05, 0.6)
        outer, inner = (r + w) * np.c_[np.cos(t), np.sin(t)], (r - w) * np.c_[np.cos(t[::-1]), np.sin(t[::-1])]
        arcs.append(np.round(np.r_[outer, inner] + rng.normal(0, 0.02, (120, 2)), 3)[::-1])
    lib = gdstk.Library()
    triangle = gdstk.Polygon([(3, 3), (3.5, 3), (3, 3.5), (3, 3)], layer=2)  # its closing point is written too
    lib.new_cell("arcs").add(*(gdstk.Polygon(arc, layer=1) for arc in arcs), triangle)
    lib.write_gds(str(tmp_path / "arcs.gds"), max_points=0)
    coarse = {l["key"]: l for l in read_chip_pack(chip_pack(tmp_path / "arcs.gds", tolerance_um=1.0))["layers"]}
    rings, starts = np.asarray(coarse["1/0"]["rings"], dtype=float).reshape(-1, 2), coarse["1/0"]["starts"]
    assert len(starts) == len(arcs) + 1
    for i, arc in enumerate(arcs):
        ring = rings[starts[i]:starts[i + 1]]
        assert shapely.hausdorff_distance(shapely.LinearRing(ring), shapely.LinearRing(arc)) <= 1.0 + 1e-5
        outline = shapely.LineString(np.r_[ring, ring[:1]])
        assert shapely.is_ccw(outline), i                  # never inside out
        assert shapely.is_simple(outline) or len(ring) == len(arc), i     # or it keeps its source points
    assert list(coarse["2/0"]["starts"]) == [0, 3]


def test_a_coarser_level_never_holds_more_points(tmp_path):
    """The two walls of a bent waveguide cross when the tolerance passes about its width: at 1 um for 0.5 um, at
    0.2 um for 0.12 um. That thinning is refused, and the outline takes what the next finer level of the ladder
    gives it, not its source points and not a level between: each level is at most as heavy as the one before.
    The last case is a cell drawn at twice its size and placed at half, so the ladder counts in the cell's lengths."""
    angle = np.radians(np.linspace(0, 330, 1500))                         # a bend through 330 degrees, radius 10 um
    turn = np.c_[np.cos(angle), np.sin(angle)]
    for width, placed_at in ((0.5, 1), (0.12, 1), (0.08, 0.5)):
        outer, inner = (10 + width / 2) / placed_at, (10 - width / 2) / placed_at
        lib = gdstk.Library()
        bend = lib.new_cell("bend").add(gdstk.Polygon(np.r_[outer * turn, inner * turn[::-1]], layer=1))
        lib.new_cell("top").add(*(gdstk.Reference(bend, (x, 0), magnification=placed_at) for x in (0, 40)))
        lib.write_gds(str(tmp_path / "bend.gds"), max_points=0)
        points = [read_chip_pack(chip_pack(tmp_path / "bend.gds", tolerance_um=t, cell="top"))["stats"]["points_out"]
                  for t in (0.002, 0.01, 0.05, 0.2, 1.0)]
        assert points == sorted(points, reverse=True) and points[-1] * 4 <= points[0] < 3000, (width, points)


def test_a_ring_stored_as_one_outline_with_a_seam_thins_too(tmp_path):
    """A shape with a hole is stored in GDS as one outline that touches itself along a seam (a ring resonator, a
    spiral). Such outlines hold most of the points of a real chip, so they must thin like any other."""
    angle = np.linspace(0, 2 * np.pi, 2001)
    outer = 20.0 * np.c_[np.cos(angle), np.sin(angle)]
    inner = 19.5 * np.c_[np.cos(angle[::-1]), np.sin(angle[::-1])]
    lib = gdstk.Library()
    lib.new_cell("top").add(gdstk.Polygon(np.r_[outer, inner], layer=1))
    lib.write_gds(str(tmp_path / "ring.gds"), max_points=0)
    (source,) = (polygon.points for polygon in gdstk.read_gds(str(tmp_path / "ring.gds")).cells[0].polygons)
    assert not shapely.is_simple(shapely.LinearRing(source))               # the seam: the outline touches itself
    (layer,) = read_chip_pack(chip_pack(tmp_path / "ring.gds", tolerance_um=0.05))["layers"]
    ring = np.asarray(layer["rings"], dtype=float).reshape(-1, 2)
    assert len(ring) * 10 <= len(source)
    assert shapely.hausdorff_distance(shapely.LinearRing(ring), shapely.LinearRing(source)) <= 0.05 + 1e-5

    def area(points):
        return abs(shapely.Polygon(points).buffer(0).area)

    assert len(layer["fill"]) > 0 and area(ring) == pytest.approx(area(source), rel=0.05)   # still a ring, not a disc
    (coarse,) = read_chip_pack(chip_pack(tmp_path / "ring.gds", tolerance_um=1.0))["layers"]
    far = np.asarray(coarse["rings"], dtype=float).reshape(-1, 2)      # past the ring's width its walls may cross,
    assert len(coarse["fill"]) > 0                                     # but every point stays within the tolerance
    assert shapely.hausdorff_distance(shapely.LinearRing(far), shapely.LinearRing(source)) <= 1.0 + 1e-5


def test_the_overview_level_fits_the_budget(tmp_path):
    import optodraw.gds.chip_packing as packing             # the module's name is not a function's name

    assert packing.chip_packs is chip_packs
    device = docs_device_gds(tmp_path)
    small = chip_packs(device)
    assert chip_packs(device)["overview"] is not small["overview"]     # no pack is kept after the call returns
    kept = packing.overview_pack(device)                               # the 3D page's own copy, kept by file
    assert packing.overview_pack(device) is kept
    assert read_chip_pack(kept)["triangles"] == read_chip_pack(small["overview"])["triangles"]
    assert set(small) == {"overview"} and read_chip_pack(small["overview"])["tolerance_um"] == 0.002
    packs = chip_packs(dense_chip_gds(tmp_path / "d"), budget=200_000)
    over = read_chip_pack(packs["overview"])
    assert over["tolerance_um"] > 0.002 and over["triangles"]["drawn"] <= 200_000 and "detail" in packs
    array = array_gds(tmp_path / "a", columns=300, rows=300)
    assert read_chip_pack(chip_packs(array, budget=200_000)["overview"])["over_budget"] is True


def test_oasis_a_missing_cell_and_two_tops(tmp_path):
    placed = placed_gds(tmp_path)
    oas = tmp_path / "placed.oas"
    gdstk.read_gds(str(placed)).write_oas(str(oas))
    nm = tmp_path / "placed_nm.gds"
    gdstk.read_gds(str(placed), unit=1e-9).write_gds(str(nm))  # the same chip in nanometre user units
    (want,) = read_chip_pack(chip_pack(placed, tolerance_um=0.002))["groups"]
    for source in (oas, oas.read_bytes(), nm):
        (group,) = read_chip_pack(chip_pack(source, tolerance_um=0.002))["groups"]
        assert group["cell"] == want["cell"] == "L"
        assert np.allclose(group["placements"], want["placements"], atol=1e-6)
        assert np.allclose(group["layers"][0]["rings"], want["layers"][0]["rings"], atol=1e-6)

    lib = gdstk.Library()
    lib.new_cell("top").add(gdstk.rectangle((0, 0), (2, 1), layer=1), gdstk.Reference("ghost"))
    ghost = tmp_path / "ghost.gds"
    lib.write_gds(str(ghost))
    with pytest.warns(UserWarning, match="ghost"):
        head = read_chip_pack(chip_pack(ghost, tolerance_um=0.002))
    assert [l["key"] for l in head["layers"]] == ["1/0"] and head["groups"] == []

    with pytest.raises(ValueError) as error:
        chip_pack(placed, tolerance_um=0.002, cell="nope")
    assert {"nope", "L", "top"} <= set(re.findall(r"\w+", str(error.value)))

    two = two_tops_gds(tmp_path)
    assert read_chip_pack(chip_pack(two, tolerance_um=0.002))["top"] == load_gds_cell(two).name
