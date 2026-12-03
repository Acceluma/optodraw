"""Tests for the optodraw editor backend (optional ``optodraw[gui]`` extra).

Guarded with ``importorskip`` so the suite stays green without FastAPI installed.
The handlers are thin adapters over registry/schema/renderers, so these tests
exercise the create -> edit -> move -> render -> round-trip loop end to end.
"""

from __future__ import annotations

import struct

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from optodraw.app.server import create_app  # noqa: E402


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    test_client = TestClient(app)
    # The session store is process-global; start each test from a clean scene.
    test_client.post("/api/scene/new", json={})
    return test_client


def test_describe_unknown_component_404(client: TestClient):
    assert client.get("/api/catalog/NoSuchThing").status_code == 404


def test_create_unknown_component_400(client: TestClient):
    assert client.post("/api/component", json={"name": "NotAComponent"}).status_code == 400


def test_update_unknown_component_404(client: TestClient):
    assert client.patch("/api/component/ghost", json={"params": {}}).status_code == 404


def test_load_preset_unknown_404(client: TestClient):
    assert client.post("/api/scene/preset", json={"name": "nope"}).status_code == 404


def test_load_preset_example_endpoint_alias(client: TestClient):
    # Back-compat: the deprecated /scene/example endpoint still seeds the scene.
    body = client.post("/api/scene/example", json={"name": "confocal_pl"}).json()
    assert len(body["spec"]["components"]) > 0


def test_load_invalid_spec_400(client: TestClient):
    bad = client.post("/api/scene", json={"spec": {"components": [{"type": "Nope"}]}})
    assert bad.status_code == 400


def test_render_svg_and_tikz(client: TestClient):
    client.post("/api/component", json={"name": "Lens"})
    svg = client.get("/api/render/svg").json()["svg"]
    assert svg.lstrip().startswith("<")
    tikz = client.get("/api/render/tikz").text
    assert "tikzpicture" in tikz or "begin" in tikz


# Sources auto-trace on placement (Optiverse-style live rays), so tests about
# MANUAL beams filter the traced-bundle entries out; trace tests keep chief rays.
def _manual_beams(spec):
    return [b for b in spec.get("beams", []) if not b.get("traced_from")]


def test_beam_requires_two_endpoints(client: TestClient):
    a = client.post("/api/component", json={"name": "Laser"}).json()["id"]
    assert client.post("/api/beam", json={"path": [a]}).status_code == 400


def test_update_and_delete_beam(client: TestClient):
    a = client.post("/api/component", json={"name": "Laser"}).json()["id"]
    b = client.post("/api/component", json={"name": "Camera"}).json()["id"]
    beam_id = client.post("/api/beam", json={"path": [a, b]}).json()["id"]
    # beams update through the same generic endpoint
    updated = client.patch(f"/api/component/{beam_id}", json={"params": {"wavelength": 405}}).json()
    entry = next(x for x in updated["spec"]["beams"] if x["id"] == beam_id)
    assert entry["wavelength"] == 405
    # and delete through the same generic endpoint
    after = client.delete(f"/api/component/{beam_id}").json()
    assert _manual_beams(after["spec"]) == []


def test_a_part_a_beam_goes_through_can_be_deleted(client: TestClient):
    a = client.post("/api/component", json={"name": "Laser"}).json()["id"]
    m = client.post("/api/component", json={"name": "Mirror"}).json()["id"]
    b = client.post("/api/component", json={"name": "Camera"}).json()["id"]
    beam_id = client.post("/api/beam", json={"path": [a, m, b]}).json()["id"]
    response = client.delete(f"/api/component/{m}")
    assert response.status_code == 200
    beam = next(x for x in response.json()["spec"]["beams"] if x["id"] == beam_id)
    assert [p if isinstance(p, str) else p[0] for p in beam["path"]] == [a, b]    # the beam skips the mirror
    # an end of the beam: fewer than two stops left, so the beam goes too
    after = client.delete(f"/api/component/{b}").json()
    assert _manual_beams(after["spec"]) == []


def test_preview_endpoint_renders_svg(client: TestClient):
    svg = client.get("/api/preview/Lens").json()["svg"]
    assert svg.lstrip().startswith("<")
    assert "<svg" in svg


def test_route_path_type_and_waypoints(client: TestClient):
    gc = client.post("/api/component", json={"name": "VerticalGratingCoupler", "params": {"center": [-40, 0]}}).json()["id"]
    pd = client.post("/api/component", json={"name": "OnChipPhotodetector", "params": {"center": [40, 20]}}).json()["id"]
    ports = client.get("/api/ports").json()["ports"]
    sp, dp = ports[gc][0]["name"], ports[pd][0]["name"]
    route = client.post(
        "/api/route",
        json={
            "src": [gc, sp], "dst": [pd, dp], "kind": "waveguide",
            "path_type": "manhattan", "smooth": True, "waypoints": [[0, -15]],
        },
    ).json()
    entry = route["spec"]["routes"][0]
    assert entry["path_type"] == "manhattan"
    assert entry["steps"] == [{"x": 0.0, "y": -15.0}]


def test_update_route_waypoints_reshapes(client: TestClient):
    gc = client.post("/api/component", json={"name": "VerticalGratingCoupler", "params": {"center": [-40, 0]}}).json()["id"]
    pd = client.post("/api/component", json={"name": "OnChipPhotodetector", "params": {"center": [40, 20]}}).json()["id"]
    ports = client.get("/api/ports").json()["ports"]
    sp, dp = ports[gc][0]["name"], ports[pd][0]["name"]
    rid = client.post("/api/route", json={"src": [gc, sp], "dst": [pd, dp], "kind": "waveguide", "path_type": "manhattan"}).json()["id"]
    # drag-to-reroute: pull the waveguide through a new interior waypoint
    res = client.patch(f"/api/route/{rid}", json={"waypoints": [[5, -25]]})
    assert res.status_code == 200
    entry = next(r for r in res.json()["spec"]["routes"] if r["id"] == rid)
    assert entry["steps"] == [{"x": 5.0, "y": -25.0}]


def test_update_route_unknown_404(client: TestClient):
    assert client.patch("/api/route/nope", json={"waypoints": [[0, 0]]}).status_code == 404


def test_threejs_editable_has_selection_bridge(client: TestClient):
    client.post("/api/component", json={"name": "Lens"})
    html = client.get("/api/render/threejs", params={"editable": "true"}).text
    assert "optodraw-select" in html  # the postMessage selection bridge
    assert "window.__odPickables" in html
    # default (export) render stays clean, no editor bridge
    assert "optodraw-select" not in client.get("/api/render/threejs").text


def test_gds_import_rejects_empty(client: TestClient):
    assert client.post("/api/gds/import", content=b"").status_code == 400


def test_model_import_adds_custom_model(client: TestClient):
    obj = b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
    res = client.post("/api/model/import", params={"filename": "tri.obj"}, content=obj)
    assert res.status_code == 200
    body = res.json()
    assert body["id"].startswith("custommodel_")
    entry = next(c for c in body["spec"]["components"] if c["id"] == body["id"])
    assert entry["type"] == "CustomModel"


def test_model_import_rejects_empty(client: TestClient):
    assert client.post("/api/model/import", content=b"").status_code == 400


def test_route_text_creates_colored_beams(client: TestClient):
    laser = client.post("/api/component", json={"name": "Laser", "params": {"center": [-40, 0]}}).json()["id"]
    mirror = client.post("/api/component", json={"name": "Mirror", "params": {"center": [0, 0], "angle": 45}}).json()["id"]
    # numeric prefix sets wavelength/color; unprefixed uses the default wavelength
    text = f"532: {laser}.out -> {mirror}.io"
    res = client.post("/api/route/text", json={"text": text, "wavelength": 780})
    assert res.status_code == 200
    body = res.json()
    assert body["created"] == 1
    assert body["errors"] == []
    beam = next(b for b in body["spec"]["beams"] if b.get("from_text"))
    assert beam["wavelength"] == 532

    # re-applying reconciles (replaces text links) and the default applies when unprefixed
    res2 = client.post("/api/route/text", json={"text": f"{laser}.out -> {mirror}.io", "wavelength": 780})
    beams = [b for b in res2.json()["spec"]["beams"] if b.get("from_text")]
    assert len(beams) == 1
    assert beams[0]["wavelength"] == 780


def test_route_text_reports_errors(client: TestClient):
    client.post("/api/component", json={"name": "Laser", "params": {"center": [-40, 0]}})
    body = client.post("/api/route/text", json={"text": "ghost.out -> nowhere.in"}).json()
    assert body["created"] == 0
    assert any("unknown component" in e for e in body["errors"])


def test_gds_layers_and_visibility_override(client: TestClient):
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    layers = client.get(f"/api/gds/{gid}/layers").json()["layers"]
    assert layers and all({"key", "name", "color", "visible"} <= set(ly) for ly in layers)
    # hide one layer via a layer_stack override and confirm it persists
    key = layers[0]["key"]
    client.patch(f"/api/component/{gid}", json={"params": {"layer_stack": {key: {"visible": False}}}})
    after = {ly["key"]: ly["visible"] for ly in client.get(f"/api/gds/{gid}/layers").json()["layers"]}
    assert after[key] is False


def test_gds_cross_section_renders(client: TestClient):
    pytest.importorskip("gdsfactory")             # its generic stack gives the layer heights
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    res = client.post(f"/api/gds/{gid}/cross_section", json={"label": "A-A'"})
    assert res.status_code == 200
    body = res.json()
    assert body["format"] == "svg"
    assert body["cross_section"].lstrip().startswith("<svg")
    assert body["top_view"].lstrip().startswith("<svg")
    assert len(body["bounds"]) == 4
    # default cut sits at the GDS center in x
    xmin, ymin, xmax, ymax = body["bounds"]
    assert body["cut"]["x"] == pytest.approx((xmin + xmax) / 2)

    # a ruler (arbitrary-angle) cut is accepted and also returns SVG
    yc = (ymin + ymax) / 2
    rres = client.post(
        f"/api/gds/{gid}/cross_section",
        json={"line": [xmin + 1, yc, xmax - 1, yc], "label": "R"},
    )
    assert rres.status_code == 200
    assert rres.json()["cross_section"].lstrip().startswith("<svg")


def _demo_gds(client: TestClient) -> str:
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    return client.post("/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()).json()["id"]


def test_gds_cross_section_slab_look_is_an_interactive_page(client: TestClient):
    pytest.importorskip("gdsfactory")             # its generic stack gives the layer heights
    gid = _demo_gds(client)
    body = client.post(f"/api/gds/{gid}/cross_section", json={"look": "slab"}).json()
    assert body["look"] == "slab" and body["format"] == "html"
    assert body["cross_section"].startswith("<!DOCTYPE html>") and "extruded_polygon" in body["cross_section"]
    assert body["top_view"].lstrip().startswith("<svg")


def test_gds_cross_section_sem_look_only_when_the_model_draws_it(client: TestClient):
    pytest.importorskip("gdsfactory")             # its generic stack gives the layer heights
    from optodraw.gds.xsection.model import CrossSection

    gid = _demo_gds(client)
    res = client.post(f"/api/gds/{gid}/cross_section", json={"look": "sem"})
    if hasattr(CrossSection, "png"):
        assert res.status_code == 200 and res.json()["cross_section"].startswith("data:image/png;base64,")
    else:
        assert res.status_code == 400 and "SEM" in res.json()["detail"]
    assert client.post(f"/api/gds/{gid}/cross_section", json={"look": "photo"}).status_code == 400


def _png_size(data_url: str) -> tuple[int, int]:
    import base64
    import io

    from PIL import Image

    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1]))).size


def test_gds_cross_section_top_look_shows_a_square_round_the_cut(client: TestClient):
    gid = _demo_gds(client)
    client.post(f"/api/gds/{gid}/stack", json={"name": "gdsfactory_generic"})
    first = client.post(f"/api/gds/{gid}/cross_section", json={"look": "top"}).json()
    xmin, ymin, xmax, ymax = first["bounds"]
    line = [xmin + 2.0, (ymin + ymax) / 2, xmin + 12.0, (ymin + ymax) / 2]     # a 10 um cut
    body = client.post(f"/api/gds/{gid}/cross_section",
                       json={"look": "top", "line": line, "width_px": 240, "tilt": 30, "stage": "chip"}).json()
    assert "top" in body["looks"] and body["look"] == "top" and body["format"] == "png"
    assert _png_size(body["cross_section"])[0] == 240
    x0, y0, x1, y1 = body["region"]
    assert (x1 - x0, y1 - y0) == (pytest.approx(10.0), pytest.approx(10.0))
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == (pytest.approx(xmin + 7.0), pytest.approx((ymin + ymax) / 2))
    assert "stroke-dasharray" in body["top_view"]                       # the square drawn on the layout


def test_gds_cross_section_top_look_reuses_its_cuts_when_only_the_tilt_changes(client: TestClient, monkeypatch):
    from optodraw.gds.xsection import top

    built = []
    original = top._build_maps
    monkeypatch.setattr(top, "_build_maps", lambda *a, **k: built.append(1) or original(*a, **k))
    gid = _demo_gds(client)
    for tilt in (0, 45):
        assert client.post(f"/api/gds/{gid}/cross_section",
                           json={"look": "top", "width_px": 200, "tilt": tilt}).status_code == 200
    assert len(built) == 1
    client.post(f"/api/gds/{gid}/cross_section", json={"look": "top", "width_px": 200, "rotation": 30})
    assert len(built) == 2                                              # a turn cuts again


