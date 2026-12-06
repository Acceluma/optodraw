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


def test_models_stay_within_their_triangle_budgets():
    """A page draws a bench of 150 stacks; each model keeps to its budget, and the package stays small."""

    over = []
    for key, entry in catalog.models().items():
        fine, light = (8000, 3000) if entry.optic else (12000, 2000)      # the exporter meshes a sphere finely
        if entry.triangles["glb"] > fine or entry.triangles.get("lod", 0) > light:
            over.append((key, entry.triangles))
    assert over == []
    assert sum(p.stat().st_size for p in catalog.folder().iterdir()) <= 12 * 1024 * 1024


def test_every_model_keeps_its_normals_in_a_byte_each():
    """The package keeps room for more models: a normal is three signed bytes (KHR_mesh_quantization, which three.js
    and Blender read with no decoder) within 1 % of unit length; the positions stay floats."""

    import json
    import struct

    for path in sorted(catalog.folder().glob("*.glb")):
        data = path.read_bytes()
        length = struct.unpack_from("<I", data, 12)[0]
        gltf, binary = json.loads(data[20:20 + length]), data[28 + length:]
        assert "KHR_mesh_quantization" in gltf.get("extensionsRequired", []), path.name
        for primitive in (p for mesh in gltf["meshes"] for p in mesh["primitives"]):
            normal, position = (gltf["accessors"][primitive["attributes"][k]] for k in ("NORMAL", "POSITION"))
            assert (normal["componentType"], normal.get("normalized"), position["componentType"]) == (5120, True, 5126)
            view = gltf["bufferViews"][normal["bufferView"]]
            start, stride = view.get("byteOffset", 0) + normal.get("byteOffset", 0), view.get("byteStride", 3)
            rows = np.frombuffer(binary, np.int8, stride * normal["count"], start).reshape(-1, stride)[:, :3] / 127
            assert np.allclose(np.linalg.norm(rows, axis=1), 1.0, atol=0.01), path.name


def test_every_glass_model_has_its_catalogue_size():
    """Each optic is its catalogue item: its diameter across, its length along the beam (the coating is a painted
    face), and lenses of both signs in each of the three diameters (the catalogue has no Ø2 in N-BK7 bi-concave)."""

    glass = {k: e for k, e in catalog.models().items() if e.optic}
    forms = {(e.optic["diameter"], e.optic["form"]) for e in glass.values() if e.optic["kind"] == "lens"}
    assert {(d, f) for d in (12.7, 25.4, 50.8) for f in ("bcx", "pcx", "bcv", "pcv")} - {(50.8, "bcv")} <= forms
    assert {"glass_mirror_flat_0p5in", "glass_mirror_flat_1in", "glass_mirror_flat_2in", "glass_plate_1in"} <= set(glass)
    for key, entry in glass.items():
        x0, y0, z0, x1, y1, z1 = entry.bounds
        assert x1 - x0 == pytest.approx(entry.optic["thickness"], abs=0.15), key      # a chamfer on a concave face
        assert (y1 - y0, z1 - z0) == pytest.approx((entry.optic["diameter"],) * 2, abs=0.02), key
        assert "optic" in entry.anchors and "glass" in entry.looks, key


def test_every_model_holds_named_looks_in_its_glb():
    """Each body of a model carries a named look (glass, anodized_black, steel, ...) in its GLB, so the page, the
    studio render and the vector export read one material. The table cells take the table's material on the page."""

    from optodraw.hardware.glb import read_glb

    known = set(catalog.looks())
    assert {"glass", "anodized_black", "steel"} <= known
    for key, entry in catalog.models().items():
        if key.startswith("table_cell_"):
            continue
        for kind in entry.files:
            looks = read_glb(entry.path(kind)).face_looks
            assert "" not in looks and set(looks) == set(entry.looks), (key, kind, sorted(set(looks)))
        assert entry.looks and set(entry.looks) <= known, (key, entry.looks)


@pytest.mark.parametrize("key, outline, depth", [("mount_km05", 29.5, 18.9), ("mount_km100", 49.9, 38.4),
                                                 ("mount_km200", 76.5, 40.2)])
def test_a_km_mount_has_its_plates_pivot_springs_and_adjusters(key, outline, depth):
    """A KM-class mount at its drawing's size (the outline across its two adjuster ears, the depth to the adjuster
    ends), built of its real pieces: not a block."""

    entry = catalog.models()[key]
    x0, y0, z0, x1, y1, z1 = entry.bounds
    assert (x1 - x0, y1 - y0, z1 - z0) == pytest.approx((depth, outline, outline), abs=0.3)
    names = _pieces(entry)
    for piece, count in (("front", 1), ("back", 1), ("pivot", 1), ("spring", 2), ("adjuster", 2), ("setscrew", 1)):
        assert names.count(piece) == count, (key, piece, names)
    assert "anodized_black" in entry.looks and {"brass", "steel"} & set(entry.looks)


def _pieces(entry, kind: str = "glb") -> list[str]:
    """The names of a model's pieces: its GLB nodes, each by the last part of its path."""

    import json
    import struct

    data = entry.path(kind).read_bytes()
    gltf = json.loads(data[20:20 + struct.unpack("<I", data[12:16])[0]])
    return [node.get("name", "").rsplit("/", 1)[-1] for node in gltf["nodes"]]


