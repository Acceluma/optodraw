"""The browser chip viewer: stack_json, one form of a layer stack from every stack source, and chip_html, the chip
in 3D in one file (chip3d.js, three.js, the packs and the stack)."""

from __future__ import annotations

import itertools
import json
import math
import re
from pathlib import Path

import pytest

import optodraw
from optodraw.gds.chip_packing import chip_packs, read_chip_pack
from optodraw.gds.chip_view import chip_html, stack_json
from optodraw.gds.lyp import stack_to_lyp
from optodraw.gds.parsers import BUNDLED_STACKS, LayerStackSpec, load_layer_stack
from optodraw.gds.styles import GDS_LAYER_PALETTE
from optodraw.materials import material_catalog
from optodraw.renderers.capture3d import find_chrome, run_page

from gds_layout_fixtures import array_gds, dense_chip_gds, docs_device_gds, mzi_mesh_gds, placed_gds

needs_chrome = pytest.mark.skipif(not find_chrome(required=False), reason="needs Chrome, Chromium or Edge")


def _shape(stack):
    return {k: (v["zmin"], v["thickness"], v["material"]) for k, v in stack_json(stack)["layers"].items()}


def _assert_same_on_shared_layers(first, other):
    shared = first.keys() & other.keys()
    assert shared and all(first[k] == pytest.approx(other[k]) for k in shared)


def test_every_stack_source_gives_the_same_heights_and_materials():
    yaml = BUNDLED_STACKS / "gdsfactory_generic.yaml"
    first = _shape("gdsfactory_generic")
    assert first["1/0"] == pytest.approx((0.0, 0.22, "silicon"))
    for other in (yaml, str(yaml), load_layer_stack("gdsfactory_generic")):
        _assert_same_on_shared_layers(first, _shape(other))
    assert stack_json(None) is None


def test_a_gdsfactory_layer_stack_gives_the_same_heights_and_materials():
    pytest.importorskip("gdsfactory")
    try:
        from gdsfactory.gpdk import LAYER_STACK
    except ImportError:                      # gdsfactory 8, which Python 3.11 gets
        from gdsfactory.generic_tech import LAYER_STACK

    _assert_same_on_shared_layers(_shape("gdsfactory_generic"), _shape(LAYER_STACK))
    assert not {"22/0", "23/0", "26/0"} & set(_shape(LAYER_STACK))     # no slab layers the stack does not hold


def test_an_object_that_is_no_stack_is_refused():
    class NoStack:
        layers = {}

    with pytest.raises(TypeError, match="NoStack"):
        stack_json(NoStack())


def test_a_lyp_gives_colours_and_guessed_heights(tmp_path):
    styles = load_layer_stack("gdsfactory_generic").styles
    text = stack_to_lyp(styles)
    assert text.count("<visible>true</visible>") > 1
    (tmp_path / "s.lyp").write_text(text.replace("<visible>true</visible>", "<visible>false</visible>", 1))
    out = stack_json(tmp_path / "s.lyp")
    assert out["heights"] == "guessed"
    assert all(v["zmin"] is None and v["thickness"] is None for v in out["layers"].values())
    assert [v["visible"] for v in out["layers"].values()].count(False) == 1      # a hidden layer stays listed
    assert out["layers"]["1/0"]["color"].lower() == styles[(1, 0)]["color"].lower()


def test_a_lyp_beside_a_stack_file_gives_its_names_and_colours_to_the_heights_of_the_stack(tmp_path):
    (tmp_path / "s.yaml").write_text(
        'name: probe\nlayers:\n'
        '  "1/0": {name: Core, zmin: 0.0, thickness: 0.22, material: silicon, color: "#111111"}\n'
        '  "2/0": {name: Slab, zmin: 0.0, thickness: 0.09, material: silicon}\n'
        '  "3/0": {name: Metal, zmin: 1.0, thickness: 0.5, material: aluminum, color: "#333333"}\n', encoding="utf-8")
    entry = "<properties><fill-color>{}</fill-color><visible>{}</visible><name>{}</name><source>{}@1</source></properties>"
    (tmp_path / "s.lyp").write_text(
        "<layer-properties>" + entry.format("#aa0000", "true", "WG", "1/0") + entry.format("#00bb00", "false", "", "2/0")
        + entry.format("#0000cc", "true", "Label", "9/0") + "</layer-properties>", encoding="utf-8")
    alone = stack_json(tmp_path / "s.yaml")
    out = stack_json(tmp_path / "s.yaml", lyp=tmp_path / "s.lyp")
    layers = out["layers"]
    assert out["heights"] == "stack" and out["name"] == "probe" and out["bodies"] == alone["bodies"]
    # mutant: let the stack file's name and colour win: 1/0 stays "Core" in #111111
    assert (layers["1/0"]["name"], layers["1/0"]["color"].lower()) == ("WG", "#aa0000")
    assert {k: (v["zmin"], v["thickness"], v["material"]) for k, v in layers.items() if k != "9/0"} == {
        k: (v["zmin"], v["thickness"], v["material"]) for k, v in alone["layers"].items()}
    # a .lyp entry with no name keeps the stack file's name; its colour and its hidden state still apply
    assert (layers["2/0"]["name"], layers["2/0"]["color"].lower(), layers["2/0"]["visible"]) == ("Slab", "#00bb00", False)
    assert layers["3/0"] == alone["layers"]["3/0"]                               # a layer of the stack file alone
    assert (layers["9/0"]["name"], layers["9/0"]["zmin"], layers["9/0"]["thickness"]) == ("Label", None, None)
    assert stack_json(None, lyp=tmp_path / "s.lyp") == stack_json(tmp_path / "s.lyp")     # no stack: heights guessed
    assert '"WG"' in chip_html(placed_gds(tmp_path), tmp_path / "s.yaml", lyp=tmp_path / "s.lyp")


