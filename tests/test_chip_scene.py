"""A GDS part in the 3D page is one chip record that the chip engine (chip3d.js) draws: the page embeds each file's
pack once, and the part's meshes stand in the part's own frame at the stack's heights."""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import warnings
from typing import Any

import pytest

from optodraw import GDSModel, Scene
from optodraw.gds.chip_packing import chip_packs, read_chip_pack
from optodraw.gds.chip_view import stack_json
from optodraw.renderers.capture3d import find_chrome, run_page
from optodraw.renderers.interactive_scene import export_interactive_html
from optodraw.renderers.threejs_renderer import ThreeJsRenderer

from gds_layout_fixtures import docs_device_gds, mzi_mesh_gds, placed_gds

pytest.importorskip("gdsfactory")           # the parts' layer heights come from its generic PDK

needs_chrome = pytest.mark.skipif(not find_chrome(required=False), reason="needs Chrome, Chromium or Edge")


def walk(value):
    """Every dict in nested scene data, the outer ones first."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def chips_script(html: str) -> str:
    """The text of the page's od-chips block: a JSON object, chip key to base64 pack."""
    match = re.search(r'<script type="application/json" id="od-chips">(.*?)</script>', html, re.S)
    assert match, "the page holds no od-chips block"
    return match.group(1)


def _part(path, **kwargs) -> GDSModel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")       # the layers the generic PDK gives no style
        return GDSModel(str(path), **kwargs)


def editable_page(*parts: GDSModel) -> str:
    """The editor's 3D page (the editor bridge and the rebuild entry) of a scene with these parts."""
    scene = Scene(title="chips", width=400, height=200, platform="free_space")
    for part in parts:
        scene.add(part)
    return ThreeJsRenderer(scene, editable=True).render()


def page_script(html: str, body: str) -> Any:
    """What ``body`` returns, through JSON: the body of an async function run at the end of the page's module, after
    its first build, so it sees the page's own names (odChipList, renderer, odContent, ...). It also has
    ``frames(n)``, which waits n frames, and ``until(test)``, which waits until test() is true."""
    script = (
        "\n(async () => {\n"
        "  const out = document.body.appendChild(Object.assign(document.createElement('textarea'), "
        "{ id: 'od-test', hidden: true }));\n"
        "  const frames = async (n) => {\n"
        "    for (let i = 0; i < n; i++) await new Promise((r) => requestAnimationFrame(r));\n"
        "  };\n"
        "  const until = async (test) => {\n"
        "    for (let i = 0; i < 600 && !test(); i++) await new Promise((r) => setTimeout(r, 50));\n"
        "    if (!test()) throw new Error('timed out');\n"
        "  };\n"
        "  try { out.value = JSON.stringify(await (async () => {\n" + body + "\n  })()); }\n"
        "  catch (error) { out.value = 'error: ' + ((error && error.stack) || error); }\n"
        "})();\n")
    end = html.rindex("</script>")                        # the end of the page's module
    value = run_page(html[:end] + script + html[end:], width=640, height=400, element="od-test", timeout=120)
    assert value and not value.startswith("error:"), value or "the script wrote nothing"
    return json.loads(value)


