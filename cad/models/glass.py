"""Optics: catalogue mirrors, N-BK7 lenses and a plate beam splitter, each one glass solid with painted faces, and
beam splitter cubes (the glass and a coating sheet inside it, the anchor ``optic`` at the cube's centre).

The frame: the optic's axis is the x axis and its front (the face the light meets first) faces -x. A mirror's or a
plate's coated face is that front face; a plano lens has its curved face in front. Anchor ``optic``: the coated
face's centre (mirror, plate), or the middle of the lens between its two vertices. The coating, the ground rim and
the chamfers are painted faces of the glass solid, so no second body sits on its surface.
"""

import math

import build123d as bd
from cad import model

from _common import CUBE_1IN, CUBE_20MM, Frame, Spec
from _looks import look, paint_look

CHAMFER = 0.2                   # src: lens-chamfer
COAT_T, COAT_INSET = 0.1, 0.3   # src: cube-coating
glass_mesh = {"angle": 10}          # no tolerance: the exporter then holds sphere faces less tightly
LIGHT_CHORDS = 4                # src: light-chords

# Lenses by diameter (mm): (item, focal length, radius of curvature, centre thickness, edge thickness), mm, the
# focal length at 587.6 nm. The items nearest 1, 2, 4 and 8 times the diameter, within 25 %.
PCX = {12.7: (("LA1540", 14.9, 7.7, 5.1, 1.8), ("LA1560", 24.9, 12.9, 3.5, 1.8),   # src: la-series
              ("LA1213", 49.8, 25.8, 2.6, 1.8), ("LA1207", 99.7, 51.5, 2.2, 1.8)),
       25.4: (("LA1951", 25.3, 13.1, 11.7, 1.8), ("LA1131", 49.8, 25.8, 5.3, 2.0),
              ("LA1509", 99.7, 51.5, 3.6, 2.0), ("LA1708", 199.3, 103.0, 2.8, 2.0)),
       50.8: (("LA1401", 59.8, 30.9, 16.3, 3.0), ("LA1050", 99.7, 51.5, 9.7, 3.0),
              ("LA1979", 199.3, 103.0, 6.2, 3.0), ("LA1725", 398.7, 206.0, 4.6, 3.0))}
BCX = {12.7: (("LB1092", 15.0, 14.6, 4.7, 1.8), ("LB1014", 25.0, 25.2, 3.4, 1.8),   # src: lb-series
              ("LB1844", 50.0, 51.1, 2.6, 1.8), ("LB1187", 100.0, 102.6, 2.2, 1.8)),
       25.4: (("LB1761", 25.4, 24.5, 9.0, 1.9), ("LB1471", 50.0, 50.6, 5.2, 2.0),
              ("LB1676", 100.0, 102.4, 3.6, 2.0), ("LB1945", 200.0, 205.6, 2.8, 2.0)),
       50.8: (("LB1723", 60.0, 59.3, 14.4, 3.0), ("LB1630", 100.0, 101.4, 9.5, 3.0),
              ("LB1199", 200.0, 205.0, 6.2, 3.0), ("LB1862", 400.0, 411.3, 4.6, 3.0))}
PCV = {12.7: (("LC1054", -24.9, -12.9, 3.0, 4.7), ("LC1439", -49.8, -25.7, 3.5, 4.3)),   # src: lc-series
       25.4: (("LC1715", -49.8, -25.7, 3.5, 6.9), ("LC1120", -99.6, -51.5, 4.0, 5.6)),
       50.8: (("LC1093", -99.6, -51.5, 4.0, 10.7),)}
BCV = {12.7: (("LD1357", -50.0, -52.1, 3.5, 4.3),),                                     # src: ld-series
       25.4: (("LD1464", -50.0, -52.0, 3.0, 6.1), ("LD1613", -100.0, -103.7, 4.0, 5.6))}

