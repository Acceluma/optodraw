"""An assembly in the real editor page: one selection, one move handle, one body."""

from __future__ import annotations

import copy
import math
import re
import time

import pytest

pytest.importorskip("fastapi")

from optodraw import Assembly, Beam, Laser, Lens, Mirror, Scene  # noqa: E402
from optodraw.schema import scene_from_spec  # noqa: E402

from test_editor_layout_view import STATIC, editor, needs_chrome  # noqa: E402, F401  (the module-scoped editor fixture)

FRAME = "document.getElementById('view3d').contentWindow"


def _bench() -> Scene:
    """A made-up source: a laser, a lens and a fold mirror, with a beam from the laser to the lens."""

    scene = Scene(title="source", width=120, height=60, platform="free_space")
    laser = scene.add(Laser(center=(-30, 0), label="laser"))
    lens = scene.add(Lens(center=(0, 0), focal_length=40, label="lens"))
    scene.add(Mirror(center=(30, 0), angle=45, label="mirror"))
    scene.add(Beam((laser, "out"), (lens, "in")))
    return scene


def _two_uses() -> dict:
    scene = Scene(title="two sources", width=300, height=200, platform="free_space")
    scene.add(Assembly(_bench(), name="source", center=(-60, 40), label="one"))
    scene.add(Assembly(_bench(), name="source", center=(60, -40), label="two"))
    scene.add(Mirror(center=(0, 0), label="fold"))
    return scene.to_spec()