def test_a_layer_without_height_stays_null_and_materials_come_from_the_catalogue():
    out = stack_json({"1/0": {"zmin": 0.0, "thickness": 0.22, "material_preset": "silicon"}, "99/0": {"name": "die"},
                      "41/0": {"zmin": 1.0, "thickness": 0.5, "material": "Aluminum"}, (49, 0): {"name": "M1"}})
    assert out["heights"] == "stack" and out["layers"]["99/0"]["thickness"] is None
    assert [out["layers"][k]["material"] for k in ("41/0", "49/0", "99/0")] == ["aluminum", "aluminum", None]
    assert out["materials"].keys() == {"silicon", "aluminum"} and out["layers"]["99/0"]["opacity"] == 1.0
    cat = material_catalog()["silicon"]
    assert out["materials"]["silicon"] == {k: cat[k] for k in ("color", "metalness", "roughness") if k in cat} | {
        k: cat[k] for k in ("opacity", "transmission", "ior") if k in cat}


def test_a_stack_with_an_oxide_envelope_gives_its_bodies(tmp_path):
    out = stack_json("gdsfactory_generic")
    bodies = out["bodies"]
    assert [(b["key"], b["zmin"], b["thickness"], b["material"]) for b in bodies] == [
        ("substrate", -5.0, 2.0, "silicon"), ("box", -3.0, 3.0, "sio2"), ("cladding", 0.0, 3.0, "sio2")]
    assert [b["name"] for b in bodies] == ["Substrate", "Buried oxide (BOX)", "Cladding"]
    assert {b["source"] for b in bodies} == {"explicit"}
    wg = '"1/0": {name: WG, zmin: 0.0, thickness: 0.22, material: silicon}'

    def oxide_bodies(name: str, box: str) -> list[dict]:   # a stack whose oxide: block gives the box ``box``
        (tmp_path / f"{name}.yaml").write_text(f"name: {name}\nunits: um\noxide:\n  box: {{{box}}}\n"
                                               f"  tox: {{thickness: 1.0}}\nlayers:\n  {wg}\n")
        return stack_json(tmp_path / f"{name}.yaml")["bodies"]

    film = oxide_bodies("nitride", "thickness: 2.0, material: silicon_nitride")[1]
    assert film["key"] == "box" and film["material"] == "silicon_nitride"
    assert not film["name"].startswith("Buried oxide")                        # a first film that is no oxide
    noisy = oxide_bodies("noisy", f"thickness: {0.1 + 0.2!r}")                # 0.30000000000000004
    assert noisy and all(b[k] == round(b[k], 6) for b in noisy for k in ("zmin", "thickness"))   # no float noise
    (tmp_path / "bare.yaml").write_text('name: bare\nunits: um\nlayers:\n  "1/0": {name: WG, zmin: 0.0, '
                                        'thickness: 0.22, material: silicon}\n')
    assert {b["source"] for b in stack_json(tmp_path / "bare.yaml")["bodies"]} == {"derived"}  # no oxide block
    cat = material_catalog()
    assert [b["color"] for b in bodies] == [cat["silicon"]["color"], cat["sio2"]["color"], cat["sio2"]["color"]]
    assert "sio2" in out["materials"]                                    # no layer of the stack is oxide
    assert stack_json({"1/0": {"zmin": 0.0, "thickness": 0.22}})["bodies"] == []
    (tmp_path / "s.lyp").write_text(stack_to_lyp(load_layer_stack("gdsfactory_generic").styles))
    assert stack_json(tmp_path / "s.lyp")["bodies"] == []
    hand = LayerStackSpec(styles={(1, 0): {"zmin": 0.0, "thickness": 0.22}})   # only the default envelope
    assert hand.oxide_source == "default" and stack_json(hand)["bodies"] == []


