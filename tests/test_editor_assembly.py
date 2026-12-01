"""An assembly in the real editor page: one selection, one move handle, one body."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("fastapi")

from optodraw import Assembly, Beam, Laser, Lens, Mirror, Scene  # noqa: E402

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