def _open_3d(editor, spec: dict) -> None:
    editor.api("POST", "/api/scene", {"spec": spec, "whole": True})
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait("!!document.querySelector('[data-component-id=\"one\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    editor.js("document.getElementById('btn-view-3d').click()")
    editor.wait(f"(() => {{ try {{ return !!{FRAME}.__odFilledKeys; }} catch (e) {{ return false; }} }})()")
    editor.js(f"(async () => {{ await {FRAME}.__odModelsReady(); }})()")


@needs_chrome
def test_the_3d_view_selects_and_moves_an_assembly_as_one_body(editor):
    """A click target of any inner part carries the use's id; the move handle sits on the use's own pivot; a drag
    carries every inner part, its CAD stack and its inner beam, and tells the editor the use's id and centre; the
    other use stays; after the editor builds the view again the use is still selected."""

    _open_3d(editor, _two_uses())
    seen = editor.js(f"""(async () => {{ const w = {FRAME};
      const of = (id) => w.__odPickables.filter((p) => p.userData.componentId === id);
      const out = {{ picks: [of('one').length, of('two').length, of('fold').length],
                    inner: w.__odPickables.filter((p) => /\\//.test(p.userData.componentId || '')).length }};
      w.postMessage({{ type: 'optodraw-highlight', id: 'one' }}, '*');
      await new Promise((r) => setTimeout(r, 200));
      const gizmo = w.__odGizmo, held = gizmo.object;
      out.pivot = [held.userData.componentId, held.userData.movable !== false,
                   Math.round(held.position.x), Math.round(held.position.z)];
      const world = (o) => {{ o.updateMatrixWorld(true); return o.matrixWorld.elements[12]; }};
      const riders = of('one').filter((p) => p !== held), others = of('two');
      const before = riders.map(world), still = others.map(world);
      const posted = [];
      window.addEventListener('message', (e) => {{ if (e.data && /^optodraw-move/.test(e.data.type)) posted.push(e.data); }});
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: true }});
      held.position.x += 7; held.updateMatrixWorld(true);
      gizmo.dispatchEvent({{ type: 'objectChange' }});
      out.moved = riders.map((r, i) => Math.round((world(r) - before[i]) * 100) / 100);
      out.others = others.map((o, i) => Math.round((world(o) - still[i]) * 100) / 100);
      w.document.dispatchEvent(new PointerEvent('pointerup'));
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: false }});
      await new Promise((r) => setTimeout(r, 600));
      out.posted = posted.map((m) => [m.type, m.id, m.center && Math.round(m.center[0])]);
      return out; }})()""")
    one, two, fold = seen["picks"]
    assert one == two and one >= 4 and fold >= 1               # the pivot, the inner parts and their stacks, per use
    assert seen["inner"] == 0                                  # no click target names an inner part
    assert seen["pivot"] == ["one", True, -60, -40]            # the handle is on the use's own centre (z = -y)
    assert seen["moved"] and all(step == 7.0 for step in seen["moved"])
    assert all(step == 0.0 for step in seen["others"])
    assert seen["posted"] and seen["posted"][0][:2] == ["optodraw-move", "one"]
    assert seen["posted"][0][2] == -53                         # the use's centre, moved by 7

    deadline = time.monotonic() + 20                           # the move queues behind the page's own requests
    while True:
        reply = editor.api("GET", "/api/scene")
        use = next(c for c in reply.get("spec", reply)["components"] if c.get("id") == "one")
        if use["center"][0] != pytest.approx(-60.0) or time.monotonic() > deadline:
            break
        time.sleep(0.2)
    assert use["center"][0] == pytest.approx(-53.0, abs=0.01)  # the editor moved the use, not an inner part
    lit = editor.js(f"""(async () => {{ const w = {FRAME};
      await new Promise((r) => setTimeout(r, 800)); await w.__odModelsReady();
      let lit = 0, other = 0;
      for (const p of w.__odPickables) p.traverse((o) => {{
        if (!o.isMesh || ![].concat(o.material).some((m) => m.emissive && m.emissive.getHex() === 0x2563eb)) return;
        if (p.userData.componentId === 'one') lit += 1; else other += 1; }});
      return [lit, other]; }})()""")
    assert lit[0] > 0 and lit[1] == 0                          # still selected after the rebuild, and only that use


def _saved(editor) -> dict:
    reply = editor.api("GET", "/api/scene")
    return reply.get("spec", reply)


def _poll(editor, done, seconds: float = 30.0) -> dict:
    """The saved scene once ``done(scene)`` holds, or at the deadline: a change from the page queues behind the page's
    own requests."""

    deadline = time.monotonic() + seconds
    while True:
        spec = _saved(editor)
        if done(spec) or time.monotonic() > deadline:
            return spec
        time.sleep(0.2)


def _entry(spec: dict, item_id: str) -> dict:
    return next(entry for entry in spec["components"] if entry.get("id") == item_id)


def _world(spec: dict) -> dict:
    """Where each part of the bench and the fold is in the scene, by id."""

    return {node._id: node.world_position.as_tuple() for node in scene_from_spec(copy.deepcopy(spec)).walk()
            if node._id in ("laser", "lens", "mirror", "fold")}


@needs_chrome
def test_a_group_moves_as_one_in_2d_and_3d(editor):
    """Ctrl+G groups three parts picked in the Outline, and is one undo step. In 2D the group carries the one id, and
    a drag that starts on an inner part moves the whole group: its parts and the stop of a beam between them go with
    it, the part outside stays. In 3D no click target names an inner part, the move handle sits on the group's own
    pivot, a drag of it carries every inner part and saves the group's new centre, and a tilt leaves each part where
    the drag left it. Ctrl+Shift+G gives the parts back where they are, and is one undo step."""

    # mutant: in SvgRenderer._render_node drop "groups=True" from the test of a part: the lens carries its own id, a
    # press on it selects the lens, and the drag changes nothing the scene keeps
    # mutant: in ThreeJsRenderer._walk give a pivot to an assembly only: the group has no handle and its parts carry
    # their own ids
    # mutant: in transformAttachedLinks (app.js) test the moved ids only: the stop stays at (15, 8)
    # mutant: in the page code of ThreeJsRenderer put the pivot at BEAM_PLANE + z again: after the tilt each part
    # lands about 2 h sin 10 degrees (h the beam height) from where the drag left it
    scene = _bench()
    lens, mirror = (next(node for node in scene.root.children if node.label == label) for label in ("lens", "mirror"))
    scene.add(Beam((lens, "out"), (15.0, 8.0), (mirror, "io")))          # a stop between two parts of the group
    scene.add(Mirror(center=(30, -40), angle=-45, label="fold"))            # stays out of the group
    editor.api("POST", "/api/scene", {"spec": scene.to_spec(), "whole": True})
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait("!!document.querySelector('#canvas [data-component-id=\"lens\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    editor.js("document.getElementById('tab-outline').click()")
    editor.wait("!!document.querySelector('.ol-row[data-id=\"mirror\"]')")
    editor.js("['laser', 'lens', 'mirror'].forEach((id, i) => document.querySelector('.ol-row[data-id=\"' + id + '\"]')"
              ".dispatchEvent(new MouseEvent('click', { bubbles: true, shiftKey: i > 0 })));"
              "document.dispatchEvent(new KeyboardEvent('keydown', { key: 'g', ctrlKey: true, bubbles: true }))")
    grouped = _poll(editor, lambda spec: any(entry.get("type") == "Group" for entry in spec["components"]))
    groups = [entry for entry in grouped["components"] if entry.get("type") == "Group"]
    assert len(groups) == 1 and [child["id"] for child in groups[0]["children"]] == ["laser", "lens", "mirror"]
    group = groups[0]
    gid = group["id"]
    assert [entry["id"] for entry in grouped["components"]] == [gid, "fold"]

    shape = f"document.querySelector('#canvas [data-component-id=\"{gid}\"]')"
    editor.wait(f"!!{shape}")
    # Group is one undo step: Ctrl+Z gives the scene with no group, Ctrl+Y gives the group back. The page waits for
    # each answer before the next key
    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true }))")
    undone = _poll(editor, lambda spec: not any(entry.get("type") == "Group" for entry in spec["components"]))
    assert [entry["id"] for entry in undone["components"]] == ["laser", "lens", "mirror", "fold"]
    editor.wait(f"!{shape}")
    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'y', ctrlKey: true, bubbles: true }))")
    redone = _poll(editor, lambda spec: any(entry.get("id") == gid for entry in spec["components"]))
    assert _entry(redone, gid) == group
    editor.wait(f"!!{shape}")
    assert editor.js("['laser', 'lens', 'mirror', 'fold'].map((id) => !!document.querySelector("
                     "'#canvas [data-component-id=\"' + id + '\"]'))") == [False, False, False, True]
    point = editor.js(f"""(() => {{ const group = {shape};
      const lens = [...group.children].filter((c) => c.tagName === 'g')[1];
      const root = document.querySelector('#canvas svg').querySelector('g:not(.od-grid):not(.od-ports)');
      for (const mark of lens.querySelectorAll('*')) {{
        const r = mark.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
        if (r.width && r.height && lens.contains(document.elementFromPoint(x, y))) return [x, y, root.getScreenCTM().a];
      }}
      return null; }})()""")
    assert point, "no point of the lens to press on"
    x, y, scale = point
    span = 40.0 * scale                                     # 40 units on screen: four steps of the 10-unit grid
    path = [("mousePressed", x), *[("mouseMoved", x + span * k / 5) for k in range(1, 6)], ("mouseReleased", x + span)]
    for kind, px in path:
        editor.pipe.call("Input.dispatchMouseEvent", {"type": kind, "x": px, "y": y, "button": "left",
                                                      "buttons": 0 if kind == "mouseReleased" else 1, "clickCount": 1},
                         editor.session)
    dragged = _poll(editor, lambda spec: _entry(spec, gid)["center"] != group["center"])
    gx, gy = _entry(dragged, gid)["center"]
    assert [gx, gy] == pytest.approx([group["center"][0] + 40.0, group["center"][1]], abs=1e-6)
    before, after = _world(grouped), _world(dragged)
    for part in ("laser", "lens", "mirror"):                # the parts went with the group, the fold stayed
        assert after[part] == pytest.approx((before[part][0] + 40.0, before[part][1], before[part][2]), abs=1e-6)
    assert after["fold"] == pytest.approx(before["fold"], abs=1e-6)
    stop = next(p for beam in dragged["beams"] for p in beam["path"] if isinstance(p[0], (int, float)))
    assert stop[:2] == pytest.approx([55.0, 8.0], abs=1e-6)  # the stop between two parts of the group went with them

    editor.js("document.getElementById('btn-view-3d').click()")
    editor.wait(f"(() => {{ try {{ return !!{FRAME}.__odFilledKeys; }} catch (e) {{ return false; }} }})()")
    editor.js(f"(async () => {{ await {FRAME}.__odModelsReady(); }})()")
    seen = editor.js(f"""(async () => {{ const w = {FRAME};
      const of = (id) => w.__odPickables.filter((p) => p.userData.componentId === id);
      const out = {{ group: of('{gid}').length, parts: ['laser', 'lens', 'mirror'].map((id) => of(id).length),
                    fold: of('fold').length }};
      w.postMessage({{ type: 'optodraw-highlight', id: '{gid}' }}, '*');
      await new Promise((r) => setTimeout(r, 200));
      const gizmo = w.__odGizmo, held = gizmo.object;
      if (!held) return out;
      out.pivot = [held.userData.componentId, held.userData.movable !== false, held.position.x, held.position.z];
      const world = (o) => {{ o.updateMatrixWorld(true); return o.matrixWorld.elements[12]; }};
      const riders = of('{gid}').filter((p) => p !== held), others = of('fold');
      const before = riders.map(world), still = others.map(world);
      const posted = [];
      window.addEventListener('message', (e) => {{ if (e.data && /^optodraw-move/.test(e.data.type)) posted.push(e.data); }});
      w.__odOld = w.__odPickables;                       // the page builds a new list when the move comes back
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: true }});
      held.position.x += 7; held.updateMatrixWorld(true);
      gizmo.dispatchEvent({{ type: 'objectChange' }});
      out.moved = riders.map((r, i) => Math.round((world(r) - before[i]) * 100) / 100);
      out.others = others.map((o, i) => Math.round((world(o) - still[i]) * 100) / 100);
      w.document.dispatchEvent(new PointerEvent('pointerup'));
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: false }});
      await new Promise((r) => setTimeout(r, 600));
      out.posted = posted.map((m) => [m.type, m.id, m.center && m.center[0]]);
      return out; }})()""")
    assert seen["group"] >= 4 and seen["parts"] == [0, 0, 0] and seen["fold"] >= 1   # the pivot, parts and stacks
    assert seen.get("pivot") and seen["pivot"][:2] == [gid, True]
    assert seen["pivot"][2:] == pytest.approx([gx, -gy], abs=1e-6)         # the handle is on the group's centre
    assert seen["moved"] and all(step == 7.0 for step in seen["moved"])
    assert all(step == 0.0 for step in seen["others"])
    assert seen["posted"] and seen["posted"][0][:2] == ["optodraw-move", gid]
    assert seen["posted"][0][2] == pytest.approx(gx + 7.0, abs=1e-6)
    moved = _poll(editor, lambda spec: abs(_entry(spec, gid)["center"][0] - gx) > 1e-6)
    assert _entry(moved, gid)["center"][0] == pytest.approx(gx + 7.0, abs=0.01)   # the editor moved the group

    # The tilt handle (Y): during the drag each part turns about the pivot; after the release the editor turns the
    # group about the same point, so each part stays where the drag left it. A part is paired with itself after the
    # page builds its content again by its engine id (odSid); the CAD stacks go, as a tilted group has no posts.
    pivot = f"{FRAME}.__odPickables.find((p) => p.userData.componentId === '{gid}' && p.userData.movable !== false)"
    editor.wait(f"(() => {{ const w = {FRAME}, p = {pivot}; return w.__odPickables !== w.__odOld && !!p "
                f"&& Math.abs(p.position.x - {gx + 7.0}) < 1e-6; }})()")     # the view of the moved group
    tilt = editor.js(f"""(async () => {{ const w = {FRAME};
      const pause = (ms) => new Promise((r) => setTimeout(r, ms));
      await w.__odModelsReady();
      w.postMessage({{ type: 'optodraw-highlight', id: '{gid}' }}, '*');
      w.postMessage({{ type: 'optodraw-gizmo', mode: 'tilt' }}, '*');
      await pause(200);
      const gizmo = w.__odGizmo, held = gizmo.object;
      if (!held || held.userData.componentId !== '{gid}') return null;
      const places = () => Object.fromEntries(w.__odPickables
        .filter((p) => p.userData.componentId === '{gid}' && p.userData.odSid)
        .map((p) => {{ p.updateMatrixWorld(true); const e = p.matrixWorld.elements;
                       return [p.userData.odSid, [e[12], e[13], e[14]]]; }}));
      const out = {{ before: places() }};
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: true }});
      held.rotateZ(20 * Math.PI / 180); held.updateMatrixWorld(true);       // the tilt ring is the pivot's local z
      gizmo.dispatchEvent({{ type: 'objectChange' }});
      out.during = places();
      const old = w.__odPickables;
      w.document.dispatchEvent(new PointerEvent('pointerup'));
      gizmo.dispatchEvent({{ type: 'dragging-changed', value: false }});
      for (let i = 0; i < 300 && w.__odPickables === old; i += 1) await pause(100);
      await w.__odModelsReady();
      out.rebuilt = w.__odPickables !== old;            // else "after" reads the parts the drag left: no test
      out.after = places();
      return out; }})()""")
    assert tilt and tilt["rebuilt"] and len(tilt["during"]) == 3 and sorted(tilt["after"]) == sorted(tilt["during"])
    assert max(math.dist(tilt["during"][sid], tilt["before"][sid]) for sid in tilt["during"]) > 1.0   # they turned
    for sid, place in tilt["during"].items():
        assert math.dist(place, tilt["after"][sid]) < 0.05, sid

    # Ungroup is one undo step too: Ctrl+Shift+G gives the parts back where they are, Ctrl+Z gives the group back
    tilted = _saved(editor)
    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'G', ctrlKey: true, shiftKey: true, "
              "bubbles: true }))")
    apart = _poll(editor, lambda spec: not any(entry.get("type") == "Group" for entry in spec["components"]))
    assert [entry["id"] for entry in apart["components"]] == ["laser", "lens", "mirror", "fold"]
    places, turned = _world(apart), _world(tilted)
    for part in ("laser", "lens", "mirror", "fold"):
        assert places[part] == pytest.approx(turned[part], abs=1e-6)
    editor.wait("!!document.querySelector('#canvas [data-component-id=\"laser\"]')")      # the page took the answer
    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true }))")
    back = _poll(editor, lambda spec: any(entry.get("id") == gid for entry in spec["components"]))
    assert _entry(back, gid) == _entry(tilted, gid)


