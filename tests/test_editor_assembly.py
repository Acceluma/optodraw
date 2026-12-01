"""An assembly in the real editor page: one selection, one move handle, one body."""

from __future__ import annotations

import copy
import time

import pytest

pytest.importorskip("fastapi")

from optodraw import Assembly, Beam, Laser, Lens, Mirror, Scene  # noqa: E402
from optodraw.schema import scene_from_spec  # noqa: E402

from test_editor_layout_view import editor, needs_chrome  # noqa: E402, F401  (the module-scoped editor fixture)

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
    """Ctrl+G groups three parts picked in the Outline. In 2D the group carries the one id, and a drag that starts on
    an inner part moves the whole group: its parts go with it, the part outside stays. In 3D no click target names an
    inner part, the move handle sits on the group's own pivot, and a drag of it carries every inner part and saves the
    group's new centre."""

    # mutant: in SvgRenderer._render_node drop "groups=True" from the test of a part: the lens carries its own id, a
    # press on it selects the lens, and the drag changes nothing the scene keeps
    # mutant: in ThreeJsRenderer._walk give a pivot to an assembly only: the group has no handle and its parts carry
    # their own ids
    scene = _bench()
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