def test_a_gds_part_is_one_chip_record_and_its_file_is_embedded_once(tmp_path, monkeypatch):
    gds = mzi_mesh_gds(tmp_path, modes=4)
    scene = Scene(title="chips", width=400, height=200, platform="free_space")
    scene.add(_part(gds, center=(-100, 0)))
    scene.add(_part(gds, center=(100, 0)))

    slow = []                                           # a call a caller's own except clause hides is counted too

    def geometry_3d(self):
        slow.append(self)
        raise AssertionError("geometry_3d is on the page's path: seconds of Python on a large chip")

    monkeypatch.setattr(GDSModel, "geometry_3d", geometry_3d)
    renderer = ThreeJsRenderer(scene, strict=True)      # strict: a shape the page does not draw in full raises
    data = renderer._collect_scene_data()
    records = [r for r in walk(data) if r.get("shape") == "chip"]
    assert len(records) == 2 and not [r for r in walk(data) if r.get("shape") == "extruded_polygon"]
    assert all("source" not in r and "cell" not in r and r["chip"] == records[0]["chip"] for r in records)
    packs = json.loads(chips_script(renderer.render()))
    assert len(packs) == 1 and read_chip_pack(base64.b64decode(packs[records[0]["chip"]]))["top"] == "top"

    plain = ThreeJsRenderer(Scene(title="plain", width=100, height=100, platform="free_space")).render()
    assert 'id="od-chips"' not in plain and "optodraw/chip3d" not in plain and 'id="od-chip-info"' not in plain

    assert _part(gds, process_context=True).chip_record_3d() is None
    layers = _part(gds, layer_stack={(47, 0): {"visible": False}}).chip_record_3d()["stack"]["layers"]
    assert layers["47/0"]["visible"] is False and layers["1/0"]["visible"] is True
    assert (layers["47/0"]["zmin"], layers["47/0"]["thickness"]) == pytest.approx((1.1, 0.75))   # keeps its height
    assert layers["99/0"]["zmin"] is None and layers["99/0"]["thickness"] is None                # no height
    assert 'id="od-chips"' in export_interactive_html(scene) and not slow                      # the sidebar page too


def test_a_part_whose_pack_fails_keeps_its_polygons(tmp_path, monkeypatch):
    import optodraw.gds.chip_packing as chip_packing

    def broken(*args, **kwargs):
        raise ValueError("the pack broke\nand this line is not in the warning")

    monkeypatch.setattr(chip_packing, "overview_pack", broken)
    scene = Scene(title="no pack", width=100, height=100, platform="free_space")
    scene.add(_part(docs_device_gds(tmp_path), label="pn"))
    renderer = ThreeJsRenderer(scene)
    with pytest.warns(RuntimeWarning, match=r"straight_pn\.gds: .*the pack broke$"):
        data = renderer._collect_scene_data()
        html = renderer.render()
    assert [r for r in walk(data) if r.get("shape") == "extruded_polygon"]
    assert not [r for r in walk(data) if r.get("shape") == "chip"] and 'id="od-chips"' not in html


@needs_chrome
def test_the_chip_record_draws_at_the_stack_heights_in_the_part_frame(tmp_path):
    gds = docs_device_gds(tmp_path)
    whole = _part(gds, center=(-30, 0), z_exaggeration=3)
    cropped = _part(gds, center=(30, 0), z_exaggeration=3, crop_region=(4, -6, 16, 6), label="cut")
    scene = Scene(title="chip frames", width=200, height=100, platform="free_space")
    scene.add(whole)
    scene.add(cropped)
    renderer = ThreeJsRenderer(scene)
    cut = [item for item in renderer._collect_scene_data() if item.get("label") == "cut"]
    assert cropped.chip_record_3d() is None and [r for r in walk(cut) if r.get("shape") == "extruded_polygon"]
    value = run_page(renderer.render(), width=640, height=400, element="od-chip-info", timeout=120)
    assert value, "the page wrote no od-chip-info"
    (first,) = json.loads(value)                          # one chip part: the cropped one draws its polygons
    assert first["look"] == "distinct" and first["error"] is None and first["overBudget"] is False
    assert first["depthWrite"] and all(first["depthWrite"])    # opacity 0.8: every layer hides what is behind it

    generic = stack_json("gdsfactory_generic")["layers"]
    drawn = {r["key"] for r in whole.layer_records()} - set(whole.layers_without_height())
    assert set(first["layers"]) == drawn
    for key, box in first["layers"].items():
        zmin, thickness = generic[key]["zmin"], generic[key]["thickness"]
        assert (box[2], box[5]) == pytest.approx((3 * zmin, 3 * (zmin + thickness)), abs=1e-4), key

    header = read_chip_pack(chip_packs(gds, cell=whole.layout_cell())["overview"])
    rings = next(layer["rings"] for layer in header["layers"] if layer["key"] == "1/0").reshape(-1, 2)
    (x0, y0), (x1, y1) = whole.file_to_local(*rings.min(axis=0)), whole.file_to_local(*rings.max(axis=0))
    assert [first["layers"]["1/0"][i] for i in (0, 1, 3, 4)] == pytest.approx([x0, y0, x1, y1], abs=1e-3)