def _capture(html: str) -> dict:
    return json.loads(run_page(html, width=640, height=400, element="od-capture"))


def _oklab(css: str) -> tuple[float, float, float]:
    """OKLab of a ``#rrggbb`` colour from the published matrices: the test's own, not the viewer's code."""
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
              for c in (int(css[i:i + 2], 16) / 255 for i in (1, 3, 5))]
    m1 = ((0.4122214708, 0.5363325363, 0.0514459929), (0.2119034982, 0.6806995451, 0.1073969566),
          (0.0883024619, 0.2817188376, 0.6299787005))
    m2 = ((0.2104542553, 0.7936177850, -0.0040720468), (1.9779984951, -2.4285922050, 0.4505937099),
          (0.0259040371, 0.7827717662, -0.8086757660))
    lms = [sum(w * c for w, c in zip(row, linear)) ** (1 / 3) for row in m1]
    return tuple(sum(w * c for w, c in zip(row, lms)) for row in m2)


_HEX_SLACK = 2e-3   # one step of a hex channel moves the OKLab lightness by up to about 0.002


def _color_distance(a: str, b: str) -> float:
    """The preview's distance: OKLab with the lightness difference weighted 0.3."""
    (la, aa, ba), (lb, ab, bb) = _oklab(a), _oklab(b)
    return math.hypot(0.3 * (la - lb), aa - ab, ba - bb)


def test_the_chip_page_is_one_file_and_fetches_nothing(tmp_path):
    gds = mzi_mesh_gds(tmp_path, modes=4)
    html = chip_html(gds, {"1/0": {"name": "</script><b>", "zmin": 0, "thickness": 0.22},
                           "2/0": {"name": "<!--<script>", "zmin": 0.3, "thickness": 0.1}}, title="a</script>b")
    assert html.count('<script type="importmap">') == 1 and "<link" not in html
    assert not re.search(r'(src|href)="https?:', html) and "</script><b>" not in html and "<!--<script" not in html
    assert len(html) <= 1.37 * sum(map(len, chip_packs(gds).values())) + 3_300_000
    chip3d_text = (Path(optodraw.__file__).parent / "renderers" / "js" / "chip3d.js").read_text(encoding="utf-8")
    assert all(c in chip3d_text for c in GDS_LAYER_PALETTE)

    # A chip over the budget even at 1 um (10,000 squares): a warning with the count, the budget and the page's own
    # advice, which the page also gives its view. The page has no control that reaches a detail pack, so it embeds
    # one only when asked.
    array = array_gds(tmp_path, columns=100, rows=100)
    drawn = read_chip_pack(chip_packs(array, budget=50_000)["overview"])["triangles"]["drawn"]
    with pytest.warns(RuntimeWarning, match=rf"budget of 50,000 \({drawn:,} triangles drawn\)") as caught:
        page = chip_html(array, budget=50_000)
    data = json.loads(re.search(r'id="od-chip-data">(.*?)</script>', page).group(1))
    assert drawn > 50_000 and data["areaHint"] and any(data["areaHint"] in str(w.message) for w in caught)
    assert 'id="od-chip-overview"' in page and 'id="od-chip-detail"' not in page
    with pytest.warns(RuntimeWarning):
        assert 'id="od-chip-detail"' in chip_html(array, budget=50_000, detail=True)
    for bad in (0.05, 101, float("nan"), "tall"):                       # the height scale: 0.1 to 100
        with pytest.raises(ValueError, match="height_scale"):
            chip_html(gds, height_scale=bad)


@needs_chrome
def test_the_mesh_chip_draws_in_layers_and_instances(tmp_path):
    layers = stack_json("gdsfactory_generic")["layers"]
    layers["1/0"]["name"] = "a<!--<script>b"          # unescaped in a JSON block, this keeps the page from running
    out = _capture(chip_html(mzi_mesh_gds(tmp_path, modes=4), layers))
    assert out["ok"] and out["instancedMeshes"] >= 1 and out["noHeight"] == ["99/0"] and not out["guessed"]
    assert out["ms"]["page"] >= out["ms"]["first"]
    assert out["drawCalls"] <= len(out["layers"]) * 2                    # one group: the mzi cell
    assert 0.7 <= out["fill"] <= 0.95                                    # the start view frames the chip
    assert (out["bbox"]["1/0"][1], out["bbox"]["1/0"][4]) == pytest.approx((0.0, 0.22), abs=1e-4)
    stack = stack_json("gdsfactory_generic")["layers"]
    for key in ("47/0", "49/0"):
        zmin, thickness = stack[key]["zmin"], stack[key]["thickness"]
        assert (out["bbox"][key][1], out["bbox"][key][4]) == pytest.approx((zmin, zmin + thickness), abs=1e-4)
    tall = _capture(chip_html(mzi_mesh_gds(tmp_path, modes=4), layers, height_scale=4))   # 4 times as tall
    assert (tall["bbox"]["1/0"][1], tall["bbox"]["1/0"][4]) == pytest.approx((0.0, 0.88), abs=1e-4)
    assert 0.7 <= tall["fill"] <= 0.95                                   # the start view frames the taller chip


