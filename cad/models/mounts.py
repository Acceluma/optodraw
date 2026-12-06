"""Optic mounts: KM-class kinematic mirror mounts, LMR-class lens mounts, CCM-class cage cubes for beam splitter
cubes, an RSP1-class rotation mount with the wave plate and the polarizer it holds, an SM1 lens tube, an SM1 iris and
an ID25-class iris on its own post.

The frame of every mount: the beam runs along +x, z is up, the mount's bottom is on z = 0, and the optic sits on
the x axis lifted to its centre height. Anchor ``optic`` is the optic's centre on the front face; ``post_top`` is
the tapped hole a post screws into.
"""

import math

import build123d as bd
from cad import model

from _common import CUBE_1IN, CUBE_20MM, Frame, Spec
from _details import along_x as _along_x, ball, collared_screw, knurled_knob, socket_screw, spring
from _looks import look, paint_look

_BASE = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

KM05_W, KM05_C = 29.5, 14.7                         # src: km05
KM05_BORE, KM05_BORE_DEPTH, KM05_CA = 13.0, 5.3, 11.9   # src: km05-bore
KM05_STACK, KM05_DEPTH = 12.6, 18.9                     # src: km05-depth
KM05_BODY, KM05_INSET = 24.6, 4.8                       # src: km05-adjusters
KM05_FRONT, KM05_GAP = 7.9, 0.6                         # src: km05-plates
KM05_SCREW = 4.76                                       # src: km05-adjuster
KM100_W = 49.9                                      # src: km100-outline
KM100_C = 25.4                                      # src: km100-centre
KM100_STACK, KM100_DEPTH, KM100_REACH = 21.1, 38.4, 10.2    # src: km100-depth
KM100_BORE, KM100_BORE_DEPTH, KM100_CA = 25.4, 7.0, 24.0    # src: km100-bore
KM100_BODY, KM100_INSET = 44.5, 7.4                 # src: km100-adjusters
KM100_FRONT = 8.4                                   # src: km100-plates
KM100_POST_X = 16.0                                 # src: km100-post-hole
KM200_W, KM200_C = 76.5, 39.6                       # src: km200
KM200_BORE, KM200_CA = 51.1, 49.3                   # src: km200-bore
KM200_STACK, KM200_DEPTH, KM200_REACH = 23.8, 40.2, 10.2    # src: km200-depth
KM200_BORE_DEPTH = 10.0                             # src: km200-bore-depth
KM200_INSET = 7.4                                   # src: km200-adjusters
KM200_FRONT, KM200_GAP = 10.2, 3.5                  # src: km200-plates
KM200_BODY = 71.0                                   # src: km200-body
KNOB_DIA = 9.5                                      # src: km-knob
ADJ_SCREW = 6.35                                    # src: km-adjuster-thread
PLATE_GAP = 1.0                                     # src: km-plates
CORNER, SLOT_LEN, SLOT_W, SLOT_IN = 0.08, 0.29, 0.1, 0.08   # src: km-shape
SETSCREW = 4.17                                     # src: km-setscrew
M4_MINOR = 3.242                                    # src: m4-minor
N8_32_MINOR = 3.306                                 # src: n8-32-minor
TAP_DEPTH = 6.0                                     # src: post-top-depth
KM05_POST_X = KM05_FRONT + KM05_GAP + (KM05_STACK - KM05_FRONT - KM05_GAP) / 2      # src: km-post-hole-x
KM200_POST_X = KM200_FRONT + KM200_GAP + (KM200_STACK - KM200_FRONT - KM200_GAP) / 2   # src: km-post-hole-x

LMR05 = (17.8, 24.9, 16.0, 7.6, 11.4, 11.0, 3.8)    # src: lmr05
LMR1_OD, LMR1_HEIGHT, LMR1_C, LMR1_T = 30.5, 37.3, 22.1, 10.2    # src: lmr1-body
LMR1_CA, LMR1_LIP = 22.9, 1.0                       # src: lmr1-bore
LMR1_TAP = 5.1                                      # src: lmr1-tap
LMR1_FLAT = 16.0                                    # src: lmr1-flat
LMR2 = (55.9, 34.4, 12.7, 48.3, 51.7, 5.6)          # src: lmr2
LMR05_FLAT, LMR2_FLAT = 9.3, 25.0                   # src: lmr-flat
LMR_CHAMFER = 0.5                                   # src: lmr-shape
RING_T, RING_ID_OVER, RING_FIT, RING_SINK = 2.0, 0.8, 0.05, 0.3     # src: sm-retaining-ring
SPANNER_W, SPANNER_D = 1.5, 1.0                     # src: sm-retaining-ring