@needs_chrome
def test_an_edit_rebuilds_only_the_changed_chip_and_refits(tmp_path):
    gds = mzi_mesh_gds(tmp_path, modes=4)
    html = editable_page(_part(gds, center=(-100, 0), label="one"), _part(gds, center=(100, 0), label="two"))
    seen = page_script(html, r"""
      const [one, two] = odChipList.map((entry) => entry.holder);
      const sid = odExpandSceneData(sceneData).find((item) => item.label === 'two').sid;
      const info = () => document.getElementById('od-chip-info').value;
      const part = () => JSON.parse(info()).find((p) => p.part === sid);
      const edit = (change) => {          // the scene's items, with this change to part two's 1/0 layer
        const items = JSON.parse(JSON.stringify(odExpandSceneData(sceneData)));
        Object.assign(items.find((item) => item.label === 'two').geometry.stack.layers['1/0'], change);
        return items;
      };
      const drawn = (change) => odDistinctStack(edit(change).find((item) => item.label === 'two').geometry.stack)
        .layers['1/0'].color;
      const geometries = async () => { await frames(3); return renderer.info.memory.geometries; };
      const markers = () => [one.children[0].userData.marker, two.children[0].userData.marker];
      const base = await geometries();
      one.children[0].userData.marker = 'one';           // on each chip group: a new chip has none
      two.children[0].userData.marker = 'two';

      __odRebuild(sceneData);
      const same = { markers: markers(), geometries: await geometries() };

      let before = info();
      __odRebuild(edit({ color: '#2040ff' }));
      const colour = { changed: info() !== before, markers: markers(), drawn: part().colors['1/0'],
                       want: drawn({ color: '#2040ff' }) };

      before = info();
      __odRebuild(edit({ thickness: 8 }));
      const onScreen = two.children.length === 1 && two.children[0].userData.marker === 'two';
      await until(() => info() !== before);
      const box = new THREE.Box3().setFromObject(odContent.children.find((anchor) => anchor.children.includes(two)));
      const tall = { onScreen, markers: markers(), top: part().layers['1/0'][5],
                     boxed: window.__odChipBox.containsBox(box), geometries: await geometries() };

      before = info();
      __odRebuild(edit({ thickness: 6, color: '#ff3020' }));
      __odRebuild(edit({ thickness: 4, color: '#20c040' }));
      await until(() => info() !== before);
      const twice = { drawn: part().colors['1/0'], want: drawn({ color: '#20c040' }),
                      first: drawn({ color: '#ff3020' }), top: part().layers['1/0'][5], groups: two.children.length,
                      geometries: await geometries() };
      return { base, same, colour, tall, twice };""")
    base = seen["base"]
    assert seen["same"] == {"markers": ["one", "two"], "geometries": base}          # the same items build no chip
    colour = seen["colour"]       # a colour: the same meshes take new materials at once
    assert colour["changed"] and colour["markers"] == ["one", "two"] and colour["drawn"] == colour["want"]
    tall = seen["tall"]           # a height: a new chip, the old one drawn until it is in, then the scene round it
    assert tall["onScreen"] and tall["markers"] == ["one", None]
    assert tall["top"] == pytest.approx(8.0, abs=1e-4) and tall["boxed"] and tall["geometries"] == base
    twice = seen["twice"]         # two edits in a row: the last is drawn, and nothing of the first stays
    assert twice["drawn"] == twice["want"] != twice["first"] and twice["top"] == pytest.approx(4.0, abs=1e-4)
    assert twice["groups"] == 1 and twice["geometries"] == base


