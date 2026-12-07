"""Regression tests for bugs identified during the v0.11.0b2 code review."""

from __future__ import annotations

import dataclasses

import pytest

from optodraw import Beam, CatalogLens, CatalogLensTube, CatalogNDFilter, Group, Laser, Mirror, MMI2x2, OpticalIOBank, Scene
from optodraw.catalog import describe_component
from optodraw.core.raytrace import _apply_grating_diffraction, _apply_thin_lens, trace_bundle
from optodraw.core.routing import Route, _backbone_crosses_boxes, _detour_around_boxes, route_bundle
from optodraw.core.transform import Vec3
from optodraw.publication import _maybe_rasterize_svg
import optodraw.publication as publication


def test_optical_io_bank_catalog_choices_all_instantiate():
    choices = describe_component("OpticalIOBank")["param_meta"]["coupler_kind"]["choices"]
    assert set(choices) == {"grating", "edge", "fiber"}
    for kind in choices:
        bank = OpticalIOBank(count=2, coupler_kind=kind)
        assert bank.coupler_kind == kind


def test_route_bundle_uses_distinct_staggered_lanes():
    left = MMI2x2(center=(0, 0))
    right = MMI2x2(center=(120, 60))
    routes = route_bundle(
        [(left, "o3"), (left, "o4")],
        [(right, "o1"), (right, "o2")],
        separation=6.0,
        sort_ports=True,
    )
    assert len(routes) == 2
    vertical_xs = []
    for route in routes:
        pts = route.resolve_points()
        xs = [round(a[0], 3) for a, b in zip(pts, pts[1:]) if abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) > 1.0]
        assert xs
        vertical_xs.append(xs[0])
    assert abs(vertical_xs[0] - vertical_xs[1]) == pytest.approx(6.0, abs=0.5)


def test_detour_around_boxes_handles_reversed_horizontal_and_vertical_routes():
    box = (40.0, -10.0, 60.0, 10.0)
    # Right-to-left horizontal route must not cross back through the box
    rl = _detour_around_boxes([Vec3(100.0, 0.0, 0.0), Vec3(0.0, 0.0, 0.0)], [box], margin=3.0)
    assert not _backbone_crosses_boxes(rl, [box], clear_of_ends=0.0)
    # Top-to-bottom vertical route must not cross back through the box
    vbox = (-10.0, 40.0, 10.0, 60.0)
    tb = _detour_around_boxes([Vec3(0.0, 100.0, 0.0), Vec3(0.0, 0.0, 0.0)], [vbox], margin=3.0)
    assert not _backbone_crosses_boxes(tb, [vbox], clear_of_ends=0.0)


def test_route_has_no_dataclass_field_on_class():
    assert not isinstance(getattr(Route, "points", None), dataclasses.Field)


def test_raytrace_angle_wrapping_and_bundle_start_z():
    from optodraw import Grating, Lens

    grating = Grating(center=(0, 0), angle=0, groove_density=600)
    ang0, kind0 = _apply_grating_diffraction(0.0, grating, wavelength_nm=633.0, diffraction_order=1)
    ang360, kind360 = _apply_grating_diffraction(360.0, grating, wavelength_nm=633.0, diffraction_order=1)
    assert kind0 == kind360 == "grating"
    assert ang0 == pytest.approx(ang360)

    lens = Lens(center=(0, 0), angle=0, focal_length=50.0)
    l0, _ = _apply_thin_lens(0.0, lens, Vec3(-10, 0, 0), Vec3(0, 0, 0))
    l360, _ = _apply_thin_lens(360.0, lens, Vec3(-10, 0, 0), Vec3(0, 0, 0))
    assert l0 == pytest.approx(l360)

    scene = Scene(title="z-bundle", width=100, height=60, platform="free_space")
    laser = scene.add(Laser(center=(-30, 0), z=12.0, wavelength=633))
    results = trace_bundle(scene, (laser, "out"), rays=3, width=2.0, mode="physical")
    assert results
    assert results[0].points[0].z == pytest.approx(12.0)


def test_scene_remove_prunes_links_inside_nested_groups():
    scene = Scene(title="nested", width=100, height=60, platform="free_space")
    grp = scene.add(Group(label="sub"))
    laser = grp.add(Laser(center=(-20, 0)))
    mirror = grp.add(Mirror(center=(20, 0)))
    beam = grp.add(Beam.through(laser, mirror))
    assert beam in grp.children
    scene.remove(mirror)
    assert beam not in grp.children


def test_html_exports_escape_script_close_tags():
    scene = Scene(title="escape", width=100, height=60, platform="free_space")
    scene.add(Laser(center=(-20, 0), label="bad </script><script>alert(1)</script>"))
    html_text = scene.render_interactive_html()
    assert "</script><script>alert(1)</script>" not in html_text


def test_vendor_parts_inherit_shared_to_dict():
    for part in (CatalogLens(), CatalogLensTube(), CatalogNDFilter(part="NDC-50C-4M-B")):
        data = part.to_dict()
        assert data["part"] == part.part