# Mirrors: flat, by diameter (item, thickness); concave Ø1 in (item, focal length, radius, centre thickness).
FLAT = {12.7: ("PF05-03-P01", 6.0), 25.4: ("PF10-03-P01", 6.0), 50.8: ("PF20-03-P01", 12.0)}   # src: pf-mirrors
CONCAVE = (("CM254-050-P01", 50.0, 100.0, 6.0), ("CM254-100-P01", 100.0, 200.0, 6.0),        # src: cm254-mirrors
           ("CM254-250-P01", 250.0, 500.0, 6.0))
CONCAVE_DIA = 25.4              # src: cm254-mirrors
PLATE = ("BSW10", 25.4, 5.0, 0.5)   # src: bsw10      (item, diameter, centre thickness, wedge in degrees)

size_names = {12.7: "0p5in", 25.4: "1in", 50.8: "2in"}


def _sag(radius: float, y: float) -> float:
    return radius - math.sqrt(radius * radius - y * y)


def _arc_points(here, end, centre_x: float, count: int) -> list:
    """``count`` points along the arc about (centre_x, 0) from ``here`` to ``end``, ``end`` last (y >= 0: no wrap)."""

    a0 = math.atan2(here[1], here[0] - centre_x)
    a1 = math.atan2(end[1], end[0] - centre_x)
    rad = math.hypot(here[0] - centre_x, here[1])
    return [(centre_x + rad * math.cos(a0 + (a1 - a0) * k / count), rad * math.sin(a0 + (a1 - a0) * k / count))
            for k in range(1, count)] + [end]


def _revolved(segments, chords: int = 0) -> bd.Part:
    """A solid of revolution about the x axis from a closed half profile in the x-y plane (y the radius):
    ``segments`` are ("line", end) or ("arc", centre x, end) steps from the first point. With ``chords`` each arc is
    that many straight chords (cones once revolved: the light mesh of the vector export)."""

    start, *steps = segments
    with bd.BuildPart() as part:
        with bd.BuildSketch(bd.Plane.XY):
            with bd.BuildLine():
                here = start
                for step in steps:
                    if step[0] == "line":
                        bd.Line(here, step[1])
                    elif chords:
                        bd.Polyline(here, *_arc_points(here, step[2], step[1], chords))
                    else:
                        bd.ThreePointArc(here, _arc_points(here, step[2], step[1], 2)[0], step[2])
                    here = step[-1]
                bd.Line(here, start)
            bd.make_face()
        bd.revolve(axis=bd.Axis.X)
    return part.part


def _is_rim(face, rim_from: float) -> bool:
    """The rim cylinder, or a chamfer: a cone between two circles at least ``rim_from`` from the axis."""

    if face.geom_type == bd.GeomType.CYLINDER:
        return True
    circles = [e.radius for e in face.edges().filter_by(bd.GeomType.CIRCLE)]
    return face.geom_type == bd.GeomType.CONE and len(circles) == 2 and min(circles) >= rim_from - 1e-6


def _finish(body: bd.Part, radius: float, coated_to: float | None = None, coating: str | None = None) -> bd.Part:
    """The glass look on the solid, the ground look on its rim and chamfers, ``coating`` on the front faces (those
    that end at most ``coated_to`` along the axis)."""

    body.label = "glass"
    look(body, "glass")
    rim = [f for f in body.faces() if _is_rim(f, radius - CHAMFER)]
    paint_look(body, rim, "ground_glass")
    if coating:
        front = [f for f in body.faces() if f not in rim and f.bounding_box().max.X <= coated_to + 1e-6]
        paint_look(body, front, coating)
    return body


def _front(radius: float, convex: bool, vertex: float, r: float) -> tuple:
    """The front surface from its vertex on the axis to the chamfer at ``r - CHAMFER``: its steps and the x where it
    meets the chamfer."""

    rc = r - CHAMFER
    if radius is None:
        return [(vertex, 0), ("line", (vertex, rc))], vertex
    x = vertex + _sag(radius, rc) if convex else vertex - _sag(radius, rc)
    return [(vertex, 0), ("arc", vertex + radius if convex else vertex - radius, (x, rc))], x


