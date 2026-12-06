"""Sources and detectors on posts: a CPS-class diode laser module in its SM1 adapter, held in an LMR1-class ring, a
DET-class photodiode housing, an FC-class fibre collimator in its adapter for a KM100-class mount, a compact camera,
a round power head, an RMS objective for an LMR1-class mount with an RMS adapter, a W26 long working distance
objective for an LMR1-class mount with a W26 adapter, and a beam block.

The frame: the beam runs along +x, z is up, the bottom is on z = 0. Anchor ``optic`` is the centre of the laser's
output window or of the detector's active area (a camera's image plane, a power head's detector surface, a beam
block's front face); ``post_top``
is the tapped hole a post screws into. The collimator and the objective sit in a mount's frame instead (see each).
"""

import math

import build123d as bd
from cad import model

from _common import Frame, Spec
from _details import _revolved_z, _rod as _prism, along_x as _along_x, socket_screw
from _looks import look, paint_look
from glass import _optic as glass_optic
from mounts import BORE_CLEARANCE, CAGE_HOLE_DEPTH, KM100_BORE_DEPTH, LMR1_C, LMR1_CA, LMR1_FLAT, LMR1_LIP, LMR1_OD, \
    LMR1_T, LMR1_TAP, M4_MINOR, N4_40_MINOR, RMS_THREAD, SM05_MINOR, SM1_MAJOR, SM1_MINOR, TAP_DEPTH, W26_THREAD, _hole, \
    lens_ring

_BASE = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

CPS_OD, CPS_LENGTH, CPS_HOUSING, CPS_CA, CPS_CAP_OD = 11.0, 72.8, 35.5, 4.8, 10.6     # src: cps532
CPS_CAP_T, CPS_SEAM, CPS_WINDOW = 1.5, 0.3, 0.5                                    # src: cps532-details
CPS_RELIEF_OD, CPS_RELIEF_LEN, CPS_CABLE_OD, CPS_CABLE_RUN = 5.0, 8.0, 3.0, 14.0   # src: cps532-cable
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
CS_D, CS_W, CS_H, CS_C, CS_IMAGE, CS_CAGE = 15.0, 43.7, 47.2, 23.6, 9.0, 30.0       # src: cs165mu
CS_TAP_X, CS_USB_X, CS_USB_Z = 6.0, 8.7, 10.0                                        # src: cs165mu
CS_SENSOR = (4.97, 3.73)                                                             # src: cs165mu-sensor
CS_CORNER, CS_RECESS, CS_RECESS_D, CS_THREAD_DEPTH, CS_WINDOW = 2.0, 31.4, 1.0, 7.0, 23.2   # src: cs165mu-details
CS_FLOOR, CS_COVER, CS_COVER_T, CS_COVER_AT, CS_DIE_T, CS_TAP_DEPTH = 0.6, 9.0, 0.5, 1.0, 0.1, 6.0   # src: cs165mu-details
USB_SHELL, USB_SHELL_T, USB_DEPTH, USB_WALL = 12.4, 2.0, 2.0, 0.2                    # src: usb3-micro-b
QUARTER_20_MINOR = 4.975                                                             # src: quarter-20-minor
S120_OD, S120_T, S120_THREAD_T, S120_CA = 30.5, 12.7, 2.5, 9.5                       # src: s120c
S120_FRONT, S120_ND, S120_TAP_X = 5.9, 3.3, 5.1                                      # src: s120c
S120_TARGET, S120_TARGET_T, S120_TARGET_SET, S120_RECESS, S120_ND_T = 21.8, 0.3, 0.08, 0.4, 0.8   # src: s120c-details
S120_BOOT, S120_BOOT_LEN, S120_CABLE, S120_CABLE_RUN, S120_CABLE_DROP = 6.0, 9.0, 3.5, 20.0, 2.0   # src: s120c-details
OBJ_LENGTH, OBJ_OD, OBJ_SHOULDER, OBJ_NOSE, OBJ_THREAD_L = 34.3, 24.0, 23.0, 10.5, 4.5     # src: rms10x
OBJ_STEPS = (1.4, 5.4, 13.1, 14.3, 34.0)                                             # src: rms10x-details
OBJ_CONE_TIP, OBJ_BACK_BORE, OBJ_BACK_DEPTH = 12.2, 16.0, 3.5                       # src: rms10x-details
OBJ_BAND_INSET, OBJ_EDGE = 0.1, 0.3                                                  # src: rms10x-band
MY_LENGTH, MY_OD, MY_GRIP_OD, MY_FACE, MY_THREAD_L = 61.0, 32.2, 34.0, 28.2, 5.0     # src: my10x
MY_GRIP, MY_BAND, MY_RELIEF, MY_RELIEF_L = (22.8, 37.9), (39.9, 41.8), 23.9, 0.8     # src: my10x-details
MY_BACK_EDGE, MY_FRONT_EDGE, MY_GRIP_EDGE, MY_BAND_DEPTH = 1.0, 2.0, 0.7, 0.15       # src: my10x-details
MY_FLUTES, MY_FLUTE_W, MY_FLUTE_D = 18, 2.8, 0.8                                     # src: my10x-details
MY_LENS, MY_RETAINER, MY_RETAINER_SET, MY_LENS_SET, MY_LENS_T = 21.0, 24.0, 0.5, 1.5, 1.2   # src: my10x-front
MY_BACK_BORE, MY_BACK_DEPTH = 20.0, 3.0                                              # src: my10x-front
OBJ_FRONT_BORE, OBJ_FRONT_DEPTH, OBJ_LENS_T = 7.0, 1.2, 0.8                          # src: rms10x-details
LB_W, LB_D, LB_H = 43.4, 22.9, 18.5                                                  # src: lb1
LB_PLATE, LB_END, LB_GROOVES, LB_GROOVE_W, LB_GROOVE_D = 1.0, 3.4, (2.4, 18.0), 1.5, 0.5   # src: lb1-details
LB_BUTTON, LB_BUTTON_T, LB_BUTTON_Y, LB_CAP, LB_CAP_T, LB_NUT, LB_NUT_T = 6.3, 0.8, 12.9, 6.6, 1.2, 6.8, 1.9   # src: lb1-details


