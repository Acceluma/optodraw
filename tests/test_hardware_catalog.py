"""The CAD model catalogue: the models build123d scripts export, read from the package's manifest."""

from __future__ import annotations

import numpy as np
import pytest

from optodraw.hardware import catalog


def test_the_metric_hole_cell_is_a_25_mm_square_with_its_anchors():
    cell = catalog.models()["table_cell_m6_25"]
    x0, y0, z0, x1, y1, z1 = cell.bounds
    assert (round(x1 - x0, 2), round(y1 - y0, 2)) == (25.0, 25.0)
    assert {"top", "hole"} <= set(cell.anchors)
    assert cell.path("glb").exists() and cell.path("lod").exists()
    assert cell.triangles["lod"] < cell.triangles["glb"]


def test_the_model_assets_stay_under_5_mb():
    assert sum(p.stat().st_size for p in catalog.folder().iterdir()) <= 5 * 1024 * 1024


def test_the_glb_reader_gives_the_cells_bounds_and_triangles():
    from optodraw.hardware.glb import read_glb

    cell = catalog.models()["table_cell_m6_25"]
    mesh = read_glb(cell.path("lod"))
    assert len(mesh.faces) == cell.triangles["lod"] and len(mesh.face_colors) == len(mesh.faces)
    plan = [0, 1 if catalog.up() == "z" else 2]                 # the two axes across the table top
    per_mm = 0.001 if catalog.glb_units() == "m" else 1.0
    assert np.allclose(np.ptp(mesh.vertices, axis=0)[plan], [25.0 * per_mm] * 2, rtol=1e-4)


def test_a_file_that_is_not_a_glb_is_refused_by_name(tmp_path):
    from optodraw.hardware.glb import read_glb

    bad = tmp_path / "x.glb"
    bad.write_bytes(b"solid nothing")
    with pytest.raises(ValueError, match="x.glb.*not a GLB"):
        read_glb(bad)


def test_an_ascii_stl_gives_its_triangle(tmp_path):
    from optodraw.hardware.glb import read_stl

    stl = tmp_path / "t.stl"
    stl.write_text("solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 2 0\n"
                   "endloop\nendfacet\nendsolid t\n")
    mesh = read_stl(stl)
    assert mesh.faces.shape == (1, 3) and np.ptp(mesh.vertices, axis=0).tolist() == [1.0, 2.0, 0.0]
