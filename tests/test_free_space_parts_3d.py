"""The 3D shape of free-space parts: each one reads as the real part on a bench.

The local origin of a free-space part is the beam axis; x runs along the beam, y up, z across it.
"""

from __future__ import annotations



import pytest

import optodraw


def _solids(node):
    if node.get("shape") == "group":
        for child in node.get("children", []):
            yield from _solids(child)
    else:
        yield node


def _boxes(node):
    """(x0, x1, y0, y1, z0, z1) of every box and upright cylinder that is not turned."""

    for s in _solids(node):
        if s["shape"] not in ("box", "cylinder") or any(s.get("rotation") or []):
            continue
        x, y, z = s.get("position") or [0.0, 0.0, 0.0]
        hx, hz = (s["width"] / 2, s["depth"] / 2) if s["shape"] == "box" else (s["radius"], s["radius"])
        yield (x - hx, x + hx, y - s["height"] / 2, y + s["height"] / 2, z - hz, z + hz)


def _inside(point, polygon):
    """Whether a point lies inside a polygon (even-odd rule)."""

    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


KINEMATIC = [optodraw.Mirror(), optodraw.ConcaveMirror(), optodraw.BiconvexMirror(), optodraw.BeamSplitter(),
             optodraw.PartialMirror(), optodraw.DichroicMirror(), optodraw.KinematicMount()]




def _luminance(hex_color):
    r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


_COILS = {"PolarizationController", "FiberAmplifier", "FiberSpool", "Cryostat", "Sample", "VacuumChamber"}


def test_the_power_meter_console_symbol_shows_a_digital_reading():
    """The PM100D shows its reading on an LCD; the symbol drew an analogue needle."""

    from importlib.resources import files

    source = (files("optodraw.symbols") / "tikz" / "od-instruments.tex").read_text()
    pic = source[source.index("pics/od powermeter/.style"):]
    pic = pic[:pic.index("}}}")]
    assert "arc" not in pic and "rectangle" in pic.split("od screen", 1)[1]


@pytest.mark.parametrize("style", ["rms", "mitutoyo"])
@pytest.mark.parametrize("power, colour", [(4, "red"), (5, "red"), (10, "yellow"), (20, "green"), (40, "light blue"),
                                           (50, "light blue"), (60, "dark blue"), (100, "white")])
def test_an_objective_wears_the_standard_colour_ring_of_its_power(style, power, colour):
    """A bench user reads an objective's power from its colour ring (ISO 8578): 4x and 5x red, 10x yellow, 20x green,
    40x and 50x light blue, 60x dark blue, 100x white. The same ring in 2D and in 3D, and on the 10x CAD models."""
    import colorsys

    part = optodraw.Objective(center=(0, 0), magnification=power, style=style, base_mount="stage")
    ring = [s["material"]["color"] for s in _solids(part.geometry_3d()) if s.get("role") == "band"]
    assert len(ring) == 1 and ring[0] in part.render_svg(padding=1.0).as_svg()
    hue, light, saturation = colorsys.rgb_to_hls(*(int(ring[0][i:i + 2], 16) / 255 for i in (1, 3, 5)))
    hue *= 360
    assert {"red": saturation > 0.5 and (hue < 12 or hue > 345), "yellow": 40 <= hue <= 60 and saturation > 0.5,
            "green": 75 <= hue <= 140, "light blue": 190 <= hue <= 215 and light > 0.5,
            "dark blue": 210 <= hue <= 235 and light < 0.5, "white": light > 0.9}[colour], (power, ring)
    if power == 10:
        from optodraw.hardware import catalog
        from optodraw.hardware.stack import OBJECTIVES

        assert "band_yellow" in catalog.models()[OBJECTIVES[(style, 10)][1]].looks


def test_the_flutes_of_a_drawn_mitutoyo_lie_on_its_grip_ring():
    """A Mitutoyo's grip ring is fluted all the way round, and every flute lies on the ring. Before, the flutes near
    45 degrees stood out of it as fins."""
    import numpy as np

    from optodraw.renderers.vector3d_solids import local_faces, nodes

    geo = optodraw.Objective(center=(0, 0), magnification=50, style="mitutoyo").geometry_3d()
    grip = max(r for s in _solids(geo) if s.get("role") == "satin" for r, _ in s["points"])
    flutes = [(node, matrix) for node, matrix in nodes(geo, np.eye(4)) if node.get("role") == "flute"]
    assert len(flutes) == 18
    for node, matrix in flutes:
        for face in local_faces(node, "flute"):
            world = face.ring @ matrix[:3, :3].T + matrix[:3, 3]
            assert np.hypot(world[:, 1], world[:, 2]).max() <= grip * 1.05
