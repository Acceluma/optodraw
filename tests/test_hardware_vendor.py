"""The user's own CAD files as the 3D look of working parts: look= with a GLB, STL or STEP file and its frame."""

from __future__ import annotations

import shutil
import sys

import numpy as np
import pytest

from optodraw import Mirror, Scene
from optodraw.hardware import catalog
from optodraw.hardware.glb import Mesh, write_glb
from optodraw.hardware.vendor import VendorModel, resolve
from optodraw.renderers.threejs_renderer import ThreeJsRenderer


def _box(path, sides_m):
    """A box of ``sides_m`` metres (x, y, z) as a GLB, corner at the origin."""

    a, b, h = sides_m
    c = np.array([[x, y, z] for x in (0, a) for y in (0, b) for z in (0, h)], float)
    faces = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                      [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    write_glb(Mesh(c, faces, ["#888888"] * 12, [0.0] * 12, [0.5] * 12), path)
    return path


def _item(part, sid):
    scene = Scene(title="t", width=80, height=60, platform="free_space")
    scene.add(part)
    return next(i for i in ThreeJsRenderer(scene)._collect_scene_data() if i.get("sid") == sid)


def test_a_vendor_glb_replaces_the_mount_and_keeps_the_glass(tmp_path):
    vendor = shutil.copy(catalog.models()["table_cell_m6_25"].path("glb"), tmp_path / "my_mount.glb")
    item = _item(Mirror(center=(0, 0), look=VendorModel(vendor, units="m", up="+y")), "mirror1")
    sources = [geo for geo in item["stack"] if "source" in geo]
    assert len(sources) == 1 and sources[0]["source"].endswith("my_mount.glb")
    assert "mount_km100" not in [geo.get("model") for geo in item["stack"]]
    glass = [geo["model"] for geo in item["stack"] if str(geo.get("model", "")).startswith("glass_")]
    assert glass == ["glass_mirror_flat_1in"]                        # the mirror keeps its glass in the user's mount


@pytest.mark.parametrize("name, device", [("Objective", "objective_rms"), ("FiberCollimator", "fiber_collimator"),
                                          ("LensTube", "tube_sm1l10")])
def test_a_vendor_file_takes_the_place_of_a_whole_catalogue_device(tmp_path, name, device):
    """An objective, a collimator or a lens tube is one device: the user's file replaces it, not only its mount."""
    import optodraw

    box = _box(tmp_path / "device.glb", (0.02, 0.02, 0.02))
    item = _item(getattr(optodraw, name)(center=(0, 0), look=VendorModel(box, units="m", up="+z")), name.lower() + "1")
    models = [geo.get("model") for geo in item["stack"]]
    assert device not in models and sum("source" in geo for geo in item["stack"]) == 1


def test_a_step_without_the_extra_names_the_install_line(tmp_path, monkeypatch):
    step = tmp_path / "mount.step"
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")
    monkeypatch.setitem(sys.modules, "cascadio", None)                # as if the extra were not installed
    with pytest.raises(ImportError, match=r"pip install optodraw\[cad\]"):
        resolve(VendorModel(step))


def test_a_metre_z_up_file_lands_at_its_size_and_upright(tmp_path):
    from optodraw.renderers.vector3d_solids import model_box, nodes

    box = _box(tmp_path / "box.glb", (0.0254, 0.0508, 0.0762))       # 1 x 2 x 3 in, its 3 in side up
    item = _item(Mirror(center=(0, 0), look=VendorModel(box, units="m", up="+z", stack=False)), "mirror1")
    geo, glass = item["stack"]                                       # the user's file and the mirror's glass
    assert glass["model"] == "glass_mirror_flat_1in"
    (node, matrix), = [(g, m) for g, m in nodes(geo, np.eye(4)) if g.get("shape") == "model"]
    lo, hi = model_box(node, matrix)
    assert hi - lo == pytest.approx([10.0, 30.0, 20.0], abs=1e-6)     # 10 units = 1 in; the view's y is up


def test_a_missing_vendor_file_warns_and_draws_the_own_look(tmp_path):
    with pytest.warns(UserWarning, match="nowhere.glb"):
        item = _item(Mirror(center=(0, 0), look=tmp_path / "nowhere.glb"), "mirror1")
    assert item["stack"][0]["model"] == "mount_km100"


def test_the_scene_file_keeps_the_path_and_the_frame(tmp_path):
    vendor = VendorModel(tmp_path / "km.step", units="mm", optic=(1.0, 2.0, 25.4), axis="-y", up="+z",
                         post_top=(16.0, 2.0, 0.0))
    scene = Scene(title="t", width=80, height=60, platform="free_space")
    scene.add(Mirror(center=(0, 0), look=vendor))
    loaded = next(n for n in Scene.from_spec(scene.to_spec()).walk() if isinstance(n, Mirror))
    assert loaded.look == vendor


def test_an_stl_is_converted_once_and_the_page_names_no_cache_path(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    corners = [(0, 0, 0), (25, 0, 0), (0, 25, 0), (0, 0, 25)]                # a tetrahedron, mm
    facets = "".join("facet normal 0 0 0\nouter loop\n" + "".join("vertex %s %s %s\n" % corners[i] for i in tri)
                     + "endloop\nendfacet\n" for tri in ([0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]))
    stl = tmp_path / "mount.stl"
    stl.write_text(f"solid mount\n{facets}endsolid mount\n")
    scene = Scene(title="t", width=80, height=60, platform="free_space")
    scene.add(Mirror(center=(0, 0), look=stl))
    html = ThreeJsRenderer(scene).render()
    assert len(list((tmp_path / "cache" / "optodraw" / "models").glob("*.glb"))) == 1
    assert str(tmp_path / "cache") not in html


def test_a_step_with_no_colours_draws_matte_grey_as_an_stl_does(tmp_path, monkeypatch):
    pytest.importorskip("cascadio")
    from pathlib import Path

    from optodraw.hardware.glb import read_glb

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    step = Path(__file__).resolve().parents[1] / "cad" / "km100_mount.step"      # build123d, no colours
    mesh = read_glb(resolve(VendorModel(step)))
    assert set(mesh.face_colors) == {"#999999"} and set(mesh.face_metalness) == {0.0}   # glTF's default: white metal


def test_a_part_with_an_s_parameter_table_saves_and_draws_in_3d():
    """``part.model`` is the part's S-parameter table; the 3D look is ``look=``, another slot."""

    from pathlib import Path

    from optodraw import DirectionalCoupler, Source
    from optodraw.sparameters import SParameters

    data = Path(__file__).resolve().parents[1] / "docs" / "examples" / "models" / "data" / "coupler_fieldrt.npz"
    scene = Scene(title="t", width=80, height=60, platform="on_chip")
    coupler = scene.add(DirectionalCoupler(center=(0, 0)))
    coupler.model = SParameters.load(str(data), source=Source("simulated", "test", ""))
    assert scene.to_spec()["components"]
    assert ThreeJsRenderer(scene)._collect_scene_data()


def test_a_step_the_converter_cannot_read_is_refused_by_name(tmp_path, monkeypatch):
    pytest.importorskip("cascadio")
    from optodraw.hardware.vendor import look

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    step = tmp_path / "broken.step"
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")                 # a header and no shape
    with pytest.raises(ValueError, match="broken.step"):
        look(VendorModel(step))                                            # not "no such file": the file is there