def test_lyp_does_not_inject_fake_z(client: TestClient):
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    lyp = (
        b'<?xml version="1.0"?><layer-properties>'
        b"<properties><name>WG</name><source>1/0@1</source><fill-color>#ff0000</fill-color></properties>"
        b"</layer-properties>"
    )
    body = client.post(f"/api/gds/{gid}/technology", params={"filename": "x.lyp"}, content=lyp).json()
    entry = next(c for c in body["spec"]["components"] if c["id"] == gid)
    ov = entry["layer_stack"]["1/0"]
    assert ov.get("color") == "#ff0000"  # colors apply
    assert "zmin" not in ov and "thickness" not in ov and "z_offset" not in ov  # no fake z


def test_reset_gds_layers_clears_overrides(client: TestClient):
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    client.post(f"/api/gds/{gid}/stack", json={"name": "gdsfactory_generic"})
    body = client.post(f"/api/gds/{gid}/reset_layers").json()
    entry = next(c for c in body["spec"]["components"] if c["id"] == gid)
    assert entry.get("layer_stack", {}) == {}


def test_gds_attach_technology_rejects_empty(client: TestClient):
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    assert client.post(f"/api/gds/{gid}/technology", content=b"").status_code == 400


def test_export_glb_is_valid_binary_gltf(client: TestClient):
    pytest.importorskip("gdsfactory")             # its generic stack gives the layer heights
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    client.post("/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes())
    res = client.get("/api/export/glb")
    assert res.status_code == 200
    body = res.content
    assert body[:4] == b"glTF"  # binary glTF magic (Blender-importable)
    assert struct.unpack_from("<I", body, 4)[0] == 2  # glTF version 2


def test_export_glb_empty_scene_400(client: TestClient):
    assert client.get("/api/export/glb").status_code == 400


def test_pdks_lists_generic(client: TestClient):
    """Every PDK on offer comes from gdsfactory, including the generic one — so
    the list is empty without it, and that is the honest answer, not a bug."""

    ids = {p["id"] for p in client.get("/api/pdks").json()["pdks"]}
    try:
        import gdsfactory  # noqa: F401
    except ImportError:
        assert ids == set()
        return
    assert "generic" in ids  # others appear when their package is installed


def test_apply_pdk_to_gds(client: TestClient):
    import pathlib

    pytest.importorskip("gdsfactory")
    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    res = client.post(f"/api/gds/{gid}/pdk", json={"name": "generic"})
    assert res.status_code == 200
    assert res.json()["applied"] > 0


def test_stack_template_downloads(client: TestClient):
    res = client.get("/api/stacks/template")
    assert res.status_code == 200
    assert "layers:" in res.text


def test_apply_unknown_stack_404(client: TestClient):
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    assert client.post(f"/api/gds/{gid}/stack", json={"name": "nope"}).status_code == 404


def test_apply_unknown_pdk_400(client: TestClient):
    import pathlib

    gds = pathlib.Path("examples/assets/demo_mask.gds")
    if not gds.exists():
        pytest.skip("sample GDS not present")
    gid = client.post(
        "/api/gds/import", params={"filename": "demo_mask.gds"}, content=gds.read_bytes()
    ).json()["id"]
    assert client.post(f"/api/gds/{gid}/pdk", json={"name": "definitely_not_a_pdk"}).status_code == 400


def test_gds_layers_unknown_404(client: TestClient):
    assert client.get("/api/gds/nope/layers").status_code == 404


def test_export_blender_script(client: TestClient):
    txt = client.get("/api/export/blender", params={"glb": "scene.glb"}).text
    assert "import bpy" in txt
    assert "'scene.glb'" in txt  # references the GLB by bare name
    assert "/optodraw_scene" not in txt  # absolute server path was rewritten out


def test_trace_bad_source_400(client: TestClient):
    assert client.post("/api/trace", json={"source_id": "nope"}).status_code == 400


def test_auth_dependency_gates_api():
    # The hosted-deployment seam: an injected auth dependency guards every /api route.
    from fastapi import HTTPException

    def deny():
        raise HTTPException(status_code=401, detail="unauthorized")

    guarded = TestClient(create_app(auth_dependency=deny))
    assert guarded.get("/api/health").status_code == 401
    # static front-end is still served (only /api is gated)
    assert guarded.get("/").status_code == 200


def test_simulate_options_and_run_for_ring(client: TestClient):
    rid = client.post("/api/component", json={"name": "MicroringResonator", "params": {"center": [0, 0]}}).json()["id"]
    opts = client.get(f"/api/simulate/{rid}/options").json()
    assert "resonance" in opts["kinds"]
    res = client.post(f"/api/simulate/{rid}", json={"kind": "resonance", "params": {"bias_voltage_v": 1.0}}).json()
    assert res["plot_svg"].lstrip().startswith(("<?xml", "<svg"))
    assert "Q" in res["data"]
    assert any(c["name"] == "bias_voltage_v" for c in res["controls"])


def test_simulate_mzm_transfer(client: TestClient):
    mid = client.post("/api/component", json={"name": "MZM", "params": {"center": [0, 0]}}).json()["id"]
    res = client.post(f"/api/simulate/{mid}", json={"kind": "mzm_transfer", "params": {"Vpi": 3.0}}).json()
    assert res["kind"] == "mzm_transfer"
    assert res["plot_svg"].lstrip().startswith(("<?xml", "<svg"))


def test_simulate_unknown_component_404(client: TestClient):
    assert client.get("/api/simulate/nope/options").status_code == 404


def test_simulate_polarization_over_chain(client: TestClient):
    # /simulate/polarization must NOT be shadowed by /simulate/{id}.
    client.post("/api/scene/preset", json={"name": "qwp_circular_lab"})
    res = client.post("/api/simulate/polarization", json={"params": {"input": "H"}}).json()
    assert res["kind"] == "polarization"
    assert res["plot_svg"].lstrip().startswith(("<?xml", "<svg"))
    assert res["data"]["stages"] >= 3


def test_generators_list_and_generate(client: TestClient):
    gens = client.get("/api/generators").json()["generators"]
    names = {g["name"] for g in gens}
    assert {"mzm_mesh", "ring_filter", "detector_readout_chain"}.issubset(names)
    res = client.post("/api/generate", json={"name": "mzm_mesh", "params": {"modes": 3, "layers": 2}}).json()
    types = {c["type"] for c in res["spec"]["components"]}
    # a real interferometric mesh interleaves MZMs with directional couplers
    assert "MZM" in types and "DirectionalCoupler" in types
    assert "data-component-id" in res["svg"]


def test_generate_unknown_404(client: TestClient):
    assert client.post("/api/generate", json={"name": "nope", "params": {}}).status_code == 404


def test_animation_recipes_and_gif(client: TestClient):
    rid = client.post("/api/component", json={"name": "MicroringResonator", "params": {"center": [0, 0]}}).json()["id"]
    recipes = client.get(f"/api/animation/{rid}/recipes").json()["recipes"]
    assert any(r["name"] == "resonance_scan" for r in recipes)
    res = client.post(f"/api/animation/{rid}/gif", json={"recipe": "resonance_scan", "params": {"steps": 3, "fps": 6}})
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/gif"
    assert res.content[:6] == b"GIF89a"


def test_animation_bad_recipe_400(client: TestClient):
    rid = client.post("/api/component", json={"name": "MicroringResonator", "params": {"center": [0, 0]}}).json()["id"]
    assert client.post(f"/api/animation/{rid}/gif", json={"recipe": "nope"}).status_code == 400


def test_animation_flow_gif_shows_motion(client: TestClient):
    client.post("/api/scene/preset", json={"name": "ring_resonator_chip"})
    res = client.post("/api/animation/flow", json={"params": {"steps": 6, "fps": 8}})
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/gif"
    assert res.content[:6] == b"GIF89a"


def test_animation_flow_empty_scene_400(client: TestClient):
    client.post("/api/scene/new", json={"title": "Empty"})
    assert client.post("/api/animation/flow", json={"params": {}}).status_code == 400


def test_validate_returns_structured_checks(client: TestClient):
    client.post("/api/scene/preset", json={"name": "qwp_circular_lab"})
    checks = client.post("/api/validate").json()["checks"]
    assert isinstance(checks, list)
    # the free-space polarization lab flags the laser's missing polarization support
    assert any(c["kind"] == "polarization" for c in checks)


def test_validate_flags_a_component_that_falls_off_the_page(client: TestClient):
    """The export frame is what a figure gets cropped to, and a part outside it
    is simply missing from the PNG, the SVG and the TikZ — silently."""

    client.post("/api/scene/new", json={"width": 200, "height": 120})
    client.post("/api/component", json={"name": "Laser", "params": {"center": [0, 0]}})
    client.post("/api/component", json={"name": "Lens", "params": {"center": [140, 0], "label": "Far lens"}})

    flagged = [c for c in client.post("/api/validate").json()["checks"] if c["kind"] == "frame"]
    assert flagged and "Far lens" in flagged[0]["message"]

    # bring it back inside and the check goes quiet
    lens = next(c["id"] for c in client.get("/api/scene").json()["components"] if c["type"] == "Lens")
    client.post(f"/api/component/{lens}/move", json={"center": [60, 0]})
    assert not [c for c in client.post("/api/validate").json()["checks"] if c["kind"] == "frame"]


def test_validate_flags_a_dichroic_with_no_cutoff(client: TestClient):
    """``dichroic=True`` alone does nothing to a ray: without an edge wavelength
    the tracer has no rule to apply and splits the beam 50/50, which looks like a
    working dichroic in the drawing and is not one."""

    client.post("/api/component", json={
        "name": "BeamSplitter",
        "params": {"center": [0, 0], "angle": 45, "dichroic": True, "label": "Dichroic"},
    })
    checks = client.post("/api/validate").json()["checks"]
    flagged = [c for c in checks if c["kind"] == "dichroic"]
    assert flagged and "Dichroic" in flagged[0]["message"]

    # give it an edge and the check goes quiet
    splitter = next(c["id"] for c in client.get("/api/scene").json()["components"] if c["type"] == "BeamSplitter")
    client.patch(f"/api/component/{splitter}", json={"params": {"cutoff_wavelength": 550}})
    assert not [c for c in client.post("/api/validate").json()["checks"] if c["kind"] == "dichroic"]


def test_validate_flags_a_detector_that_receives_no_light(client: TestClient):
    """The most useful free-space check there is: the rays are traced, so the
    checker can say whether the light actually lands on the detector."""

    laser = client.post("/api/component", json={"name": "Laser", "params": {"center": [-60, 0]}}).json()["id"]
    # a mirror square-on sends the beam straight back — the detector stays dark
    client.post("/api/component", json={"name": "Mirror", "params": {"center": [-20, 0], "angle": 0}})
    client.post("/api/component", json={"name": "Photodiode", "params": {"center": [20, 0], "angle": 180}})
    client.post("/api/trace", json={"source_id": laser})

    dark = client.post("/api/validate").json()["checks"]
    hit = [c for c in dark if c["kind"] == "illumination"]
    assert hit and "Photodiode" in hit[0]["message"]

    # turn the mirror out of the way and the same check goes quiet
    mirror = next(c["id"] for c in client.get("/api/scene").json()["components"] if c["type"] == "Mirror")
    client.post(f"/api/component/{mirror}/move", json={"center": [-20, 60]})
    lit = client.post("/api/validate").json()["checks"]
    assert not [c for c in lit if c["kind"] == "illumination"]


def test_validate_on_chip_grating_coupler(client: TestClient):
    client.post("/api/scene/preset", json={"name": "ring_resonator_chip"})
    # the stock coupler pitch phase-matches at 1550 — a healthy preset must NOT
    # be flagged (the old free-space grating equation called every pitch evanescent)
    checks = client.post("/api/validate").json()["checks"]
    assert not any(c["kind"] == "coupler" for c in checks)

    # a genuinely inconsistent declared coupling angle IS flagged, with its id
    spec = client.get("/api/scene").json()
    gc_id = next(c["id"] for c in spec["components"] if c["type"] == "VerticalGratingCoupler")
    client.patch(f"/api/component/{gc_id}", json={"params": {"coupling_angle_deg": 90.0}})
    checks = client.post("/api/validate").json()["checks"]
    flagged = [c for c in checks if c["kind"] == "coupler"]
    assert flagged and flagged[0]["component_id"] == gc_id


def test_free_route_from_points(client: TestClient):
    # port-less components are wired with free polyline routes
    res = client.post("/api/route", json={"points": [[0, 0], [40, 0], [40, 30]], "kind": "electrical"})
    assert res.status_code == 200
    rid = res.json()["id"]
    spec = client.get("/api/scene").json()
    entry = next(e for e in spec["routes"] if e["id"] == rid)
    assert entry["points"] == [[0, 0], [40, 0], [40, 30]]
    assert "from" not in entry
    # neither ports nor points is a 400, not a crash
    assert client.post("/api/route", json={"kind": "waveguide"}).status_code == 400


def test_publication_templates_and_figure_zip(client: TestClient):
    client.post("/api/scene/preset", json={"name": "ring_resonator_chip"})
    info = client.get("/api/publication/templates").json()
    assert "single_figure" in info["templates"]
    assert info["presets"]
    res = client.post("/api/export/figure", json={"template": "single_figure", "formats": ["svg", "json"], "caption": "Fig 1"})
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    assert res.content[:2] == b"PK"


class TestRouteWidthsAndTapers:
    """Port widths are DRAWN widths (routes visually mate with the drawing) and
    mismatched ports taper automatically: width at the start, width2 at the end."""


    def test_matched_ports_stay_uniform(self):
        from optodraw import Scene
        from optodraw.registry import component_registry

        registry = component_registry()
        scene = Scene()
        a = scene.add(registry["MicroringResonator"].cls(center=(-30, 0)))
        b = scene.add(registry["RacetrackResonator"].cls(center=(40, 0)))
        route = scene.route((a, "o2"), (b, "o1"), kind="waveguide")
        assert route.width == pytest.approx(1.2)                         # rings draw the common 1.2 width
        assert route.width2 is None


class TestOnChipBaseDetection:


    def test_platform_meta_forces_chip_mode(self, client: TestClient):
        client.post("/api/component", json={"name": "MicroringResonator", "params": {"center": [0, 0]}})
        client.post("/api/component", json={"name": "Laser", "params": {"center": [-60, 0]}})
        client.patch("/api/scene/meta", json={"platform": "on_chip"})
        html = client.get("/api/render/threejs").text
        assert "const IS_ONCHIP = true" in html


class TestArrangeLayout:
    """Grid / line placement — the layout helpers, reachable from the editor."""

    def _seed(self, client: TestClient, count: int = 4) -> list[str]:
        return [
            client.post("/api/component", json={"name": "Lens", "params": {"center": [i * 3.0, i * 7.0]}}).json()["id"]
            for i in range(count)
        ]

    def test_arrange_grid_lays_components_out_in_rows(self, client: TestClient):
        self._seed(client)
        response = client.post("/api/scene/arrange", json={"strategy": "grid", "columns": 2, "spacing": 30})
        assert response.status_code == 200
        centers = [c["center"] for c in response.json()["spec"]["components"]]
        xs = sorted({round(c[0], 3) for c in centers})
        ys = sorted({round(c[1], 3) for c in centers})
        assert len(xs) == 2 and len(ys) == 2  # 4 components -> a 2x2 grid
        assert round(xs[1] - xs[0], 3) == 30.0
        assert round(ys[1] - ys[0], 3) == 30.0

    def test_arrange_line_only_touches_the_given_ids(self, client: TestClient):
        ids = self._seed(client)
        before = {c["id"]: list(c["center"]) for c in client.get("/api/scene").json()["components"]}
        response = client.post("/api/scene/arrange", json={"ids": ids[:2], "strategy": "line", "spacing": 12})
        after = {c["id"]: c["center"] for c in response.json()["spec"]["components"]}
        assert after[ids[2]] == before[ids[2]]  # untouched
        assert after[ids[3]] == before[ids[3]]
        assert after[ids[0]][1] == after[ids[1]][1]  # the two named ones share a row

    def test_arrange_needs_two_components(self, client: TestClient):
        self._seed(client, count=1)
        assert client.post("/api/scene/arrange", json={"strategy": "grid"}).status_code == 400


# -- Group and Ungroup ------------------------------------------------------------------------------------------- #

_BENCH_PARTS = ("laser", "lens", "mirror", "detector")


def _bench_to_group() -> dict:
    """A made-up bench: a laser, a lens and a lifted fold mirror to group, and a detector beside them; a beam from the
    laser to the lens, one from the lens off the mirror into the detector, and a cable from the detector to the laser."""

    from optodraw import Beam, Laser, Lens, Mirror, Photodiode, Scene

    scene = Scene(title="bench", width=200, height=120, platform="free_space")
    laser = scene.add(Laser(center=(-50, 0), label="laser"))
    lens = scene.add(Lens(center=(-20, 0), focal_length=40, label="lens"))
    mirror = scene.add(Mirror(center=(20, 0), angle=45, z=4, label="mirror"))
    detector = scene.add(Photodiode(center=(20, 40), angle=-90, label="detector"))
    scene.add(Beam((laser, "out"), (lens, "in")))
    scene.add(Beam((lens, "out"), (mirror, "io"), (detector, "in")))
    scene.route((detector, "e1"), (laser, "e1"), kind="electrical")
    return scene.to_spec()


def _places(spec: dict) -> dict[str, float]:
    """Where each part of the bench is in the scene, as numbers by name: the 16 entries of its world transform, and
    each port's centre and the way it faces (cosine and sine, so that 270 and -90 degrees agree)."""

    import copy
    import math

    from optodraw.schema import scene_from_spec

    numbers: dict[str, float] = {}
    for node in scene_from_spec(copy.deepcopy(spec)).walk():
        if node._id not in _BENCH_PARTS:
            continue
        for index, value in enumerate(node.world_transform.to_matrix_4x4().ravel()):
            numbers[f"{node._id} {index}"] = float(value)
        for name, port in node.world_ports().items():
            way = math.radians(port.orientation_deg)
            for axis, value in zip("xyzcs", (*port.center.as_tuple(), math.cos(way), math.sin(way))):
                numbers[f"{node._id}.{name} {axis}"] = float(value)
    return numbers


def test_group_and_ungroup_keep_every_part_and_link_in_place(client: TestClient):
    """Group puts three parts into one group and Ungroup gives them back: each part and each port stays where it is in
    the scene, and the beams and routes stay. Ungroup is checked on a group that was turned, lifted and tilted. A
    group that holds a link does not ungroup, and a new group stands at the middle of the parts inside a nested group.
    The browser test checks that Undo gives the scene from before."""

    import copy

    from optodraw.core.transform import Vec3
    from optodraw.layout import estimate_component_bounds
    from optodraw.schema import scene_from_spec

    # mutant: in EditorSession.group keep each part's centre as it was: the parts jump by the group's centre
    # mutant: in EditorSession.ungroup write node.transform, not node.world_transform: the parts lose the group's turn
    assert client.post("/api/scene", json={"spec": _bench_to_group()}).status_code == 200
    flat = client.get("/api/scene").json()
    reply = client.post("/api/group", json={"ids": ["mirror", "laser", "lens"]})
    assert reply.status_code == 200
    group_id, grouped = reply.json()["id"], reply.json()["spec"]
    group = next(entry for entry in grouped["components"] if entry["id"] == group_id)
    assert group["type"] == "Group" and [child["id"] for child in group["children"]] == ["laser", "lens", "mirror"]
    assert [entry["id"] for entry in grouped["components"]] == [group_id, "detector"]    # in the place of the first
    assert (grouped["beams"], grouped["routes"]) == (flat["beams"], flat["routes"])
    assert _places(grouped) == pytest.approx(_places(flat), abs=1e-6)

    turn = {"angle": 90, "z": 5, "rotation_y": 15}
    assert client.patch(f"/api/component/{group_id}", json={"params": turn}).status_code == 200
    turned = client.get("/api/scene").json()
    assert _places(turned) != pytest.approx(_places(grouped), abs=1e-6)                  # the parts went with it
    reply = client.post("/api/ungroup", json={"id": group_id})
    assert reply.status_code == 200 and reply.json()["ids"] == ["laser", "lens", "mirror"]
    back = reply.json()["spec"]
    assert [entry["id"] for entry in back["components"]] == ["laser", "lens", "mirror", "detector"]
    assert (back["beams"], back["routes"]) == (flat["beams"], flat["routes"])
    assert _places(back) == pytest.approx(_places(turned), abs=1e-6)

    # mutant: in EditorSession.ungroup drop the test of a link or a mark child: the route goes to the top, unseen
    held = {"title": "held", "width": 200, "height": 120, "components": [
        {"type": "Group", "id": "ring", "center": [50, 0], "angle": 90, "children": [
            {"type": "Laser", "id": "source", "center": [0, 0]},
            {"type": "WaveguideRoute", "id": "bus", "points": [[0, 0], [30, 0], [30, 20]]}]}]}
    assert client.post("/api/scene", json={"spec": held}).status_code == 200
    kept = client.get("/api/scene").json()
    assert client.post("/api/ungroup", json={"id": "ring"}).status_code == 400
    assert client.get("/api/scene").json() == kept                                      # the session keeps its scene

    # mutant: in EditorSession.group take estimate_component_bounds of every entry: the nested group's default box,
    # not its lenses, sets the centre
    nested = {"title": "nested", "width": 200, "height": 120, "components": [
        {"type": "Group", "id": "pair", "center": [0, 30], "angle": 0, "children": [
            {"type": "Lens", "id": "near", "center": [-20, 0], "focal_length": 40},
            {"type": "Lens", "id": "far", "center": [20, 0], "focal_length": 40}]},
        {"type": "Laser", "id": "source", "center": [-60, 0]}]}
    xs, ys = [], []
    for node in scene_from_spec(copy.deepcopy(nested)).walk():
        if node._id in ("near", "far", "source"):
            x0, y0, x1, y1 = estimate_component_bounds(node)
            for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
                corner = node.world_transform.apply_to_point(Vec3(x, y, 0.0))
                xs.append(float(corner.x))
                ys.append(float(corner.y))
    assert client.post("/api/scene", json={"spec": nested}).status_code == 200
    reply = client.post("/api/group", json={"ids": ["pair", "source"]})
    assert reply.status_code == 200
    outer = next(entry for entry in reply.json()["spec"]["components"] if entry["id"] == reply.json()["id"])
    assert outer["center"] == pytest.approx([(min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0], abs=1e-3)


def test_a_beam_to_a_part_in_a_group_follows_the_group_in_the_drawn_scene(client: TestClient):
    """The editor keeps a drawn scene and builds only what changed. A beam names the laser, which is inside the group
    that moved: it starts at the laser's new place."""

    from optodraw import Beam, Laser, Mirror, Scene
    from optodraw.app.api import _session

    scene = Scene(title="bench", width=200, height=120, platform="free_space")
    laser = scene.add(Laser(center=(-50, 0), label="laser"))
    scene.add(Mirror(center=(-20, 30), label="mirror"))
    fold = scene.add(Mirror(center=(40, 0), angle=45, label="fold"))
    scene.add(Beam((laser, "out"), (fold, "io")))
    assert client.post("/api/scene", json={"spec": scene.to_spec()}).status_code == 200
    reply = client.post("/api/group", json={"ids": ["laser", "mirror"]}).json()
    group = next(entry for entry in reply["spec"]["components"] if entry["id"] == reply["id"])

    def start() -> tuple[float, ...]:
        beam = next(node for node in _session().scene().root.children if node.component_type == "Beam")
        return tuple(beam.resolve_points()[0])

    before = start()
    moved = [group["center"][0], group["center"][1] + 25.0]
    assert client.post(f"/api/component/{reply['id']}/move", json={"center": moved, "angle": 0}).status_code == 200
    assert start() == pytest.approx((before[0], before[1] + 25.0, before[2]))


def test_the_editor_finds_a_part_inside_a_group(client: TestClient):
    """The paths that name a part by its id find a part inside a group: a text link to it applies, and applies again;
    a traced ray from it takes an edit; the 1D view saves its place. Ungroup of a group whose parts have labels and no
    ids gives each part its label as its id, so that a beam that names them by label still loads."""

    # mutant: in EditorSession._resolve_component_ref read the top-level list: "unknown component 'laser'"
    # mutant: in EditorSession._update_traced_beam read the top-level list: the colour edit answers 404
    # mutant: in save_one_d_layout read the top-level list: the laser's 1D place is not saved
    # mutant: in EditorSession.ungroup give the parts no id before the check: the beam names L1, which is gone
    import copy

    from optodraw import Laser, Lens, Mirror, Scene
    from optodraw.schema import scene_from_spec

    scene = Scene(title="bench", width=200, height=120, platform="free_space")
    scene.add(Laser(center=(-50, 0), label="laser"))
    scene.add(Lens(center=(-20, 0), focal_length=40, label="lens"))
    scene.add(Mirror(center=(40, 0), angle=45, label="mirror"))
    assert client.post("/api/scene", json={"spec": scene.to_spec()}).status_code == 200
    assert client.post("/api/group", json={"ids": ["laser", "lens"]}).status_code == 200

    text = {"text": "laser.out -> mirror.io", "wavelength": 633}
    for _ in range(2):                                      # an Apply replaces every text link: the link stays
        reply = client.post("/api/route/text", json=text)
        assert reply.status_code == 200 and reply.json()["errors"] == []
        links = [beam["path"] for beam in reply.json()["spec"]["beams"] if beam.get("from_text")]
        assert links == [[["laser", "out"], ["mirror", "io"]]]

    assert client.post("/api/trace", json={"source_id": "laser"}).status_code == 200
    ray = next(beam for beam in client.get("/api/scene").json()["beams"] if beam.get("traced_from") == "laser")
    assert client.patch(f"/api/component/{ray['id']}", json={"params": {"color": "#00ff00"}}).status_code == 200
    group = next(entry for entry in client.get("/api/scene").json()["components"] if entry.get("type") == "Group")
    assert next(child for child in group["children"] if child["id"] == "laser")["beam_color"] == "#00ff00"

    assert client.put("/api/scene/1d/layout", json={"laser": [10.0, 20.0], "mirror": [50.0, 20.0]}).status_code == 200
    assert client.get("/api/scene").json()["metadata"]["one_d_layout"]["laser"] == [10.0, 20.0]

    labelled = {"title": "labels", "width": 200, "height": 120, "components": [
        {"type": "Group", "label": "pair", "center": [10, 5], "angle": 90, "children": [
            {"type": "Laser", "label": "L1", "center": [0, 0]},
            {"type": "Lens", "label": "F1", "center": [20, 0], "focal_length": 10}]}],
        "beams": [{"type": "Beam", "path": [["L1", "out"], ["F1", "in"]]}]}
    assert client.post("/api/scene", json={"spec": labelled}).status_code == 200
    group_id = client.get("/api/scene").json()["components"][0]["id"]
    reply = client.post("/api/ungroup", json={"id": group_id})
    assert reply.status_code == 200 and reply.json()["ids"] == ["L1", "F1"]
    scene_from_spec(copy.deepcopy(reply.json()["spec"]))   # it loads: the beam finds L1 and F1 by their ids


# -- Save as part, My parts --------------------------------------------------------------------------------------- #

def _own_library(monkeypatch, folder) -> None:
    """Point the editor at a workspace folder of its own: a new editor, with an empty My parts."""

    from optodraw.app import api
    from optodraw.app.session import SessionStore
    from optodraw.app.workspaces import WorkspaceStore

    monkeypatch.setattr(api, "_store", SessionStore(WorkspaceStore(folder)))


def _drawn(spec: dict) -> list[list[float]]:
    """Where the scene of ``spec`` draws its links: each beam's stops and each route's points, as numbers, sorted."""

    import copy

    from optodraw.core.component import LINK_TYPES
    from optodraw.schema import scene_from_spec

    drawn = []
    for node in scene_from_spec(copy.deepcopy(spec)).root.children:
        if node.component_type in ("Beam", "FocusingBeam"):
            drawn.append([float(v) for point in node.resolve_points() for v in point])
        elif node.component_type in LINK_TYPES:
            drawn.append([float(v) for point in node.points for v in point.as_tuple()])
    return sorted(drawn, key=lambda numbers: [round(v, 3) for v in numbers])


def test_save_as_part_turns_the_group_into_a_use_and_keeps_the_outer_links(client: TestClient, tmp_path,
                                                                           monkeypatch):
    """Save as part on a turned, lifted group: My parts keeps the assembly, and a use of it takes the group's place
    with the group's id, place and turns, and the assembly's name as its label. The beams and the cable between parts
    inside go into the definition, a beam with a stop between two of them and the cable with two waypoints too, and
    each beam and route is drawn where it was, point by point; the cable inside moves with the use. The cable outside
    names the port the request shows; the beam to the detector ends on two ports the request left out, which the use
    shows all the same; a beam that names the laser by its bare id names it on the use, and a delete of the use takes
    that beam too. The 1D place of the laser follows it. GET /api/parts lists the assembly and a new scene adds it.
    Undo (the page sends the scene from before) gives the group back; a save of a changed part under a name My parts
    holds, and a save of the group stood on its edge, are refused with no change."""

    # mutant: in EditorSession.save_as_part do not show the ports that outer links end on: the beam to the detector
    # ends on lens.out, which the use does not show, and the save answers 400
    # mutant: in _into_frame give the link back as it is: the stop between the lens and the mirror is drawn turned 30
    # degrees about the group's centre
    # mutant: in EditorSession.save_as_part set the new scene before keep: the refused save leaves a use in the scene
    # mutant: in _in_frame leave a route's steps as they are: the cable inside keeps its waypoints when the use moves
    # mutant: in EditorSession.save_as_part leave metadata.one_d_layout as it is: the laser's place stays at "laser"
    # mutant: in EditorSession.delete count only a whole id as removed: the beam on "<use id>/laser" stays, and the
    # scene after the delete does not load
    # mutant: in _into_frame drop the test of the plan matrix: the save of the group on its edge answers 200
    import copy

    import numpy as np

    from optodraw.schema import scene_from_spec

    _own_library(monkeypatch, tmp_path)
    bench = _bench_to_group()
    bench["components"].append({"type": "Photodiode", "id": "monitor", "center": [-50.0, 25.0]})
    bench["routes"].append({"id": "sense", "from": ["monitor", "e1"], "to": ["laser", "e1"], "kind": "electrical",
                            "steps": [{"x": -60.0, "y": 12.0}, {"x": -40.0, "y": 12.0}]})
    bench["beams"] += [{"type": "Beam", "path": [["lens", "out"], [0.0, 10.0], ["mirror", "io"]], "wavelength": 532},
                       {"type": "Beam", "id": "direct", "path": ["laser", "detector"]}]    # bare ids, as Beam(a, b)
    assert client.post("/api/scene", json={"spec": bench}).status_code == 200
    group_id = client.post("/api/group", json={"ids": ["laser", "lens", "mirror", "monitor"]}).json()["id"]
    assert client.patch(f"/api/component/{group_id}", json={"params": {"angle": 30, "z": 5}}).status_code == 200
    assert client.put("/api/scene/1d/layout", json={"laser": [10.0, 20.0], "detector": [60.0, 20.0]}).status_code == 200
    grouped = client.get("/api/scene").json()
    group = next(entry for entry in grouped["components"] if entry["id"] == group_id)

    reply = client.post("/api/parts/assembly", json={"id": group_id, "name": "bench",
                                                     "ports": {"cable": ["laser", "e1"]}})
    assert reply.status_code == 200, reply.text
    saved, digest = reply.json()["spec"], reply.json()["part"]["definition_hash"]
    assert [entry["id"] for entry in saved["components"]] == [group_id, "detector"]
    assert saved["components"][0] == {"type": "Assembly", "id": group_id, "assembly": digest, "label": "bench",
                                      "center": group["center"], "angle": 30, "z": 5}
    record = saved["assemblies"][digest]
    assert record["name"] == "bench" and record["spec"]["components"] == group["children"]
    assert record["ports"] == {"cable": ["laser", "e1"], "lens.out": ["lens", "out"], "mirror.io": ["mirror", "io"]}
    # laser to lens; lens off the mirror to the detector; the stop; the laser to the detector by bare ids
    first, through, stopped, direct = grouped["beams"]
    assert [beam["id"] for beam in record["spec"]["beams"]] == [first["id"], stopped["id"]]
    on_use = [[group_id, "lens.out"], [group_id, "mirror.io"], ["detector", "in"]]
    assert saved["beams"] == [{**through, "path": on_use}, {**direct, "path": [f"{group_id}/laser", "detector"]}]
    cable, sense = grouped["routes"]
    assert saved["routes"] == [{**cable, "to": [group_id, "cable"]}]
    assert [route["id"] for route in record["spec"]["routes"]] == [sense["id"]]
    assert saved["metadata"]["one_d_layout"] == {f"{group_id}/laser": [10.0, 20.0], "detector": [60.0, 20.0]}
    before, after = _drawn(grouped), _drawn(saved)
    assert len(after) == len(before) == 6
    for was, now in zip(before, after):
        assert now == pytest.approx(was, abs=1e-6)

    def drawn_sense(spec: dict) -> np.ndarray:         # the points of the cable inside, where the scene draws them
        node = next(node for node in scene_from_spec(copy.deepcopy(spec)).root.children
                    if node._id == f"{group_id}/{sense['id']}")
        return np.array([point.as_tuple() for point in node.points])

    moved = client.post(f"/api/component/{group_id}/move", json={"center": [group["center"][0] + 30.0,
                                                                            group["center"][1]]})
    assert moved.status_code == 200, moved.text
    assert drawn_sense(moved.json()["spec"]) == pytest.approx(drawn_sense(saved) + [30.0, 0.0, 0.0], abs=1e-6)
    assert client.delete(f"/api/component/{group_id}").status_code == 200
    scene_from_spec(copy.deepcopy(client.get("/api/scene").json()))      # it loads: the beam on the laser went too

    listed = client.get("/api/parts").json()["parts"]["assembly:bench"]
    assert (listed["kind"], listed["name"], listed["definition_hash"]) == ("assembly", "bench", digest)
    assert listed["ports"] == ["cable", "lens.out", "mirror.io"]

    assert client.post("/api/scene", json={"spec": grouped}).status_code == 200      # Undo
    assert client.get("/api/scene").json() == grouped
    refused = client.post("/api/parts/assembly", json={"id": group_id, "name": "bench", "ports": {}})
    assert refused.status_code == 400 and "already registered" in refused.json()["detail"]
    assert client.get("/api/scene").json() == grouped

    # stood on its edge, the group has no plan: the stop between the lens and the mirror has no place in the part
    assert client.patch(f"/api/component/{group_id}", json={"params": {"rotation_x": 90}}).status_code == 200
    upright = client.get("/api/scene").json()
    refused = client.post("/api/parts/assembly", json={"id": group_id, "name": "upright", "ports": {}})
    assert refused.status_code == 400 and "edge" in refused.json()["detail"]
    assert client.get("/api/scene").json() == upright

    assert client.post("/api/scene/new", json={}).status_code == 200
    added = client.post("/api/component", json={"name": "assembly:bench"})
    assert added.status_code == 200, added.text
    use = next(entry for entry in added.json()["spec"]["components"] if entry["id"] == added.json()["id"])
    assert (use["type"], use["assembly"]) == ("Assembly", digest)
    assert added.json()["spec"]["assemblies"] == {digest: record}


def test_save_as_part_keeps_the_light_of_a_laser_inside(client: TestClient, tmp_path, monkeypatch):
    """A laser traced before its group is saved as a part shines on from the use: the same number of rays, each
    traced from the laser by its new id "<use id>/laser", and they stay when the next edit traces them again."""

    # mutant: in EditorSession.save_as_part leave traced_from as it is: the trace after the save finds no part
    # "laser", and the light goes off
    # mutant: in EditorSession._refresh_traces take the ids from the spec's entries again: "<use id>/laser" is in none
    # of them, and the light goes off
    _own_library(monkeypatch, tmp_path)
    assert client.post("/api/scene", json={"spec": _bench_to_group()}).status_code == 200
    assert client.post("/api/trace", json={"source_id": "laser"}).status_code == 200
    group_id = client.post("/api/group", json={"ids": ["laser", "lens", "mirror"]}).json()["id"]
    rays = [beam for beam in client.get("/api/scene").json()["beams"] if beam.get("traced_from")]
    reply = client.post("/api/parts/assembly", json={"id": group_id, "name": "source", "ports": {}})
    assert reply.status_code == 200, reply.text
    traced = [beam for beam in reply.json()["spec"]["beams"] if beam.get("traced_from")]
    assert len(traced) == len(rays) > 0
    assert {beam["traced_from"] for beam in traced} == {f"{group_id}/laser"}
    moved = client.post("/api/component/detector/move", json={"center": [25.0, 40.0]})
    assert moved.status_code == 200, moved.text
    assert {beam["traced_from"] for beam in moved.json()["spec"]["beams"] if beam.get("traced_from")} == {
        f"{group_id}/laser"}
    # the laser is inside the part now: an edit of its ray says so, and a 1D place of it is kept under its new id
    ray = next(beam for beam in moved.json()["spec"]["beams"] if beam.get("traced_from"))
    refused = client.patch(f"/api/component/{ray['id']}", json={"params": {"wavelength": 532}})
    assert refused.status_code == 400 and "source" in refused.json()["detail"]
    placed = client.put("/api/scene/1d/layout", json={f"{group_id}/laser": [10, 20], "detector": [50, 20]})
    assert placed.json()["positions"] == {f"{group_id}/laser": [10.0, 20.0], "detector": [50.0, 20.0]}


def test_the_editor_keeps_and_sets_an_item(client: TestClient, tmp_path, monkeypatch):
    """A lab item sent with a key optodraw does not keep is stored as its clean record; the size and the ports of an
    Equipment box sent as text, as the inspector sends them, set the box and are stored as lists; Save as part of a
    group with an item gives a use with that item."""

    # mutant: in EditorSession.update store params["item"] as it came: the scene keeps "shelf" and the spaces
    # mutant: in EditorSession.update store size_mm as it came: the spec keeps the text
    # mutant: in EditorSession.save_as_part leave "item" out of the keys of the use: the use has no item
    from optodraw import Equipment, Mirror, Scene
    from optodraw.app.api import _session

    _own_library(monkeypatch, tmp_path)
    scene = Scene(title="bench", width=200, height=120, platform="free_space")
    scene.add(Mirror(center=(-40, 0), label="mirror"))
    scene.add(Equipment(center=(40, 0), size_mm=(50, 50, 20), label="box"))
    scene.add(Mirror(center=(-40, 40), label="m1"))
    scene.add(Mirror(center=(0, 40), label="m2"))
    assert client.post("/api/scene", json={"spec": scene.to_spec()}).status_code == 200

    sent = {"item": {"code": " OPT-1 ", "name": "Mirror 1in", "shelf": "B2"}}
    assert client.patch("/api/component/mirror", json={"params": sent}).status_code == 200
    mirror = next(entry for entry in client.get("/api/scene").json()["components"] if entry["id"] == "mirror")
    assert mirror["item"] == {"code": "OPT-1", "name": "Mirror 1in"}

    reply = client.patch("/api/component/box", json={"params": {"size_mm": "200, 160, 60",
                                                                "ports": "in:fiber; dc:Electrical"}})
    assert reply.status_code == 200, reply.text
    box = next(node for node in _session().scene().root.children if node._id == "box")
    assert (box.size_mm, list(box.ports())) == ((200.0, 160.0, 60.0), ["in", "dc"])
    # the spec keeps them as lists, not as the texts sent
    # mutant: in EditorSession.update store an Equipment's ports as they came: the spec keeps the text
    stored = next(entry for entry in client.get("/api/scene").json()["components"] if entry["id"] == "box")
    assert (stored["size_mm"], stored["ports"]) == ([200.0, 160.0, 60.0], ["in:fiber", "dc:electrical"])

    group_id = client.post("/api/group", json={"ids": ["m1", "m2"]}).json()["id"]
    assert client.patch(f"/api/component/{group_id}", json={"params": {"item": {"code": "RACK-1"}}}).status_code == 200
    reply = client.post("/api/parts/assembly", json={"id": group_id, "name": "pair", "ports": {}})
    assert reply.status_code == 200, reply.text
    use = next(entry for entry in reply.json()["spec"]["components"] if entry["id"] == group_id)
    assert (use["type"], use["item"]) == ("Assembly", {"code": "RACK-1"})


# -- The editor's item list ------------------------------------------------------------------------------------------ #

_ITEMS = [
    {"code": "OPT-1", "name": "Mirror 1in", "manufacturer": "Acme", "model_number": "AM-1", "kind": "Mirror"},
    {"code": "OPT-2", "name": "Splitter 1x2", "manufacturer": "Acme", "model_number": "AS-12",
     "kind": "Fiber Splitter"},
    {"code": "A/1 x", "name": "Amplifier", "manufacturer": "Acme", "model_number": "AE-1", "kind": "EDFA"},
    {"code": "OPT-3", "name": "Laser 1550", "manufacturer": "Acme", "model_number": "AL-1550", "kind": "Laser"},
]


def _item_list(monkeypatch, folder) -> str:
    """Write ``_ITEMS`` as a JSON list in ``folder`` and make it the editor's item list; the editor has a workspace
    folder of its own there. Returns the list's path."""

    import json

    path = folder / "items.json"
    path.write_text(json.dumps(_ITEMS), encoding="utf-8")
    monkeypatch.setenv("OPTODRAW_INVENTORY", str(path))
    _own_library(monkeypatch, folder / "workspaces")
    return str(path)


def test_the_editor_lists_the_items_and_marks_the_placed_ones(client: TestClient, tmp_path, monkeypatch):
    """GET /api/inventory gives the items of the editor's list in list order, each with the type of its part, the
    link of the link setting (the code percent-encoded) and the part that holds it; q finds by every word. A part
    added with a row of the answer as its item keeps the clean record, and its row is marked, also when the part is
    in a group. The checks name the part that needs an item and has none. A link setting that is no http(s) link
    gives no link and a warning. A Refresh of a list that is now broken keeps the last good list beside the error. The
    inspector's size text is stored as a list, and an empty one removes the size."""

    # mutant: in EditorSession.add_component keep params["item"] as it came: the spec keeps "part", "placed" and "shelf"
    # mutant: in the list answer look at the top of the scene only: the mirror in the group is not marked
    # mutant: in run_checks leave out the item checks: the lens with no item is not named
    # mutant: in _answer take any link setting: the items get an ftp link
    # mutant: in _load forget the last good list on a failed read: the Refresh answer has no items
    # mutant: in EditorSession.update store size_mm as it came: the spec keeps the text, and then ""
    from optodraw.app.api import _session
    from optodraw.inventory import Item

    source = _item_list(monkeypatch, tmp_path)
    monkeypatch.setenv("OPTODRAW_INVENTORY_LINK", "https://example.org/item/{code}")
    listed = client.get("/api/inventory")
    assert listed.status_code == 200, listed.text
    answer = listed.json()
    assert (answer["configured"], answer["source"], answer["error"], answer["warnings"]) == (True, source, None, [])
    assert [(row["code"], row["part"], row["placed"]) for row in answer["items"]] == [
        ("OPT-1", "Mirror", None), ("OPT-2", "FiberCoupler", None), ("A/1 x", "FiberAmplifier", None),
        ("OPT-3", "Laser", None)]
    mirror = Item.from_dict(_ITEMS[0])
    row = answer["items"][0]
    assert row == {**mirror.to_dict(), "part": "Mirror", "placed": None, "link": "https://example.org/item/OPT-1"}
    assert answer["items"][2]["link"] == "https://example.org/item/A%2F1%20x"
    found = client.get("/api/inventory", params={"q": "acme 1x2"}).json()["items"]
    assert [item["code"] for item in found] == ["OPT-2"]

    added = client.post("/api/component", json={"name": row["part"], "params": {"item": {**row, "shelf": "B2"}}})
    assert added.status_code == 200, added.text
    mirror_id = added.json()["id"]
    entry = next(entry for entry in added.json()["spec"]["components"] if entry["id"] == mirror_id)
    assert entry["item"] == mirror.to_dict()
    assert next(node for node in _session().scene().walk() if node._id == mirror_id).item == mirror
    lens_id = client.post("/api/component", json={"name": "Lens"}).json()["id"]
    assert client.post("/api/group", json={"ids": [mirror_id, lens_id]}).status_code == 200
    placed = {item["code"]: item["placed"] for item in client.get("/api/inventory").json()["items"]}
    assert placed == {"OPT-1": mirror_id, "OPT-2": None, "A/1 x": None, "OPT-3": None}

    checks = [check for check in client.post("/api/validate").json()["checks"] if check["kind"] == "item"]
    assert checks == [{"kind": "item", "level": "warning", "message": f"part {lens_id} (Lens) has no item"}]

    # the model map gives every unit of a model its part: the laser's model is a box
    # mutant: in _load read the list with no model map: the laser's part is a Laser
    import json

    models = tmp_path / "models.json"
    models.write_text(json.dumps({"AL-1550": {"part": "Equipment", "size_mm": [110, 160, 60]}}), encoding="utf-8")
    monkeypatch.setenv("OPTODRAW_INVENTORY_MODELS", str(models))
    assert [row["part"] for row in client.get("/api/inventory").json()["items"]][3] == "Equipment"

    # a link setting with another scheme: no item gets a link, and the answer says why once
    monkeypatch.setenv("OPTODRAW_INVENTORY_LINK", "ftp://example.org/item/{code}")
    answer = client.get("/api/inventory").json()
    assert not any("link" in row for row in answer["items"])
    assert len(answer["warnings"]) == 1 and "OPTODRAW_INVENTORY_LINK" in answer["warnings"][0]

    # the list breaks after a good read: a Refresh keeps the items of the last good list and gives the error
    (tmp_path / "items.json").write_text("[{", encoding="utf-8")
    refreshed = client.post("/api/inventory/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert [row["code"] for row in refreshed.json()["items"]] == [row["code"] for row in _ITEMS]
    assert refreshed.json()["error"].startswith(f"could not read {source}: ")

    # the inspector's size text is stored as the list of three numbers, and an empty field removes the size
    scope = client.post("/api/component", json={"name": "Oscilloscope"}).json()["id"]

    def size_of(params: dict) -> object:
        reply = client.patch(f"/api/component/{scope}", json={"params": params})
        assert reply.status_code == 200, reply.text
        entry = next(entry for entry in reply.json()["spec"]["components"] if entry["id"] == scope)
        return entry.get("size_mm", "none")

    assert size_of({"size_mm": "200, 160, 60"}) == [200.0, 160.0, 60.0]
    assert size_of({"size_mm": ""}) == "none"


def test_the_list_answer_gives_at_most_limit_rows_and_the_total(client: TestClient, tmp_path, monkeypatch):
    """GET /api/inventory gives the first ``limit`` items that the search finds, in list order, with ``total``, the
    number it finds; a limit over 1000 is refused. With a model map set the answer says so (``models``)."""

    # mutant: in _answer give every item the search finds: limit=2 gives five rows
    # mutant: in _answer count the rows it gives: total is 2
    # mutant: in _answer leave out models: the answer with a map set has no "models"
    import json

    items = [*_ITEMS, {"code": "OPT-5", "name": "Lens 50mm", "manufacturer": "Acme", "model_number": "AL-50"}]
    path = tmp_path / "five.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    monkeypatch.setenv("OPTODRAW_INVENTORY", str(path))
    _own_library(monkeypatch, tmp_path / "workspaces")

    answer = client.get("/api/inventory", params={"limit": 2}).json()
    assert ([row["code"] for row in answer["items"]], answer["total"]) == (["OPT-1", "OPT-2"], 5)
    assert "models" not in answer
    found = client.get("/api/inventory", params={"q": "opt", "limit": 2}).json()
    assert ([row["code"] for row in found["items"]], found["total"]) == (["OPT-1", "OPT-2"], 4)
    assert client.get("/api/inventory", params={"limit": 1001}).status_code == 422

    models = tmp_path / "models.json"
    models.write_text(json.dumps({"AM-1": {"part": "Mirror"}}), encoding="utf-8")
    monkeypatch.setenv("OPTODRAW_INVENTORY_MODELS", str(models))
    answer = client.get("/api/inventory").json()
    assert (answer["error"], answer["models"], answer["total"], len(answer["items"])) == (None, True, 5, 5)


def test_adding_codes_puts_each_item_once(client: TestClient, tmp_path, monkeypatch):
    """POST /api/inventory/add puts the part of each new item on shelves on the table, in one edit, apart from every
    part of the scene, a part in a group too: a code given twice counts once, a code that a part in a group holds is
    placed already, and a code the list does not have is unknown. A new part's id is its code made safe and free in
    the scene. The same codes again add nothing. On a turned table the parts stand on the table as it is drawn. With
    an assembly open, an item on the page is placed: the list marks it, and Add items does not add it again. With no
    table, sized instruments added together stand apart."""

    # mutant: in EditorSession.held_items read the top of the open scene only: OPT-1 in the group is added again
    # mutant: in EditorSession.add_items give safe_id no taken ids: the laser's id is "OPT-3", the lens's id
    # mutant: in EditorSession.add_items take the boxes of the top of the scene only: a new part stands on the mirror
    # in the group
    # mutant: in EditorSession.add_items lay out along the table's length in x: the parts leave the turned table
    # mutant: in EditorSession.held_items leave out the outer levels: OPT-1 of the page is added in the assembly
    # mutant: in EditorSession.add_items put each part at a fixed step with no table: the two instruments overlap
    import itertools
    import json

    from optodraw import Assembly, Group, Lens, Mirror, OpticalTable, Scene
    from optodraw.app.api import _session

    def apart(boxes: list) -> bool:
        return all(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
                   for a, b in itertools.combinations(boxes, 2))

    def on(table: tuple, boxes: list) -> bool:
        x0, y0, x1, y1 = table
        return all(x0 <= b[0] and b[2] <= x1 and y0 <= b[1] and b[3] <= y1 for b in boxes)

    _item_list(monkeypatch, tmp_path)
    scene = Scene(title="bench")
    scene.add(OpticalTable(center=(20, 10), length=600, width=400, label="bench"))
    scene.add(Lens(center=(-100, 120), label="OPT-3"))           # its id is the safe id of an item it does not hold
    # a mirror in a group at the table's top left, where the first new part would stand
    scene.add(Group(label="pair")).add(Mirror(center=(-262, 195), label="held", item={"code": "OPT-1"}))
    assert client.post("/api/scene", json={"spec": scene.to_spec()}).status_code == 200

    codes = ["OPT-2", "A/1 x", "OPT-1", "NOPE-9", "OPT-2", "OPT-3"]
    reply = client.post("/api/inventory/add", json={"codes": codes[:-1]})
    assert reply.status_code == 200, reply.text
    first = reply.json()
    assert (first["added"], first["unknown"], first["placed"]) == (["OPT-2", "A_1_x"], ["NOPE-9"], ["OPT-1"])
    # a second Add items stands its part in a free place, not on the parts of the first
    answer = client.post("/api/inventory/add", json={"codes": ["OPT-3"]}).json()
    assert answer["added"] == ["OPT-3_1"]
    answer["added"] = [*first["added"], *answer["added"]]
    entries = {entry["id"]: entry for entry in answer["spec"]["components"]}
    assert [(entries[part_id]["type"], entries[part_id]["item"]["code"]) for part_id in answer["added"]] == [
        ("FiberCoupler", "OPT-2"), ("FiberAmplifier", "A/1 x"), ("Laser", "OPT-3")]
    built = {node._id: node for node in _session().scene().walk() if node._id}
    assert on(built["bench"].drawn_box(), [built[part_id].drawn_box() for part_id in answer["added"]])
    parts = [node for node in _session().scene().walk() if node.component_type not in ("OpticalTable", "Group")]
    assert len(parts) == 5 and apart([node.drawn_box() for node in parts])     # the lens and the grouped mirror too
    # each new part has its first port over a hole of the bench (5 past each ten here), as Scene.from_items puts it
    # mutant: in EditorSession.add_items give shelves no anchors: the ports stand between the holes
    firsts = [next(iter(built[part_id].world_ports().values())).center for part_id in answer["added"]]
    assert all(abs(at.x % 10 - 5) < 1e-6 and abs(at.y % 10 - 5) < 1e-6 for at in firsts)

    before = client.get("/api/scene").json()
    again = client.post("/api/inventory/add", json={"codes": codes}).json()
    assert (again["added"], again["unknown"], again["placed"]) == ([], ["NOPE-9"], ["OPT-2", "A/1 x", "OPT-1", "OPT-3"])
    assert client.get("/api/scene").json() == before

    # a table turned by 90 degrees: the parts stand on the table as it is drawn
    turned = Scene(title="turned")
    turned.add(OpticalTable(center=(300, 100), angle=90, length=600, width=200, label="bench"))
    assert client.post("/api/scene", json={"spec": turned.to_spec()}).status_code == 200
    added = client.post("/api/inventory/add", json={"codes": ["OPT-1", "OPT-2", "A/1 x", "OPT-3"]}).json()["added"]
    built = {node._id: node for node in _session().scene().walk() if node._id}
    assert len(added) == 4 and on(built["bench"].drawn_box(), [built[part_id].drawn_box() for part_id in added])

    # with an assembly open, an item on the page is placed: the list marks it, and Add items does not add it again
    rack = Scene(title="rack")
    rack.add(Lens(center=(0, 0), label="lens"))
    page = Scene(title="page")
    page.add(Assembly(rack, name="rack", center=(100, 0)))
    page.add(Mirror(center=(-100, 0), label="m1", item={"code": "OPT-1"}))
    assert client.post("/api/scene", json={"spec": page.to_spec()}).status_code == 200
    use = next(entry["id"] for entry in client.get("/api/scene").json()["components"] if entry["type"] == "Assembly")
    assert client.post("/api/scene/inset/open", json={"id": use}).status_code == 200
    marks = {row["code"]: row["placed"] for row in client.get("/api/inventory").json()["items"]}
    assert (marks["OPT-1"], marks["OPT-2"]) == (True, None)
    inside = client.post("/api/inventory/add", json={"codes": ["OPT-1"]}).json()
    assert (inside["added"], inside["placed"]) == ([], ["OPT-1"])

    # with no table, the shelves start at the editor's default place: two sized instruments added together stand apart
    instruments = tmp_path / "instruments.json"
    instruments.write_text(json.dumps([{"code": "OSA-1", "kind": "Optical Spectrum Analyzer"},
                                       {"code": "SC-1", "kind": "Oscilloscope"}]), encoding="utf-8")
    monkeypatch.setenv("OPTODRAW_INVENTORY", str(instruments))
    assert client.post("/api/scene/new", json={}).status_code == 200
    alone = client.post("/api/inventory/add", json={"codes": ["OSA-1", "SC-1"]}).json()["added"]
    built = {node._id: node for node in _session().scene().walk() if node._id}
    assert alone == ["OSA-1", "SC-1"] and apart([built[part_id].drawn_box() for part_id in alone])


def test_an_item_list_that_does_not_answer_leaves_the_editor_working(client: TestClient, tmp_path, monkeypatch):
    """Review Focus 3: a list URL that does not answer (a local port that nothing listens on) gives the list answer
    one error, with status 200 and no items, also after Refresh; a part goes in, the catalogue and the checks answer,
    and Add items says why it adds nothing."""

    # mutant: in _load let the InventoryError through: GET /api/inventory answers 500
    import socket

    monkeypatch.setenv("no_proxy", "*")                     # no proxy of the machine is asked: the request stays here
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}/items.json"
    monkeypatch.setenv("OPTODRAW_INVENTORY", url)
    _own_library(monkeypatch, tmp_path)
    for reply in (client.get("/api/inventory"), client.post("/api/inventory/refresh")):
        assert reply.status_code == 200, reply.text
        answer = reply.json()
        assert answer.pop("error").startswith(f"could not read {url}: ")
        assert answer == {"configured": True, "source": url, "items": [], "warnings": []}
    assert client.post("/api/component", json={"name": "Mirror"}).status_code == 200
    assert client.get("/api/catalog").status_code == 200
    assert client.post("/api/validate").status_code == 200
    refused = client.post("/api/inventory/add", json={"codes": ["OPT-1"]})
    assert refused.status_code == 400 and refused.json()["detail"].startswith(f"could not read {url}: ")


def test_no_setting_no_inventory(client: TestClient, tmp_path, monkeypatch):
    """The catalogue is the same with a list read and with none. With no item list set the editor reads none, and a
    list read before the setting went is not used: the list answer says there is no list, the checks are those of the
    scene alone, and Add items says what to set."""

    # mutant: in _load read the list with an empty setting: the test's Inventory.load fails
    # mutant: in loaded_inventory leave out the test of the settings: the checks name the mirror with no item
    from optodraw.app import validation
    from optodraw.app.api import _session
    from optodraw.inventory import Inventory

    _item_list(monkeypatch, tmp_path)
    catalog = client.get("/api/catalog").json()
    assert client.get("/api/inventory").json()["configured"] is True
    assert client.get("/api/catalog").json() == catalog
    assert client.get("/api/render/svg").json()["inventory"] is True     # the page asks for the list only then

    for name in ("OPTODRAW_INVENTORY", "OPTODRAW_INVENTORY_MODELS", "OPTODRAW_INVENTORY_LINK"):
        monkeypatch.delenv(name, raising=False)

    def no_read(*args, **kwargs):
        raise AssertionError("the editor read an item list with no list set")

    monkeypatch.setattr(Inventory, "load", no_read)
    none = {"configured": False, "source": "", "error": None, "items": []}
    assert "inventory" not in client.get("/api/render/svg").json()       # no list set: the page asks nothing new
    assert client.get("/api/inventory").json() == none
    assert client.post("/api/inventory/refresh").json() == none
    assert client.post("/api/component", json={"name": "Mirror"}).status_code == 200
    assert client.post("/api/validate").json()["checks"] == validation.run_checks(_session().scene())
    assert client.get("/api/catalog").json() == catalog
    refused = client.post("/api/inventory/add", json={"codes": ["OPT-1"]})
    assert refused.status_code == 400 and "OPTODRAW_INVENTORY" in refused.json()["detail"]


_TAP_SVG = ('<svg viewBox="-10 -5 20 10"><rect x="-10" y="-5" width="20" height="10"/>'
            '<circle id="port:in" cx="-10" cy="0" data-orientation="180"/><circle id="port:out" cx="10" cy="0"/></svg>')


def test_an_assembly_goes_to_another_editor_as_one_file(client: TestClient, tmp_path, monkeypatch):
    """An assembly that holds a user part leaves one editor as one file and loads in another editor whose library is
    empty: the user part travels inside it, and does not join that library. The download keeps a name in any script.
    The import builds the assembly first: a file that does not load, or a malformed one, is refused, and My parts
    does not keep it."""

    # mutant: in EditorSession.save_as_part leave out the part_definitions of the user parts inside: the file names a
    # user part that the second editor does not have
    # mutant: in import_part drop the Assembly(definition) build: the broken file is kept, and My parts lists it
    # mutant: in Assembly._build catch no AttributeError: the record whose components are a string answers 500
    # mutant: in export_part leave out filename*: a name in another script downloads as "__ bench.odassembly"
    import json

    from optodraw.parts import UserPart
    from optodraw.schema import scene_from_spec

    _own_library(monkeypatch, tmp_path / "one")
    assert client.post("/api/parts", json={"name": "user:demo/Tap", "svg": _TAP_SVG}).status_code == 200
    tap = client.post("/api/component", json={"name": "user:demo/Tap", "params": {"center": [-30, 0]}}).json()["id"]
    lens = client.post("/api/component", json={"name": "Lens", "params": {"center": [10, 0]}}).json()["id"]
    group_id = client.post("/api/group", json={"ids": [tap, lens]}).json()["id"]
    reply = client.post("/api/parts/assembly", json={"id": group_id, "name": "tap bench",
                                                     "ports": {"out": [tap, "out"]}})
    assert reply.status_code == 200, reply.text
    digest = reply.json()["part"]["definition_hash"]
    record = reply.json()["spec"]["assemblies"][digest]
    exported = client.get("/api/parts/export", params={"name": "assembly:tap bench"})
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == ('attachment; filename="tap bench.odassembly"; '
                                                       "filename*=UTF-8''tap%20bench.odassembly")
    assert exported.json() == record
    renamed = client.post("/api/parts/import", content=json.dumps({**record, "name": "光学 bench"}).encode())
    assert renamed.status_code == 200, renamed.text
    header = client.get("/api/parts/export", params={"name": "assembly:光学 bench"}).headers["content-disposition"]
    assert "filename*=UTF-8''%E5%85%89%E5%AD%A6%20bench.odassembly" in header       # the whole name, in UTF-8

    _own_library(monkeypatch, tmp_path / "two")
    assert client.get("/api/parts").json()["parts"] == {}
    imported = client.post("/api/parts/import", content=exported.content)
    assert imported.status_code == 200, imported.text
    assert (imported.json()["kind"], imported.json()["definition_hash"]) == ("assembly", digest)
    added = client.post("/api/component", json={"name": "assembly:tap bench"})
    assert added.status_code == 200, added.text
    assert sum(isinstance(node, UserPart) for node in scene_from_spec(added.json()["spec"]).walk()) == 1

    broken = {**record, "name": "broken", "spec": {**record["spec"], "components": [
        *record["spec"]["components"], {"type": "FutureMount", "id": "mount", "center": [0, 0]}]}}
    refused = client.post("/api/parts/import", content=json.dumps(broken).encode())
    assert refused.status_code == 400
    assert "'broken'" in refused.json()["detail"] and "FutureMount" in refused.json()["detail"]
    malformed = {**record, "name": "malformed", "spec": {"components": "x"}}
    refused = client.post("/api/parts/import", content=json.dumps(malformed).encode())
    assert refused.status_code == 400 and "'malformed'" in refused.json()["detail"]
    assert list(client.get("/api/parts").json()["parts"]) == ["assembly:tap bench"]

    from optodraw.app import parts                      # a file over the size My parts reads is refused, not kept

    _own_library(monkeypatch, tmp_path / "three")
    monkeypatch.setattr(parts, "_MAX_ASSEMBLY", 200)
    too_large = client.post("/api/parts/import", content=exported.content)
    assert too_large.status_code == 400 and "tap bench" in too_large.json()["detail"]
    assert client.get("/api/parts").json()["parts"] == {}


# -- Open and Back on an assembly ---------------------------------------------------------------------------------- #

def _bench_as_part(client: TestClient) -> str:
    """The bench with its laser, lens and mirror saved as the part "bench"; returns the id of the use. The use shows
    the ports that the links outside end on: lens.out and mirror.io (the beam to the detector), laser.e1 (the cable)."""

    assert client.post("/api/scene", json={"spec": _bench_to_group()}).status_code == 200
    group_id = client.post("/api/group", json={"ids": ["laser", "lens", "mirror"]}).json()["id"]
    reply = client.post("/api/parts/assembly", json={"id": group_id, "name": "bench", "ports": {}})
    assert reply.status_code == 200, reply.text
    return group_id


def _entry(spec: dict, item_id: str) -> dict:
    return next(entry for entry in spec["components"] if entry.get("id") == item_id)


def _in_my_parts(client: TestClient, name: str) -> str:
    """The digest of the assembly ``name`` in My parts."""

    return client.get("/api/parts").json()["parts"][f"assembly:{name}"]["definition_hash"]


def test_an_edit_inside_an_assembly_reaches_every_use(client: TestClient, tmp_path, monkeypatch):
    """Open on a use edits its assembly's scene, in the outer scene's size, with the assembly's name in the path bar;
    Back with no change changes nothing. An edit (a new focal length, a new part) reaches every use: each takes the
    new digest and keeps its id, place, turns and label, the scene's table holds only the new definition, the shown
    ports stay, the new part shows its free ports, and My parts takes the new version. With update_library false My
    parts keeps its version, the scene holds the newer one, and the palette's add places the scene's version; the
    shown ports of a part that went go with it. The nested levels are in
    test_an_assembly_inside_another_keeps_one_version_in_the_scene."""

    # mutant: in _with_edit give the new digest to the opened use only: the other use names the old digest, which the
    # table no longer holds, and Back answers 400
    # mutant: in _with_edit keep the old definition in the table: the table holds two digests
    # mutant: in edited take the whole scene, its title and size too: the definition keeps a title
    # mutant: in edited leave out the ports of a part new in the edit: the photodiode shows no port
    # mutant: in EditorSession.close_inset save to My parts with update_library false too: My parts takes the newer one
    # mutant: in EditorSession.add_component take the version in My parts: the new use names that digest, and the
    # table holds two
    # mutant: in EditorSession.open_inset open every entry as an inset: "only an inset opens" (400)
    import copy

    from optodraw.schema import scene_from_spec

    _own_library(monkeypatch, tmp_path)
    first = _bench_as_part(client)
    second = client.post("/api/component", json={"name": "assembly:bench", "params": {"center": [0.0, -40.0]}})
    assert second.status_code == 200, second.text
    second = second.json()["id"]
    turned = {"angle": 90, "z": 3, "rotation_y": 10, "label": "spare"}
    assert client.patch(f"/api/component/{second}", json={"params": turned}).status_code == 200
    before = client.get("/api/scene").json()
    old = _entry(before, first)["assembly"]
    assert _entry(before, second)["assembly"] == old and _in_my_parts(client, "bench") == old

    opened = client.post("/api/scene/inset/open", json={"id": first})
    assert opened.status_code == 200, opened.text
    assert opened.json()["path"] == [{"name": "Page"}, {"id": first, "name": "bench", "kind": "assembly"}]
    inside = opened.json()["spec"]
    assert (inside["title"], inside["width"], inside["height"]) == ("bench", before["width"], before["height"])
    assert [entry["id"] for entry in inside["components"]] == ["laser", "lens", "mirror"]
    back = client.post("/api/scene/inset/close", json={"depth": 0})
    assert back.status_code == 200 and back.json()["path"] == [{"name": "Page"}]
    assert client.get("/api/scene").json() == before and _in_my_parts(client, "bench") == old     # no change at all

    assert client.post("/api/scene/inset/open", json={"id": first}).status_code == 200
    assert client.patch("/api/component/lens", json={"params": {"focal_length": 60}}).status_code == 200
    added = client.post("/api/component", json={"name": "Photodiode", "params": {"center": [40.0, 20.0]}}).json()["id"]
    ports = client.get("/api/ports").json()["ports"][added]
    shown = {f"{added}.{port['name']}": [added, port["name"]] for port in ports}
    assert shown
    back = client.post("/api/scene/inset/close", json={"depth": 0})                # update_library is true by default
    assert back.status_code == 200, back.text
    after = back.json()["spec"]
    new = _entry(after, first)["assembly"]
    assert new != old and list(after["assemblies"]) == [new]
    for use in (first, second):
        assert _entry(after, use) == {**_entry(before, use), "assembly": new}
    record = after["assemblies"][new]
    assert record["name"] == "bench" and set(record["spec"]) <= {"components", "routes", "beams", "part_definitions",
                                                                  "assets", "assemblies"}
    assert record["ports"] == {**before["assemblies"][old]["ports"], **shown}
    assert _entry(record["spec"], "lens")["focal_length"] == 60
    assert (after["beams"], after["routes"]) == (before["beams"], before["routes"])
    ids = {node._id for node in scene_from_spec(copy.deepcopy(after)).walk()}
    assert {f"{first}/{added}", f"{second}/{added}"} <= ids                        # every use shows the edit
    assert _in_my_parts(client, "bench") == new

    assert client.post("/api/scene/inset/open", json={"id": second}).status_code == 200
    assert client.delete(f"/api/component/{added}").status_code == 200    # no link outside ends on its ports
    # My parts cannot save: Back with Yes is refused and the editor stays inside the part, so Back with No still works
    # mutant: in EditorSession.close_inset leave the part before My parts saves: the page stays inside, the server
    # does not, and the Back below answers "no inset is open"
    from optodraw.app.parts import EditorParts

    def full(*args, **kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(EditorParts, "save", full)
        refused = client.post("/api/scene/inset/close", json={"depth": 0})
    assert refused.status_code == 400 and "My parts" in refused.json()["detail"], refused.text
    back = client.post("/api/scene/inset/close", json={"depth": 0, "update_library": False})
    assert back.status_code == 200, back.text
    newer = _entry(back.json()["spec"], second)["assembly"]
    assert newer not in (old, new) and _entry(back.json()["spec"], first)["assembly"] == newer
    assert list(back.json()["spec"]["assemblies"]) == [newer]
    assert back.json()["spec"]["assemblies"][newer]["ports"] == before["assemblies"][old]["ports"]
    assert _in_my_parts(client, "bench") == new                                    # My parts keeps its version
    placed = client.post("/api/component", json={"name": "assembly:bench"})
    assert placed.status_code == 200, placed.text
    assert _entry(placed.json()["spec"], placed.json()["id"])["assembly"] == newer  # one name, one version
    assert list(placed.json()["spec"]["assemblies"]) == [newer]


def _holder_page() -> dict:
    """A made-up page with an assembly inside another: "pair" is two lenses, "near" and "far", each of focal length 20;
    "holder" holds a use of pair with the id "pair"; the page holds a use of holder ("holder") and one of pair
    ("alone")."""

    from optodraw import Assembly, Lens, Scene

    pair = Scene(title="pair", width=100, height=60, platform="free_space")
    pair.add(Lens(center=(-10, 0), focal_length=20, label="near"))
    pair.add(Lens(center=(10, 0), focal_length=20, label="far"))
    holder = Scene(title="holder", width=100, height=60, platform="free_space")
    holder.add(Assembly(pair, name="pair", label="pair"))
    page = Scene(title="page", width=200, height=120, platform="free_space")
    page.add(Assembly(holder, name="holder", label="holder"))
    page.add(Assembly(pair, name="pair", label="alone", center=(50, 0)))
    return page.to_spec()


def _versions(spec: dict) -> dict[str, set[str]]:
    """Each assembly name in the scene's table and in the nested tables of its records, at any depth, with its
    digests."""

    found: dict[str, set[str]] = {}
    tables = [spec["assemblies"]]
    while tables:
        for digest, record in tables.pop().items():
            found.setdefault(record["name"], set()).add(digest)
            tables.append(record["spec"].get("assemblies") or {})
    return found


def test_back_refuses_an_edit_that_breaks_an_outer_link(client: TestClient, tmp_path, monkeypatch):
    """Inside an assembly, an edit that removes a shown port that a beam or a cable outside ends on does not go back:
    Back answers 400 with the use, the port and the link, and the session stays inside with the edit; a Save says why
    too; My parts keeps its version. Undo inside puts the port back, and Back goes through with no change."""

    # mutant: in _with_edit drop the test of the links outside: the page with the beam on a port the use no longer
    # shows is still refused, but the message names neither the use nor the beam
    # mutant: in _with_edit test the beams only: the cable on laser.e1 is not named
    # mutant: in get_scene let the ValueError through: the Save answers 500
    _own_library(monkeypatch, tmp_path)
    use = _bench_as_part(client)
    page = client.get("/api/scene").json()
    digest = _entry(page, use)["assembly"]
    through = next(beam for beam in page["beams"] if [use, "mirror.io"] in beam["path"])
    cable = next(route for route in page["routes"] if [use, "laser.e1"] in (route["from"], route["to"]))

    opened = client.post("/api/scene/inset/open", json={"id": use}).json()["spec"]
    assert client.delete("/api/component/mirror").status_code == 200
    changed = client.get("/api/scene").json()
    refused = client.post("/api/scene/inset/close", json={"depth": 0})
    assert refused.status_code == 400
    assert all(name in refused.json()["detail"] for name in (use, "mirror.io", through["id"])), refused.text
    assert client.get("/api/render/svg").json()["path"][-1] == {"id": use, "name": "bench", "kind": "assembly"}
    assert client.get("/api/scene").json() == changed                              # still inside, with the edit
    saved = client.get("/api/scene", params={"whole": True})
    assert saved.status_code == 400 and through["id"] in saved.json()["detail"]
    assert _in_my_parts(client, "bench") == digest

    assert client.post("/api/scene", json={"spec": opened, "depth": 1}).status_code == 200        # Undo
    assert client.delete("/api/component/laser").status_code == 200
    refused = client.post("/api/scene/inset/close", json={"depth": 0})
    assert refused.status_code == 400
    assert all(name in refused.json()["detail"] for name in (use, "laser.e1", cable["id"])), refused.text

    assert client.post("/api/scene", json={"spec": opened, "depth": 1}).status_code == 200        # Undo
    assert client.post("/api/scene/inset/close", json={"depth": 0}).status_code == 200
    assert client.get("/api/scene").json() == page and _in_my_parts(client, "bench") == digest


def test_an_assembly_inside_another_keeps_one_version_in_the_scene(client: TestClient, tmp_path, monkeypatch):
    """One name has one version in the whole scene. An edit through the use "alone" of pair reaches the use of pair
    inside holder, and holder takes a new digest that its use names. An assembly inside an open assembly opens one more
    level; its edit reaches the outer assembly, the page and alone. With Yes, My parts takes the assembly the person
    leaves, and not the one inside it that it did not hold. A workspace switch while inside goes back and leaves My
    parts as it was. Inside pair, a use of pair cannot be placed."""

    # mutant: in _with_edit leave out _new_holders: holder keeps the old pair, and the scene holds two versions
    # mutant: in _with_edit leave out _changed_inside: after Back and Back from holder › pair, alone keeps the old
    # pair
    # mutant: in EditorSession._keep_versions save every changed definition: My parts gains pair
    # mutant: in EditorSession.close_insets go back with update_library true: the switch puts pair into My parts
    # mutant: in EditorSession.add_component drop the test of the open path: pair goes inside itself (200)
    _own_library(monkeypatch, tmp_path)
    home = client.get("/api/workspaces").json()["current"]
    assert client.post("/api/workspaces", json={"name": "Other"}).status_code == 200
    assert client.post(f"/api/workspaces/{home}/open").status_code == 200
    assert client.post("/api/scene", json={"spec": _holder_page()}).status_code == 200
    page = client.get("/api/scene").json()

    def far(spec: dict) -> float:
        """The focal length of far in the pair that holder holds."""

        held = spec["assemblies"][_entry(spec, "holder")["assembly"]]["spec"]
        return _entry(held["assemblies"][_entry(held, "pair")["assembly"]]["spec"], "far")["focal_length"]

    def one_each(spec: dict) -> bool:
        """The tables hold one version of each name: the one the page's use of it names."""

        return _versions(spec) == {name: {_entry(spec, use)["assembly"]} for name, use in (("holder", "holder"),
                                                                                           ("pair", "alone"))}

    assert one_each(page) and far(page) == 20
    assert client.post("/api/scene/inset/open", json={"id": "alone"}).status_code == 200
    refused = client.post("/api/component", json={"name": "assembly:pair"})
    assert refused.status_code == 400 and "cannot hold itself" in refused.json()["detail"]
    assert client.patch("/api/component/far", json={"params": {"focal_length": 44}}).status_code == 200
    back = client.post("/api/scene/inset/close", json={"depth": 0, "update_library": False})
    assert back.status_code == 200, back.text
    after = back.json()["spec"]
    assert one_each(after) and far(after) == 44
    assert _entry(after, "holder")["assembly"] != _entry(page, "holder")["assembly"]

    assert client.post("/api/scene/inset/open", json={"id": "holder"}).status_code == 200
    deeper = client.post("/api/scene/inset/open", json={"id": "pair"})
    assert deeper.status_code == 200, deeper.text
    assert [level["name"] for level in deeper.json()["path"]] == ["Page", "holder", "pair"]
    assert client.patch("/api/component/far", json={"params": {"focal_length": 30}}).status_code == 200
    back = client.post("/api/scene/inset/close", json={"depth": 0})                # Yes
    assert back.status_code == 200, back.text
    after = back.json()["spec"]
    assert one_each(after) and far(after) == 30
    mine = client.get("/api/parts").json()["parts"]
    assert list(mine) == ["assembly:holder"]                                        # not pair, which it did not hold
    assert mine["assembly:holder"]["definition_hash"] == _entry(after, "holder")["assembly"]

    # Back one level at a time (the page's Back button) gives the same page as one Back to the page
    assert client.post("/api/scene/inset/open", json={"id": "holder"}).status_code == 200
    assert client.post("/api/scene/inset/open", json={"id": "pair"}).status_code == 200
    assert client.patch("/api/component/far", json={"params": {"focal_length": 55}}).status_code == 200
    assert client.post("/api/scene/inset/close", json={"depth": 1, "update_library": False}).status_code == 200
    back = client.post("/api/scene/inset/close", json={"depth": 0, "update_library": False})
    assert back.status_code == 200, back.text
    after = back.json()["spec"]
    assert one_each(after) and far(after) == 55
    assert _entry(after["assemblies"][_entry(after, "alone")["assembly"]]["spec"], "far")["focal_length"] == 55

    assert client.post("/api/scene/inset/open", json={"id": "alone"}).status_code == 200
    assert client.patch("/api/component/near", json={"params": {"focal_length": 15}}).status_code == 200
    switched = client.post("/api/workspaces/Other/open")
    assert switched.status_code == 200, switched.text
    assert switched.json()["path"] == [{"name": "Page"}] and client.get("/api/parts").json()["parts"] == mine


def test_a_refused_edit_inside_an_assembly_keeps_the_file_on_disk_loadable(client: TestClient, tmp_path,
                                                                            monkeypatch):
    """A beam outside names the laser inside a use by its bare id ("<use id>/laser"). Inside, a delete of the laser
    is refused at once: its answer says the page is not saved and names the beam, and so does the drawing a page loaded
    again starts from. The workspace file on disk stays the page from before, which loads. Save and the download
    answer 400, and so does Back, with the beam's id; a switch to another workspace answers 400, and the session stays
    inside. With the laser back, the next edit is saved."""

    # mutant: in _with_edit test only the ends [use id, shown port]: the delete writes a file that does not load
    # mutant: in _svg_payload leave out "unsaved": the delete's answer does not say that the page is not saved
    # mutant: in render_svg leave out "unsaved": the drawing a page loaded again starts from does not say it
    # mutant: in open_workspace catch KeyError only: the switch raises the ValueError (500)
    import copy
    import json

    from optodraw.schema import scene_from_spec

    _own_library(monkeypatch, tmp_path)
    home = client.get("/api/workspaces").json()["current"]
    assert client.post("/api/workspaces", json={"name": "Other"}).status_code == 200
    assert client.post(f"/api/workspaces/{home}/open").status_code == 200
    bench = _bench_to_group()
    bench["routes"] = []                                    # only the beam by bare ids names the laser from outside
    bench["beams"].append({"type": "Beam", "id": "direct", "path": ["laser", "detector"]})
    assert client.post("/api/scene", json={"spec": bench}).status_code == 200
    use = client.post("/api/group", json={"ids": ["laser", "lens", "mirror"]}).json()["id"]
    assert client.post("/api/parts/assembly", json={"id": use, "name": "bench", "ports": {}}).status_code == 200
    page = client.get("/api/scene").json()
    assert next(beam for beam in page["beams"] if beam["id"] == "direct")["path"] == [f"{use}/laser", "detector"]

    def on_disk() -> dict:
        """The workspace file, which loads."""

        saved = json.loads((tmp_path / f"{home}.json").read_text(encoding="utf-8"))
        scene_from_spec(copy.deepcopy(saved))
        return saved

    opened = client.post("/api/scene/inset/open", json={"id": use})
    assert opened.status_code == 200 and "unsaved" not in opened.json()
    deleted = client.delete("/api/component/laser")
    assert deleted.status_code == 200 and "direct" in deleted.json()["unsaved"]
    assert on_disk() == page
    assert client.get("/api/scene", params={"whole": True}).status_code == 400
    assert client.get("/api/scene/download").status_code == 400
    refused = client.post("/api/scene/inset/close", json={"depth": 0})
    assert refused.status_code == 400 and "direct" in refused.json()["detail"]
    assert client.post("/api/workspaces/Other/open").status_code == 400
    assert len(client.get("/api/render/svg").json()["path"]) == 2 and client.get("/api/workspaces").json()[
        "current"] == home
    assert "direct" in client.get("/api/render/svg").json().get("unsaved", "")   # a page loaded again says it at once
    assert on_disk() == page

    assert client.post("/api/scene", json={"spec": opened.json()["spec"], "depth": 1}).status_code == 200   # Undo
    changed = client.patch("/api/component/lens", json={"params": {"focal_length": 60}})
    assert changed.status_code == 200 and "unsaved" not in changed.json()
    saved = on_disk()
    assert _entry(saved["assemblies"][_entry(saved, use)["assembly"]]["spec"], "lens")["focal_length"] == 60

    # a note outside is anchored on a text inset inside the use: the links have no word for it, the load check has
    assert client.post("/api/inset", json={"kind": "Text", "source": {"text": "inside"}, "center": [0, 30]}
                       ).status_code == 200
    inset = client.get("/api/scene").json()["components"][-1]["id"]
    assert client.post("/api/scene/inset/close", json={"depth": 0, "update_library": False}).status_code == 200
    page = client.get("/api/scene").json()
    page["components"].append({"type": "Note", "id": "note_out", "text": "here",
                               "center": {"anchor": f"{use}/{inset}", "point": [0, 0]}})
    assert client.post("/api/scene", json={"spec": page, "edit": True, "depth": 0}).status_code == 200
    page = on_disk()
    assert client.post("/api/scene/inset/open", json={"id": use}).status_code == 200
    made = client.post("/api/generate", json={"name": "mzm_mesh", "params": {"modes": 3, "layers": 2}})
    assert made.status_code == 409                          # a generated scene would take the place of the part
    deleted = client.delete(f"/api/component/{inset}")
    assert deleted.status_code == 200 and inset in deleted.json().get("unsaved", "")
    assert on_disk() == page
    assert client.get("/api/scene", params={"whole": True}).status_code == 400
    assert client.post("/api/workspaces/Other/open").status_code == 400
    assert len(client.get("/api/render/svg").json()["path"]) == 2 and on_disk() == page


def test_preset_preview_renders_and_404s_on_a_bad_name(client: TestClient):
    assert client.get("/api/presets/confocal_pl/preview").json()["svg"].startswith("<?xml")
    assert client.get("/api/presets/nope/preview").status_code == 404


def _ftir(client: TestClient) -> None:
    client.post("/api/scene/preset", json={"name": "ftir"})


def test_scene3d_light_carries_the_engines_pulse(client: TestClient):
    _ftir(client)
    body = client.get("/api/scene3d", params={"light": 1}).json()
    assert body["items"] and body["light"]["enabled"]
    assert body["light"]["pulse"]["edges"]


# -- Light settings per part (the inspector's "Light" section) --------------------------------------------------- #


def _load_ring_filter(client: TestClient) -> str:
    """The Mak 2015 filter: five rings, each with a heater; returns the editor id of the filter."""

    client.post("/api/scene/preset", json={"name": "ring_resonator_chip"})
    return "5th-order filter"


def _single_ring_spec() -> dict:
    from optodraw import Scene
    from optodraw.components.onchip.rings import MicroringResonator
    from optodraw.registry import build_component

    scene = Scene(width=360, height=200, platform="on_chip")
    laser = scene.add(build_component("OnChipLaser", center=(-150, 0)))
    ring = scene.add(MicroringResonator(center=(0, 0), add_drop=True, with_heater=True))
    det = scene.add(build_component("OnChipPhotodetector", center=(150, 0)))
    scene.route((laser, "o1"), (ring, "o1"), kind="waveguide")
    scene.route((ring, "o2"), (det, "o1"), kind="waveguide")
    return scene.to_spec()


def test_scene3d_tour_carries_the_drive_tables_of_the_tours_driven_stops(client: TestClient):
    assert client.post("/api/scene", json={"spec": _single_ring_spec()}).status_code == 200
    plain = client.get("/api/scene3d", params={"light": 1}).json()["light"]
    driven = [s["drive"] for s in plain["tour"]["stops"] if s["drive"]]
    assert driven and plain["drives"] == []                                # turning the light on stays quick
    toured = client.get("/api/scene3d", params={"light": 1, "tour": 1}).json()["light"]
    assert [d["param"] for d in toured["drives"]] == driven and toured["tour"] == plain["tour"]
    assert client.get("/api/scene3d", params={"tour": 1}).json()["light"]["drives"] == toured["drives"]


def _ring_id(client: TestClient) -> str:
    spec = client.get("/api/scene/download").json()
    return next(c["id"] for c in spec["components"] if c["type"] == "MicroringResonator")


def test_a_modulator_gets_a_drive_control_up_to_its_v_pi(client: TestClient):
    from optodraw.animation_engine.behaviours.interferometers import mzm_v_pi

    client.post("/api/scene/preset", json={"name": "mzm_mesh_chip"})
    spec = client.get("/api/scene/download").json()
    mzm = next(c for c in spec["components"] if c["type"] == "MZM")
    controls = client.get(f"/api/component/{mzm['id']}/light").json()["controls"]
    (drive,) = [c for c in controls if c["kind"] == "drive"]
    assert drive["unit"] == "V" and drive["min"] == 0.0 and drive["max"] > 0
    assert drive["param"].startswith("drive:mzm")
    assert not [c for c in controls if c["kind"] == "heater"] or all(c["max"] == 40.0 for c in controls if c["kind"] == "heater")
    assert drive["max"] == pytest.approx(mzm_v_pi(_part(client, mzm["id"])))


def _part(client: TestClient, component_id: str):
    from optodraw.app import api

    return next(n for n in api._session().scene().walk() if getattr(n, "_id", "") == component_id)


def test_a_light_value_back_at_its_default_removes_the_key(client: TestClient):
    cid = _load_ring_filter(client)
    key = "heater:coupledringfilter1:ring1"
    client.patch(f"/api/component/{cid}", json={"params": {"light": {key: 5.0, "tuning:coupledringfilter1:ring3": 0.5}}})
    params = client.get("/api/scene/download").json()["metadata"]["animation"]["params"]
    assert params[key] == 5.0 and "phase:coupledringfilter1:ring3" in params
    client.patch(f"/api/component/{cid}", json={"params": {"light": {key: 0.0, "tuning:coupledringfilter1:ring3": 0.0}}})
    assert client.get("/api/scene/download").json()["metadata"]["animation"].get("params", {}) == {}


def test_light_values_outside_the_range_or_without_a_control_are_refused(client: TestClient):
    cid = _load_ring_filter(client)
    for bad in ({"heater:coupledringfilter1:ring1": 41.0}, {"heater:coupledringfilter1:ring1": -1.0},
                {"tuning:coupledringfilter1:ring1": 2.5}, {"drive:coupledringfilter1": 1.0},
                {"heater:coupledringfilter1:ring1": "hot"}):
        assert client.patch(f"/api/component/{cid}", json={"params": {"light": bad}}).status_code == 400, bad
    assert client.patch("/api/component/In", json={"params": {"light": {"heater:verticalgratingcoupler1": 1.0}}}).status_code == 400
    assert "animation" not in client.get("/api/scene/download").json().get("metadata", {})


def _drop_power(client: TestClient) -> float:
    light = client.get("/api/scene3d", params={"light": 1}).json()["light"]
    return sum(e["power"] for e in light["cw"]["exits"] if e["part"] == "microringresonator1" and e["port"] == "o3")


@pytest.mark.filterwarnings("ignore:.*unconnected port:RuntimeWarning")
def test_a_ring_tuned_one_linewidth_drops_what_the_engines_lorentzian_gives(client: TestClient):
    from optodraw.animation_engine.graph import build_graph
    from optodraw.animation_engine.solver import resonance_phases, ring_linewidths
    from optodraw.animation3d.inputs import default_inputs, input_wavelength
    from optodraw.app import api

    assert client.post("/api/scene", json={"spec": _single_ring_spec()}).status_code == 200
    cid = _ring_id(client)
    on = _drop_power(client)
    assert on > 0
    # tuning 0 is the engine's own default: the key stays out of the params
    client.patch(f"/api/component/{cid}", json={"params": {"light": {"tuning:microringresonator1": 0.0}}})
    assert _drop_power(client) == pytest.approx(on)
    client.patch(f"/api/component/{cid}", json={"params": {"light": {"tuning:microringresonator1": 1.0}}})
    scene = api._session().scene()
    part = build_graph(scene).parts["microringresonator1"]
    inputs, _ = default_inputs(scene)
    wl = input_wavelength(build_graph(scene), inputs, {})
    stored = client.get("/api/scene/download").json()["metadata"]["animation"]["params"]["phase:microringresonator1"]
    (res,) = resonance_phases(part, "microringresonator1", wl).values()
    (width,) = ring_linewidths(part, "microringresonator1", wl).values()
    assert stored == pytest.approx(res + width)
    # one linewidth (FWHM) away the Lorentzian is 1 / (1 + (2 d / FWHM)^2) = 1/5 of the peak
    assert _drop_power(client) / on == pytest.approx(0.2, rel=0.03)


# -- record video: one render job at a time, run in a worker thread ----------------------------------------------- #

def _chip_spec() -> dict:
    from optodraw import Scene
    from optodraw.registry import build_component

    scene = Scene(width=600, height=160, platform="on_chip")
    laser = scene.add(build_component("OnChipLaser", center=(-200, 0)))
    mzm = scene.add(build_component("MZM", center=(0, 0)))
    det = scene.add(build_component("OnChipPhotodetector", center=(200, 0)))
    scene.route((laser, "o1"), (mzm, "o1"), kind="waveguide")
    scene.route((mzm, "o3"), (det, "o1"), kind="waveguide")
    return scene.to_spec()


def _wait_job(client: TestClient, job_id: str, timeout: float = 240.0) -> dict:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/render/video/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.5)
    raise AssertionError("the video job did not finish")


@pytest.fixture()
def video_jobs(monkeypatch):
    from optodraw.app import api

    monkeypatch.setattr(api, "_VIDEO_JOBS", {})
    return api


def test_a_second_video_request_while_one_runs_gets_409(client: TestClient, video_jobs, monkeypatch):
    import threading

    from optodraw.core.scene import Scene

    release = threading.Event()

    def slow(self, path, **options):
        release.wait(30)
        raise RuntimeError("stopped by the test")

    monkeypatch.setattr(Scene, "render_tour_video", slow)
    try:
        first = client.post("/api/render/video", json={})
        assert first.status_code == 200 and first.json()["id"]
        second = client.post("/api/render/video", json={})
        assert second.status_code == 409 and "already" in second.json()["detail"]
        assert client.get(f"/api/render/video/{first.json()['id']}").json()["state"] == "running"
        running = client.get("/api/render/video").json()                  # a reload finds the running job again
        assert running["id"] == first.json()["id"] and running["state"] == "running"
        release.set()
        job = _wait_job(client, first.json()["id"])
        assert job["state"] == "failed" and "stopped by the test" in job["error"]
        assert client.get("/api/render/video").json() == {"id": None, "state": "idle"}
        assert client.post("/api/render/video", json={}).status_code == 200      # the failed job frees the slot
    finally:
        release.set()


def _fast_job(monkeypatch):
    from pathlib import Path

    from optodraw.core.scene import Scene

    def fake(self, path, **options):
        Path(path).write_bytes(b"\x00\x00\x00\x18ftypmp42")
        return Path(path)

    monkeypatch.setattr(Scene, "render_tour_video", fake)


def test_a_done_job_past_the_time_limit_is_gone_after_a_request(client: TestClient, video_jobs, monkeypatch):
    from pathlib import Path

    _fast_job(monkeypatch)
    job_id = client.post("/api/render/video", json={}).json()["id"]
    assert _wait_job(client, job_id)["state"] == "done"
    folder = Path(video_jobs._VIDEO_JOBS[job_id]["folder"])
    assert folder.exists()
    video_jobs._VIDEO_JOBS[job_id]["finished"] -= video_jobs._VIDEO_KEEP_S + 1
    assert client.get(f"/api/render/video/{job_id}").status_code == 404
    assert not folder.exists()


def test_the_server_start_sweeps_the_video_folders_a_stopped_server_left(tmp_path, monkeypatch):
    """Minor 18 of the final review: a job folder in the system temp that has not changed for the time limit goes
    when the app starts; a fresh one (a job that may still run) and other folders stay."""

    import os
    import tempfile
    import time

    from optodraw.app import api

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, fresh, other = (tmp_path / "optodraw-video-job-old"), (tmp_path / "optodraw-video-job-new"), (tmp_path / "keep")
    for folder in (old, fresh, other):
        folder.mkdir()
        (folder / "tour.mp4").write_bytes(b"x")
    past = time.time() - api._VIDEO_KEEP_S - 60
    for path in (old, old / "tour.mp4", other, other / "tour.mp4"):
        os.utime(path, (past, past))
    create_app()
    assert not old.exists() and fresh.exists() and other.exists()


def test_the_job_renders_the_scenes_own_animation_settings(client: TestClient, video_jobs, monkeypatch):
    from optodraw.core.scene import Scene

    seen = {}

    def fake(self, path, **options):
        seen.update(options, metadata=self.metadata.get("animation"))
        out = __import__("pathlib").Path(path)
        out.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        if options.get("progress"):
            options["progress"](5, 10)
        return out

    monkeypatch.setattr(Scene, "render_tour_video", fake)
    spec = _chip_spec()
    spec.setdefault("metadata", {})["animation"] = {"look": "field", "params": {}}
    client.post("/api/scene", json={"spec": spec})
    job = client.post("/api/render/video", json={"width": 320, "height": 180, "fps": 10}).json()
    done = _wait_job(client, job["id"])
    assert done["state"] == "done" and done["done"] == 10 and done["total"] == 10
    assert (seen["width"], seen["height"], seen["fps"]) == (320, 180, 10) and seen["metadata"]["look"] == "field"
    got = client.get(f"/api/render/video/{job['id']}/file")
    assert got.status_code == 200 and got.headers["content-type"] == "video/mp4" and got.content[4:8] == b"ftyp"
    assert client.get(f"/api/render/video/{job['id']}/file").status_code == 404      # the file goes after the download