@needs_chrome
def test_the_palette_adds_a_saved_assembly(editor, tmp_path, monkeypatch):
    """Save as part on a selected group, in the page: the box lists the free ports of the parts inside, the one that a
    beam outside ends on locked on; the group becomes a use of the part, with the name and the ports the box gave,
    and the outer beam ends on the use. Undo gives the group back in one step. The part is in the palette under My
    parts, and a click on its card adds a use of it, which the Inspector names."""

    # mutant: in saveSelectedAsPart (app.js) call applyPayload, not commit: Undo finds no step, and the group does not
    # come back
    # mutant: in saveSelectedAsPart drop the catalogue refresh: the palette has no card for the part until a reload
    # mutant: in EditorSession.add_component look an "assembly:" name up as a user part: the card adds nothing
    from optodraw.app import api
    from optodraw.app.session import SessionStore
    from optodraw.app.workspaces import WorkspaceStore

    monkeypatch.setattr(api, "_store", SessionStore(WorkspaceStore(tmp_path)))      # an editor with an empty My parts
    scene = _bench()
    lens = next(node for node in scene.root.children if node.label == "lens")
    fold = scene.add(Mirror(center=(20, -40), angle=45, label="fold"))
    scene.add(Beam((lens, "out"), (fold, "io")))                 # from a part of the group to a part outside it
    editor.api("POST", "/api/scene", {"spec": scene.to_spec(), "whole": True})
    gid = editor.api("POST", "/api/group", {"ids": ["laser", "lens", "mirror"]})["id"]
    before = _saved(editor)
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"!!document.querySelector('#canvas [data-component-id=\"{gid}\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    editor.js("document.getElementById('tab-outline').click()")
    row = f"document.querySelector('.ol-row[data-id=\"{gid}\"]')"
    editor.wait(f"!!{row}")
    editor.js(f"{row}.click()")
    button = "[...document.querySelectorAll('#context-actions button')].find((b) => b.textContent === 'Save as part')"
    editor.wait(f"!!{button}")
    editor.js(f"{button}.click()")
    box = "document.querySelector('.od-modal[aria-label=\"Save as part\"]')"
    editor.wait(f"!!{box}")
    listed = editor.js(f"[...{box}.querySelectorAll('[data-port]')].map((r) => "
                       "[r.dataset.port, r.querySelector('input[type=checkbox]').disabled])")
    assert sorted(listed) == [["laser.e1", False], ["lens.out", True], ["mirror.io", False]]
    editor.js(f"""(() => {{ const box = {box};
      box.querySelector('#od-part-name').value = 'source';
      box.querySelector('[data-port="laser.e1"] input[type=checkbox]').click();
      box.querySelector('[data-port="mirror.io"] input:not([type=checkbox])').value = 'side';
      box.querySelector('.od-primary').click(); }})()""")
    saved = _poll(editor, lambda spec: _entry(spec, gid).get("type") == "Assembly")
    digest = _entry(saved, gid).get("assembly")
    record = saved["assemblies"][digest]
    assert record["name"] == "source" and record["ports"] == {"lens.out": ["lens", "out"], "side": ["mirror", "io"]}
    assert [beam["path"] for beam in saved["beams"]] == [[[gid, "lens.out"], ["fold", "io"]]]   # the inner beam went in

    card = "document.querySelector('.palette-item[data-name=\"assembly:source\"]')"
    editor.wait(f"!!{card}")
    section = editor.js(f"""(() => {{ let node = {card};
      while (node && !node.classList.contains('palette-section-title')) node = node.previousElementSibling;
      return node && node.querySelector('span:not(.pg-count)').textContent; }})()""")
    assert section == "My parts"

    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true }))")
    undone = _poll(editor, lambda spec: _entry(spec, gid).get("type") == "Group")
    assert (undone["components"], undone["beams"], undone.get("assemblies")) == (before["components"], before["beams"],
                                                                                  None)
    editor.js(f"{card}.click()")
    added = _poll(editor, lambda spec: any(entry.get("type") == "Assembly" for entry in spec["components"]))
    (use,) = [entry for entry in added["components"] if entry.get("type") == "Assembly"]
    assert use["assembly"] == digest and added["assemblies"] == {digest: record}
    inner = {node._id for node in scene_from_spec(copy.deepcopy(added)).walk()}
    assert {f"{use['id']}/{part}" for part in ("laser", "lens", "mirror")} <= inner
    editor.wait("[...document.querySelectorAll('#props-form input')].some((i) => i.readOnly && i.value === 'source')")