SM1_MAJOR = 26.29                                   # src: sm1-thread
SM1_MINOR = 25.60                                   # src: sm1-minor
SM05_MINOR = 12.90                                  # src: sm05-minor
SM2_MINOR = 51.00                                   # src: sm2-minor
BORE_CLEARANCE = 0.2                                # src: bore-clearance
TUBE_OD, TUBE_DEPTH, TUBE_THREAD, TUBE_CA = 30.5, 25.4, 3.0, 22.9   # src: sm1l10
SM1L05_DEPTH, SM1L20_DEPTH, SM1L30_DEPTH = 12.7, 50.8, 76.2         # src: sm1l-series
SM1TC_OD, SM1TC_C, SM1TC_T = 44.2, 25.4, 11.2                       # src: sm1tc
SM1TC_FOOT, SM1TC_PIN, SM1TC_SPLIT = 12.0, 3.0, 0.4                 # src: sm1tc-details
IRIS_OD, IRIS_T, IRIS_THREAD, IRIS_OPEN = 35.8, 11.9, 3.3, 12.0     # src: sm1d12d
CCM1_SIDE, CCM1_C = 38.1, 19.05                     # src: ccm1
CCM1_CAGE, CCM1_PIN, CCM1_PIN_SPAN = 30.0, 2.4, 31.2    # src: ccm1-cage
CCM5_SIDE, CCM5_C, CCM5_CAGE = 30.0, 16.3, 16.0     # src: ccm5
N4_40_MINOR = 2.157                                 # src: n4-40-minor
CAGE_HOLE_DEPTH, PIN_DEPTH = 5.0, 2.5               # src: cage-hole-depth
CCM_CHAMFER = 0.5                                   # src: ccm-chamfer
RSP1_OD, RSP1_C, RSP1_DEPTH, RSP1_BASE = 56.4, 27.7, 15.5, 7.2      # src: rsp1
RSP1_SEAT, RSP1_CA, RSP1_TAP_DEPTH = 14.0, 23.0, 6.5                # src: rsp1-bore
RSP1_KNURL_OD, RSP1_KNURL_T, RSP1_BEVEL_OD, RSP1_GROOVE = 52.9, 3.0, 49.4, 0.4    # src: rsp1-dial
RSP1_RIDGES, RSP1_RIDGE_DEPTH = 120, 0.4                            # src: rsp1-dial
RSP1_TICK_W, RSP1_TICK_DEPTH, RSP1_TICK_SHORT, RSP1_TICK_LONG = 0.4, 0.3, 2.0, 3.5               # src: rsp1-scale
RSP1_TICK_STEP, RSP1_NUMBER_STEP = 10, 20                           # src: rsp1-scale
RSP1_LOCK, RSP1_LOCK_LEN, RSP1_LOCK_BACK = 4.0, 3.0, 2.0            # src: rsp1-lock
WPH_OD, WPH_LENGTH, WPH_BODY, WPH_RING_ID, WPH_LIP = 30.5, 12.7, 9.7, 22.9, 23.2   # src: wph10m
WPH_PLATE, WPH_PLATE_T, WPH_SEAT = 25.4, 2.5, 1.2                   # src: wph10m-plate
POL_DIA, POL_T, FILM_T, FILM_INSET = 25.4, 3.3, 0.1, 0.3            # src: lpvise100
ID25_OD, ID25_T, ID25_OPEN, ID25_C, ID25_LEVER_TOP = 43.7, 6.6, 25.0, 21.5, 30.2   # src: id25
ID25_PLATE, ID25_STEP, ID25_HOLE_R, ID25_HOLES = 35.0, 0.5, 14.4, 12             # src: id25-details
ID25_HOLE, ID25_HOLE_DEPTH, ID25_PIN = 1.5, 0.8, 2.3                              # src: id25-details
FMP_W, FMP_HEIGHT, FMP_C, FMP_T, FMP_SEAT, FMP_DEPTH, FMP_CA = 31.5, 39.9, 22.1, 6.4, 25.4, 5.3, 23.9   # src: fmp1
FMP_SCREW_X, FMP_TAP_DEPTH = 2.8, 6.35                                              # src: fmp1
FMP_FLAT, FMP_CHAMFER, FMP_SETSCREW = 10.2, 0.3, 4.0                                # src: fmp1-details
FELH_OD, FELH_CA, FELH_T = 25.0, 21.1, 3.5                                          # src: felh0500
NE_DIA, NE_T = 25.0, 1.9                                                            # src: ne10b
SM1A3_T = 5.1                                                                       # src: sm1a3
RMS_THREAD = 20.3                                                                   # src: rms10x
W26_THREAD = 26.0                                                                   # src: my10x
SM1A27_STUB, SM1A27_FLANGE, SM1A27_OD, SM1A27_CA, SM1A27_DEPTH = 3.0, 6.0, 30.5, 24.1, 5.3   # src: sm1a27

def _outline(y0: float, y1: float, z1: float, ears, ear_r: float, arms: float = 0.0, light: bool = False):
    """A plate's outline in the y-z plane, to extrude along +x: the body (y0..y1, 0..z1) with rounded corners, or,
    with ``arms``, an L of two arms that wide along the -y edge and the bottom; a round ear on each adjuster.
    ``light``: square corners and eight-sided ears, for the vector export's light mesh."""

    with bd.BuildSketch(bd.Plane.YZ) as sketch:
        if arms:
            with bd.Locations((y0 + arms / 2, z1 / 2)):
                bd.Rectangle(arms, z1)
            with bd.Locations(((y0 + y1) / 2, arms / 2)):
                bd.Rectangle(y1 - y0, arms)
        else:
            if light:
                bd.Polygon(*_rounded_corners(y0, y1, 0.0, z1, (y1 - y0) * CORNER), align=None)
            else:
                with bd.Locations(((y0 + y1) / 2, z1 / 2)):
                    bd.RectangleRounded(y1 - y0, z1, (y1 - y0) * CORNER)
        with bd.Locations(*ears):
            if light:                                    # a 12-gon of the circle's area
                bd.RegularPolygon(ear_r * math.sqrt(math.pi / (6 * math.sin(math.pi / 6))), 12)
            else:
                bd.Circle(ear_r)
    return sketch.sketch


def _rounded_corners(y0: float, y1: float, z0: float, z1: float, r: float, chords: int = 3) -> list:
    """A rectangle's outline with each corner rounded by ``chords`` chords of radius ``r``: flat sides only."""

    out = []
    for cy, cz, start in ((y1 - r, z0 + r, -90), (y1 - r, z1 - r, 0), (y0 + r, z1 - r, 90), (y0 + r, z0 + r, 180)):
        out += [(cy + r * math.cos(math.radians(start + 90 * k / chords)),
                 cz + r * math.sin(math.radians(start + 90 * k / chords))) for k in range(chords + 1)]
    return out


def _hole(dia: float, length: float, light: bool):
    """A round hole's cutter on the z axis from z = 0: a cylinder, or for the light mesh a 24-sided prism round it
    (its flats on the circle, so the hole never cuts into the glass it holds)."""

    if light:
        return bd.extrude(bd.RegularPolygon(dia / 2 / math.cos(math.pi / 24), 24), amount=length)
    return bd.Cylinder(dia / 2, length, align=_BASE)


def _slot(centre, along_z: bool, length: float, width: float, light: bool = False):
    """A spring slot's outline in the y-z plane: round ends, or for the light mesh eight-sided ends round them."""

    with bd.BuildSketch(bd.Plane.YZ) as sketch:
        with bd.Locations(centre):
            if light:
                bd.Rectangle(width, length) if along_z else bd.Rectangle(length, width)
            else:
                bd.SlotCenterToCenter(length, width, rotation=90 if along_z else 0)
        if light:
            ends = [(0.0, length / 2), (0.0, -length / 2)] if along_z else [(length / 2, 0.0), (-length / 2, 0.0)]
            with bd.Locations(*[(centre[0] + dy, centre[1] + dz) for dy, dz in ends]):
                bd.RegularPolygon(width / 2 / math.cos(math.pi / 8), 8)
    return sketch.sketch


def _adjusters(a1, a2, front_t, stack, depth, reach, screw, knob, light=False):
    """The two adjusters: each screw from the front plate through the back one, a brass bushing at the back, and a
    knurled knob (KM100, KM200) or a hex socket in its end (KM05)."""

    out = []
    sink = 0.3                                           # into the plates and the knob: no face shares a plane
    for at in (a1, a2):
        shaft = collared_screw(screw, (depth - front_t if not knob else stack - front_t + reach + 1.0) + sink,
                               stack - front_t, screw + 2.4, 1.5)
        parts = [_along_x(shaft, front_t - sink, *at)]
        if knob and light:                               # the light mesh: a plain prism for the knurled knob
            plain = bd.extrude(bd.RegularPolygon(KNOB_DIA / 2, 16), amount=depth - stack - reach)
            plain.label = "knob"
            parts.append(_along_x(look(plain, "anodized_black"), stack + reach, *at))
        elif knob:
            parts.append(_along_x(knurled_knob(KNOB_DIA, depth - stack - reach), stack + reach, *at))
        else:
            socket = bd.extrude(bd.RegularPolygon(screw * 0.25, 6), amount=screw * 0.4)
            parts[0] = parts[0] - _along_x(socket, depth - screw * 0.4, *at)
            parts[0].label = "screw"
        out.append(bd.Compound(children=parts, label="adjuster"))
    return out