@needs_chrome
def test_the_editor_messages_of_the_first_build_take_effect_in_their_order(tmp_path):
    # the editor's older rebuild comes during the first build, which keeps it; a newer one comes in the page's last
    # synchronous run after that build, before the kept messages are given again: the newer one must win
    html = editable_page(_part(mzi_mesh_gds(tmp_path, modes=4), label="one"))
    first, rebuild = "await odChipsPrepare(sceneData);\n", "window.__odRebuild = odRebuild;\n"
    assert html.count(first) == html.count(rebuild) == 1
    send = ("const odTestSend = (color) => {\n"
            "  const items = JSON.parse(JSON.stringify(odExpandSceneData(sceneData)));\n"
            "  items.find((item) => item.label === 'one').geometry.stack.layers['1/0'].color = color;\n"
            "  window.postMessage({ type: 'optodraw-rebuild', items }, '*');\n"
            "};\n")
    html = html.replace(first, send + "odTestSend('#2040ff');\n" + first + "odTestSend('#20c040');\n")
    # the colour of each rebuild the editor bridge makes
    html = html.replace(rebuild, rebuild + (
        "const odTestRebuilds = [];\n"
        "{\n"
        "  const real = window.__odRebuild;\n"
        "  window.__odRebuild = (items, ...rest) => {\n"
        "    odTestRebuilds.push(items.find((item) => item.label === 'one').geometry.stack.layers['1/0'].color);\n"
        "    return real(items, ...rest);\n"
        "  };\n"
        "}\n"))
    seen = page_script(html, r"""
      await frames(3);
      const drawn = (color) => {           // the colour the page draws for 1/0 given this one
        const items = JSON.parse(JSON.stringify(odExpandSceneData(sceneData)));
        const geo = items.find((item) => item.label === 'one').geometry;
        geo.stack.layers['1/0'].color = color;
        return odDistinctStack(geo.stack).layers['1/0'].color;
      };
      const shown = JSON.parse(document.getElementById('od-chip-info').value)[0].colors['1/0'];
      return { rebuilds: odTestRebuilds, shown, newer: drawn('#20c040'), older: drawn('#2040ff') };""")
    assert seen["rebuilds"] == ["#2040ff", "#20c040"]                   # in their order, each once
    assert seen["shown"] == seen["newer"] != seen["older"]


@needs_chrome
def test_the_chip_frame_matches_the_polygons_for_scale_offset_and_rotation(tmp_path, monkeypatch):
    import gdstk

    lib = gdstk.Library()
    cell = lib.new_cell("TOP")    # the cell's box is 90..130 by 40..60: its centre is not on y = 0
    cell.add(gdstk.rectangle((100, 50), (130, 60), layer=1), gdstk.rectangle((90, 40), (95, 45), layer=2))
    lib.write_gds(str(tmp_path / "frames.gds"))
    scene = Scene(title="frames", width=400, height=200, platform="free_space")
    # a GDS part with a negative scale reads no polygons (it draws its fallback box), so the scales here are positive
    scene.add(_part(tmp_path / "frames.gds", center=(-60, 20), scale=2, angle=90))
    scene.add(_part(tmp_path / "frames.gds", center=(60, -20), scale=1.5, z_exaggeration=3))
    value = run_page(ThreeJsRenderer(scene).render(), width=640, height=400, element="od-chip-info", timeout=120)
    chips = {part["part"]: part["world"] for part in json.loads(value)}

    monkeypatch.setattr(GDSModel, "chip_record_3d", lambda self: None)      # the page draws the polygons
    polygons = page_script(ThreeJsRenderer(scene).render(), r"""
      const boxes = {};
      for (const anchor of odContent.children.filter((child) => child.userData.odSid)) {
        const box = new THREE.Box3().setFromObject(anchor);
        boxes[anchor.userData.odSid] = [...box.min.toArray(), ...box.max.toArray()];
      }
      return boxes;""")
    assert set(chips) == set(polygons) == {"gdsmodel1", "gdsmodel2"}
    for part, box in chips.items():
        assert box == pytest.approx(polygons[part], abs=1e-3), part