@needs_chrome
def test_open_and_back_in_the_editor(editor, tmp_path, monkeypatch):
    """Open on a selected use, from the Inspector and from the context bar, shows the part's scene, and the path bar
    names the part. Back asks "Update My parts too?" with Yes focused. An edit that removes a shown port that a beam
    outside ends on is refused: the status shows the server's words and the page stays inside. Undo puts the port
    back; an allowed edit goes back with No, and both uses take it while My parts keeps its version; one more edit
    goes back with Enter on the focused Yes, and My parts takes it. New asks the question too, and Cancel there is no
    error. After a refused edit, a reload shows the "Not saved" line at once."""

    # mutant: in leaveInsets (app.js) throw on Cancel again: a red line and a rejected promise
    # mutant: in the page's boot (app.js) leave out svg.unsaved: after the reload the status says "ready"
    # mutant: in closeInsetTo (app.js) leave out the question: no box opens
    # mutant: in closeInsetTo send no answer (api.closeInset(depth)): after No, My parts takes the new version
    # mutant: in askUpdateLibrary give Yes the class od-ghost: the box focuses no button, and Enter does not answer Yes
    # mutant: in properties.js leave out the Open button: the Inspector has no Open
    # mutant: in renderContextActions leave out Open for a use: the context bar has no Open
    from optodraw.app import api
    from optodraw.app.parts import EditorParts
    from optodraw.app.session import SessionStore
    from optodraw.app.workspaces import WorkspaceStore
    from optodraw.assembly import AssemblyDefinition

    monkeypatch.setattr(api, "_store", SessionStore(WorkspaceStore(tmp_path)))      # an editor with an empty My parts
    scene = Scene(title="two sources", width=300, height=200, platform="free_space")
    one = scene.add(Assembly(_bench(), name="source", center=(-60, 40), label="one"))
    scene.add(Assembly(_bench(), name="source", center=(60, -40), label="two"))
    fold = scene.add(Mirror(center=(0, 0), angle=45, label="fold"))
    scene.add(Beam((one, "mirror.io"), (fold, "io")))                  # a beam outside, on a shown port of one use
    spec = scene.to_spec()
    (digest,) = spec["assemblies"]
    EditorParts(tmp_path).save(AssemblyDefinition.from_dict(spec["assemblies"][digest]))          # My parts has it
    editor.api("POST", "/api/scene", {"spec": spec, "whole": True})
    (outer,) = _saved(editor)["beams"]

    def mine() -> str:
        return editor.api("GET", "/api/parts")["parts"]["assembly:source"]["definition_hash"]

    def has(item_id: str):
        return lambda spec: any(entry.get("id") == item_id for entry in spec["components"])

    def pick(item_id: str) -> None:
        row = f"document.querySelector('.ol-row[data-id=\"{item_id}\"]')"
        editor.wait(f"!!{row}")
        editor.js(f"{row}.click()")

    def press(text: str, where: str = "#context-actions") -> None:
        button = f"[...document.querySelectorAll('{where} button')].find((b) => b.textContent === '{text}')"
        editor.wait(f"!!{button}")
        editor.js(f"{button}.click()")

    here = "document.querySelector('#inset-path .ip-here')"
    box = "document.querySelector('.od-modal[aria-label=\"Update My parts too?\"]')"
    back = "document.querySelector('#inset-path .ip-back').click()"
    # Back asks only when the page's own undo history holds an edit, and the page takes an edit when the server's
    # answer arrives: after the server has it, wait for the page too
    undo_off = "document.getElementById('btn-undo').disabled"

    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait("!!document.querySelector('#canvas [data-component-id=\"one\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    editor.js("document.getElementById('tab-outline').click()")
    pick("one")
    press("Open", "#props-form")                                          # the Inspector's Assembly section
    editor.wait(f"!!{here} && {here}.textContent === 'source'")            # the part's name, not the use's label
    assert editor.api("GET", "/api/render/svg")["path"][-1] == {"id": "one", "name": "source", "kind": "assembly"}

    pick("mirror")
    press("Delete")
    _poll(editor, lambda spec: not has("mirror")(spec))
    editor.wait(f"!{undo_off}")
    editor.js(back)
    editor.wait(f"!!{box}")
    editor.wait("document.activeElement && document.activeElement.textContent === 'Yes'")    # Yes is the default
    press("Yes", '.od-modal[aria-label="Update My parts too?"]')
    editor.wait("document.getElementById('status').textContent.includes('mirror.io')")
    status = editor.js("document.getElementById('status').textContent")
    assert outer["id"] in status and "'one'" in status                     # the link, the port and the use
    assert editor.js(f"{here} && {here}.textContent") == "source"
    assert len(editor.api("GET", "/api/render/svg")["path"]) == 2 and mine() == digest

    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true }))")
    assert has("mirror")(_poll(editor, has("mirror")))                     # Undo: the port is back
    editor.wait(undo_off)
    pick("laser")
    press("Delete")
    _poll(editor, lambda spec: not has("laser")(spec))
    editor.wait(f"!{undo_off}")
    # New goes back to the page first, so it asks too. Cancel there is no error: no red line, no rejected promise,
    # and the page stays inside
    editor.js("window.__rejected = []; window.addEventListener('unhandledrejection', "
              "(e) => window.__rejected.push(String(e.reason)))")
    editor.js("document.getElementById('btn-new').click()")
    editor.wait(f"!!{box}")
    press("Cancel", '.od-modal[aria-label="Update My parts too?"]')
    editor.wait(f"!{box} && document.getElementById('status').textContent === ''")     # "New scene…" is over
    assert editor.js("window.__rejected") == [] and editor.js(f"{here} && {here}.textContent") == "source"
    editor.js(back)
    editor.wait(f"!!{box}")
    press("No", '.od-modal[aria-label="Update My parts too?"]')
    page = _poll(editor, has("two"))
    newer = _entry(page, "one").get("assembly")
    assert newer not in (None, digest) and _entry(page, "two")["assembly"] == newer
    assert list(page["assemblies"]) == [newer]
    assert not any(entry["id"] == "laser" for entry in page["assemblies"][newer]["spec"]["components"])
    assert mine() == digest                                                # No: My parts keeps its version
    editor.wait("document.getElementById('inset-path').hidden")

    pick("two")
    press("Open")                                                          # the context bar
    editor.wait(f"!!{here} && {here}.textContent === 'source'")
    pick("lens")
    press("Delete")
    _poll(editor, lambda spec: not has("lens")(spec))
    editor.wait(f"!{undo_off}")
    editor.js(back)
    editor.wait(f"!!{box}")
    editor.wait("document.activeElement && document.activeElement.textContent === 'Yes'")
    for kind in ("keyDown", "keyUp"):                                      # Enter on the focused Yes
        editor.pipe.call("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter",
                                                     "windowsVirtualKeyCode": 13, **({"text": "\r"} if kind == "keyDown"
                                                                                     else {})}, editor.session)
    page = _poll(editor, lambda spec: any(entry.get("id") == "two" and entry.get("assembly") != newer
                                          for entry in spec["components"]))
    latest = _entry(page, "two")["assembly"]
    assert latest not in (digest, newer) and _entry(page, "one")["assembly"] == latest
    assert mine() == latest                                                # Yes: My parts takes the new version

    # a refused edit, then a reload: the page shows the "Not saved" line at once, not after the next edit
    pick("one")
    press("Open")
    editor.wait(f"!!{here} && {here}.textContent === 'source'")
    pick("mirror")
    press("Delete")
    not_saved = "document.getElementById('status')?.textContent.startsWith('Not saved')"   # none while the page loads
    editor.wait(not_saved)
    editor.js("window.__before = true")                                     # the page before the reload
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait(f"!window.__before && {not_saved}")