def _back(radius: float, convex: bool, vertex: float, r: float) -> tuple:
    """The back surface from the chamfer at ``r - CHAMFER`` to its vertex on the axis: the x where it leaves the
    chamfer and its steps."""

    rc = r - CHAMFER
    if radius is None:
        return vertex, [("line", (vertex, 0))]
    x = vertex - _sag(radius, rc) if convex else vertex + _sag(radius, rc)
    return x, [("arc", vertex - radius if convex else vertex + radius, (vertex, 0))]


def _optic(front_r, front_convex, back_r, back_convex, length: float, r: float, chords: int) -> bd.Part:
    """A round optic with its front vertex at the front of ``length``: each face flat (radius None), convex or
    concave; the rim chamfered 45 degrees by ``CHAMFER``."""

    rc = r - CHAMFER
    sag_f = 0.0 if front_r is None or front_convex else _sag(front_r, r)
    sag_b = 0.0 if back_r is None or back_convex else _sag(back_r, r)
    first, meet = _front(front_r, front_convex, sag_f, r)
    leave, last = _back(back_r, back_convex, length - sag_b, r)
    steps = [*first, ("line", (meet + CHAMFER, r)), ("line", (leave - CHAMFER, r)), ("line", (leave, rc)), *last]
    return _revolved(steps, chords)


def lens(form: str, diameter: float, radius: float, centre: float, edge: float, chords: int = 0) -> bd.Part:
    """A spherical lens: ``form`` pcx, bcx (from the radius and the centre thickness) or pcv, bcv (from the radius
    and the edge thickness, given before the chamfer)."""

    big, r = abs(radius), diameter / 2
    shape = {"pcx": (big, True, None, True, centre), "bcx": (big, True, big, True, centre),
             "pcv": (big, False, None, True, edge), "bcv": (big, False, big, False, edge)}[form]
    return _finish(_optic(*shape, r, chords), r)


def flat_mirror(diameter: float, thick: float, chords: int = 0) -> bd.Part:
    r = diameter / 2
    return _finish(_optic(None, True, None, True, thick, r, chords), r, 0.0, "coating_silver")


def concave_mirror(diameter: float, radius: float, centre: float, chords: int = 0) -> bd.Part:
    r = diameter / 2
    vertex = _sag(radius, r)
    return _finish(_optic(radius, False, None, True, centre + vertex, r, chords), r, vertex, "coating_silver")