@needs_chrome
def test_photoreal_look_and_glb_flatten_restore_the_chips(tmp_path):
    scene = Scene(title="looks", width=400, height=200, platform="free_space")
    scene.add(_part(mzi_mesh_gds(tmp_path, modes=4)))
    scene.add(_part(placed_gds(tmp_path), center=(0, 200)))    # its cell L has a mirrored copy
    # the page of export_interactive_html: the 3D page's bar, with the sidebar that selects and colours a part
    seen = page_script(export_interactive_html(scene), r"""
      const holder = odChipList[0].holder;
      const info = () => JSON.parse(document.getElementById('od-chip-info').value)[0];
      const look = () => info().look;
      const meshes = () => { const out = []; holder.traverse((o) => { if (o.isMesh) out.push(o); }); return out; };
      const ids = () => meshes().map((m) => m.geometry.uuid).sort().join();
      const instanced = () => meshes().filter((m) => m.isInstancedMesh).length;
      const geometries = async () => { await frames(3); return renderer.info.memory.geometries; };
      const vertices = (m) => (m.isInstancedMesh ? m.count : 1) * m.geometry.attributes.position.count;
      const perKey = (list) => {          // each layer's vertices, every copy counted
        const sum = {};
        for (const m of list) sum[m.userData.key] = (sum[m.userData.key] || 0) + vertices(m);
        return sum;
      };
      const pressed = () => document.getElementById('btn-chip-look').getAttribute('aria-pressed');
      const base = await geometries(), first = ids(), copies = instanced();

      await odChipsLook('materials');
      const materials = { look: look(), lit: meshes().every((m) => m.material.isMeshStandardMaterial),
                          same: ids() === first, geometries: await geometries(), pressed: pressed() };
      odChipsLook(null);
      const preview = { look: look(), groups: holder.children.length,
                        unlit: meshes().every((m) => m.material.isMeshBasicMaterial), same: ids() === first,
                        geometries: await geometries() };

      const want = perKey(meshes());
      // the chip whose cell has a mirrored copy (an instance matrix with a negative determinant)
      const copy = new THREE.Matrix4();
      const mirrors = (o) => o.isInstancedMesh
        && Array.from({ length: o.count }, (_, c) => o.getMatrixAt(c, copy).determinant()).some((d) => d < 0);
      const placed = odChipList.find((entry) => entry.holder.getObjectsByProperty('isInstancedMesh', true)
        .some(mirrors));
      const faces = (holder) => {         // [agree, disagree]: each triangle's cross product against its stored normal
        const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3();
        const out = [0, 0];
        holder.traverse((m) => {
          if (!m.isMesh) return;
          const { position, normal } = m.geometry.attributes;
          for (let i = 0; i < position.count; i += 3) {
            a.fromBufferAttribute(position, i);
            b.fromBufferAttribute(position, i + 1).sub(a);
            c.fromBufferAttribute(position, i + 2).sub(a);
            out[b.cross(c).dot(n.fromBufferAttribute(normal, i)) > 0 ? 0 : 1]++;
          }
        });
        return out;
      };
      const undo = odChipsFlatten();      // from the Colours view: the file takes the stack's lit materials
      const flat = meshes();
      const attributes = (m) => m.geometry.attributes.position && !m.geometry.attributes.color
                                && m.geometry.attributes.normal.array instanceof Float32Array;
      const flattened = { instanced: instanced(), want, got: perKey(flat), attributes: flat.every(attributes),
                          lit: flat.every((m) => m.material.isMeshStandardMaterial), mirrored: Boolean(placed),
                          faces: placed ? faces(placed.holder) : null };
      await frames(2);
      undo();
      const back = { instanced: instanced(), same: ids() === first, geometries: await geometries(), look: look(),
                     unlit: meshes().every((m) => m.material.isMeshBasicMaterial) };

      // while an export holds the chips, a look switch, then a colour edit, waits for its undo: no mesh keeps a
      // material that a relook of the plain meshes freed
      const freed = new Set(), free = THREE.Material.prototype.dispose;
      THREE.Material.prototype.dispose = function () { freed.add(this); return free.call(this); };
      const kept = () => meshes().every((m) => !freed.has(m.material));
      let release = odChipsFlatten();
      odChipsUserLook('distinct');
      release();
      const switched = { look: look(), kept: kept(), unlit: meshes().every((m) => m.material.isMeshBasicMaterial) };
      odChipsUserLook(null);
      const items = JSON.parse(JSON.stringify(odExpandSceneData(sceneData)));
      const part = items.find((item) => item.geometry && item.geometry.shape === 'chip');
      part.geometry.stack.layers['1/0'].color = '#2040ff';
      release = odChipsFlatten();
      __odRebuild(items);
      release();
      const recoloured = { kept: kept(), drawn: info().colors['1/0'],
                           want: odDistinctStack(part.geometry.stack).layers['1/0'].color };
      THREE.Material.prototype.dispose = free;

      // Photoreal while the chip builds again (a new height): the render waits for it, and takes the Materials look
      const tall = JSON.parse(JSON.stringify(odExpandSceneData(sceneData)));
      tall.find((item) => item.geometry && item.geometry.shape === 'chip').geometry.stack.layers['1/0'].thickness = 8;
      __odRebuild(tall);
      const photoreal = { building: odChipList.some((c) => !c.done) }, studio = odStudio.render;
      odStudio.render = async () => {                // in place of the studio renderer's workers
        Object.assign(photoreal, { done: odChipList.every((c) => c.done),
                                   lit: meshes().every((m) => m.material.isMeshStandardMaterial) });
        return 'data:,';
      };
      await odStartRender();
      odStudio.render = studio;
      odExitRender();
      photoreal.look = look();

      // the editor's selection highlight on an unlit chip material: the colour changes, and comes back
      const picked = meshes()[0], hex = () => picked.material.color.getHexString();
      const plain = hex();
      odHighlightMaterial(picked, true);
      const lit = hex();
      odHighlightMaterial(picked, false);
      const highlight = { changed: lit !== plain, restored: hex() === plain };

      // the sidebar: the part's row tints its chip; a colour given while it is selected stays when the selection goes
      const id = Object.keys(componentHighlightSets)
        .find((key) => [...componentHighlightSets[key]].some((o) => o.children.includes(holder)));
      const row = [...document.querySelectorAll('.component-row')].find((r) => r.dataset.componentId === id);
      const shown = () => meshes()[0].material.color.getHexString();
      const sidebar = { before: shown() };
      row.click();
      sidebar.selected = shown();
      applySelectionHighlight(null);
      sidebar.deselected = shown();
      row.click();
      const colour = document.getElementById('author-color');
      colour.value = '#10a0e0';
      colour.dispatchEvent(new Event('input'));
      applySelectionHighlight(null);
      sidebar.authored = shown();
      return { base, copies, materials, preview, flattened, back, switched, recoloured, photoreal, highlight,
               sidebar };""")
    base = seen["base"]
    assert seen["copies"] > 0                                          # the mesh's cell is drawn by instances
    assert seen["materials"] == {"look": "materials", "lit": True, "same": True, "geometries": base,
                                 "pressed": "false"}                   # no rebuild; the button keeps the user's view
    assert seen["preview"] == {"look": "distinct", "groups": 1, "unlit": True, "same": True, "geometries": base}
    flattened = seen["flattened"]
    assert flattened["instanced"] == 0 and flattened["attributes"] and flattened["got"] == flattened["want"]
    assert flattened["lit"]                                            # the GLB has the Materials look, no shades
    # the mirrored copy is the right way round: every face of the placed chip turns as its stored normal says
    agree, disagree = flattened["faces"]
    assert flattened["mirrored"] and agree > 0 and disagree == 0
    assert seen["back"] == {"instanced": seen["copies"], "same": True, "geometries": base, "look": "distinct",
                            "unlit": True}
    assert seen["switched"] == {"look": "distinct", "kept": True, "unlit": True}
    recoloured = seen["recoloured"]
    assert recoloured["kept"] and recoloured["drawn"] == recoloured["want"]
    assert seen["photoreal"] == {"building": True, "done": True, "lit": True, "look": "distinct"}
    assert seen["highlight"] == {"changed": True, "restored": True}
    sidebar = seen["sidebar"]                                          # the unlit chip shows the sidebar's selection
    assert sidebar["selected"] != sidebar["before"] == sidebar["deselected"] and sidebar["authored"] == "10a0e0"


