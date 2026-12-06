"""Sources and detectors on posts: a CPS-class diode laser module in its SM1 adapter, held in an LMR1-class ring, a
DET-class photodiode housing, and an FC-class fibre collimator in its adapter for a KM100-class mount.

The frame: the beam runs along +x, z is up, the bottom is on z = 0. Anchor ``optic`` is the centre of the laser's
output window or of the detector's active area; ``post_top`` is the tapped hole a post screws into.
"""

import math

import build123d as bd
from cad import model

from _common import Frame, Spec
from _details import _rod as _prism, along_x as _along_x, socket_screw
from _looks import look
from glass import _optic as glass_optic
from mounts import BORE_CLEARANCE, KM100_BORE_DEPTH, LMR1_C, LMR1_CA, LMR1_FLAT, LMR1_LIP, LMR1_OD, LMR1_T, LMR1_TAP, M4_MINOR, \
    SM05_MINOR, SM1_MAJOR, SM1_MINOR, _hole, lens_ring

_BASE = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

CPS_OD, CPS_LENGTH, CPS_HOUSING, CPS_CA, CPS_CAP_OD = 11.0, 72.8, 35.5, 4.8, 10.6     # src: cps532
CPS_CAP_T, CPS_SEAM, CPS_WINDOW = 1.5, 0.3, 0.5                                    # src: cps532-details
CPS_RELIEF_OD, CPS_RELIEF_LEN, CPS_CABLE_OD, CPS_CABLE_RUN, CPS_BEND = 5.0, 8.0, 3.0, 6.0, 8.0   # src: cps532-cable
AD11F_BODY_OD, AD11F_LENGTH, AD11F_BODY = 17.8, 15.0, 9.9                         # src: ad11f
AD11F_SPANNER, AD11F_SPANNER_SPAN, AD11F_SCREW_AT = 1.2, 20.3, (2.8, 6.9)          # src: ad11f
AD11F_SPANNER_DEPTH, AD11F_SCREW = 1.0, 3.0                                        # src: ad11f-details
DET_W, DET_H, DET_D, DET_C, DET_BOSS, DET_TAP_X, DET_TAP_DEPTH = 49.8, 59.3, 20.3, 25.0, 2.2, 10.7, 6.0   # src: det10a2
DET_ACTIVE, DET_BNC_TOP = 1.0, 70.9                                               # src: det10a2
DET_CORNER, DET_BNC_Y, DET_CAP_Y, DET_CAP, DET_CAP_TOP = 4.0, 7.3, -8.4, 14.0, 67.0     # src: det10a2-details
DET_CAN, DET_CAN_T, DET_WINDOW = 8.1, 0.5, 3.0                                    # src: to5-can
BNC_BARREL, BNC_BORE, BNC_NUT, BNC_NUT_T, BNC_STUD = 9.6, 6.0, 12.0, 2.0, 1.5      # src: bnc-jack
FC_OD, FC_HOUSING, FC_LENGTH, FC_LENS = 11.0, 15.6, 20.2, 7.2                     # src: f220fc
FC_LENS_SET, FC_LENS_T, FC_LENS_R, FC_GROOVE_AT, FC_GROOVE_W, FC_GROOVE_D = 0.1, 5.0, 8.2, 2.75, 0.6, 0.5  # src: f220fc-details
FC_THREAD, FC_MOUTH, FC_MOUTH_DEPTH, FC_FERRULE, FC_FERRULE_DEPTH = 8.0, 6.0, 3.4, 2.5, 7.0   # src: fc-receptacle
FC_KEY, FC_KEY_DEPTH = 2.0, 2.8                                                    # src: fc-receptacle
AD11NT_OD, AD11NT_LENGTH, AD11NT_BORE, AD11NT_SCREW_AT = 25.4, 12.2, 11.1, (3.5, 8.7)   # src: ad11nt
AD11NT_SCREW = 3.51                                                                # src: ad11nt


def _rod(dia: float, x0: float, x1: float):
    """A round rod on the optic's axis from ``x0`` to ``x1``."""

    return _along_x(bd.Cylinder(dia / 2, x1 - x0, align=_BASE), x0, 0.0, LMR1_C)


