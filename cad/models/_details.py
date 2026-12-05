# /// script
# requires-python = ">=3.11"
# dependencies = ["cad[build123d]"]
# ///
"""Small hardware details the mount models share: knurled knobs, socket screws, balls, springs. CAD only.

Each detail is built on the z axis from z = 0 and wears its look; ``along_x`` lays one along +x.
"""

import math

import build123d as bd

from _looks import look, paint_look


def along_x(part, x0: float = 0.0, y: float = 0.0, z: float = 0.0):
    """A part built on the z axis from z = 0, laid along +x from ``x0``, its axis through (y, z)."""

    return bd.Pos(x0, y, z) * bd.Rot(0, 90, 0) * part


def _star(outer: float, inner: float, ridges: int):
    """A ridged outline on the origin: ``ridges`` points at ``outer``, valleys at ``inner``."""

    points = [((outer if k % 2 == 0 else inner) * math.cos(math.pi * k / ridges),
               (outer if k % 2 == 0 else inner) * math.sin(math.pi * k / ridges)) for k in range(2 * ridges)]
    return bd.Polygon(*points, align=None)


def knurled_knob(dia: float, length: float, ridges: int = 16, name: str = "knob", finish: str = "anodized_black",
                 depth: float | None = None):
    """A thumb knob: a ridged prism (the knurl) between two plain bands a little smaller. Flat faces only. ``depth``:
    the ridges' depth, for a fine knurl on a large dial (the bands then sit at the valleys); else a tenth of the
    radius."""

    r, band = dia / 2, min(0.6, length * 0.1)
    valley = r - depth if depth else r * 0.9
    plain = bd.extrude(bd.RegularPolygon(valley if depth else r * 0.94, 2 * ridges), amount=length)
    knurl = bd.Pos(0, 0, band) * bd.extrude(_star(r, valley, ridges), amount=length - 2 * band)
    body = plain + knurl
    body.label = name
    return look(body, finish)


def _rod(dia: float, length: float, sides: int = 16):
    """A round rod on the z axis from z = 0 as a ``sides``-sided prism: flat faces, light to mesh."""

    return bd.extrude(bd.RegularPolygon(dia / 2, sides), amount=length)


def socket_screw(dia: float, length: float, head_dia: float = 0.0, head_len: float = 0.0, name: str = "screw",
                 finish: str = "steel"):
    """A screw on the z axis, its end at z = 0 and a hex socket in it; with a head, the head at that end."""

    body = _rod(dia, length)
    socket_dia = (head_dia or dia) * 0.5
    if head_dia:
        body += _rod(head_dia, head_len)
    body -= bd.extrude(bd.RegularPolygon(socket_dia / 2, 6), amount=min(socket_dia, length * 0.4))
    body.label = name
    return look(body, finish)


def collared_screw(dia: float, length: float, collar_at: float, collar_dia: float, collar_len: float,
                   name: str = "screw", finish: str = "steel", collar: str = "brass"):
    """A screw on the z axis from z = 0 with a collar (a bushing) round it at ``collar_at``: one solid, the collar's
    faces painted ``collar``."""

    body = _rod(dia, length) + bd.Pos(0, 0, collar_at) * _rod(collar_dia, collar_len)
    body.label = name
    look(body, finish)
    ring = [f for f in body.faces() if f.bounding_box().min.Z >= collar_at - 1e-6
            and f.bounding_box().max.Z <= collar_at + collar_len + 1e-6 and f.bounding_box().size.X > dia + 1e-6]
    return paint_look(body, ring, collar)


def _revolved_z(points):
    """A solid of revolution about the z axis from a closed half profile of straight segments in the x-z plane
    (x the radius): cones and planes, which the exporter meshes lightly."""

    with bd.BuildPart() as part:
        with bd.BuildSketch(bd.Plane.XZ):
            with bd.BuildLine():
                bd.Polyline(*points, close=True)
            bd.make_face()
        bd.revolve(axis=bd.Axis.Z)
    return part.part


def ball(dia: float, name: str = "pivot", finish: str = "steel"):
    """A ball on the origin as a 26-face polyhedron (three octagonal prisms crossed): flat faces mesh lightly, and a
    pivot ball shows only a sliver between two plates."""

    side = dia / 2 / math.cos(math.pi / 8)
    prism = bd.extrude(bd.RegularPolygon(side, 8, major_radius=True), amount=dia / 2, both=True)
    body = prism & (bd.Rot(0, 90, 0) * prism) & (bd.Rot(90, 0, 0) * prism)
    body.label = name
    return look(body, finish)


def spring(dia: float, length: float, wire: float, turns: int, name: str = "spring", finish: str = "steel"):
    """A coil spring on the z axis from z = 0: ``turns`` ridges of the wire on a core, as 10-sided prisms (flat
    faces, light to mesh), so it reads as a coil."""

    pitch = length / turns
    body = bd.extrude(bd.RegularPolygon(dia / 2 - wire, 10), amount=length)
    for k in range(turns):
        body += bd.Pos(0, 0, k * pitch + pitch / 4) * bd.extrude(bd.RegularPolygon(dia / 2, 10), amount=pitch / 2)
    body.label = name
    return look(body, finish)


if __name__ == "__main__":
    for part in (knurled_knob(9.5, 7.1), socket_screw(6.35, 20.0), ball(3.0), spring(3.6, 13.0, 0.5, 8),
                 collared_screw(6.35, 20.0, 12.0, 8.75, 1.5)):
        box = part.bounding_box()
        print(part.label, round(box.size.X, 2), round(box.size.Y, 2), round(box.size.Z, 2), part.is_valid)