@needs_chrome
def test_the_3d_view_has_no_tooltip_of_its_own(editor):
    # the frame of the 3D view has a title, its name for a screen reader. As a tooltip it stayed for as long as the
    # pointer was over the view (a page gets no mouse event from inside a frame) and lay over the buttons above it
    # mutant: in tooltip.js take the title of a frame as a tooltip again: "3D preview" shows over the view
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait("!!document.querySelector('.od-tip') && !!document.getElementById('view3d')")
    shown = editor.js("""(async () => {
      const tip = document.querySelector('.od-tip'), frame = document.getElementById('view3d'), seen = [];
      for (const target of [frame, document.querySelector('[title]:not(iframe), [data-tip]:not(iframe)')]) {
        for (const kind of ['mouseover', 'focusin']) target.dispatchEvent(new Event(kind, { bubbles: true }));
        await new Promise((done) => setTimeout(done, 400));
        seen.push(!tip.hidden && tip.textContent !== '');
        target.dispatchEvent(new MouseEvent('mouseout', { bubbles: true }));
        document.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
      }
      return [...seen, frame.title]; })()""")
    assert shown == [False, True, "3D preview"]


@needs_chrome
def test_a_menu_opens_inside_the_window(editor):
    # the Help menu hangs from the right end of its button. In a narrow window the top bar wraps, the button stands
    # at the left edge, and the menu ran out of the window. A menu that hangs from the left end did so on the right
    # mutant: in app.js leave out the call of keepInWindow: the first menu starts left of the window
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait("!!document.getElementById('btn-help')")
    inside = editor.js("""(async () => {
      const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      const within = (menu) => { const box = menu.getBoundingClientRect();
        return box.width > 150 && box.left >= 0 && box.right <= window.innerWidth; };
      const help = document.getElementById('help-control'), seen = [];
      help.style.cssText = 'position: fixed; top: 4px; left: 4px';
      const helpMenu = document.getElementById('help-menu');
      for (let tries = 0; tries < 100 && helpMenu.hidden; tries++) {    // the page's code may still load
        document.getElementById('btn-help').click();
        await frame();
      }
      seen.push(within(helpMenu));
      const menu = document.querySelector('.route-menu:not(.export-menu)');
      menu.parentElement.style.cssText = 'position: fixed; top: 4px; right: 4px';
      menu.hidden = false;
      await frame();
      seen.push(within(menu));
      return seen; })()""")
    assert inside == [True, True]