# The chip view of the page: the look on screen of each step, through its toolbar button (a page of its own) or the
# editor's message (an editable page), with the chip's geometries and whether its layers are lit.
_CHIP_VIEW = r"""
      const info = () => JSON.parse(document.getElementById('od-chip-info').value)[0];
      const meshes = () => {
        const out = [];
        odChipList[0].holder.traverse((o) => { if (o.isMesh) out.push(o); });
        return out;
      };
      const ids = () => meshes().map((m) => m.geometry.uuid).sort().join();
      const first = ids();
      const toggle = () => {              // the toolbar button: its name and its pressed state
        const b = document.getElementById('btn-chip-look');
        return b && [b.textContent.trim(), b.getAttribute('aria-pressed')];
      };
      const step = async (change) => {
        await change();
        return { look: info().look, same: ids() === first,
                 lit: meshes().every((m) => m.material.isMeshStandardMaterial), button: toggle() };
      };
      CHANGES"""
_BY_BUTTON = """const button = document.getElementById('btn-chip-look');
      const start = await step(() => {});
      return { start, materials: await step(() => button.click()), distinct: await step(() => button.click()) };"""
_BY_MESSAGE = """const send = (look) => async () => {
        window.postMessage({ type: 'optodraw-chip-look', look }, '*');
        await until(() => info().look === look);
      };
      return { materials: await step(send('materials')), distinct: await step(send('distinct')) };"""


