"""The editor's "Import 3D look": the user's GLB, STL or STEP file in place of a selected part's mount."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from optodraw.app.server import create_app  # noqa: E402
from optodraw.hardware import catalog  # noqa: E402

GLB = catalog.models()["table_cell_m6_25"].path("glb")              # any GLB will do


@pytest.fixture()
def client() -> TestClient:
    test_client = TestClient(create_app())
    test_client.post("/api/scene/new", json={})
    return test_client


def test_a_file_sent_to_a_mirror_becomes_its_model_and_stays_in_the_workspace(client):
    from optodraw.app.api import _store

    mid = client.post("/api/component", json={"name": "Mirror"}).json()["id"]
    reply = client.post(f"/api/component/{mid}/look", params={"filename": "my km.glb"}, content=GLB.read_bytes())
    assert reply.status_code == 200
    entry = next(c for c in reply.json()["spec"]["components"] if c["id"] == mid)
    stored = Path(entry["look"]["path"])
    assert stored.read_bytes() == GLB.read_bytes()
    assert stored.is_relative_to(_store.workspaces.root)                # a temp folder is gone after a restart


def test_a_file_the_editor_cannot_use_is_refused(client):
    mid = client.post("/api/component", json={"name": "Mirror"}).json()["id"]
    assert client.post(f"/api/component/{mid}/look", params={"filename": "m.obj"}, content=b"v 0 0 0").status_code == 400
    assert client.post(f"/api/component/{mid}/look", params={"filename": "m.glb"}, content=b"not a glb").status_code == 400
    assert client.post("/api/component/ghost/look", params={"filename": "m.glb"}, content=GLB.read_bytes()).status_code == 404


def test_a_look_for_every_unit_of_a_model_goes_into_the_model_map(client, tmp_path, monkeypatch):
    """With all_units=1 the model map keeps the file in its models/ folder and the row of the part's model number
    takes it (its other keys and the other rows stay), and every part of the open scene with that model number, in a
    group too, takes the look in the one edit. With no map set, or for a part with no item, the call answers 400 and
    the scene and the map stay as they were."""

    # mutant: in import_look give the look to the chosen part only: the mirror in the group keeps its mount
    # mutant: in import_look give the look to every part with an item: the mirror of model AX-9 takes it
    # mutant: in save_model_look write the row with the look alone: the row of AM-1 loses its part
    # mutant: in import_look leave out the test of the map setting: the call with no map answers 200
    import json
    import os
    import stat

    from optodraw.app.session import _entries

    models = tmp_path / "models.json"
    models.write_text(json.dumps({"AM-1": {"part": "Mirror"}, "AX-9": {"part": "Mirror"}}), encoding="utf-8")
    models.chmod(0o664)                                     # a map that a lab shares: the group writes it too

    def mirror(item: dict | None = None) -> str:
        params = {"item": item} if item else {}
        return client.post("/api/component", json={"name": "Mirror", "params": params}).json()["id"]

    one = mirror({"code": "OPT-1", "model_number": "AM-1"})
    two = mirror({"code": "OPT-2", "model_number": "AM-1"})
    other = mirror({"code": "OPT-3", "model_number": "AX-9"})
    bare = mirror()
    assert client.post("/api/group", json={"ids": [two, other]}).status_code == 200

    def import_all(part_id: str):
        return client.post(f"/api/component/{part_id}/look", params={"filename": "my km.glb", "all_units": 1},
                           content=GLB.read_bytes())

    monkeypatch.delenv("OPTODRAW_INVENTORY_MODELS", raising=False)
    before = client.get("/api/scene").json()
    refused = import_all(one)
    assert refused.status_code == 400 and "OPTODRAW_INVENTORY_MODELS" in refused.json()["detail"]
    monkeypatch.setenv("OPTODRAW_INVENTORY_MODELS", str(models))
    assert import_all(bare).status_code == 400
    assert client.get("/api/scene").json() == before
    assert not (tmp_path / "models").exists()

    reply = import_all(one)
    assert reply.status_code == 200, reply.text
    entries = {entry["id"]: entry for entry in _entries(reply.json()["spec"]["components"])}
    assert entries[one]["look"] == entries[two]["look"]
    assert Path(entries[one]["look"]["path"]).read_bytes() == GLB.read_bytes()
    assert "look" not in entries[other] and "look" not in entries[bare]
    assert json.loads(models.read_text(encoding="utf-8")) == {
        "AM-1": {"part": "Mirror", "look": "models/AM-1.glb"}, "AX-9": {"part": "Mirror"}}
    assert (tmp_path / "models" / "AM-1.glb").read_bytes() == GLB.read_bytes()
    # the map keeps its mode, and the new file has the mode of any new file: the others of the lab still read both
    if os.name == "posix":                   # Windows keeps no group and other bits
        mask = os.umask(0)
        os.umask(mask)
        assert stat.S_IMODE(models.stat().st_mode) == 0o664
        assert stat.S_IMODE((tmp_path / "models" / "AM-1.glb").stat().st_mode) == 0o666 & ~mask


# -- the real editor page ------------------------------------------------------ #

from test_editor_layout_view import editor, needs_chrome  # noqa: E402, F401  (the module-scoped editor fixture)

FRAME = "document.getElementById('view3d').contentWindow"


def _filled(editor) -> list[str]:
    """The keys of the CAD models the 3D view has drawn, once its models have settled."""

    return editor.js(f"(async () => {{ const w = {FRAME}; if (!w || !w.__odFilledKeys) return null;"
                     " await w.__odModelsReady(); return w.__odFilledKeys(); })()") or []


@needs_chrome
def test_the_3d_view_draws_the_imported_look_in_place_of_the_mount(editor):
    editor.api("POST", "/api/scene/new", {})
    mid = editor.api("POST", "/api/component", {"name": "Mirror"})["id"]
    shape = f"document.querySelector('[data-component-id=\"{mid}\"]')"
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"!!{shape}")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    x, y = editor.js(f"(() => {{ const r = {shape}.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()")
    for kind in ("mousePressed", "mouseReleased"):                       # select the mirror as a user does
        editor.pipe.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
                         editor.session)
    link = "[...document.querySelectorAll('#props-form a')].find(a => a.textContent === 'Import 3D look')"
    editor.wait(f"!!{link}")
    editor.js("document.getElementById('btn-view-3d').click()")
    editor.wait(f"(() => {{ try {{ return !!{FRAME}.__odFilledKeys; }} catch (e) {{ return false; }} }})()")
    assert "mount_km100" in _filled(editor)

    editor.js(f"{link}.click()")
    data = base64.b64encode(GLB.read_bytes()).decode()
    editor.js("(() => { const input = document.getElementById('file-look'); const t = new DataTransfer();"
              f" t.items.add(new File([Uint8Array.from(atob('{data}'), c => c.charCodeAt(0))], 'my-km.glb'));"
              " input.files = t.files; input.dispatchEvent(new Event('change')); })()")
    editor.wait(f"(async () => {{ try {{ const w = {FRAME}; await w.__odModelsReady();"
                " return w.__odFilledKeys().some(k => k.startsWith('src-')); } catch (e) { return false; } })()")
    assert "mount_km100" not in _filled(editor)


@needs_chrome
def test_the_3d_view_picks_a_mount_with_its_part_and_drags_it_along(editor):
    editor.api("POST", "/api/scene/new", {})
    mid = editor.api("POST", "/api/component", {"name": "Mirror"})["id"]
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"!!document.querySelector('[data-component-id=\"{mid}\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    editor.js("document.getElementById('btn-view-3d').click()")
    editor.wait(f"(() => {{ try {{ return !!{FRAME}.__odFilledKeys; }} catch (e) {{ return false; }} }})()")
    assert "mount_km100" in _filled(editor)
    picked = editor.js(f"(() => {{ const w = {FRAME}; return w.__odPickables.filter((p) => p.userData.componentId === '{mid}')"
                       ".some((p) => { let found = false; p.traverse((o) => { if (o.userData.odModel"
                       " && o.userData.odModel.key === 'mount_km100') found = true; }); return found; }); })()")
    assert picked                                                         # a click on the mount selects the mirror
    assert "glass_mirror_flat_1in" in _filled(editor)
    glass = editor.js(f"(() => {{ const w = {FRAME}; return w.__odPickables.filter((p) => p.userData.componentId === '{mid}')"
                      ".some((p) => { let found = false; p.traverse((o) => { if (o.userData.odModel"
                      " && o.userData.odModel.key === 'glass_mirror_flat_1in') found = true; }); return found; }); })()")
    assert glass                                                          # and so does a click on its glass
    moved = editor.js(f"""(async () => {{ const w = {FRAME};
      w.postMessage({{ type: 'optodraw-highlight', id: '{mid}' }}, '*');
      await new Promise((r) => setTimeout(r, 200));
      const gizmo = w.__odGizmo, anchor = gizmo.object;
      const stack = w.__odPickables.find((p) => p.userData.componentId === '{mid}' && p !== anchor);
      stack.updateMatrixWorld(true);
      const before = stack.children[0].matrixWorld.elements[12];
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: true }});
      anchor.position.x += 5; anchor.updateMatrixWorld(true);
      gizmo.dispatchEvent({{ type: 'objectChange' }});
      stack.updateMatrixWorld(true);
      return stack.children[0].matrixWorld.elements[12] - before; }})()""")
    assert moved == pytest.approx(5.0)                                     # the mount rides along with the part
    lit = editor.js(f"""(async () => {{ const w = {FRAME};
      const {{ items, models }} = await (await fetch('/api/scene3d?light=0')).json();
      w.postMessage({{ type: 'optodraw-rebuild', items, models }}, '*');     // what the editor sends after an edit
      await new Promise((r) => setTimeout(r, 300));
      await w.__odModelsReady();
      let lit = 0;
      for (const p of w.__odPickables) if (p.userData.componentId === '{mid}') p.traverse((o) => {{
        if (o.isMesh && [].concat(o.material).some((m) => m.emissive && m.emissive.getHex() === 0x2563eb)) lit += 1; }});
      return lit; }})()""")
    assert lit > 0                                                         # the selected mirror keeps its highlight


@needs_chrome
def test_a_group_drag_in_3d_brings_each_parts_stack_and_a_rebuild_keeps_the_selection(editor):
    """Two selected mirrors: a drag of the first moves the second and its CAD stack by the same amount, and after
    the editor rebuilds the view both are still highlighted."""

    editor.api("POST", "/api/scene/new", {})
    one = editor.api("POST", "/api/component", {"name": "Mirror"})["id"]
    two = editor.api("POST", "/api/component", {"name": "Mirror", "params": {"center": [40, 0]}})["id"]
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"!!document.querySelector('[data-component-id=\"{two}\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    editor.js("document.getElementById('btn-view-3d').click()")
    editor.wait(f"(() => {{ try {{ return !!{FRAME}.__odFilledKeys; }} catch (e) {{ return false; }} }})()")
    assert "mount_km100" in _filled(editor)
    moved = editor.js(f"""(async () => {{ const w = {FRAME};
      w.postMessage({{ type: 'optodraw-highlight', ids: ['{one}', '{two}'] }}, '*');
      await new Promise((r) => setTimeout(r, 200));
      const gizmo = w.__odGizmo, held = gizmo.object;
      const of = (id, movable) => w.__odPickables.find((p) => p.userData.componentId === id
        && (p.userData.movable !== false) === movable);
      const anchor = of('{two}', true), stack = of('{two}', false);
      stack.updateMatrixWorld(true);
      const before = [anchor.position.x, stack.children[0].matrixWorld.elements[12]];
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: true }});
      held.position.x += 5; held.updateMatrixWorld(true);
      gizmo.dispatchEvent({{ type: 'objectChange' }});
      stack.updateMatrixWorld(true);
      return [held.userData.componentId, anchor.position.x - before[0],
              stack.children[0].matrixWorld.elements[12] - before[1]]; }})()""")
    assert moved == [one, pytest.approx(5.0), pytest.approx(5.0)]
    lit = editor.js(f"""(async () => {{ const w = {FRAME};
      const {{ items, models }} = await (await fetch('/api/scene3d?light=0')).json();
      w.postMessage({{ type: 'optodraw-rebuild', items, models }}, '*');
      await new Promise((r) => setTimeout(r, 300));
      await w.__odModelsReady();
      const lit = (id) => {{ let n = 0;
        for (const p of w.__odPickables) if (p.userData.componentId === id) p.traverse((o) => {{
          if (o.isMesh && [].concat(o.material).some((m) => m.emissive && m.emissive.getHex() === 0x2563eb)) n += 1; }});
        return n; }};
      return [lit('{one}'), lit('{two}')]; }})()""")
    assert min(lit) > 0                                                    # both parts keep their highlight
