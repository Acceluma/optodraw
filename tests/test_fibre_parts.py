"""Fibre parts that papers show: an amplifier, a circulator, a 2x2 coupler, a spool, a variable attenuator."""

from __future__ import annotations

import pytest

import optodraw
from optodraw.registry import build_component

FIBRE_PARTS = {
    "FiberAmplifier": {"in", "out"},
    "FiberCirculator": {"p1", "p2", "p3"},
    "FiberCoupler": {"in1", "in2", "out1", "out2"},
    "FiberSpool": {"in", "out"},
    "FiberSwitch": {"in", "o1", "o2", "o3", "o4"},
    "VariableAttenuator": {"in", "out"},
}


def test_the_coupler_and_the_spool_keep_their_numbers():
    coupler = optodraw.FiberCoupler(ratio=0.9)
    spool = optodraw.FiberSpool(fiber_length_km=25.0)
    assert coupler.physics_metadata()["ratio"] == pytest.approx(0.9)
    assert spool.physics_metadata()["fiber_length_km"] == pytest.approx(25.0)
    with pytest.raises(ValueError):
        optodraw.FiberCoupler(ratio=1.5)


def test_a_1xn_switch_draws_every_output_and_sends_the_light_to_its_state():
    from optodraw.animation_engine import spectrum
    from optodraw.animation_engine.inputs import InputSignal

    switch = optodraw.FiberSwitch(outputs=20, state=7)
    assert set(switch.ports()) == {"in", *(f"o{k}" for k in range(1, 21))}
    scene = optodraw.Scene(width=100, height=120, platform="free_space")
    scene.add(switch)
    assert "od fiberswitch" in scene.render_tikz(view="1d")            # its own symbol, not a labelled box
    scene.render_tikz(strict=True)                                      # the 2D view draws in TikZ, no fallback
    light = [InputSignal("port:fiberswitch1:in")]
    power = spectrum(scene, start_nm=1550, stop_nm=1550, points=1, inputs=light).power
    assert power["fiberswitch1:o7"][0] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        optodraw.FiberSwitch(outputs=4, state=5)


def test_the_switch_arm_points_at_the_output_the_light_takes():
    def drawings(state):
        scene = optodraw.Scene(width=100, height=80, platform="free_space")
        scene.add(optodraw.FiberSwitch(outputs=4, state=state))
        return scene.render_tikz(view="1d", include_library=False), scene.render_tikz(include_library=False)

    assert all("state=3" in tikz for tikz in drawings(3))               # the 1D and the 2D pic both get the state
    assert not any("state=" in tikz for tikz in drawings(1))            # the default draws the prebuilt symbol


# ---------------------------------------------------------------- 3D: fibre parts lie on the table
FIBRE_3D = ["FiberAmplifier", "FiberCirculator", "FiberCoupler", "FiberSpool", "FiberSwitch", "VariableAttenuator",
            "PolarizationController", "SNSPD"]


def _shapes(node):
    yield node
    for child in node.get("children", []):
        yield from _shapes(child)


def _lowest(geometry) -> float:
    import math

    lows = []
    for shape in _shapes(geometry):
        x, y, z = shape.get("position", [0.0, 0.0, 0.0])
        kind = shape.get("shape")
        if kind == "box":
            lows.append(y - shape["height"] / 2.0)
        elif kind == "cylinder":
            rotation = shape.get("rotation") or [0.0, 0.0, 0.0]
            lying = abs(rotation[0] - math.pi / 2.0) < 1e-6 or abs(rotation[2] - math.pi / 2.0) < 1e-6
            lows.append(y - (shape["radius"] if lying else shape["height"] / 2.0))
        elif kind == "extruded_polygon":
            lows.append(y)
        elif kind == "tube_path":
            lows.append(min(p[1] for p in shape["points"]) - shape.get("radius", 0.2))
    return min(lows)


@pytest.mark.parametrize("name", FIBRE_3D)
def test_a_fibre_part_lies_on_the_table_not_on_a_post(name):
    """A post lifted the parts to the beam height, while their fibre cables ran on the table."""

    from optodraw.renderers.threejs_renderer import ThreeJsRenderer

    scene = optodraw.Scene(width=120, height=60, platform="free_space")
    part = scene.add(build_component(name, label=""))
    assert not ThreeJsRenderer(scene)._is_beam_plane_optic(part)
    assert _lowest(part.geometry_3d()) == pytest.approx(0.0, abs=1e-6)      # its base is the table


# ---------------------------------------------------------------- 3D: a cable rises to a connector on a post