@needs_chrome
def test_with_no_stack_every_layer_draws_at_a_guessed_height(tmp_path):
    out = _capture(chip_html(mzi_mesh_gds(tmp_path, modes=4)))
    assert out["guessed"] and out["noHeight"] == [] and "99/0" in out["layers"] and out["cover"] == ["99/0"]
    assert out["bbox"]["99/0"][4] <= out["bbox"]["1/0"][1] + 1e-6        # the die rectangle lies below the rest
    assert out["bodies"] == [] and set(out["colors"]) == set(out["layers"])
    assert min(_color_distance(a, b) for a, b in itertools.combinations(out["colors"].values(), 2)) >= 0.08 - 1e-6


@needs_chrome
def test_the_preview_gives_every_component_its_own_colour(tmp_path):
    gds = docs_device_gds(tmp_path)
    out = _capture(chip_html(gds, "gdsfactory_generic"))
    assert out["ok"] and out["look"] == "distinct" and out["bodies"] == ["substrate", "box", "cladding"]
    colors = out["colors"]
    assert set(colors) == set(out["layers"]) | set(out["bodies"])
    assert min(_color_distance(a, b) for a, b in itertools.combinations(colors.values(), 2)) >= 0.08 - 1e-6
    assert all(0.5 - _HEX_SLACK <= _oklab(c)[0] <= 0.88 + _HEX_SLACK for c in colors.values())  # seen on either page
    assert colors["1/0"].lower() == "#ff9d9d"                 # a stack colour that is distinct and in the band stays
    assert colors["41/0"].lower() == "#7f8c8d"                # M1 keeps its grey: the layers choose before the bodies
    assert _color_distance(colors["cladding"], colors["1/0"]) >= 0.15   # the big see-through body is off its hue
    assert min(_color_distance(c, page) for c in colors.values() for page in ("#f5f7fb", "#13171c")) >= 0.08 - 1e-6
    # a stack colour too dark or too light takes a lightness in the band; the dark one keeps its hue, and so does
    # pure blue, which leaves the sRGB gamut at the band's lightness unless its colourfulness shrinks
    dark, light, blue = "#3a0028", "#fff0a0", "#0000ff"
    hand = _capture(chip_html(gds, {"1/0": {"zmin": 0, "thickness": 0.22, "color": dark},
                                    "3/0": {"zmin": 0, "thickness": 0.09, "color": light},
                                    "41/0": {"zmin": 0.5, "thickness": 0.5, "color": blue}}))["colors"]
    (l0, a0, b0), (l1, a1, b1) = _oklab(dark), _oklab(hand["1/0"])
    assert l0 < 0.5 - _HEX_SLACK <= l1 and abs(math.atan2(b1, a1) - math.atan2(b0, a0)) <= 0.05
    assert _oklab(light)[0] > 0.88 + _HEX_SLACK >= _oklab(hand["3/0"])[0]
    (_, a2, b2), (l3, a3, b3) = _oklab(blue), _oklab(hand["41/0"])
    assert l3 >= 0.5 - _HEX_SLACK and abs(math.atan2(b3, a3) - math.atan2(b2, a2)) <= 0.05
    assert out["meshes"] == len(out["layers"])                # one mesh a layer here: the bodies are not counted
    assert out["bodyBox"]["cladding"][1] == pytest.approx(0.0) and out["bodyBox"]["cladding"][4] == pytest.approx(3.0)
    assert out["bodyBox"]["box"][1] == pytest.approx(-3.0) and out["bodyBox"]["substrate"][1] == pytest.approx(-5.0)
    assert out["triangles"] == _drawn(read_chip_pack(chip_packs(gds)["overview"]), set(out["layers"]))  # no bodies
    # the same page in the materials look: the stack's own colours, the bodies still drawn, the same count
    stack = stack_json("gdsfactory_generic")
    own = {key: layer["color"] for key, layer in stack["layers"].items()}
    own |= {body["key"]: body["color"] for body in stack["bodies"]}
    materials = _capture(chip_html(gds, "gdsfactory_generic", look="materials"))
    assert materials["ok"] and materials["look"] == "materials" and materials["bodies"] == out["bodies"]
    assert materials["colors"] == {key: own[key].lower() for key in colors}
    assert materials["triangles"] == out["triangles"]