def kinematic(width, centre, body, inset, front_t, gap, stack, depth, reach, bore, bore_depth, clear, screw, post_x,
              tap, back="frame", slots=True, knob=True, light=False):
    """A kinematic mirror mount as its drawing shows it. The front plate: the body square with rounded corners, a
    round ear at each adjuster, the optic bore and its lip, the spring slots in the ears, the optic's setscrew on top.
    Behind a gap, the back plate: an L of two arms (``back="L"``) or a frame round the clear aperture; the ball pivot
    between them at the third corner; the two adjusters through the back plate, with knurled knobs or hex ends.
    ``light``: the plates, the adjusters and the bore with flat faces only, for the vector export's light mesh."""

    y0, y1 = -centre, body - centre                      # the optic is ``centre`` from the -y edge and the bottom
    ear = width - body                                   # an ear reaches the outline across the adjusters
    a1, a2, pivot = (y0 + inset, body), (y1, inset), (y0 + inset, inset)
    back_t = stack - front_t - gap

    front = bd.extrude(_outline(y0, y1, body, (a1, a2), ear, light=light), amount=front_t)
    front -= _along_x(_hole(bore + BORE_CLEARANCE, bore_depth, light), 0.0, 0.0, centre)
    front -= _along_x(_hole(clear, front_t, light), 0.0, 0.0, centre)
    length, wide, inward = SLOT_LEN * body, SLOT_W * body, SLOT_IN * body
    slot_at = ((a1[0], a1[1] - inward), (a2[0] - inward, a2[1]))
    if slots:
        for at, upright in zip(slot_at, (True, False)):
            front -= bd.extrude(_slot(at, upright, length, wide, light), amount=front_t)
    top = centre + (bore + BORE_CLEARANCE) / 2
    front -= bd.Pos(bore_depth / 2, 0, top) * _hole(SETSCREW + 0.2, body - top, light)
    front.label = "front"
    pieces = [look(front, "anodized_black")]

    plate = _outline(y0, y1, body, (a1, a2), ear, arms=2 * inset if back == "L" else 0.0, light=light)
    rear = bd.Pos(front_t + gap, 0, 0) * bd.extrude(plate, amount=back_t)
    if back != "L":
        rear -= _along_x(_hole(clear + 3.0, stack, light), 0.0, 0.0, centre)
    if not light:
        rear -= bd.Pos(post_x, 0, 0) * bd.Cylinder(tap / 2, TAP_DEPTH, align=_BASE)
    rear.label = "back"
    pieces.append(look(rear, "anodized_black"))

    pieces.append(bd.Pos(front_t + gap / 2, *pivot) * ball(gap + 2.0))
    turns = 1 if light else 6                            # the light mesh keeps every piece, in the same order
    if slots:
        for at, upright in zip(slot_at, (True, False)):
            coil = spring(wide * 0.75, length, wide * 0.12, turns)
            turn = bd.Rot(0, 0, 0) if upright else bd.Rot(90, 0, 0)
            pieces.append(bd.Pos(front_t / 2, at[0], at[1]) * turn * bd.Pos(0, 0, -length / 2) * coil)
    else:                                                # hidden in the gap: the plates' own pockets hold them
        for at in slot_at:
            pieces.append(_along_x(spring(screw * 0.8, gap + 4.0, screw * 0.1, 1 if light else 4), front_t - 2.0, *at))
    set_len = body - top - 0.3
    pieces.append(bd.Pos(bore_depth / 2, 0, body - 0.3) * bd.Rot(180, 0, 0)
                  * socket_screw(SETSCREW, set_len, name="setscrew", finish="steel"))

    pieces += _adjusters(a1, a2, front_t, stack, depth, reach, screw, knob, light)
    return bd.Compound(children=pieces, label="mount")


def _teardrop(od: float, centre: float, flat: float, top: tuple[float, float] | None = None):
    """An LMR-class outline in the y-z plane: the ring of ``od`` round the optic at ``centre`` and its straight sides
    down to the flat foot of width ``flat`` on z = 0 (the hull of the two). ``top``: the height and width of a flat
    top that the ring's sides also run up to (an FMP-class plate)."""

    r = od / 2

    def tangent(y: float, z: float, side: int) -> tuple[float, float]:
        """The right side's tangent point on the ring seen from the corner (y, z): below it, or above (side -1)."""

        turn = math.atan2(z - centre, y) + side * math.acos(r / math.hypot(y, z - centre))
        return r * math.cos(turn), centre + r * math.sin(turn)

    (ty, tz), half = tangent(flat / 2, 0.0, 1), flat / 2
    if top is None:
        upper = [(0.0, centre)]
    else:
        (uy, uz), height, width = tangent(top[1] / 2, top[0], -1), *top
        upper = [(uy, uz), (width / 2, height), (-width / 2, height), (-uy, uz)]
    with bd.BuildSketch(bd.Plane.YZ) as sketch:
        with bd.Locations((0.0, centre)):
            bd.Circle(r)
        bd.Polygon((-half, 0.0), (half, 0.0), (ty, tz), *upper, (-ty, tz), align=None)
    return sketch.sketch