def test_publication_export_figure_in_all_and_resvg_raster(tmp_path):
    assert "export_figure" in publication.__all__
    svg_path = tmp_path / "sample.svg"
    png_path = tmp_path / "sample.png"
    svg_path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm" viewBox="0 0 20 10"><rect width="20" height="10" fill="red"/></svg>', encoding="utf-8")
    out, reason = _maybe_rasterize_svg(svg_path, png_path, dpi=96)
    assert reason is None
    assert out == png_path
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_editor_download_headers_handle_unicode_and_quotes():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from optodraw.app.server import create_app

    client = TestClient(create_app())
    client.post("/api/scene/new", json={"title": 'Setup λ=1550 µm "A"'})
    dl = client.get("/api/scene/download")
    assert dl.status_code == 200
    assert "filename*=UTF-8''" in dl.headers["content-disposition"]
    assert '"A"' not in dl.headers["content-disposition"]


def test_mcp_new_tools_filter_describe_check_and_export(tmp_path):
    import json

    from optodraw.mcp_server import dispatch_tool

    # Filtered component listing
    filtered = json.loads(dispatch_tool("optodraw_list_components", {"platform": "on_chip", "query": "mzi"}))
    assert filtered and all(item["platform"] == "on_chip" for item in filtered)
    assert any(item["type"] == "MZI" for item in filtered)

    # Describe component returns full parameter metadata and enum choices
    described = json.loads(dispatch_tool("optodraw_describe_component", {"name": "OpticalIOBank"}))
    assert set(described["param_meta"]["coupler_kind"]["choices"]) == {"grating", "edge", "fiber"}

    # Check figure catches unconnected ports on a chip
    chip_spec = {
        "title": "Unwired chip",
        "platform": "on_chip",
        "components": [{"type": "MMI1x2", "id": "mmi1", "center": [0, 0]}],
    }
    report = json.loads(dispatch_tool("optodraw_check_figure", {"spec": chip_spec}))
    assert report["ok"] is False
    assert report["figure_findings"]

    # Export figure writes calibrated SVG and PNG files
    bench_spec = {
        "title": "MCP Figure",
        "platform": "free_space",
        "components": [
            {"type": "Laser", "id": "l1", "center": [-30, 0]},
            {"type": "Mirror", "id": "m1", "center": [20, 0], "angle": 45},
        ],
    }
    stem = tmp_path / "fig1"
    exported = json.loads(
        dispatch_tool("optodraw_export_figure", {"spec": bench_spec, "output_path": str(stem), "formats": ["svg", "png"]})
    )
    assert (tmp_path / "fig1.svg").is_file()
    assert (tmp_path / "fig1.png").is_file()
    assert set(exported["paths"]) == {"svg", "png"}

    # Path safety still blocks writing outside allowed roots
    with pytest.raises(ValueError, match="outside the directories"):
        dispatch_tool("optodraw_export_figure", {"spec": bench_spec, "output_path": "/optodraw-denied/fig"})


def test_interactive_scene_preserves_ids_with_focusing_and_envelope_beams():
    from optodraw import FocusingBeam
    from optodraw.renderers.interactive_scene import _annotate_scene_data_with_ids
    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = Scene(title="complex-interactive", width=120, height=80, platform="free_space")
    laser = scene.add(Laser(center=(-30, 0), label="L1"))
    mirror = scene.add(Mirror(center=(30, 0), angle=45, label="M1"))
    scene.add(FocusingBeam(laser, mirror, width1=2.0, width2=0.5))
    scene.add(Beam((-30, 2), (30, 2), (30, -2), (-30, -2), envelope=True))

    annotated = _annotate_scene_data_with_ids(scene, ThreeJsRenderer(scene)._collect_scene_data())
    ids = [entry.get("id") for entry in annotated if entry.get("id")]
    assert len(ids) >= 2


def test_tikz_2d_parity_flips_tapers_segments_and_zorder():
    from optodraw import OpticalTable

    scene = Scene(title="tikz-parity", width=120, height=80, platform="free_space")
    laser = scene.add(Laser(center=(-30, 0), label="LaserTag"))
    laser.flip_horizontal = True
    mirror = scene.add(Mirror(center=(30, 0), angle=45, label="MirrorTag"))
    scene.add(Beam(laser, mirror, wavelength=532))
    scene.add(Route([(-20, -10), (20, -10)], width=1.0, width2=3.0, kind="waveguide"))
    # Add OpticalTable AFTER optics; TikZ must still emit it before the beam and laser
    scene.add(OpticalTable(center=(0, 0), width=100, height=60, label="TableTag"))

    tex = scene.render_tikz(include_library=False)
    body = tex.split("\\begin{tikzpicture}", 1)[1]
    assert "xscale=-1" in body
    assert "\\path[fill=" in body
    assert body.index("{TableTag}") < body.index("\\draw[line width=") < body.index("{LaserTag}")


def test_upload_streaming_rejects_oversized_payload(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import optodraw.app.api as api_mod
    from optodraw.app.server import create_app

    monkeypatch.setattr(api_mod, "_MAX_UPLOAD_BYTES", 16)
    client = TestClient(create_app())
    resp = client.post("/api/files", params={"filename": "big.bin"}, content=b"x" * 32)
    assert resp.status_code == 413