def plate(diameter: float, centre: float, wedge_deg: float, chords: int = 0) -> bd.Part:
    """A round plate, its coated front flat at x = 0, its back wedged: thickest at +y."""

    r = diameter / 2
    slope = math.tan(math.radians(wedge_deg))
    blank = bd.Pos(centre, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(r, 2 * centre)
    back = bd.Plane(origin=(centre, 0, 0), z_dir=(1, -slope, 0))
    body = bd.split(blank, bisect_by=back, keep=bd.Keep.BOTTOM)
    front_edges = [e for e in body.edges().filter_by(bd.GeomType.CIRCLE) if abs(e.center().X) < 1e-6]
    body = bd.chamfer(front_edges, CHAMFER)
    return _finish(body, r, 0.0, "coating_dielectric")


def cube(edge: float) -> bd.Compound:
    """A beam splitter cube centred on the origin: the glass, and its coating on the diagonal plane x = y that turns
    a beam along +x to +y. The coating is a thin sheet inside the glass: two prisms touching on one plane would
    flicker in a render."""

    glass = look(bd.Box(edge, edge, edge), "glass")
    span = edge * math.sqrt(2) - 2 * COAT_INSET
    sheet = look(bd.Rot(0, 0, 45) * bd.Box(span, COAT_T, edge - 2 * COAT_INSET), "coating_dielectric")
    glass.label, sheet.label = "glass", "coating"
    return bd.Compound(children=[glass, sheet], label="cube")


MODELS = {}


def _declare(key: str, build):
    def make():
        return build()

    make.__name__ = make.__qualname__ = key
    globals()[key] = declared = model(name=key)(make)      # the cad runner finds a model among the globals
    return declared


def _add(key, build, title, cls, optic_x, sources, optic):
    """A glass model and its light twin (each arc a few chords) for the vector export."""

    MODELS[key] = Spec(model=_declare(key, build), title=title, cls=cls, sources=sources,
                       anchors={"optic": Frame((optic_x, 0.0, 0.0))}, fine=glass_mesh, optic=optic,
                       light=_declare(f"{key}_light", lambda: build(chords=LIGHT_CHORDS)))


_FORMS = (("pcx", PCX, "Plano-convex lens", "la-series"), ("bcx", BCX, "Bi-convex lens", "lb-series"),
          ("pcv", PCV, "Plano-concave lens", "lc-series"), ("bcv", BCV, "Bi-concave lens", "ld-series"))
for _form, _table, _title, _source in _FORMS:
    for _dia, _items in _table.items():
        for _item, _focal, _radius, _centre, _edge in _items:
            _nominal = round(abs(_focal) / 5) * 5 if abs(_focal) >= 20 else round(abs(_focal))
            _s = _sag(abs(_radius), _dia / 2)
            _length = _centre if _form in ("pcx", "bcx") else _edge
            _mid = {"pcx": _centre / 2, "bcx": _centre / 2, "pcv": (_s + _edge) / 2, "bcv": _edge / 2}[_form]
            _add(f"glass_lens_{_form}_{size_names[_dia]}_f{_nominal}",
                 lambda chords=0, f=_form, d=_dia, R=_radius, c=_centre, e=_edge: lens(f, d, R, c, e, chords),
                 f"{_title}, Ø{_dia:g} mm, f = {_focal:g} mm", f"{_item}-class", _mid,
                 [_source, "lens-chamfer", "n-bk7-index"],
                 {"kind": "lens", "form": _form, "diameter": _dia, "focal": _focal, "thickness": _length})
for _dia, (_item, _thick) in FLAT.items():
    _add(f"glass_mirror_flat_{size_names[_dia]}", lambda chords=0, d=_dia, t=_thick: flat_mirror(d, t, chords),
         f"Flat mirror, protected silver, Ø{_dia:g} mm", f"{_item}-class", 0.0, ["pf-mirrors", "lens-chamfer"],
         {"kind": "mirror", "form": "flat", "diameter": _dia, "focal": None, "thickness": _thick})
for _item, _focal, _radius, _centre in CONCAVE:
    _s = _sag(_radius, CONCAVE_DIA / 2)
    _add(f"glass_mirror_concave_1in_f{_focal:g}", lambda chords=0, R=_radius, c=_centre: concave_mirror(CONCAVE_DIA, R, c, chords),
         f"Concave mirror, protected silver, Ø25.4 mm, f = {_focal:g} mm", f"{_item}-class", _s,
         ["cm254-mirrors", "lens-chamfer"],
         {"kind": "mirror", "form": "concave", "diameter": CONCAVE_DIA, "focal": _focal, "thickness": _centre + _s})
_item, _dia, _centre, _wedge = PLATE
_add("glass_plate_1in", lambda chords=0: plate(_dia, _centre, _wedge, chords), "Plate beam splitter, wedged, Ø25.4 mm",
     f"{_item}-class", 0.0, ["bsw10", "lens-chamfer"],
     {"kind": "plate", "form": "flat", "diameter": _dia, "focal": None,
      "thickness": _centre + _dia / 2 * math.tan(math.radians(_wedge))})
for _edge, _item, _name in ((CUBE_1IN, "BS013", "1in"), (CUBE_20MM, "BS016", "20mm")):
    MODELS[f"glass_cube_{_name}"] = Spec(
        model=_declare(f"glass_cube_{_name}", lambda e=_edge: cube(e)), title=f"Beam splitter cube, {_edge:g} mm",
        cls=f"{_item}-class", sources=[f"cube-{_name}", "cube-coating"], anchors={"optic": Frame((0.0, 0.0, 0.0))},
        optic={"kind": "cube", "form": "flat", "diameter": _edge, "focal": None, "thickness": _edge})


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