# A view straight down on the centre of the upper 49/0 pad of docs_device_gds, (0, 1) to (20, 11): the pixel at the
# canvas centre is the pad's top face. view.draw() renders at once, so the drawing buffer is read in the same task,
# before the page shows (and clears) it. A second view, in the "materials" look, gives its shading. Then a chip made
# by hand: one rectangle, 0..4 by 0..2, as a counter-clockwise ring on 1/0 and as a clockwise one on 2/0 (GDS Lens
# keeps a raw file's turn), and each wall's shade and normal per layer, by the wall's two ends in three x and z.
_TOP_VIEW = """const view = mountChipView(root, options);
  const info = await view.ready;
  const top = info.bbox["49/0"][4];
  view.controls.target.set(10, top, -6);                                   // three z is -y
  view.camera.position.set(10, top + 40, -6);
  view.controls.update();
  view.draw();
  const gl = view.renderer.getContext(), pixel = new Uint8Array(4);
  gl.readPixels(gl.drawingBufferWidth >> 1, gl.drawingBufferHeight >> 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
  const pad = view.chipGroup.children.find((mesh) => mesh.userData.key === "49/0").geometry.attributes;
  const kind = (a) => ({ type: a.array.constructor.name, normalized: a.normalized, itemSize: a.itemSize,
                         values: [...a.array] });
  const holder = document.body.appendChild(document.createElement("div"));
  const lit = mountChipView(holder, { ...options, look: "materials" });
  const litShading = (await lit.ready).shading;
  const { buildChip } = await import("optodraw/chip3d");
  const rect = (ring) => ({ fill: new Float32Array([0, 0, 4, 0, 4, 2, 0, 0, 4, 2, 0, 2]), rings: new Float32Array(ring),
                            starts: new Uint32Array([0, 4]) });
  const handChip = { units: "um", top: "hand", bbox: [0, 0, 4, 2], tolerance: null, overBudget: false, groups: [],
                     layers: [{ key: "1/0", ...rect([0, 0, 4, 0, 4, 2, 0, 2]) },
                              { key: "2/0", ...rect([0, 0, 0, 2, 4, 2, 4, 0]) }] };
  const slab = { zmin: 0, thickness: 1 };
  const built = await buildChip(handChip, { layers: { "1/0": slab, "2/0": slab } });
  const hand = {};
  for (const mesh of built.children) {
    const { position: p, color: c, normal: n } = mesh.geometry.attributes, walls = {};
    for (let v = 12; v < p.count; v += 6) { // after the two fill triangles' tops and bottoms: six vertices a wall
      const ends = [v, v + 1].map((u) => `${p.getX(u)},${p.getZ(u)}`).sort().join(" ");
      walls[ends] = [c.array[3 * v], n.array[3 * v], n.array[3 * v + 1], n.array[3 * v + 2]];
    }
    hand[mesh.userData.key] = walls;
  }
  capture({ ...info, pixel: [...pixel.subarray(0, 3)], lit: litShading, color: kind(pad.color),
            normal: pad.normal ? kind(pad.normal) : null, positions: [...pad.position.array], hand });
"""