def _rod(dia: float, x0: float, x1: float):
    """A round rod on the optic's axis from ``x0`` to ``x1``."""

    return _along_x(bd.Cylinder(dia / 2, x1 - x0, align=_BASE), x0, 0.0, LMR1_C)


def cps_module(light=False):
    """A CPS-class diode laser module, its window's face at x = 0: the front cap with the window in its clear
    aperture, the laser housing and the PCB cover (a seam between them), the strain relief and a short stub of its
    cable straight behind it; the SM1 adapter round its front, threaded into the ring holder whose lip faces the beam. The light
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
    with bd.BuildPart() as swept:                        # straight back: a stub of the cable, cut short
        with bd.BuildLine() as path:
            bd.Line((start, 0, LMR1_C), (start - CPS_CABLE_RUN, 0, LMR1_C))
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


def camera(light=False):
    """A compact machine-vision camera (CS165MU-class), its image plane on x = 0 and the light from -x: the body with
    rounded corners; in its front the counterbore, the SM1 internal thread and the bore to the sensor; the sensor under
    its cover glass; the four 4-40 cage taps round the front; the USB 3.0 Micro-B socket on its side (-y); a 1/4-20
    tap underneath and one on top. The light twin leaves out the taps and the rounded corners."""

    front = -CS_IMAGE
    body = bd.Pos(front, 0, 0) * bd.Box(CS_D, CS_W, CS_H, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    if not light:
        body = bd.fillet(body.edges().filter_by(bd.Axis.X), CS_CORNER)
    body -= _along_x(_hole(CS_RECESS, CS_RECESS_D, light), front, 0.0, CS_C)
    body -= _along_x(_hole(SM1_MINOR, CS_THREAD_DEPTH, light), front, 0.0, CS_C)
    body -= _along_x(_hole(CS_WINDOW, CS_FLOOR - front, light), front, 0.0, CS_C)
    usb_x, usb_z, side = front + CS_USB_X, CS_C + CS_USB_Z, -CS_W / 2
    # the socket's pocket: the shell set in by its wall, with that gap round it and behind it
    body -= bd.Pos(usb_x, side + (USB_DEPTH + USB_WALL) / 2, usb_z) * bd.Box(
        USB_SHELL_T + 2 * USB_WALL, USB_DEPTH + 3 * USB_WALL, USB_SHELL + 2 * USB_WALL)
    if not light:
        for dy in (-CS_CAGE / 2, CS_CAGE / 2):
            for dz in (-CS_CAGE / 2, CS_CAGE / 2):
                body -= _along_x(bd.Cylinder(N4_40_MINOR / 2, CAGE_HOLE_DEPTH, align=_BASE), front, dy, CS_C + dz)
        for z in (0.0, CS_H - CS_TAP_DEPTH):
            body -= bd.Pos(front + CS_TAP_X, 0, z) * bd.Cylinder(QUARTER_20_MINOR / 2, CS_TAP_DEPTH, align=_BASE)
    body.label = "body"
    cover = bd.Pos(-CS_COVER_AT - CS_COVER_T / 2, 0, CS_C) * bd.Box(CS_COVER_T, CS_COVER, CS_COVER)
    cover.label = "cover_glass"
    die = bd.Pos(CS_DIE_T / 2, 0, CS_C) * bd.Box(CS_DIE_T, *CS_SENSOR)
    die.label = "sensor"
    shell = bd.Box(USB_SHELL_T, USB_DEPTH, USB_SHELL) - bd.Pos(0, -USB_WALL, 0) * bd.Box(
        USB_SHELL_T - 2 * USB_WALL, USB_DEPTH, USB_SHELL - 2 * USB_WALL)
    shell = bd.Pos(usb_x, side + USB_WALL + USB_DEPTH / 2, usb_z) * shell
    shell.label = "usb"
    return bd.Compound(children=[look(body, "anodized_black"), look(cover, "glass"), look(die, "coating_dielectric"),
                                 look(shell, "steel")], label="camera")


def power_head(light=False):
    """A round photodiode power head (S120C-class), its detector surface on x = 0 and the light from -x: the black head
    with the SM1 thread on its front, the viewing target in the front recess round the aperture, the ND filter behind
    the aperture, the cable leaving its side (-y) in a strain relief, the 8-32/M4 post tap underneath. The light twin
    leaves out the tap; its filter and its cable are prisms."""

    c, front = S120_OD / 2, -S120_FRONT
    body_front, back = front + S120_THREAD_T, front + S120_T
    head = _along_x(bd.Cylinder(c, back - body_front, align=_BASE), body_front, 0.0, c)
    head += _along_x(bd.Cylinder(SM1_MAJOR / 2, S120_THREAD_T, align=_BASE), front, 0.0, c)
    head -= _along_x(_hole(S120_TARGET + BORE_CLEARANCE, S120_RECESS, light), front, 0.0, c)
    head -= _along_x(_hole(S120_CA, S120_FRONT - S120_ND + S120_ND_T + BORE_CLEARANCE, light), front, 0.0, c)
    if not light:
        head -= bd.Pos(back - S120_TAP_X, 0, 0) * bd.Cylinder(M4_MINOR / 2, TAP_DEPTH, align=_BASE)
    head.label = "head"
    target = bd.Cylinder(S120_TARGET / 2, S120_TARGET_T, align=_BASE) - _hole(S120_CA + BORE_CLEARANCE,
                                                                              S120_TARGET_T, light)
    target = _along_x(target, front + S120_TARGET_SET, 0.0, c)
    target.label = "target"
    nd_dia = S120_CA - BORE_CLEARANCE
    nd = _prism(nd_dia, S120_ND_T, 12) if light else bd.Cylinder(nd_dia / 2, S120_ND_T, align=_BASE)
    nd = _along_x(nd, -S120_ND, 0.0, c)
    nd.label = "nd_filter"
    mid, drop = (body_front + back) / 2, c - S120_CABLE_DROP
    inset = (c * c - (S120_CABLE_DROP + S120_BOOT / 2) ** 2) ** 0.5     # the relief's root, inside the head all round

    def rod(dia, length, y0):                            # along -y from y0
        shape = _prism(dia, length, 8) if light else bd.Cylinder(dia / 2, length, align=_BASE)
        return bd.Pos(mid, y0, drop) * bd.Rot(90, 0, 0) * shape

    cable = rod(S120_BOOT, S120_BOOT_LEN, -inset) + rod(S120_CABLE, S120_CABLE_RUN, -inset - S120_BOOT_LEN)
    cable.label = "cable"
    return bd.Compound(children=[look(head, "anodized_black"), look(target, "viewing_target"), look(nd, "glass_dark"),
                                 look(cable, "rubber")], label="power_head")


def _faces(body, x0: float, x1: float, dia: float | None = None) -> list:
    """The faces of a body along x that lie between ``x0`` and ``x1``, and inside diameter ``dia`` when given."""

    return [f for f in body.faces() if f.bounding_box().min.X >= x0 - 1e-6 and f.bounding_box().max.X <= x1 + 1e-6
            and (dia is None or f.bounding_box().size.Y <= dia + 1e-6)]


def objective(light=False):
    """An RMS-thread microscope objective (RMS10X-class) in the frame of the mount that holds it: its shoulder's face
    on x = 0, where it seats on its adapter, the RMS thread behind it (-x), the nose ahead (+x). One polished chrome
    solid of revolution from the drawing's steps (the barrel, the front band, the cone, the nose) with the open back
    and the bore round the front lens; the brass thread, the yellow ring of a 10x in the groove between the barrel
    and the front band, and the black bore are painted on it; the lens in that bore. Anchors: ``optic`` on the
    shoulder's face, ``nose`` at the nose's tip, one working distance short of the focus. The light twin's lens is a
    prism."""

    nose, cone, band, groove, body = (OBJ_LENGTH - step for step in OBJ_STEPS)
    back, floor = -OBJ_THREAD_L, OBJ_LENGTH - OBJ_FRONT_DEPTH
    r, e, ring = OBJ_OD / 2, OBJ_EDGE, OBJ_OD / 2 - OBJ_BAND_INSET
    profile = [(OBJ_BACK_BORE / 2, back), (RMS_THREAD / 2, back), (RMS_THREAD / 2, 0.0), (OBJ_SHOULDER / 2, 0.0),
               (OBJ_SHOULDER / 2, body), (r - e, body), (r, body + e), (r, groove), (ring, groove), (ring, band),
               (r, band), (r, cone), (OBJ_CONE_TIP / 2, nose), (OBJ_NOSE / 2, nose), (OBJ_NOSE / 2, OBJ_LENGTH - e),
               (OBJ_NOSE / 2 - e, OBJ_LENGTH), (OBJ_FRONT_BORE / 2, OBJ_LENGTH), (OBJ_FRONT_BORE / 2, floor),
               (0.0, floor), (0.0, back + OBJ_BACK_DEPTH), (OBJ_BACK_BORE / 2, back + OBJ_BACK_DEPTH)]
    barrel = _along_x(_revolved_z(profile))
    barrel.label = "barrel"
    look(barrel, "chrome")
    paint_look(barrel, _faces(barrel, back, 0.0, RMS_THREAD), "brass")
    paint_look(barrel, _faces(barrel, groove, band), "band_yellow")
    paint_look(barrel, _faces(barrel, floor, OBJ_LENGTH, OBJ_FRONT_BORE), "anodized_black")
    lens_dia = OBJ_FRONT_BORE - BORE_CLEARANCE
    lens = _prism(lens_dia, OBJ_LENS_T, 12) if light else bd.Cylinder(lens_dia / 2, OBJ_LENS_T, align=_BASE)
    lens = _along_x(lens, OBJ_LENGTH - BORE_CLEARANCE - OBJ_LENS_T)
    lens.label = "front_lens"
    return bd.Compound(children=[barrel, look(lens, "glass_dark")], label="objective")


def objective_w26(light=False):
    """A long working distance objective with a W26 thread (M26 x 0.706; MY10X-803-class, an M Plan Apo 10x) in
    the frame of the mount that holds it: its back face on x = 0, where it seats on its adapter's flange, the thread
    behind it (-x), the front face ahead (+x). One satin chrome solid of revolution from the drawing: the thread and
    its relief, the barrel with its back chamfer, the grip ring with its flutes, the colour line in a shallow groove,
    the chamfer down to the front face; painted on it: the brass thread, the yellow line of a 10x, the black
    retaining ring and bore. The front lens sits in that bore. Anchors: ``optic`` on the back face, ``nose`` on the
    front face. The light twin has no flutes and a prism lens."""

    length, r, grip = MY_LENGTH, MY_OD / 2, MY_GRIP_OD / 2
    (g0, g1), (b0, b1), e, ge = MY_GRIP, MY_BAND, MY_BACK_EDGE, MY_GRIP_EDGE
    back, retainer = -MY_THREAD_L, length - MY_RETAINER_SET
    lens_back = length - MY_LENS_SET - MY_LENS_T
    floor = lens_back - BORE_CLEARANCE
    profile = [(MY_BACK_BORE / 2, back), (W26_THREAD / 2, back), (W26_THREAD / 2, -MY_RELIEF_L),
               (MY_RELIEF / 2, -MY_RELIEF_L), (MY_RELIEF / 2, 0.0), (r - e, 0.0), (r, e), (r, g0), (grip - ge, g0),
               (grip, g0 + ge), (grip, g1 - ge), (grip - ge, g1), (r, g1), (r, b0), (r - MY_BAND_DEPTH, b0),
               (r - MY_BAND_DEPTH, b1), (r, b1), (r, length - MY_FRONT_EDGE), (MY_FACE / 2, length),
               (MY_RETAINER / 2, length), (MY_RETAINER / 2, retainer), (MY_LENS / 2, retainer), (MY_LENS / 2, floor),
               (0.0, floor), (0.0, back + MY_BACK_DEPTH), (MY_BACK_BORE / 2, back + MY_BACK_DEPTH)]
    body = _revolved_z(profile)
    if not light:                                   # each flute a round-bottomed cut along the grip
        reach = grip + MY_FLUTE_W / 2 - MY_FLUTE_D
        for k in range(MY_FLUTES):
            turn = 2 * math.pi * (k + 0.5) / MY_FLUTES
            body -= bd.Pos(reach * math.cos(turn), reach * math.sin(turn), g0) * \
                bd.Cylinder(MY_FLUTE_W / 2, g1 - g0, align=_BASE)
    barrel = _along_x(body)
    barrel.label = "barrel"
    look(barrel, "chrome_satin")
    paint_look(barrel, _faces(barrel, back, 0.0, W26_THREAD), "brass")
    paint_look(barrel, _faces(barrel, b0, b1), "band_yellow")
    paint_look(barrel, _faces(barrel, floor, length, MY_RETAINER), "anodized_black")
    lens_dia = MY_LENS - BORE_CLEARANCE
    lens = _prism(lens_dia, MY_LENS_T, 16) if light else bd.Cylinder(lens_dia / 2, MY_LENS_T, align=_BASE)
    lens = _along_x(lens, lens_back)
    lens.label = "front_lens"
    return bd.Compound(children=[barrel, look(lens, "glass_dark")], label="objective")


def beam_block():
    """A beam block (LB1-class), its black front face on x = 0 and the light from -x: the black core between its top and
    bottom plates, the grooved aluminium end pieces, the cap screw for its post on top, the two button-head screws and
    their nuts that clamp the plates."""

    core = bd.Box(LB_D, LB_W - 2 * LB_END, LB_H, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    for z in (0.0, LB_H - LB_PLATE):
        core += bd.Pos(0, 0, z) * bd.Box(LB_D, LB_W, LB_PLATE, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    core += bd.Pos(LB_D / 2, 0, LB_H) * bd.Cylinder(LB_CAP / 2, LB_CAP_T, align=_BASE)
    core.label = "body"
    ends = []
    for side in (-1, 1):
        y = side * (LB_W - LB_END) / 2
        end = bd.Pos(0, y, LB_PLATE) * bd.Box(LB_D, LB_END, LB_H - 2 * LB_PLATE,
                                              align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
        for x in LB_GROOVES:
            end -= bd.Pos(x + LB_GROOVE_W / 2, side * LB_W / 2, LB_H / 2) * bd.Box(LB_GROOVE_W, 2 * LB_GROOVE_D, LB_H)
        ends.append(end)
    ends = ends[0] + ends[1]
    ends.label = "end_pieces"
    screws = []
    for y in (-LB_BUTTON_Y, LB_BUTTON_Y):
        screws.append(bd.Pos(LB_D / 2, y, LB_H) * bd.Cylinder(LB_BUTTON / 2, LB_BUTTON_T, align=_BASE))
        screws.append(bd.Pos(LB_D / 2, y, -LB_NUT_T) * bd.extrude(
            bd.RegularPolygon(LB_NUT / 2, 6, major_radius=False), amount=LB_NUT_T))
    screws = sum(screws[1:], screws[0])
    screws.label = "screws"
    return bd.Compound(children=[look(core, "anodized_black"), look(ends, "steel"), look(screws, "steel")],
                       label="beam_block")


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


@model
def camera_compact():
    return camera()


@model
def camera_compact_light():
    return camera(light=True)


@model
def power_head_round():
    return power_head()


@model
def power_head_round_light():
    return power_head(light=True)


@model
def objective_rms():
    return objective()


@model
def objective_rms_light():
    return objective(light=True)


@model
def objective_w26_10x():
    return objective_w26()


@model
def objective_w26_10x_light():
    return objective_w26(light=True)


@model
def beam_dump():
    return beam_block()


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
    "camera_compact": Spec(model=camera_compact, title="Compact camera, USB 3.0, SM1 front", cls="CS165MU-class",
                           anchors={"optic": Frame((0.0, 0.0, CS_C)),
                                    "post_top": Frame((CS_TAP_X - CS_IMAGE, 0.0, 0.0))},
                           sources=["cs165mu", "cs165mu-sensor", "cs165mu-details", "usb3-micro-b", "quarter-20-minor",
                                    "sm1-minor", "n4-40-minor", "cage-hole-depth"], light=camera_compact_light),
    "power_head_round": Spec(model=power_head_round, title="Photodiode power head, round, Ø9.5 mm aperture",
                             cls="S120C-class", anchors={"optic": Frame((0.0, 0.0, S120_OD / 2)),
                                                         "post_top": Frame((S120_T - S120_FRONT - S120_TAP_X, 0.0, 0.0))},
                             sources=["s120c", "s120c-details", "sm1-thread", "m4-minor", "post-top-depth",
                                      "bore-clearance"], light=power_head_round_light),
    "objective_rms": Spec(model=objective_rms, title="Microscope objective, RMS thread, 10x", cls="RMS10X-class",
                          anchors={"optic": Frame((0.0, 0.0, 0.0)), "nose": Frame((OBJ_LENGTH, 0.0, 0.0))},
                          sources=["rms10x", "rms10x-details", "rms10x-band", "bore-clearance", "looks"],
                          light=objective_rms_light),
    "objective_w26_10x": Spec(model=objective_w26_10x, title="Microscope objective, long working distance, W26 thread, 10x",
                              cls="MY10X-803-class", anchors={"optic": Frame((0.0, 0.0, 0.0)),
                                                              "nose": Frame((MY_LENGTH, 0.0, 0.0))},
                              sources=["my10x", "my10x-details", "my10x-front", "bore-clearance", "looks"],
                              light=objective_w26_10x_light),
    "beam_dump": Spec(model=beam_dump, title="Beam block, black, on a post", cls="LB1-class",
                      anchors={"optic": Frame((0.0, 0.0, LB_H / 2)), "post_top": Frame((LB_D / 2, 0.0, 0.0))},
                      sources=["lb1", "lb1-details"]),
}


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
