"""The CAD model catalogue: the models build123d scripts export, read from the package's manifest."""

from __future__ import annotations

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