def cps_module(light=False):
    """A CPS-class diode laser module, its window's face at x = 0: the front cap with the window in its clear
    aperture, the laser housing and the PCB cover (a seam between them), the strain relief and the cable that bends
    down behind it; the SM1 adapter round its front, threaded into the ring holder whose lip faces the beam. The light
    twin leaves out the seam, the adapter's spanner bores, the holes of its set screws and the holder's chamfers and
    tap; it keeps every outline, as the vector export draws it."""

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
    with bd.BuildPart() as swept:                        # straight back, a quarter bend, then down to the foot
        with bd.BuildLine() as path:
            run = bd.Line((start, 0, LMR1_C), (start - CPS_CABLE_RUN, 0, LMR1_C))
            bend = bd.TangentArc(run @ 1, (drop, 0, LMR1_C - CPS_BEND), tangent=run % 1)
            bd.Line(bend @ 1, (drop, 0, 0.0))
        with bd.BuildSketch(bd.Plane(origin=(start, 0, LMR1_C), z_dir=(-1, 0, 0))):
            if light:                                    # eight flats on the circle: the outline, light
                bd.RegularPolygon(CPS_CABLE_OD / 2 / math.cos(math.pi / 8), 8)
            else:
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

    ring = lens_ring(LMR1_OD, LMR1_C, LMR1_T, SM1_MINOR, LMR1_CA, LMR1_LIP, LMR1_TAP, LMR1_FLAT, light).children[0]
    holder = bd.Pos(LMR1_LIP, 0, 0) * bd.Rot(0, 0, 180) * ring      # its lip toward the beam, the adapter behind
    holder.label = "holder"
    return bd.Compound(children=[look(body, "anodized_black"), look(window, "glass"), look(cable, "rubber"),
                                 look(adapter, "anodized_black"), *screws, look(holder, "anodized_black")],
                       label="laser")