def test_lens_mounts_holders_and_bases_show_their_retaining_ring_thumbscrew_and_screw():
    """An LMR-class mount is its teardrop with the retaining ring in its thread; a post holder has its own
    thumbscrew; a base and a clamping fork hold their cap screw; a post is steel. The light mesh has each piece."""

    models = catalog.models()
    for key in ("mount_lmr05", "mount_lmr1", "mount_lmr2"):
        assert _pieces(models[key]).count("retaining_ring") == 1, (key, _pieces(models[key]))
    x0, y0, z0, x1, y1, z1 = models["mount_lmr1"].bounds
    assert (x1 - x0, y1 - y0, z1 - z0) == pytest.approx((10.2, 30.5, 37.3), abs=0.1)      # the LMR1 drawing
    for key, entry in models.items():
        if key.startswith("holder_ph_"):
            assert "thumbscrew" in _pieces(entry) and "thumbscrew" in _pieces(entry, "lod"), key
        if key.startswith(("base_ba1s", "fork_")):
            assert "screw" in _pieces(entry), key
        if key.startswith("post_tr_"):
            assert entry.looks == ("steel",), key


def test_the_glb_reader_gives_the_cells_bounds_and_triangles():
    from optodraw.hardware.glb import read_glb

    cell = catalog.models()["table_cell_m6_25"]
    mesh = read_glb(cell.path("lod"))
    assert len(mesh.faces) == cell.triangles["lod"] and len(mesh.face_colors) == len(mesh.faces)
    assert set(mesh.face_metalness) == {0.0} and set(mesh.face_roughness) == {0.6}     # the cell's glTF material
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


def test_every_dimension_in_the_model_scripts_names_its_source():
    import ast
    import re
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "cad" / "models"
    keys = set(re.findall(r"^\| ([a-z0-9-]+) \|", (folder / "SOURCES.md").read_text(), re.M))
    missing = []
    for script in sorted(folder.glob("*.py")):
        lines = script.read_text().splitlines()
        for node in ast.parse(script.read_text()).body:
            names = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)]
            names += [e.id for t in getattr(node, "targets", []) if isinstance(t, ast.Tuple) for e in t.elts]
            numbers = [n for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
                       and not isinstance(n.value, bool)]
            if isinstance(node, ast.Assign) and names and all(n.isupper() for n in names) and numbers \
                    and names != ["MODELS"]:                # the anchors a model declares are no dimensions
                found = re.search(r"# src: ([a-z0-9-]+)", lines[node.lineno - 1])
                if not found or found.group(1) not in keys:
                    missing.append(f"{script.name}:{node.lineno} {', '.join(names)}")
    assert missing == []


def test_every_post_has_its_catalogue_length_and_anchors():
    import re

    models = catalog.models()
    posts = {k: v for k, v in models.items() if k.startswith("post_tr_m_")}
    assert sorted(int(k.rsplit("_", 1)[1]) for k in posts) == [20, 30, 40, 50, 75, 100, 150]
    for key, entry in posts.items():
        assert entry.bounds[5] - entry.bounds[2] == pytest.approx(int(re.search(r"\d+$", key).group()), abs=0.05)
        assert {"top", "bottom"} <= set(entry.anchors)
    assert models["post_tr_2in"].bounds[5] - models["post_tr_2in"].bounds[2] == pytest.approx(50.8, abs=0.05)
    assert models["post_tr_0p5in"].bounds[5] - models["post_tr_0p5in"].bounds[2] == pytest.approx(12.7, abs=0.05)
    for key in ("holder_ph_m_50", "holder_ph_2in"):
        assert {"insert_min", "insert_max", "bottom", "bore_top"} <= set(models[key].anchors)


@pytest.mark.parametrize("cell", ["table_cell_m6_25", "table_cell_q20_1in"])
def test_a_hole_cell_is_round_and_light_enough_for_a_lab_table(cell):
    """A 1.2 m x 2.4 m table repeats its cell 4608 times: 1172 triangles a cell drew 37 M of a frame's 45 M."""

    from optodraw.hardware.glb import read_glb

    entry = catalog.models()[cell]
    mesh = read_glb(entry.path("glb"))
    assert len(mesh.faces) <= 500
    x, z = mesh.vertices[:, 0], mesh.vertices[:, 2]                       # glTF: y up, the bore on the y axis
    radius = np.hypot(x, z)
    bore = np.unique(np.round(np.degrees(np.arctan2(z, x))[radius < radius.min() + 1e-5], 3))
    assert len(bore) >= 24                                                # the hole still reads round up close


@pytest.mark.parametrize("kind", ["glb", "lod"])
def test_the_laser_cable_leaves_straight_back_at_the_module_height(kind):
    """The cable stub runs straight back from the strain relief: it never drops below the module into the air."""

    from optodraw.hardware.glb import read_glb

    entry = catalog.models()["laser_module"]
    mesh = read_glb(entry.path(kind))                                       # glTF: CAD z is y, in metres
    rubber = sorted({v for face, look in zip(mesh.faces, mesh.face_looks) if look == "rubber" for v in face})
    heights = mesh.vertices[rubber, 1] * 1000.0
    axis = entry.anchors["optic"].origin[2]
    assert rubber and np.abs(heights - axis).max() <= 2.5 + 1e-3              # inside the relief's radius
