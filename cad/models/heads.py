"""Light sources on posts: a CPS-class diode laser module in its SM1 adapter, held in an LMR1-class ring.

The frame: the beam leaves along +x, z is up, the holder's bottom is on z = 0. Anchor ``optic`` is the centre of the
output window; ``post_top`` is the tapped hole a post screws into.
"""

import build123d as bd
from cad import model

from _common import Frame, Spec
from _details import along_x as _along_x, socket_screw
from _looks import look
from mounts import BORE_CLEARANCE, LMR1_C, LMR1_CA, LMR1_FLAT, LMR1_LIP, LMR1_OD, LMR1_T, LMR1_TAP, SM1_MAJOR, \
    SM1_MINOR, _hole, _teardrop, lens_ring

_BASE = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

CPS_OD, CPS_LENGTH, CPS_HOUSING, CPS_CA, CPS_CAP_OD = 11.0, 72.8, 35.5, 4.8, 10.6     # src: cps532
CPS_CAP_T, CPS_SEAM, CPS_WINDOW = 1.5, 0.3, 0.5                                    # src: cps532-details
CPS_RELIEF_OD, CPS_RELIEF_LEN, CPS_CABLE_OD, CPS_CABLE_RUN, CPS_BEND = 5.0, 8.0, 3.0, 6.0, 8.0   # src: cps532-cable
AD11F_BODY_OD, AD11F_LENGTH, AD11F_BODY = 17.8, 15.0, 9.9                         # src: ad11f
AD11F_SPANNER, AD11F_SPANNER_SPAN, AD11F_SCREW_AT = 1.2, 20.3, (2.8, 6.9)          # src: ad11f
AD11F_SPANNER_DEPTH, AD11F_SCREW = 1.0, 3.0                                        # src: ad11f-details


def _rod(dia: float, x0: float, x1: float):
    """A round rod on the optic's axis from ``x0`` to ``x1``."""

    return _along_x(bd.Cylinder(dia / 2, x1 - x0, align=_BASE), x0, 0.0, LMR1_C)


def cps_module(light=False):
    """A CPS-class diode laser module, its window's face at x = 0: the front cap with the window in its clear
    aperture, the laser housing and the PCB cover (a seam between them), the strain relief and the cable that bends
    down behind it; the SM1 adapter round its front, threaded into the ring holder whose lip faces the beam. The light
    twin leaves out the seam, the adapter's spanner bores, the holes of its set screws, the cable's bend and the
    holder's chamfers, lip and tap."""

    back = -CPS_LENGTH
    body = _rod(CPS_CAP_OD, -CPS_CAP_T, CPS_WINDOW) + _rod(CPS_OD, -CPS_HOUSING, -CPS_CAP_T)
    if light:
        body += _rod(CPS_OD, back, -CPS_HOUSING)
    else:
        body += _rod(CPS_OD, back, -CPS_HOUSING - CPS_SEAM) + _rod(CPS_OD - 2 * CPS_SEAM, -CPS_HOUSING - CPS_SEAM,
                                                                    -CPS_HOUSING)
    body -= _rod(CPS_CA, -CPS_CAP_T, CPS_WINDOW)
    body.label = "body"
    window = _rod(CPS_CA, -CPS_CAP_T, 0.0)
    window.label = "window"
    relief = _rod(CPS_RELIEF_OD, back - CPS_RELIEF_LEN, back)
    start = back - CPS_RELIEF_LEN
    drop = start - CPS_CABLE_RUN - CPS_BEND              # where the cable runs down to the foot
    if light:                                           # straight back, then straight down
        cable = _rod(CPS_CABLE_OD, drop - CPS_CABLE_OD / 2, start) + bd.Pos(drop, 0, 0) * bd.Cylinder(
            CPS_CABLE_OD / 2, LMR1_C, align=_BASE)
    else:                                               # straight back, a quarter bend, then down to the foot
        with bd.BuildPart() as swept:
            with bd.BuildLine() as path:
                run = bd.Line((start, 0, LMR1_C), (start - CPS_CABLE_RUN, 0, LMR1_C))
                bend = bd.TangentArc(run @ 1, (drop, 0, LMR1_C - CPS_BEND), tangent=run % 1)
                bd.Line(bend @ 1, (drop, 0, 0.0))
            with bd.BuildSketch(bd.Plane(origin=(start, 0, LMR1_C), z_dir=(-1, 0, 0))):
                bd.Circle(CPS_CABLE_OD / 2)
            bd.sweep(path=path.wire())
        cable = swept.part
    cable += relief
    cable.label = "cable"

    adapter = _rod(SM1_MAJOR, -(AD11F_LENGTH - AD11F_BODY), 0.0) + _rod(AD11F_BODY_OD, -AD11F_LENGTH,
                                                                         -(AD11F_LENGTH - AD11F_BODY))
    adapter -= _rod(CPS_OD + BORE_CLEARANCE, -AD11F_LENGTH, 0.0)
    top = LMR1_C + AD11F_BODY_OD / 2
    if not light:
        for y in (-AD11F_SPANNER_SPAN / 2, AD11F_SPANNER_SPAN / 2):
            adapter -= _along_x(bd.Cylinder(AD11F_SPANNER / 2, AD11F_SPANNER_DEPTH, align=_BASE),
                                -AD11F_SPANNER_DEPTH, y, LMR1_C)
        for at in AD11F_SCREW_AT:                        # the two set screws that grip the module sit in holes
            adapter -= bd.Pos(-AD11F_LENGTH + at, 0, top - AD11F_SCREW) * bd.Cylinder(
                (AD11F_SCREW + BORE_CLEARANCE) / 2, AD11F_SCREW, align=_BASE)
    adapter.label = "adapter"
    screws = [bd.Pos(-AD11F_LENGTH + at, 0, top) * bd.Rot(180, 0, 0) * socket_screw(AD11F_SCREW, AD11F_SCREW,
                                                                                     name="screw")
              for at in AD11F_SCREW_AT]

    if light:
        ring = bd.extrude(_teardrop(LMR1_OD, LMR1_C, LMR1_FLAT), amount=LMR1_T) - _along_x(
            _hole(SM1_MINOR, LMR1_T, light), 0.0, 0.0, LMR1_C)
    else:
        ring = lens_ring(LMR1_OD, LMR1_C, LMR1_T, SM1_MINOR, LMR1_CA, LMR1_LIP, LMR1_TAP, LMR1_FLAT).children[0]
    holder = bd.Pos(LMR1_LIP, 0, 0) * bd.Rot(0, 0, 180) * ring      # its lip toward the beam, the adapter behind
    holder.label = "holder"
    return bd.Compound(children=[look(body, "anodized_black"), look(window, "glass"), look(cable, "rubber"),
                                 look(adapter, "anodized_black"), *screws, look(holder, "anodized_black")],
                       label="laser")


@model
def laser_module():
    return cps_module()


@model
def laser_module_light():
    return cps_module(light=True)


MODELS = {
    "laser_module": Spec(model=laser_module, title="Diode laser module, Ø11 mm, in a ring holder",
                         cls="CPS532-class", anchors={"optic": Frame((0.0, 0.0, LMR1_C)),
                                                      "post_top": Frame((LMR1_LIP - LMR1_TAP, 0.0, 0.0))},
                         sources=["cps532", "cps532-details", "cps532-cable", "ad11f", "ad11f-details", "lmr1-body",
                                  "lmr1-bore", "lmr1-tap", "lmr1-flat", "sm1-thread", "sm1-minor", "bore-clearance"],
                         light=laser_module_light, fine={"angle": 10}),
}


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
