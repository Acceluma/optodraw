"""The fibre polarization controller: a fibre wound on paddles, fibre in and fibre out."""

from __future__ import annotations


import pytest

import optodraw


def _shapes(geometry: dict, key: str, kind: str) -> list[dict]:
    found = [geometry] if geometry.get(key) == kind else []
    for child in geometry.get("children", []):
        found.extend(_shapes(child, key, kind))
    return found


def test_it_refuses_a_controller_with_no_paddle():
    with pytest.raises(ValueError, match="paddles"):
        optodraw.PolarizationController(paddles=0)


def test_it_draws_in_every_renderer_and_carries_a_fibre():
    scene = optodraw.Scene(width=260, height=120, platform="on_chip")
    controller = scene.add(optodraw.PolarizationController(center=(-60, 0), label="PC"))
    coupler = scene.add(optodraw.EdgeCoupler(center=(60, 0), label="EC"))
    scene.route((controller, "b"), (coupler, "f1"), kind="fiber")
    assert "<svg" in scene.render_svg().as_svg()
    assert "tikzpicture" in scene.render_tikz()
    assert "PolarizationController" in scene.render_threejs() or "torus" in scene.render_threejs()
    data = controller.to_dict()
    assert data["type"] == "PolarizationController" and data["paddles"] == 3




def test_light_goes_either_way_so_the_ports_have_neutral_names():
    scene = optodraw.Scene(width=260, height=120)
    first = scene.add(optodraw.PolarizationController(center=(-60, 0), label="A"))
    second = scene.add(optodraw.PolarizationController(center=(60, 0), label="B"))
    assert list(first.ports()) == ["a", "b"]
    # a script or a saved scene from before names "in" and "out": the link holds the names of today
    link = scene.route((first, "out"), (second, "in"), kind="fiber")
    assert (link.start_port, link.end_port) == ("b", "a")
    spec = scene.to_spec()
    saved = next(route for route in spec["routes"] if "from" in route)
    assert (saved["from"][1], saved["to"][1]) == ("b", "a")
    saved["from"][1], saved["to"][1] = "out", "in"
    loaded = next(route for route in optodraw.Scene.from_spec(spec).to_spec()["routes"] if "from" in route)
    assert (loaded["from"][1], loaded["to"][1]) == ("b", "a")
    assert "od polcontroller" in scene.render_tikz(view="1d") and "<path" in scene.render_svg(view="1d").as_svg()