def det_housing(light=False):
    """A DET-class photodiode housing, its front face on x = 0: the box with rounded edges, the SM1 boss on its
    front with the SM05 bore, the detector can at the bottom of the bore (its window, the active area flush with the
    housing's front), the BNC output and the battery cap on top, the post tap underneath. The light twin leaves out
    the tap and the BNC's bore and studs."""

    body = bd.fillet(bd.Box(DET_D, DET_W, DET_H, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
                     .edges().filter_by(bd.Axis.X), DET_CORNER)
    body += _along_x(bd.Cylinder(SM1_MAJOR / 2, DET_BOSS, align=_BASE), -DET_BOSS, 0.0, DET_C)
    body -= _along_x(_hole(SM05_MINOR, DET_BOSS, light), -DET_BOSS, 0.0, DET_C)
    body -= _along_x(bd.Cylinder((DET_CAN + BORE_CLEARANCE) / 2, DET_CAN_T, align=_BASE), 0.0, 0.0, DET_C)
    if not light:
        body -= bd.Pos(DET_TAP_X, 0, 0) * bd.Cylinder(M4_MINOR / 2, DET_TAP_DEPTH, align=_BASE)
    body.label = "housing"
    can = _along_x(bd.Cylinder(DET_CAN / 2, DET_CAN_T, align=_BASE) - bd.Cylinder(DET_WINDOW / 2, DET_CAN_T,
                                                                               align=_BASE), 0.0, 0.0, DET_C)
    can.label = "can"
    window = _along_x(bd.Cylinder((DET_WINDOW - BORE_CLEARANCE) / 2, DET_CAN_T / 2, align=_BASE), 0.0, 0.0, DET_C)
    window.label = "window"
    active = bd.Pos(DET_CAN_T * 0.75, 0, DET_C) * bd.Box(DET_CAN_T / 5, DET_ACTIVE, DET_ACTIVE)
    active.label = "active_area"
    mid = DET_D / 2
    nut = bd.Pos(mid, DET_BNC_Y, DET_H) * bd.extrude(bd.RegularPolygon(BNC_NUT / 3 ** 0.5, 6), amount=BNC_NUT_T)
    bnc = nut + bd.Pos(mid, DET_BNC_Y, DET_H) * bd.Cylinder(BNC_BARREL / 2, DET_BNC_TOP - DET_H, align=_BASE)
    if not light:
        bnc -= bd.Pos(mid, DET_BNC_Y, DET_BNC_TOP - BNC_BARREL) * bd.Cylinder(BNC_BORE / 2, BNC_BARREL, align=_BASE)
        for side in (-1, 1):                            # the bayonet studs, one each side
            bnc += bd.Pos(mid, DET_BNC_Y + side * BNC_BARREL / 2, DET_BNC_TOP - 2 * BNC_STUD) * bd.Rot(90, 0, 0) \
                * bd.Cylinder(BNC_STUD / 2, BNC_STUD * 2)
    bnc.label = "bnc"
    cap = bd.Pos(mid, DET_CAP_Y, DET_H) * bd.Cylinder(DET_CAP / 2, DET_CAP_TOP - DET_H, align=_BASE)
    cap.label = "battery_cap"
    return bd.Compound(children=[look(body, "anodized_black"), look(can, "steel"), look(window, "glass"),
                                 look(active, "plastic_black"), look(bnc, "steel"), look(cap, "steel")],
                       label="detector")


def collimator(light=False):
    """An FC-class fibre collimator in its AD11NT-class adapter, in the frame of the KM100-class mount that holds it
    (its front face on x = 0, the beam leaving toward -x): the adapter in the mount's bore against its lip, its two
    set screws on top; the collimator's front flush with the adapter's, the lens just inside it, the groove round the
    steel housing, the FC receptacle at the back with its key slot and the ferrule's bore. Anchors: ``optic`` on the
    mount's front face, ``fiber`` at the receptacle's end, where the fibre's plug meets it. The light twin leaves out
    the set screws' holes and the ferrule's bore; its lens, inside the bore, is a prism with flat faces."""

    front = KM100_BORE_DEPTH - AD11NT_LENGTH
    top = AD11NT_OD / 2
    adapter = _along_x(bd.Cylinder(top, AD11NT_LENGTH, align=_BASE) - _hole(AD11NT_BORE, AD11NT_LENGTH, light),
                       front)
    if not light:
        for at in AD11NT_SCREW_AT:
            adapter -= bd.Pos(front + at, 0, top - AD11NT_SCREW) * bd.Cylinder(
                (AD11NT_SCREW + BORE_CLEARANCE) / 2, AD11NT_SCREW, align=_BASE)
    adapter.label = "adapter"
    screws = [bd.Pos(front + at, 0, top) * bd.Rot(180, 0, 0) * socket_screw(AD11NT_SCREW, AD11NT_SCREW, name="screw")
              for at in AD11NT_SCREW_AT]

    housing = _along_x(bd.Cylinder(FC_OD / 2, FC_HOUSING, align=_BASE), front)
    housing -= _along_x(_hole(FC_LENS + BORE_CLEARANCE / 2, FC_LENS_SET + FC_LENS_T, light), front)
    housing -= _along_x(bd.Cylinder(FC_OD / 2, FC_GROOVE_W, align=_BASE)
                        - bd.Cylinder(FC_OD / 2 - FC_GROOVE_D, FC_GROOVE_W, align=_BASE), front + FC_GROOVE_AT)
    back = front + FC_LENGTH
    receptacle = _along_x(bd.Cylinder(FC_THREAD / 2, FC_LENGTH - FC_HOUSING, align=_BASE), front + FC_HOUSING)
    receptacle -= _along_x(bd.Cylinder(FC_MOUTH / 2, FC_MOUTH_DEPTH, align=_BASE), back - FC_MOUTH_DEPTH)
    receptacle -= bd.Pos(back - FC_KEY_DEPTH / 2, 0, FC_THREAD / 2) * bd.Box(FC_KEY_DEPTH, FC_KEY, FC_THREAD - FC_MOUTH)
    if not light:
        receptacle -= _along_x(bd.Cylinder(FC_FERRULE / 2, FC_FERRULE_DEPTH, align=_BASE), back - FC_FERRULE_DEPTH)
    body = housing + receptacle
    body.label = "body"
    if light:                                            # flat faces: the exporter meshes a small curve finely
        lens = _along_x(_prism(FC_LENS, FC_LENS_T, 12), front + FC_LENS_SET)
    else:                                                # its rim is hidden in the bore: one look, the glass
        lens = bd.Pos(front + FC_LENS_SET, 0, 0) * glass_optic(FC_LENS_R, True, None, True, FC_LENS_T, FC_LENS / 2, 0)
    lens.label = "lens"
    return bd.Compound(children=[look(adapter, "anodized_black"), *screws, look(body, "steel"), look(lens, "glass")],
                       label="collimator")


@model
def laser_module():
    return cps_module()


@model
def laser_module_light():
    return cps_module(light=True)


@model
def photodiode_housing():
    return det_housing()


@model
def photodiode_housing_light():
    return det_housing(light=True)


@model
def fiber_collimator():
    return collimator()


@model
def fiber_collimator_light():
    return collimator(light=True)


MODELS = {
    "laser_module": Spec(model=laser_module, title="Diode laser module, Ø11 mm, in a ring holder",
                         cls="CPS532-class", anchors={"optic": Frame((0.0, 0.0, LMR1_C)),
                                                      "post_top": Frame((LMR1_LIP - LMR1_TAP, 0.0, 0.0))},
                         sources=["cps532", "cps532-details", "cps532-cable", "ad11f", "ad11f-details", "lmr1-body",
                                  "lmr1-bore", "lmr1-tap", "lmr1-flat", "sm1-thread", "sm1-minor", "bore-clearance"],
                         light=laser_module_light, fine={"angle": 10}),
    "photodiode_housing": Spec(model=photodiode_housing, title="Photodiode housing, biased, Si", cls="DET10A2-class",
                               anchors={"optic": Frame((0.0, 0.0, DET_C)), "post_top": Frame((DET_TAP_X, 0.0, 0.0))},
                               sources=["det10a2", "det10a2-details", "to5-can", "bnc-jack", "sm1-thread", "sm05-minor",
                                        "m4-minor", "bore-clearance"],
                               light=photodiode_housing_light),
    "fiber_collimator": Spec(model=fiber_collimator, title="Fibre collimator, FC, Ø11 mm, in its adapter",
                             cls="F220FC-class", anchors={"optic": Frame((0.0, 0.0, 0.0)),
                                                          "fiber": Frame((KM100_BORE_DEPTH - AD11NT_LENGTH + FC_LENGTH,
                                                                          0.0, 0.0))},
                             sources=["f220fc", "f220fc-details", "fc-receptacle", "ad11nt", "km100-bore",
                                      "lens-chamfer", "bore-clearance"],
                             light=fiber_collimator_light, fine={"angle": 10}),
}


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