@needs_chrome
def test_the_preview_shows_each_layer_in_its_listed_colour_in_any_light(tmp_path):
    gds = docs_device_gds(tmp_path)
    lines = "const view = mountChipView(root, options);\n  capture(await view.ready);\n"
    for theme in ("dark", "light"):                          # two worlds, each with its own lights and exposure
        html = chip_html(gds, "gdsfactory_generic", theme=theme)
        assert html.count(lines) == 1
        out = _capture(html.replace(lines, _TOP_VIEW))
        assert out["ok"] and out["shading"] == "fixed" and out["lit"] == "lit"
        listed = list(bytes.fromhex(out["colors"]["49/0"][1:]))
        assert all(abs(p - c) <= 3 for p, c in zip(out["pixel"], listed)), (theme, out["pixel"], listed)
    color, normal, xyz = out["color"], out["normal"], out["positions"]
    assert (color["type"], color["normalized"], color["itemSize"]) == ("Uint8Array", True, 3)
    assert normal and (normal["type"], normal["normalized"], normal["itemSize"]) == ("Int8Array", True, 3)
    grey, nor = color["values"], normal["values"]
    assert grey[:9] == [255] * 9 and grey[9:18] == [140] * 9   # the first top triangle, then its bottom (0.55)
    assert nor[:9] == [0, 127, 0] * 3                          # the first top triangle faces up: (0, 1, 0) normalised
    fills = grey.count(255) // 9                               # every top vertex is 255, and no other vertex is
    walls = range(6 * fills, len(grey) // 3)                   # a wall: two triangles, six vertices
    assert {tuple(nor[3 * v:3 * v + 3]) for v in walls} == {(127, 0, 0), (-127, 0, 0), (0, 0, 127), (0, 0, -127)}
    facing_x, facing_z = {}, {}   # the walls along y (by GDS x) and along x (by three z): shades and normals
    for v in walls[::6]:
        for axis, facing in ((0, facing_x), (2, facing_z)):
            values = {xyz[3 * (v + k) + axis] for k in range(6)}
            if len(values) == 1:
                facing.setdefault(values.pop(), set()).update(
                    (tuple(grey[3 * u:3 * u + 3]), tuple(nor[3 * u:3 * u + 3])) for u in range(v, v + 6))
    # 0.74 -/+ 0.12: the -x walls darker, the +x ones lighter, each with its outward normal
    assert facing_x == {0: {((158,) * 3, (-127, 0, 0))}, 20: {((219,) * 3, (127, 0, 0))}}
    # the upper pad, GDS y 1..11 (three z is -y): 0.74 -/+ 0.08, its y = 1 wall faces -y, its y = 11 wall +y
    assert facing_z[-1] == {((168,) * 3, (0, 0, 127))} and facing_z[-11] == {((209,) * 3, (0, 0, -127))}
    hand = out["hand"]                        # a clockwise ring's walls are shaded as a counter-clockwise ring's
    assert len(hand["1/0"]) == 4 and hand["2/0"] == hand["1/0"]


# A browser with no WebGL, from before the page's module runs; once the page has captured, the text it shows.
_NO_WEBGL = """<script>
HTMLCanvasElement.prototype.getContext = () => null;
const odWait = setInterval(() => {
  const value = document.getElementById("od-capture").value;
  if (!value) return;
  clearInterval(odWait);
  const shown = document.body.innerText;
  const out = document.body.appendChild(Object.assign(document.createElement("textarea"), { id: "od-test" }));
  out.hidden = true;
  out.value = JSON.stringify({ ...JSON.parse(value), shown });
}, 50);
</script>
"""


@needs_chrome
def test_stop_ends_the_build(tmp_path):
    html = chip_html(mzi_mesh_gds(tmp_path, modes=4))
    lines = "const view = mountChipView(root, options);\n  capture(await view.ready);\n"
    assert html.count(lines) == 1
    # a build that Stop did not end would add its meshes in the 400 ms after it
    out = _capture(html.replace(lines, "const view = mountChipView(root, options);\n  view.stop();\n"
                                "  const stopped = await view.ready;\n  await new Promise((r) => setTimeout(r, 400));\n"
                                "  const later = view.info().meshes;\n  await view.setHidden('47/0', true);\n"
                                "  capture({ ...stopped, later, afterHide: view.info().meshes });\n"))
    assert out["ok"] is False and out["stopped"] is True and out["meshes"] == 0 and out["later"] == 0
    assert out["afterHide"] == 0                               # Stop stays in effect: a hide does not restart the rest
    # a view that cannot start: the page says why in plain text, not only in the hidden capture
    module = '<script type="module">'
    assert html.count(module) == 1
    failed = json.loads(run_page(html.replace(module, _NO_WEBGL + module), width=640, height=400, element="od-test"))
    assert failed["ok"] is False and "WebGL" in failed["error"] and "WebGL" in failed["shown"]


# The view's own switch, pressed by the names of its buttons: what the view has before, in "materials", and back in
# "distinct" after a colour picked for 1/0 in "materials".
_LOOK_SWITCH = """const view = mountChipView(root, options);
  const first = await view.ready;
  const group = root.querySelector("#od-look");
  const buttons = [...group.querySelectorAll("button")];
  const press = (name) => {
    const looked = new Promise((resolve) => {
      view.addEventListener("look", (event) => resolve(event.detail.look), { once: true });
    });
    buttons.find((button) => button.textContent === name).click();
    return looked;
  };
  const seen = () => ({
    info: view.info(), environment: view.scene.environment !== null,
    geometries: view.chipGroup.children.map((mesh) => mesh.geometry.uuid),
    layerTypes: [...new Set(view.layerMeshes().map((mesh) => mesh.material.type))],
    pressed: Object.fromEntries(buttons.map((button) => [button.textContent, button.getAttribute("aria-pressed")])),
  });
  const start = seen();
  const lit = { event: await press("Materials"), ...seen() };
  view.setColor("1/0", "#123456");
  const back = { event: await press("Colours"), ...seen() };
  const refused = await view.setLook("glass").then(() => "resolved", (err) => err.message);
  view.dispose();                                       // a dead view: setLook resolves and changes nothing
  let dead;
  try {
    await view.setLook("materials");
    dead = { look: view.look, room: Boolean(view.environment) };
  } catch (err) {
    dead = { error: String(err.message) };
  }
  capture({ first, start, lit, back, refused, dead, role: group.getAttribute("role"),
            label: group.getAttribute("aria-label") });
"""


@needs_chrome
def test_the_look_switch_changes_materials_in_place(tmp_path):
    html = chip_html(docs_device_gds(tmp_path), "gdsfactory_generic")
    lines = "const view = mountChipView(root, options);\n  capture(await view.ready);\n"
    assert html.count(lines) == 1
    out = _capture(html.replace(lines, _LOOK_SWITCH))
    first, start, lit, back = out["first"], out["start"], out["lit"], out["back"]
    assert first["ok"] and first["look"] == "distinct" and (out["role"], out["label"]) == ("group", "View")
    assert start["pressed"] == {"Colours": "true", "Materials": "false"} and not start["environment"]
    stack = stack_json("gdsfactory_generic")
    own = {key: layer["color"].lower() for key, layer in stack["layers"].items()}
    own |= {body["key"]: body["color"].lower() for body in stack["bodies"]}
    info = lit["info"]                                    # Materials: the stack's colours, lit, with the room map
    assert lit["event"] == info["look"] == "materials" and info["shading"] == "lit" and lit["environment"]
    assert lit["layerTypes"] == ["MeshStandardMaterial"] and lit["geometries"] == start["geometries"]
    assert info["colors"]["41/0"] == own["41/0"] and info["colors"] == {key: own[key] for key in first["colors"]}
    assert info["colors"] != first["colors"] and lit["pressed"] == {"Colours": "false", "Materials": "true"}
    info = back["info"]                                   # Colours again: the preview's colours, and the picked one
    assert back["event"] == info["look"] == "distinct" and info["shading"] == "fixed" and not back["environment"]
    assert info["colors"] == {**first["colors"], "1/0": "#123456"} and back["layerTypes"] == ["MeshBasicMaterial"]
    assert back["geometries"] == start["geometries"] and back["pressed"] == start["pressed"]
    assert "glass" in out["refused"] and out["dead"] == {"look": "distinct", "room": False}


# A page message posted in the build's first slice, which the listener makes longer than a slice: a build that
# yields as a normal task lets the message run before its next entry.
_LONG_CHIP = """const view = mountChipView(root, options);
  let during = null;
  window.addEventListener("message", () => { during = view.state; }, { once: true });
  view.addEventListener("progress", () => {
    window.postMessage("od-probe", "*");
    const since = performance.now();
    while (performance.now() - since < 20);
  }, { once: true });
  capture({ ...(await view.ready), during });
"""


@needs_chrome
def test_a_long_chip_with_many_cells_fits_the_frame_and_builds_at_once(tmp_path):
    # 400 cells, each one taper on 1/0 placed twice: an outline of x 0..18 and y -1.5..1597.5 um, a column about 89
    # times as long as it is wide, drawn as 400 instanced meshes; at a 100 nm step the ripple falls on its zeros, so
    # each taper thins to its 4 corners (4,800 stored triangles, a 124 KB pack, a 3.2 MB page)
    html = chip_html(dense_chip_gds(tmp_path, cells=400, copies=2, tapers_per_cell=1, step_nm=100, tiny=False))
    lines = "const view = mountChipView(root, options);\n  capture(await view.ready);\n"
    assert html.count(lines) == 1
    out = _capture(html.replace(lines, _LONG_CHIP))
    assert out["ok"] and out["instancedMeshes"] == 400
    assert out["fill"] == pytest.approx(0.85, abs=0.01)  # exact on the limiting axis; a fit in rounds gave 0.006
    assert out["ms"]["build"] < 900                       # a yield after every entry waited at least 400 x 4 ms
    assert out["during"] == "building"                    # scheduler.yield() made the page's messages wait for the end


def _drawn(header, keys):
    """The contract's count for the pack layers ``keys``: 2 f + 2 n per ring set, times its placements."""
    def count(layer):
        return 2 * (len(layer["fill"]) // 6) + 2 * (len(layer["rings"]) // 2)

    return (sum(count(layer) for layer in header["layers"] if layer["key"] in keys)
            + sum(count(layer) * (len(group["placements"]) // 6)
                  for group in header["groups"] for layer in group["layers"] if layer["key"] in keys))


_DRIVE = """const view = mountChipView(root, options);
  const { readPack } = await import("optodraw/chip3d");
  const step = () => ({ info: view.info(), built: view.built() });
  await view.ready;
  const out = { first: step() };
  const materials = view.chipGroup.children.map((mesh) => mesh.material);         // the layers' and the bodies'
  out.first.unlit = { environment: view.scene.environment, types: materials.map((m) => m.type),
                      toneMapped: materials.map((m) => m.toneMapped) };
  await view.showBox(BOX);
  out.box = { ...step(), planes: view.chipGroup.children.map((mesh) => (mesh.material.clippingPlanes || []).length) };
  const [bx0, by0, bx1, by1] = BOX, cx = (bx0 + bx1) / 2, cy = (by0 + by1) / 2;
  const cut = view.chipGroup.children[0].material.clippingPlanes;       // a plane keeps a point at a distance >= 0
  const side = (x, y) => Math.min(...cut.map((p) => p.normal.x * x - p.normal.z * y + p.constant));
  const edges = (m) => [side(bx0 - m, cy), side(bx1 + m, cy), side(cx, by0 - m), side(cx, by1 + m)];
  out.box.inside = edges(-0.5).every((v) => v > 0);                  // half a micron inside each side is kept
  out.box.outside = edges(0.5).every((v) => v < 0);                  // half a micron outside each side is cut
  await view.setHidden("47/0", true);
  out.hidden = view.info().layers;
  await view.setHidden("47/0", false);
  out.shown = view.info().layers;
  try {
    readPack(new Uint8Array(options.chip, 0, options.chip.byteLength - 4));
    out.truncated = "read";
  } catch (err) {
    out.truncated = String(err.message);
  }
  // a second view: every layer with a height hidden and a box asked during its first build leaves nothing to make
  const second = mountChipView(document.body.appendChild(document.createElement("div")), options);
  second.setSolo("99/0");
  await second.showBox(BOX);
  const late = new Promise((resolve) => setTimeout(() => resolve(false), 500));
  const settled = await Promise.race([second.ready.then(() => true), late]);
  out.second = { state: second.state, settled };
  capture(out);
"""


@needs_chrome
def test_the_count_the_box_and_hide_match_what_is_built(tmp_path):
    gds = mzi_mesh_gds(tmp_path, modes=4)
    header = read_chip_pack(chip_packs(gds)["overview"])
    cell = header["groups"][0]
    a, b, c, d, tx, ty = map(float, cell["placements"][:6])
    x0, y0, x1, y1 = cell["bbox"]
    xs = [a * x + c * y + tx for x in (x0, x1) for y in (y0, y1)]
    ys = [b * x + d * y + ty for x in (x0, x1) for y in (y0, y1)]
    box = [min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1]           # the first mzi placement and a margin
    html = chip_html(gds, "gdsfactory_generic")
    lines = "const view = mountChipView(root, options);\n  capture(await view.ready);\n"
    assert html.count(lines) == 1
    out = _capture(html.replace(lines, _DRIVE.replace("BOX", json.dumps(box))))
    first, boxed = out["first"], out["box"]
    drawn = set(first["info"]["layers"])
    keys = {layer["key"] for layer in header["layers"]} | {
        layer["key"] for group in header["groups"] for layer in group["layers"]}
    assert first["info"]["triangles"] == first["built"]["triangles"] == _drawn(header, drawn)
    assert header["triangles"]["drawn"] - _drawn(header, keys - drawn) == _drawn(header, drawn)
    assert boxed["info"]["triangles"] == boxed["built"]["triangles"] < first["info"]["triangles"]
    assert boxed["info"]["layers"] == first["info"]["layers"]               # the box holds the whole placement
    assert boxed["info"]["clippingPlanes"] == 4 and set(boxed["planes"]) == {4}
    assert boxed["inside"] and boxed["outside"]                             # the planes keep the box and cut around it
    x0, y0, x1, y1 = header["bbox"]                                         # a body spans the chip's box; three z is -y
    slab = first["info"]["bodyBox"]["cladding"]
    assert (slab[0], slab[2], slab[3], slab[5]) == pytest.approx((x0, -y1, x1, -y0), abs=1e-3) and y0 != -y1
    unlit = first["unlit"]                                                  # the preview: no room map, no light at all
    assert unlit["environment"] is None and set(unlit["types"]) == {"MeshBasicMaterial"}
    assert set(unlit["toneMapped"]) == {False}
    for xmin, _, zmin, xmax, _, zmax in boxed["info"]["bbox"].values():   # three z is -y
        assert box[0] - 1e-3 <= xmin and xmax <= box[2] + 1e-3 and -box[3] - 1e-3 <= zmin and zmax <= -box[1] + 1e-3
    assert "47/0" not in out["hidden"] and out["shown"] == boxed["info"]["layers"]
    assert "truncated" in out["truncated"]
    assert out["second"] == {"state": "ready", "settled": True}           # never left in "building"


@needs_chrome
def test_mirrored_placements_draw_both_faces(tmp_path):
    out = _capture(chip_html(placed_gds(tmp_path)))
    xmin, _, zmin, xmax, _, zmax = out["bbox"]["1/0"]
    # the L (10 x 12) turned 90 degrees at (100, 0) and mirrored, doubled at (0, 50): x 0..100, y 0..50; three z is -y
    assert (xmin, zmin, xmax, zmax) == pytest.approx((0, -50, 100, 0), abs=1e-3)
    assert set(out["sides"]) == {2}                                    # THREE.DoubleSide