@needs_chrome
def test_the_shortcuts_panel_lists_the_keys_the_editor_handles(editor):
    """? opens the keyboard shortcuts panel, but not under the welcome screen. It holds a row for each row of
    shortcuts.js and no other, in the group of its view, with Cmd in place of Ctrl on a Mac. It fits a 920 x 600
    window, and the same window at 200 percent zoom, with its list scrolling inside it. Esc closes it. In a frame of
    730 x 590 on a site, the top bar wraps and cuts no button, and Scene settings fits and scrolls. The Help menu and
    the command palette open it too. With the 3D view holding the keyboard, ?, Ctrl/Cmd+K, Ctrl/Cmd+A and the arrow
    keys still reach the editor."""

    # mutant: in the page's keydown handler (app.js) leave out the ? branch: no panel opens
    # mutant: in shortcuts.js leave out the "ungroup" row: the rows differ
    # mutant: in shortcuts.js give a row the view "3D": the panel leaves it out, and the rows differ from the file
    # mutant: in app.css leave out the max-height of .shortcuts-modal: at 920 x 600 the card runs past the window
    # mutant: in shortcuts.js show Ctrl on every system: on a Mac the rows differ
    # mutant: in shortcutsMayOpen (app.js) leave out the welcome screen: the panel opens under it
    # mutant: in app.css leave out flex-wrap of .tb-row: in a narrow frame the view buttons are past the right edge
    # mutant: in app.css leave out the max-height of .od-modal: Scene settings runs past the top and the bottom
    # mutant: in editor_bridge.js pass Ctrl/Cmd+K, or ? and the arrow keys, no more: from the 3D view no panel or
    # command palette opens, and nothing moves
    editor.api("POST", "/api/scene", {"spec": _bench().to_spec(), "whole": True})
    editor.pipe.call("Page.navigate", {"url": editor.base + "/"}, editor.session)
    editor.wait("!!document.querySelector('#canvas [data-component-id=\"lens\"]')")
    editor.js("document.querySelectorAll('.welcome, #welcome').forEach(e => e.hidden = true)")
    panel = "document.querySelector('.od-modal[aria-label=\"Keyboard shortcuts\"]')"

    # under the welcome screen the panel would hide and take the keys: ? opens nothing there (the handler is
    # synchronous, so the panel would be in the page at once)
    editor.js("document.getElementById('welcome').hidden = false;"
              "document.dispatchEvent(new KeyboardEvent('keydown', { key: '?', shiftKey: true, bubbles: true }))")
    assert editor.js(f"!{panel}")
    editor.js("document.getElementById('welcome').hidden = true")

    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: '?', shiftKey: true, bubbles: true }))")
    editor.wait(f"!!{panel}")
    mod = "Cmd" if editor.js("/Mac|iPhone|iPad/.test(navigator.platform || '')") else "Ctrl"
    rows = editor.js(f"Object.fromEntries([...{panel}.querySelectorAll('[data-shortcut]')].map((r) => "
                     "[r.dataset.shortcut, [r.closest('[data-view]').dataset.view, "
                     "r.querySelector('.sc-keys').textContent]]))")
    wanted = {
        "help": ["all", "?"], "palette": ["all", f"{mod}+K"],
        "undo": ["all", f"{mod}+Z"], "redo": ["all", f"{mod}+Shift+Z or {mod}+Y"],
        "copy": ["all", f"{mod}+C"], "paste": ["all", f"{mod}+V"], "duplicate": ["all", f"{mod}+D"],
        "delete": ["all", "Delete or Backspace"], "select-all": ["all", f"{mod}+A"],
        "group": ["all", f"{mod}+G"], "ungroup": ["all", f"{mod}+Shift+G"],
        "escape": ["all", "Esc"], "centre-xy": ["all", "A"], "centre-xz": ["all", "S"], "centre-yz": ["all", "D"],
        "nudge": ["all", "Arrow keys or Shift+Arrow keys"], "code-apply": ["all", f"{mod}+Enter"],
        "shift-click": ["2d", "Shift+click"], "shift-click-3d": ["3d", "Shift+click"],
        "move-3d": ["3d", "M or G or T"], "turn-vertical": ["3d", "Z or R"], "turn-x": ["3d", "X"],
        "turn-y": ["3d", "Y"], "free-turn": ["3d", "Shift"],
    }
    assert {key: rows.get(key) for key in wanted} == wanted
    source = (STATIC / "js" / "shortcuts.js").read_text(encoding="utf-8")
    listed = re.findall(r'\{ id: "([\w-]+)", view: "(\w+)"', source)        # each row's id and view, from the file
    shown = editor.js(f"[...{panel}.querySelectorAll('[data-shortcut]')].map((r) => "
                      "[r.dataset.shortcut, r.closest('[data-view]').dataset.view])")
    assert sorted(shown) == sorted(map(list, listed))      # every row of shortcuts.js once, in its view, and no other

    try:
        for width, height in ((920, 600), (460, 300)):       # the window, and the same window at 200 percent zoom
            editor.pipe.call("Emulation.setDeviceMetricsOverride",
                             {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
                             editor.session)
            seen = editor.wait(f"""(() => {{ if (innerWidth !== {width} || innerHeight !== {height}) return null;
              const card = {panel}, list = card.querySelector('.shortcuts-body');
              card.getAnimations().forEach((a) => a.finish());
              const r = card.getBoundingClientRect();
              return {{ box: [r.left, r.top, r.right, r.bottom], sideways: list.scrollWidth - list.clientWidth,
                       scrolls: list.scrollHeight > list.clientHeight }}; }})()""")
            left, top, right, bottom = seen["box"]
            assert left >= 0 and top >= 0 and right <= width and bottom <= height, (width, height, seen["box"])
            assert seen["sideways"] <= 0 and seen["scrolls"], (width, height, seen)
    finally:
        editor.pipe.call("Emulation.clearDeviceMetricsOverride", {}, editor.session)

    editor.wait(f"{panel}.contains(document.activeElement)")                  # the box focuses its Close button
    editor.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))")
    assert editor.js(f"!{panel}")

    try:                                    # the editor in a frame of a site page: narrower than its top bar is long
        editor.pipe.call("Emulation.setDeviceMetricsOverride",
                         {"width": 730, "height": 590, "deviceScaleFactor": 1, "mobile": False}, editor.session)
        editor.wait("innerWidth === 730 && innerHeight === 590")
        cut = editor.js("[...document.querySelectorAll('.topbar button')].filter((b) => b.offsetParent && "
                        "(b.getBoundingClientRect().right > innerWidth || b.getBoundingClientRect().left < 0))"
                        ".map((b) => b.id || b.textContent.trim())")
        assert cut == [] and editor.js("document.documentElement.scrollWidth") <= 730
        editor.js("document.getElementById('btn-scene').click()")
        seen = editor.wait("""(() => { const card = document.querySelector('.od-modal'); if (!card) return null;
          card.getAnimations().forEach((a) => a.finish());
          const r = card.getBoundingClientRect(), body = card.querySelector('.od-modal-body');
          return { box: [r.left, r.top, r.right, r.bottom], scrolls: body.scrollHeight > body.clientHeight }; })()""")
        left, top, right, bottom = seen["box"]
        assert left >= 0 and top >= 0 and right <= 730 and bottom <= 590 and seen["scrolls"], seen
        editor.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))")
        editor.wait("!document.querySelector('.od-modal')")
    finally:
        editor.pipe.call("Emulation.clearDeviceMetricsOverride", {}, editor.session)

    editor.js("document.getElementById('btn-help').click()")
    editor.js("[...document.querySelectorAll('#help-menu .route-menu-item')]"
              ".find((item) => item.textContent.includes('Keyboard shortcuts')).click()")
    editor.wait(f"!!{panel}")
    editor.js(f"{panel}.querySelector('.od-modal-foot button').click()")
    assert editor.js(f"!{panel}")

    editor.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true }))")
    editor.wait("!!document.getElementById('cmdk-input')")
    editor.js("(() => { const input = document.getElementById('cmdk-input'); input.value = 'keyboard';"
              " input.dispatchEvent(new Event('input')); })()")
    entry = ("[...document.querySelectorAll('.cmdk-item')]"
             ".find((row) => row.querySelector('.cmdk-label').textContent === 'Keyboard shortcuts')")
    editor.wait(f"!!{entry}")
    editor.js(f"{entry}.click()")
    editor.wait(f"!!{panel}")
    editor.js(f"{panel}.querySelector('.od-modal-foot button').click()")

    # a click in the 3D view gives it the keyboard: its bridge passes the keys of "All views" up to the editor
    editor.js("document.getElementById('btn-view-3d').click()")
    editor.wait(f"(() => {{ try {{ return !!{FRAME}.__odGizmo; }} catch (e) {{ return false; }} }})()")   # the bridge
    press = ("((key, held) => { const w = " + FRAME + "; w.document.body.dispatchEvent("
             "new w.KeyboardEvent('keydown', { key, bubbles: true, ...held })); })")
    editor.js(f"{press}('?', {{ shiftKey: true }})")
    editor.wait(f"!!{panel}")
    editor.js(f"{panel}.querySelector('.od-modal-foot button').click()")
    palette = "document.querySelector('.cmdk-host:not([hidden])')"
    editor.js(f"{press}('k', {{ ctrlKey: true }})")
    editor.wait(f"!!{palette}")
    editor.js("document.getElementById('cmdk-input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', "
              "bubbles: true }))")
    assert editor.js(f"!{palette}")
    editor.js(f"{press}('a', {{ ctrlKey: true }}); {press}('ArrowRight', {{}})")      # select all, then one step right
    moved = _poll(editor, lambda spec: _entry(spec, "laser")["center"][0] != -30)
    assert [_entry(moved, part)["center"] for part in ("laser", "lens", "mirror")] == [[-29, 0], [1, 0], [31, 0]]