def lens_ring(od, centre, thick, bore, clear, lip, tap_x, flat, light=False, ring=True):
    """An LMR-class lens mount as its drawing shows it: the teardrop body (the ring and its sides down to the flat
    foot) with chamfered edges, the threaded bore (``bore``, the thread's minor diameter) behind a lip of ``clear``
    aperture at the front, the tapped hole in the foot, and the retaining ring in the thread at the back, with its
    two spanner slots. ``light``: the body's outline, lip and bores only, with flat faces, for the vector export's
    light mesh. ``ring``: False for a mount whose thread holds an adapter instead of the retaining ring."""

    body = bd.extrude(_teardrop(od, centre, flat), amount=thick)
    if not light:
        outer = [e for e in body.edges() if abs(e.center().X - thick / 2) > thick / 2 - 1e-6]
        body = bd.chamfer(outer, LMR_CHAMFER)
    body -= _along_x(_hole(bore, thick - lip, light), lip, 0.0, centre)
    body -= _along_x(_hole(clear, lip, light), 0.0, 0.0, centre)
    if light:
        body.label = "body"
        return bd.Compound(children=[look(body, "anodized_black")], label="mount")
    body -= bd.Pos(tap_x, 0, 0) * bd.Cylinder(N8_32_MINOR / 2, TAP_DEPTH, align=_BASE)
    body.label = "body"
    if not ring:
        return bd.Compound(children=[look(body, "anodized_black")], label="mount")
    ring = bd.Cylinder(bore / 2 - RING_FIT, RING_T, align=_BASE) - bd.Cylinder((clear + RING_ID_OVER) / 2, RING_T,
                                                                             align=_BASE)
    for side in (1, -1):                                  # the spanner slots, top and bottom of the inner edge
        ring -= bd.Pos(0, side * (clear + RING_ID_OVER) / 2, RING_T / 2) * bd.Box(SPANNER_W, 2 * SPANNER_D, RING_T)
    ring = _along_x(ring, thick - RING_T - RING_SINK, 0.0, centre)
    ring.label = "retaining_ring"
    return bd.Compound(children=[look(body, "anodized_black"), look(ring, "anodized_black")], label="mount")