@needs_chrome
def test_the_page_lets_the_user_choose_the_chip_view(tmp_path):
    gds = docs_device_gds(tmp_path)
    scene = Scene(title="views", width=200, height=100, platform="free_space")
    scene.add(_part(gds))
    html = ThreeJsRenderer(scene).render()
    assert html.count('id="btn-chip-look" aria-pressed="false"') == 1 and "let odChipUserLook = null;" in html
    materials = ThreeJsRenderer(scene, chip_look="Materials").render()
    assert "let odChipUserLook = \"materials\";" in materials and 'id="btn-chip-look" aria-pressed="true"' in materials
    with pytest.raises(ValueError, match="chip_look"):
        ThreeJsRenderer(scene, chip_look="glass")
    plain = ThreeJsRenderer(Scene(title="plain", width=100, height=100, platform="free_space")).render()
    assert 'id="btn-chip-look"' not in plain and "odChipUserLook" not in plain        # no GDS part, no control

    seen = page_script(html, _CHIP_VIEW.replace("CHANGES", _BY_BUTTON))
    # a toggle with a fixed name, as Labels: pressed in the Materials view
    assert seen["start"] == {"look": "distinct", "same": True, "lit": False, "button": ["Materials", "false"]}
    assert seen["materials"] == {"look": "materials", "same": True, "lit": True, "button": ["Materials", "true"]}
    assert seen["distinct"] == seen["start"]
    sent = page_script(editable_page(_part(gds)), _CHIP_VIEW.replace("CHANGES", _BY_MESSAGE))
    assert sent["materials"] == {"look": "materials", "same": True, "lit": True, "button": None}
    assert sent["distinct"] == {"look": "distinct", "same": True, "lit": False, "button": None}


def test_the_page_script_parses(tmp_path):
    # the page's module is put together from several blocks: a name two of them declare stops the whole page, which
    # a check of each block alone does not see
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed; cannot parse-check JavaScript")
    gds = docs_device_gds(tmp_path)
    chip = Scene(title="chip", width=200, height=100, platform="free_space")
    chip.add(_part(gds))
    plain = Scene(title="plain", width=100, height=100, platform="free_space")
    pages = {"chip": ThreeJsRenderer(chip).render(), "editable chip": editable_page(_part(gds)),
             "no gds part": ThreeJsRenderer(plain).render(), "interactive chip": export_interactive_html(chip)}
    for name, html in pages.items():
        modules = re.findall(r'<script type="module">(.*?)</script>', html, re.S)
        assert modules, name
        for i, body in enumerate(modules):
            path = tmp_path / f"{name.replace(' ', '-')}-{i}.mjs"
            path.write_text(body, encoding="utf-8")
            result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            assert result.returncode == 0, f"the {name} page's module {i} does not parse:\n{result.stderr}"