def tube(depth=TUBE_DEPTH):
    """An SM1 lens tube ``depth`` deep along +x from x = 0, its axis on the x axis; the external thread at its far
    end."""

    body = bd.Pos(depth / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(TUBE_OD / 2, depth)
    body += bd.Pos(depth + TUBE_THREAD / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(SM1_MAJOR / 2, TUBE_THREAD)
    body -= bd.Pos((depth + TUBE_THREAD) / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(SM1_MINOR / 2, depth + TUBE_THREAD)
    body.label = "tube"
    return look(body, "anodized_black")


def iris():
    """An SM1 iris along +x from x = 0: the knurled ring, its thread, the open aperture."""

    body = bd.Pos(IRIS_T / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(IRIS_OD / 2, IRIS_T)
    body += bd.Pos(IRIS_T + IRIS_THREAD / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(SM1_MAJOR / 2, IRIS_THREAD)
    body -= bd.Pos((IRIS_T + IRIS_THREAD) / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(IRIS_OPEN / 2, IRIS_T + IRIS_THREAD)
    body.label = "iris"
    return look(body, "anodized_black")


def cage_cube(side, centre, cage, bore, cube, pin=None, light=False):
    """A CCM-class cage cube housing: the block on z = 0 with chamfered edges, the optic at ``centre`` above its
    middle; a threaded bore (``bore``, the thread's minor diameter) through each pair of opposite sides on the axis;
    the pocket of the ``cube``; on each side four 4-40 cage holes on a ``cage`` square round the bore and two location
    holes (``pin``: diameter, span) at the axis height; the post tap under the optic. The light twin keeps the block,
    the bores and the pocket."""

    body = bd.Box(side, side, side, align=_BASE)
    if not light:
        body = bd.chamfer(body.edges(), CCM_CHAMFER)
    cutters = [bd.Pos(0, 0, centre) * bd.Box(cube + BORE_CLEARANCE, cube + BORE_CLEARANCE, cube + BORE_CLEARANCE)]
    face = [_along_x(_hole(bore, side, light), -side / 2, 0.0, centre)]
    if not light:
        face += [_along_x(bd.Cylinder(N4_40_MINOR / 2, CAGE_HOLE_DEPTH, align=_BASE), -side / 2, y, centre + z)
                 for y in (-cage / 2, cage / 2) for z in (-cage / 2, cage / 2)]
        if pin:
            face += [_along_x(bd.Cylinder(pin[0] / 2, PIN_DEPTH, align=_BASE), -side / 2, y, centre)
                     for y in (-pin[1] / 2, pin[1] / 2)]
        cutters.append(bd.Cylinder(M4_MINOR / 2, TAP_DEPTH, align=_BASE))
    cutters += [bd.Rot(0, 0, turn) * cut for turn in (0, 90, 180, 270) for cut in face]
    body = body.cut(*cutters)
    body.label = "body"
    return look(body, "anodized_black")


def rotation_mount(light=False):
    """An RSP1-class rotation mount, its front face on x = 0: the fixed body (the back disc, the bevel with the
    engraved degree scale, the foot whose flat carries the post tap, the locking screw on top) and the knurled dial
    in front that turns the optic. The SM1 bore runs from the front to the seat at ``RSP1_SEAT``; behind it the clear
    aperture. The light twin keeps the bodies, the bore and the screw."""

    joint = RSP1_DEPTH - RSP1_BASE                      # where the bevel meets the back disc: the tap's plane
    front = RSP1_KNURL_T + RSP1_GROOVE                  # where the bevel starts behind the dial
    chord = 2 * math.sqrt((RSP1_OD / 2) ** 2 - RSP1_C ** 2)       # the flat under the disc
    body = _along_x(bd.Cylinder(RSP1_OD / 2, RSP1_BASE, align=_BASE), joint, 0.0, RSP1_C)
    body += _along_x(bd.Cone(RSP1_BEVEL_OD / 2, RSP1_OD / 2, joint - front, align=_BASE), front, 0.0, RSP1_C)
    body += bd.Pos(front, 0, 0) * bd.Box(joint - front, chord, RSP1_C, align=(bd.Align.MIN, bd.Align.CENTER,
                                                                                  bd.Align.MIN))
    cutters = [bd.Box(4 * RSP1_OD, 4 * RSP1_OD, RSP1_OD, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX)),
               _along_x(_hole(SM1_MINOR, RSP1_SEAT, light), 0.0, 0.0, RSP1_C),
               _along_x(_hole(RSP1_CA, RSP1_DEPTH, light), 0.0, 0.0, RSP1_C)]
    top = RSP1_C + RSP1_OD / 2
    lock_x = joint + RSP1_LOCK_BACK
    cutters.append(bd.Pos(lock_x, 0, top - RSP1_LOCK_LEN) * _hole(RSP1_LOCK + BORE_CLEARANCE, RSP1_LOCK_LEN, light))
    if not light:
        cutters.append(bd.Pos(joint, 0, 0) * _hole(M4_MINOR, RSP1_TAP_DEPTH, light))
        run, rise = joint - front, (RSP1_OD - RSP1_BEVEL_OD) / 2
        dx, dr = run / math.hypot(run, rise), rise / math.hypot(run, rise)       # along the bevel, toward the back
        tilt = -math.degrees(math.atan2(dr, dx))
        for angle in range(0, 360, RSP1_TICK_STEP):          # the scale: long ticks at the numbered degrees
            length = RSP1_TICK_LONG if angle % RSP1_NUMBER_STEP == 0 else RSP1_TICK_SHORT
            s = RSP1_TICK_DEPTH + length / 2                 # from the bevel's back edge toward the front
            cutters.append(bd.Pos(0, 0, RSP1_C) * bd.Rot(angle, 0, 0) * bd.Pos(joint - s * dx, 0, RSP1_OD / 2 - s * dr)
                           * bd.Rot(0, tilt, 0) * bd.Box(length, RSP1_TICK_W, 2 * RSP1_TICK_DEPTH))
    body = body.cut(*cutters)
    body.label = "body"
    if light:
        dial = _along_x(bd.Cylinder(RSP1_KNURL_OD / 2, RSP1_KNURL_T, align=_BASE), 0.0, 0.0, RSP1_C)
    else:
        dial = _along_x(knurled_knob(RSP1_KNURL_OD, RSP1_KNURL_T, RSP1_RIDGES, depth=RSP1_RIDGE_DEPTH), 0.0, 0.0, RSP1_C)
    dial += _along_x(bd.Cylinder(RSP1_BEVEL_OD / 2 - BORE_CLEARANCE, RSP1_GROOVE, align=_BASE), RSP1_KNURL_T, 0.0,
                     RSP1_C)
    dial -= _along_x(_hole(SM1_MINOR, front, light), 0.0, 0.0, RSP1_C)
    dial.label = "dial"
    lock = bd.Pos(lock_x, 0, top) * bd.Rot(180, 0, 0) * socket_screw(RSP1_LOCK, RSP1_LOCK_LEN, name="lock")
    return bd.Compound(children=[look(body, "anodized_black"), look(dial, "anodized_black"), lock], label="mount")


def _ring(od: float, bore: float, thick: float, x0: float):
    """A plain ring on the x axis from ``x0``: a retaining ring or a housing."""

    return _along_x(bd.Cylinder(od / 2, thick, align=_BASE) - bd.Cylinder(bore / 2, thick, align=_BASE), x0)


def waveplate():
    """A WPH-class mounted wave plate in the rotation mount's frame: its engraved housing in front of the mount's
    front face (x = 0), the SM1 stub threaded into the mount, the plate on the housing's lip held by a retaining
    ring. Anchor ``optic``: the housing's shoulder, which rests on the mount's front face."""

    housing = _along_x(bd.Cylinder(WPH_OD / 2, WPH_BODY, align=_BASE), -WPH_BODY)
    housing += _along_x(bd.Cylinder(SM1_MAJOR / 2, WPH_LENGTH - WPH_BODY, align=_BASE), 0.0)
    housing -= _along_x(bd.Cylinder(SM1_MINOR / 2, WPH_BODY - WPH_SEAT, align=_BASE), -WPH_BODY)
    housing -= _along_x(bd.Cylinder(WPH_LIP / 2, WPH_LENGTH, align=_BASE), -WPH_BODY)
    housing.label = "housing"
    plate = _along_x(bd.Cylinder(WPH_PLATE / 2, WPH_PLATE_T, align=_BASE), -WPH_SEAT - WPH_PLATE_T)
    plate.label = "glass"
    ring = _ring(SM1_MINOR - 2 * RING_FIT, WPH_RING_ID, RING_T, -WPH_SEAT - WPH_PLATE_T - RING_T)
    ring.label = "retaining_ring"
    return bd.Compound(children=[look(housing, "anodized_black"), look(plate, "glass"),
                                 look(ring, "anodized_black")], label="waveplate")


def polarizer():
    """An LPVISE-class polarizer in the rotation mount's frame (its front face on x = 0): the glass on the mount's
    seat, the dark film inside it between its two windows, the retaining ring in front of it. Anchor ``optic``: the
    mount's front face, where the polarizer's mount meets the beam point."""

    front = RSP1_SEAT - POL_T
    glass = _along_x(bd.Cylinder(POL_DIA / 2, POL_T, align=_BASE), front)
    glass.label = "glass"
    film = _along_x(bd.Cylinder(POL_DIA / 2 - FILM_INSET, FILM_T, align=_BASE), front + (POL_T - FILM_T) / 2)
    film.label = "film"
    ring = _ring(SM1_MINOR - 2 * RING_FIT, RSP1_CA, RING_T, front - RING_T)
    ring.label = "retaining_ring"
    return bd.Compound(children=[look(glass, "glass"), look(film, "plastic_black"), look(ring, "anodized_black")],
                       label="polarizer")


def filter_plate(light=False):
    """An FMP-class fixed mount for a 1 in optic as its drawing shows it, its front face on x = 0: the plate (the ring
    round the optic, its sides up to a flat top and down to a flat foot, the edges chamfered), the seat behind the
    front and the lip of the clear aperture behind it, the nylon-tipped setscrew in the top, the tapped hole in the
    foot. ``light``: the outline, the seat, the lip and the setscrew's hole with flat faces, no chamfer and no tap,
    for the vector export's light mesh."""

    body = bd.extrude(_teardrop(FMP_W, FMP_C, FMP_FLAT, (FMP_HEIGHT, FMP_FLAT)), amount=FMP_T)
    if not light:
        outer = [e for e in body.edges() if abs(e.center().X - FMP_T / 2) > FMP_T / 2 - 1e-6]
        body = bd.chamfer(outer, FMP_CHAMFER)
    body -= _along_x(_hole(FMP_SEAT + BORE_CLEARANCE, FMP_DEPTH, light), 0.0, 0.0, FMP_C)
    body -= _along_x(_hole(FMP_CA, FMP_T, light), 0.0, 0.0, FMP_C)
    seat_top = FMP_C + (FMP_SEAT + BORE_CLEARANCE) / 2
    body -= bd.Pos(FMP_SCREW_X, 0, seat_top) * _hole(FMP_SETSCREW + BORE_CLEARANCE, FMP_HEIGHT - seat_top, light)
    if not light:
        body -= bd.Pos(FMP_T / 2, 0, 0) * bd.Cylinder(M4_MINOR / 2, FMP_TAP_DEPTH, align=_BASE)
    body.label = "body"
    screw = bd.Pos(FMP_SCREW_X, 0, FMP_HEIGHT - 0.3) * bd.Rot(180, 0, 0) * socket_screw(
        FMP_SETSCREW, FMP_HEIGHT - seat_top - 0.3, name="setscrew", finish="steel")
    return bd.Compound(children=[look(body, "anodized_black"), screw], label="mount")


def filter_glass(light=False):
    """An FELH-class mounted filter, its front face on x = 0: the black ring and the glass in its clear aperture, the
    glass's front coated, so it reads tinted. The drawing gives the ring only: the glass fills its depth. Anchor
    ``optic``: the ring's middle. ``light``: the ring's bore with flat faces, round the glass."""

    ring = _along_x(bd.Cylinder(FELH_OD / 2, FELH_T, align=_BASE) - _hole(FELH_CA, FELH_T, light), 0.0)
    ring.label = "ring"
    glass = _along_x(bd.Cylinder((FELH_CA - BORE_CLEARANCE) / 2, FELH_T, align=_BASE), 0.0)
    glass.label = "glass"
    look(glass, "glass")
    paint_look(glass, [f for f in glass.faces() if f.bounding_box().max.X <= 1e-6], "coating_dielectric")
    return bd.Compound(children=[look(ring, "anodized_black"), glass], label="filter")


def nd_glass():
    """An NE-class absorptive ND filter, its front face on x = 0: a plain disc of dark glass. Anchor ``optic``: its
    middle."""

    disc = _along_x(bd.Cylinder(NE_DIA / 2, NE_T, align=_BASE), 0.0)
    disc.label = "glass"
    return bd.Compound(children=[look(disc, "glass_dark")], label="nd_filter")


def iris_on_post(light=False):
    """An ID25-class iris on its own post, its front face on x = 0: the ring round the widest opening, its front plate
    stepped in with the heads of its screws on a circle, flat at the bottom where the post screws in; the lever pin
    out of its top. The part draws its own blades, closed down to its opening. The light twin keeps the ring and the
    pin."""

    ring = _along_x(bd.Cylinder(ID25_OD / 2, ID25_T, align=_BASE), 0.0, 0.0, ID25_C)
    cutters = [_along_x(_hole(ID25_OPEN, ID25_T, light), 0.0, 0.0, ID25_C),
               bd.Box(2 * ID25_OD, 2 * ID25_OD, ID25_OD, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))]
    if not light:
        cutters.append(_along_x(bd.Cylinder(ID25_PLATE / 2, ID25_STEP, align=_BASE), 0.0, 0.0, ID25_C))
        cutters += [_along_x(bd.Cylinder(ID25_HOLE / 2, ID25_HOLE_DEPTH, align=_BASE), ID25_STEP,
                             ID25_HOLE_R * math.sin(2 * math.pi * k / ID25_HOLES),
                             ID25_C + ID25_HOLE_R * math.cos(2 * math.pi * k / ID25_HOLES)) for k in range(ID25_HOLES)]
        cutters.append(bd.Pos(ID25_T / 2, 0, 0) * bd.Cylinder(M4_MINOR / 2, TAP_DEPTH, align=_BASE))
    ring = ring.cut(*cutters)
    ring.label = "ring"
    rim = ID25_C + ID25_OD / 2 - ID25_PIN                # the pin starts inside the rim
    lever = bd.Pos(ID25_T / 2, 0, rim) * bd.Cylinder(ID25_PIN / 2, ID25_C + ID25_LEVER_TOP - rim, align=_BASE)
    lever.label = "lever"
    return bd.Compound(children=[look(ring, "anodized_black"), look(lever, "steel")], label="iris")


@model
def iris_post():
    return iris_on_post()


@model
def iris_post_light():
    return iris_on_post(light=True)


@model
def filter_mount_1in():
    return filter_plate()


@model
def filter_mount_1in_light():
    return filter_plate(light=True)


@model
def glass_filter_1in():
    return filter_glass()


@model
def glass_filter_1in_light():
    return filter_glass(light=True)


@model
def glass_nd_1in():
    return nd_glass()


@model
def rotation_mount_1in():
    return rotation_mount()


@model
def rotation_mount_1in_light():
    return rotation_mount(light=True)


@model
def glass_waveplate_1in():
    return waveplate()


@model
def glass_polarizer_1in():
    return polarizer()


@model
def cage_cube_30mm():
    return cage_cube(CCM1_SIDE, CCM1_C, CCM1_CAGE, SM1_MINOR, CUBE_1IN, (CCM1_PIN, CCM1_PIN_SPAN))


@model
def cage_cube_30mm_light():
    return cage_cube(CCM1_SIDE, CCM1_C, CCM1_CAGE, SM1_MINOR, CUBE_1IN, light=True)


@model
def cage_cube_16mm():
    return cage_cube(CCM5_SIDE, CCM5_C, CCM5_CAGE, SM05_MINOR, CUBE_20MM)


@model
def cage_cube_16mm_light():
    return cage_cube(CCM5_SIDE, CCM5_C, CCM5_CAGE, SM05_MINOR, CUBE_20MM, light=True)


@model
def mount_km05_light():
    return kinematic(KM05_W, KM05_C, KM05_BODY, KM05_INSET, KM05_FRONT, KM05_GAP, KM05_STACK, KM05_DEPTH,
                     KM05_DEPTH - KM05_STACK, KM05_BORE, KM05_BORE_DEPTH, KM05_CA, KM05_SCREW, KM05_POST_X,
                     N8_32_MINOR, back="frame", slots=False, knob=False, light=True)


@model
def mount_km100_light():
    return kinematic(KM100_W, KM100_C, KM100_BODY, KM100_INSET, KM100_FRONT, PLATE_GAP, KM100_STACK, KM100_DEPTH,
                     KM100_REACH, KM100_BORE, KM100_BORE_DEPTH, KM100_CA, ADJ_SCREW, KM100_POST_X, M4_MINOR, back="L",
                     light=True)


@model
def mount_km200_light():
    return kinematic(KM200_W, KM200_C, KM200_BODY, KM200_INSET, KM200_FRONT, KM200_GAP, KM200_STACK, KM200_DEPTH,
                     KM200_REACH, KM200_BORE, KM200_BORE_DEPTH, KM200_CA, ADJ_SCREW, KM200_POST_X, M4_MINOR,
                     light=True)


@model
def mount_km05():
    return kinematic(KM05_W, KM05_C, KM05_BODY, KM05_INSET, KM05_FRONT, KM05_GAP, KM05_STACK, KM05_DEPTH,
                     KM05_DEPTH - KM05_STACK, KM05_BORE, KM05_BORE_DEPTH, KM05_CA, KM05_SCREW, KM05_POST_X,
                     N8_32_MINOR, back="frame", slots=False, knob=False)


@model
def mount_km100():
    return kinematic(KM100_W, KM100_C, KM100_BODY, KM100_INSET, KM100_FRONT, PLATE_GAP, KM100_STACK, KM100_DEPTH,
                     KM100_REACH, KM100_BORE, KM100_BORE_DEPTH, KM100_CA, ADJ_SCREW, KM100_POST_X, M4_MINOR, back="L")


@model
def mount_km200():
    return kinematic(KM200_W, KM200_C, KM200_BODY, KM200_INSET, KM200_FRONT, KM200_GAP, KM200_STACK, KM200_DEPTH,
                     KM200_REACH, KM200_BORE, KM200_BORE_DEPTH, KM200_CA, ADJ_SCREW, KM200_POST_X, M4_MINOR)


@model
def mount_lmr05():
    od, height, centre, thick, _, clear, tap = LMR05
    return lens_ring(od, centre, thick, SM05_MINOR, clear, LMR1_LIP, tap, LMR05_FLAT)


@model
def mount_lmr1():
    return lens_ring(LMR1_OD, LMR1_C, LMR1_T, SM1_MINOR, LMR1_CA, LMR1_LIP, LMR1_TAP, LMR1_FLAT)


def lmr1_rms():
    """An LMR1-class lens mount with an SM1A3-class RMS adapter in its thread in place of the retaining ring: the
    adapter's back face flush with the mount's back, where an RMS objective's shoulder seats; its two spanner slots
    across that face, top and bottom."""

    mount = lens_ring(LMR1_OD, LMR1_C, LMR1_T, SM1_MINOR, LMR1_CA, LMR1_LIP, LMR1_TAP, LMR1_FLAT, ring=False)
    outer, inner = SM1_MINOR / 2 - RING_FIT, (RMS_THREAD + BORE_CLEARANCE) / 2
    adapter = bd.Cylinder(outer, SM1A3_T, align=_BASE) - bd.Cylinder(inner, SM1A3_T, align=_BASE)
    for side in (1, -1):                                  # each slot a little past both walls: no sliver left
        adapter -= bd.Pos(side * (outer + inner) / 2, 0, SM1A3_T - SPANNER_D / 2) * \
            bd.Box(outer - inner + 1.0, SPANNER_W, SPANNER_D)
    adapter = _along_x(adapter, LMR1_T - SM1A3_T, 0.0, LMR1_C)
    adapter.label = "adapter"
    return bd.Compound(children=[*mount.children, look(adapter, "anodized_black")], label="mount")


@model
def mount_lmr1_rms():
    return lmr1_rms()


def lmr1_w26():
    """An LMR1-class lens mount with an SM1A27-class W26 adapter in place of its retaining ring: the adapter's SM1
    stub in the mount's thread, flush with the mount's back; its knurled flange outside that face, the W26 thread
    (M26 x 0.706) in the flange. A W26 objective's back face seats on the flange's outer face."""

    mount = lens_ring(LMR1_OD, LMR1_C, LMR1_T, SM1_MINOR, LMR1_CA, LMR1_LIP, LMR1_TAP, LMR1_FLAT, ring=False)
    length = SM1A27_STUB + SM1A27_FLANGE
    adapter = bd.Cylinder(SM1_MINOR / 2 - RING_FIT, SM1A27_STUB, align=_BASE)
    adapter += bd.Pos(0, 0, SM1A27_STUB) * bd.Cylinder(SM1A27_OD / 2, SM1A27_FLANGE, align=_BASE)
    adapter -= bd.Cylinder(SM1A27_CA / 2, length, align=_BASE)
    adapter -= bd.Pos(0, 0, length - SM1A27_DEPTH) * bd.Cylinder((W26_THREAD + BORE_CLEARANCE) / 2, SM1A27_DEPTH,
                                                                  align=_BASE)
    adapter = _along_x(adapter, LMR1_T - SM1A27_STUB, 0.0, LMR1_C)
    adapter.label = "adapter"
    return bd.Compound(children=[*mount.children, look(adapter, "anodized_black")], label="mount")


@model
def mount_lmr1_w26():
    return lmr1_w26()


@model
def mount_lmr2():
    od, centre, thick, lip_bore, _, tap = LMR2
    return lens_ring(od, centre, thick, SM2_MINOR, lip_bore, LMR1_LIP, tap, LMR2_FLAT)


def tube_clamp():
    """An SM1TC-class clamp for an SM1 lens tube, ``SM1TC_T`` thick along +x from x = 0: the teardrop ring round the
    tube on its flat foot, split at the axis on its +y side where the arm closes, the hinge pin on its -y side. The
    cap screw that holds it to its post sits inside, under the tube."""

    body = bd.extrude(_teardrop(SM1TC_OD, SM1TC_C, SM1TC_FOOT), amount=SM1TC_T)
    bore = (TUBE_OD + BORE_CLEARANCE) / 2
    body -= _along_x(bd.Cylinder(bore, SM1TC_T, align=_BASE), 0.0, 0.0, SM1TC_C)
    wall = SM1TC_OD / 2 - bore
    body -= bd.Pos(SM1TC_T / 2, bore + wall / 2, SM1TC_C) * bd.Box(SM1TC_T + 1.0, wall + 1.0, SM1TC_SPLIT)
    body.label = "body"
    pin = _along_x(bd.Cylinder(SM1TC_PIN / 2, SM1TC_T + SM1TC_PIN / 2, align=_BASE), -SM1TC_PIN / 4,
                   -(bore + wall / 2), SM1TC_C)
    pin.label = "hinge_pin"
    return bd.Compound(children=[look(body, "anodized_black"), look(pin, "steel")], label="clamp")


@model
def tube_sm1l05():
    return tube(SM1L05_DEPTH)


@model
def tube_sm1l10():
    return tube()


@model
def tube_sm1l20():
    return tube(SM1L20_DEPTH)


@model
def tube_sm1l30():
    return tube(SM1L30_DEPTH)


@model
def clamp_sm1tc():
    return tube_clamp()


@model
def iris_sm1d12d():
    return iris()


def _mount(fn, title, cls, centre, post_x, sources, optic_x=0.0, light=None, fine=None):
    """A mount's anchors: ``optic`` on the optic's axis at ``optic_x`` (a mirror's face sits on the front face; a
    lens sits in the middle of its ring), ``post_top`` at the tapped hole underneath. ``light``: its light twin;
    ``fine``: its mesh setting, when the default is too dense."""

    return Spec(model=fn, title=title, cls=cls, sources=sources, light=light, fine=fine,
                anchors={"optic": Frame((optic_x, 0.0, centre)), "post_top": Frame((post_x, 0.0, 0.0))})


KM = ["km-knob", "km-plates", "km-shape", "km-setscrew", "km-adjuster-thread", "m4-minor", "n8-32-minor"]
cage_mesh = {"angle": 10}          # its many small holes: the default mesh is over the budget
CAGE_CUBE = ["n4-40-minor", "cage-hole-depth", "ccm-chamfer", "bore-clearance", "m4-minor", "post-top-depth"]
MODELS = {
    "mount_km05": _mount(mount_km05, "Kinematic mirror mount, 1/2 in", "KM05-class", KM05_C, KM05_POST_X,
                         ["km05", "km05-bore", "km05-depth", "km05-adjusters", "km05-plates", "km05-adjuster", "km-post-hole-x", *KM],
                         light=mount_km05_light),
    "mount_km100": _mount(mount_km100, "Kinematic mirror mount, 1 in", "KM100-class", KM100_C, KM100_POST_X,
                          ["km100-outline", "km100-centre", "km100-depth", "km100-bore", "km100-adjusters",
                           "km100-post-hole", "km100-plates", *KM], light=mount_km100_light),
    "mount_km200": _mount(mount_km200, "Kinematic mirror mount, 2 in", "KM200-class", KM200_C,
                          KM200_POST_X,
                          ["km200", "km200-bore", "km200-depth", "km200-bore-depth", "km200-adjusters",
                           "km200-plates", "km200-body", "km-post-hole-x", *KM], light=mount_km200_light),
    "mount_lmr05": _mount(mount_lmr05, "Lens mount, 1/2 in", "LMR05-class", LMR05[2], LMR05[6],
                          ["lmr05", "lmr-flat", "n8-32-minor"], optic_x=LMR05[3] / 2),
    "mount_lmr1": _mount(mount_lmr1, "Lens mount, 1 in", "LMR1-class", LMR1_C, LMR1_TAP,
                         ["lmr1-body", "lmr1-bore", "lmr1-tap", "lmr1-flat", "n8-32-minor"], optic_x=LMR1_T / 2),
    "mount_lmr1_rms": _mount(mount_lmr1_rms, "Lens mount, 1 in, with an RMS objective adapter",
                             "LMR1-class + SM1A3-class", LMR1_C, LMR1_TAP,
                             ["lmr1-body", "lmr1-bore", "lmr1-tap", "lmr1-flat", "n8-32-minor", "sm1a3", "rms10x",
                              "sm1-minor", "sm-retaining-ring", "bore-clearance"], optic_x=LMR1_T),
    "mount_lmr1_w26": _mount(mount_lmr1_w26, "Lens mount, 1 in, with a W26 objective adapter",
                             "LMR1-class + SM1A27-class", LMR1_C, LMR1_TAP,
                             ["lmr1-body", "lmr1-bore", "lmr1-tap", "lmr1-flat", "n8-32-minor", "sm1a27", "my10x",
                              "sm1-minor", "sm-retaining-ring", "bore-clearance"],
                             optic_x=LMR1_T + SM1A27_FLANGE),
    "mount_lmr2": _mount(mount_lmr2, "Lens mount, 2 in", "LMR2-class", LMR2[1], LMR2[5],
                         ["lmr2", "lmr-flat", "n8-32-minor"], optic_x=LMR2[2] / 2),
    **{key: Spec(model=fn, title=f"SM1 lens tube, {title} deep", cls=f"{key[5:].upper()}-class",
                 anchors={"optic": Frame((depth / 2, 0.0, 0.0))},
                 sources=["sm1l10", "sm1-thread", "sm1-minor", *(["sm1l-series"] if depth != TUBE_DEPTH else [])])
       for key, fn, title, depth in (("tube_sm1l05", tube_sm1l05, "1/2 in", SM1L05_DEPTH),
                                     ("tube_sm1l10", tube_sm1l10, "1 in", TUBE_DEPTH),
                                     ("tube_sm1l20", tube_sm1l20, "2 in", SM1L20_DEPTH),
                                     ("tube_sm1l30", tube_sm1l30, "3 in", SM1L30_DEPTH))},
    "clamp_sm1tc": _mount(clamp_sm1tc, "Clamp for an SM1 lens tube", "SM1TC-class", SM1TC_C, SM1TC_T / 2,
                          ["sm1tc", "sm1tc-details", "sm1l10", "bore-clearance"], optic_x=SM1TC_T / 2),
    "iris_sm1d12d": Spec(model=iris_sm1d12d, title="SM1 iris, 12 mm", cls="SM1D12D-class",
                         anchors={"optic": Frame((IRIS_T / 2, 0.0, 0.0))},
                         sources=["sm1d12d", "sm1-thread"]),
    "cage_cube_30mm": _mount(cage_cube_30mm, "Cage cube for a 1 in beam splitter cube, 30 mm cage", "CCM1-class",
                             CCM1_C, 0.0, ["ccm1", "ccm1-cage", "cube-1in", "sm1-minor", *CAGE_CUBE],
                             light=cage_cube_30mm_light, fine=cage_mesh),
    "rotation_mount_1in": _mount(rotation_mount_1in, "Rotation mount for 1 in optics", "RSP1-class", RSP1_C,
                                 RSP1_DEPTH - RSP1_BASE,
                                 ["rsp1", "rsp1-bore", "rsp1-dial", "rsp1-scale", "rsp1-lock", "sm1-minor", "m4-minor",
                                  "bore-clearance"], light=rotation_mount_1in_light),
    "glass_waveplate_1in": Spec(model=glass_waveplate_1in, title="Mounted wave plate, Ø25.4 mm", cls="WPH10M-class",
                                anchors={"optic": Frame((0.0, 0.0, 0.0))},
                                sources=["wph10m", "wph10m-plate", "sm1-thread", "sm1-minor", "sm-retaining-ring"]),
    "glass_polarizer_1in": Spec(model=glass_polarizer_1in, title="Linear polarizer, Ø25.4 mm", cls="LPVISE100-class",
                                anchors={"optic": Frame((0.0, 0.0, 0.0))},
                                sources=["lpvise100", "rsp1-bore", "sm1-minor", "sm-retaining-ring"]),
    "iris_post": _mount(iris_post, "Iris on its post, 25 mm widest opening", "ID25-class", ID25_C, ID25_T / 2,
                        ["id25", "id25-details", "m4-minor", "post-top-depth"], optic_x=ID25_T / 2,
                        light=iris_post_light),
    "filter_mount_1in": _mount(filter_mount_1in, "Fixed mount for 1 in filters", "FMP1-class", FMP_C, FMP_T / 2,
                               ["fmp1", "fmp1-details", "m4-minor", "bore-clearance"],
                               optic_x=FMP_T / 2, light=filter_mount_1in_light),
    "glass_filter_1in": Spec(model=glass_filter_1in, title="Filter, mounted, Ø25 mm", cls="FELH0500-class",
                             anchors={"optic": Frame((FELH_T / 2, 0.0, 0.0))},
                             sources=["felh0500", "bore-clearance"], light=glass_filter_1in_light),
    "glass_nd_1in": Spec(model=glass_nd_1in, title="Absorptive ND filter, Ø25 mm", cls="NE10B-class",
                         anchors={"optic": Frame((NE_T / 2, 0.0, 0.0))}, sources=["ne10b"]),
    "cage_cube_16mm": _mount(cage_cube_16mm, "Cage cube for a 20 mm beam splitter cube, 16 mm cage", "CCM5-class",
                             CCM5_C, 0.0, ["ccm5", "cube-20mm", "sm05-minor", *CAGE_CUBE],
                             light=cage_cube_16mm_light, fine=cage_mesh),
}


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
