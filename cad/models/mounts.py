"""Optic mounts: KM-class kinematic mirror mounts, LMR-class lens mounts, an SM1 lens tube and an SM1 iris.

The frame of every mount: the beam runs along +x, z is up, the mount's bottom is on z = 0, and the optic sits on
the x axis lifted to its centre height. Anchor ``optic`` is the optic's centre on the front face; ``post_top`` is
the tapped hole a post screws into.
"""

import build123d as bd
from cad import model

from _common import Frame, Spec
from _looks import look

KM05_W, KM05_C = 29.5, 14.7                         # src: km05
KM05_BORE, KM05_BORE_DEPTH, KM05_CA = 13.0, 5.3, 11.9   # src: km05-bore
KM05_STACK, KM05_DEPTH, KM05_REACH = 12.6, 18.9, 7.9    # src: km05-depth
KM05_SPACING, KM05_INSET = 24.6, 4.8                    # src: km05-adjusters
KM100_W = 49.9                                      # src: km100-outline
KM100_C = 25.4                                      # src: km100-centre
KM100_STACK, KM100_DEPTH, KM100_REACH = 21.1, 38.4, 10.2    # src: km100-depth
KM100_BORE, KM100_BORE_DEPTH, KM100_CA = 25.4, 7.0, 24.0    # src: km100-bore
KM100_SPACING, KM100_INSET = 44.4, 7.4              # src: km100-adjusters
KM100_POST_X = 16.0                                 # src: km100-post-hole
KM200_W, KM200_C = 76.5, 39.6                       # src: km200
KM200_BORE, KM200_CA = 51.1, 49.3                   # src: km200-bore
KM200_STACK, KM200_DEPTH, KM200_REACH = 23.8, 40.2, 10.2    # src: km200-depth
KM200_BORE_DEPTH = 10.0                             # src: km200-bore-depth
KM200_INSET = 7.4                                   # src: km200-adjusters
KNOB_DIA, KNOB_LEN = 9.5, 8.0                       # src: km-knob
SCREW_DIA = 4.0                                     # src: km-knob
FRONT_SHARE, PLATE_GAP = 0.45, 1.0                  # src: km-plates
POST_X_SHARE = 0.5                                  # src: km-post-hole-x
M4_MINOR = 3.242                                    # src: m4-minor
N8_32_MINOR = 3.306                                 # src: n8-32-minor
TAP_DEPTH = 6.0                                     # src: post-top-depth

LMR05 = (17.8, 24.9, 16.0, 7.6, 11.4, 11.0, 3.8)    # src: lmr05
LMR1_OD, LMR1_HEIGHT, LMR1_C, LMR1_T = 30.5, 37.3, 22.1, 10.2    # src: lmr1-body
LMR1_CA, LMR1_LIP = 22.9, 1.0                       # src: lmr1-bore
LMR1_TAP = 5.1                                      # src: lmr1-tap
LMR1_FLAT = 16.0                                    # src: lmr1-flat
LMR2 = (55.9, 34.4, 12.7, 48.3, 51.7, 5.6)          # src: lmr2
LMR05_FLAT, LMR2_FLAT = 9.3, 25.0                   # src: lmr-flat

SM1_MAJOR = 26.29                                   # src: sm1-thread
SM1_MINOR = 25.60                                   # src: sm1-minor
SM05_MINOR = 12.90                                  # src: sm05-minor
SM2_MINOR = 51.00                                   # src: sm2-minor
BORE_CLEARANCE = 0.2                                # src: bore-clearance
TUBE_OD, TUBE_DEPTH, TUBE_THREAD, TUBE_CA = 30.5, 25.4, 3.0, 22.9   # src: sm1l10
IRIS_OD, IRIS_T, IRIS_THREAD, IRIS_OPEN = 35.8, 11.9, 3.3, 12.0     # src: sm1d12d

def kinematic(width, centre, stack, bore, bore_depth, clear, inset, knob_dia, knob_len, post_x, tap):
    """Two square plates (front with the optic bore, back with a clear hole), the adjusters behind at two corners,
    the tapped post hole under the back of the stack."""

    front_t = stack * FRONT_SHARE
    back_t = stack - front_t - PLATE_GAP
    centre_z = centre                                    # the optic centre above the mount's bottom
    plate_y = width / 2 - centre                         # the plate's middle across the beam: the optic is `centre` from its side

    def plate(x0, thick, hole):
        body = bd.Pos(x0 + thick / 2, plate_y, width / 2) * bd.Box(thick, width, width)
        return body - bd.Pos(x0 + thick / 2, 0, centre_z) * bd.Rot(0, 90, 0) * bd.Cylinder(hole / 2, thick)

    front = plate(0.0, front_t, clear)
    front -= bd.Pos(bore_depth / 2, 0, centre_z) * bd.Rot(0, 90, 0) * bd.Cylinder((bore + BORE_CLEARANCE) / 2, bore_depth)
    back = plate(front_t + PLATE_GAP, back_t, clear)
    body = front + back
    rear = stack
    for y, z in ((plate_y - width / 2 + inset, width - inset), (plate_y + width / 2 - inset, inset)):
        body += bd.Pos(rear + knob_len / 2, y, z) * bd.Rot(0, 90, 0) * bd.Cylinder(knob_dia / 2, knob_len)
    body -= bd.Pos(post_x, 0, 0) * bd.Cylinder(tap / 2, TAP_DEPTH, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body.label = "mount"
    return look(body, "anodized_black")


def lens_ring(od, centre, thick, bore, clear, lip, tap_x, flat):
    """A ring round the optic on a flat foot: the threaded bore (``bore``, the thread's minor diameter, which the
    lens slips into) behind a lip of ``clear`` aperture at the front, the tapped hole in the foot."""

    ring = bd.Pos(thick / 2, 0, centre) * bd.Rot(0, 90, 0) * bd.Cylinder(od / 2, thick)
    foot_h = centre
    foot = bd.Pos(thick / 2, 0, foot_h / 2) * bd.Box(thick, flat, foot_h)
    body = ring + foot
    body -= bd.Pos(lip + (thick - lip) / 2, 0, centre) * bd.Rot(0, 90, 0) * bd.Cylinder(bore / 2, thick - lip)
    body -= bd.Pos(lip / 2, 0, centre) * bd.Rot(0, 90, 0) * bd.Cylinder(clear / 2, lip)
    body -= bd.Pos(tap_x, 0, 0) * bd.Cylinder(N8_32_MINOR / 2, TAP_DEPTH,
                                           align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body.label = "mount"
    return look(body, "anodized_black")


def tube():
    """An SM1 lens tube along +x from x = 0, its axis on the x axis; the external thread at its far end."""

    body = bd.Pos(TUBE_DEPTH / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(TUBE_OD / 2, TUBE_DEPTH)
    body += bd.Pos(TUBE_DEPTH + TUBE_THREAD / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(SM1_MAJOR / 2, TUBE_THREAD)
    body -= bd.Pos((TUBE_DEPTH + TUBE_THREAD) / 2, 0, 0) * bd.Rot(0, 90, 0) * \
        bd.Cylinder(SM1_MINOR / 2, TUBE_DEPTH + TUBE_THREAD)
    body.label = "tube"
    return look(body, "anodized_black")


def iris():
    """An SM1 iris along +x from x = 0: the knurled ring, its thread, the open aperture."""

    body = bd.Pos(IRIS_T / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(IRIS_OD / 2, IRIS_T)
    body += bd.Pos(IRIS_T + IRIS_THREAD / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(SM1_MAJOR / 2, IRIS_THREAD)
    body -= bd.Pos((IRIS_T + IRIS_THREAD) / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(IRIS_OPEN / 2, IRIS_T + IRIS_THREAD)
    body.label = "iris"
    return look(body, "anodized_black")


@model
def mount_km05():
    return kinematic(KM05_W, KM05_C, KM05_STACK, KM05_BORE, KM05_BORE_DEPTH, KM05_CA, KM05_INSET, SCREW_DIA,
                     KM05_REACH, KM05_STACK * POST_X_SHARE, N8_32_MINOR)


@model
def mount_km100():
    return kinematic(KM100_W, KM100_C, KM100_STACK, KM100_BORE, KM100_BORE_DEPTH, KM100_CA, KM100_INSET, KNOB_DIA,
                     KM100_REACH, KM100_POST_X, M4_MINOR)


@model
def mount_km200():
    return kinematic(KM200_W, KM200_C, KM200_STACK, KM200_BORE, KM200_BORE_DEPTH, KM200_CA, KM200_INSET, KNOB_DIA,
                     KM200_REACH, KM200_STACK * POST_X_SHARE, M4_MINOR)


@model
def mount_lmr05():
    od, height, centre, thick, _, clear, tap = LMR05
    return lens_ring(od, centre, thick, SM05_MINOR, clear, LMR1_LIP, tap, LMR05_FLAT)


@model
def mount_lmr1():
    return lens_ring(LMR1_OD, LMR1_C, LMR1_T, SM1_MINOR, LMR1_CA, LMR1_LIP, LMR1_TAP, LMR1_FLAT)


@model
def mount_lmr2():
    od, centre, thick, lip_bore, _, tap = LMR2
    return lens_ring(od, centre, thick, SM2_MINOR, lip_bore, LMR1_LIP, tap, LMR2_FLAT)


@model
def tube_sm1l10():
    return tube()


@model
def iris_sm1d12d():
    return iris()


def _mount(fn, title, cls, centre, post_x, sources, optic_x=0.0):
    """A mount's anchors: ``optic`` on the optic's axis at ``optic_x`` (a mirror's face sits on the front face; a
    lens sits in the middle of its ring), ``post_top`` at the tapped hole underneath."""

    return Spec(model=fn, title=title, cls=cls, sources=sources,
                anchors={"optic": Frame((optic_x, 0.0, centre)), "post_top": Frame((post_x, 0.0, 0.0))})


KM = ["km-knob", "km-plates", "m4-minor", "n8-32-minor"]
MODELS = {
    "mount_km05": _mount(mount_km05, "Kinematic mirror mount, 1/2 in", "KM05-class", KM05_C, KM05_STACK * POST_X_SHARE,
                         ["km05", "km05-bore", "km05-depth", "km05-adjusters", "km-post-hole-x", *KM]),
    "mount_km100": _mount(mount_km100, "Kinematic mirror mount, 1 in", "KM100-class", KM100_C, KM100_POST_X,
                          ["km100-outline", "km100-centre", "km100-depth", "km100-bore", "km100-adjusters",
                           "km100-post-hole", *KM]),
    "mount_km200": _mount(mount_km200, "Kinematic mirror mount, 2 in", "KM200-class", KM200_C,
                          KM200_STACK * POST_X_SHARE,
                          ["km200", "km200-bore", "km200-depth", "km200-bore-depth", "km200-adjusters",
                           "km-post-hole-x", *KM]),
    "mount_lmr05": _mount(mount_lmr05, "Lens mount, 1/2 in", "LMR05-class", LMR05[2], LMR05[6],
                          ["lmr05", "lmr-flat", "n8-32-minor"], optic_x=LMR05[3] / 2),
    "mount_lmr1": _mount(mount_lmr1, "Lens mount, 1 in", "LMR1-class", LMR1_C, LMR1_TAP,
                         ["lmr1-body", "lmr1-bore", "lmr1-tap", "lmr1-flat", "n8-32-minor"], optic_x=LMR1_T / 2),
    "mount_lmr2": _mount(mount_lmr2, "Lens mount, 2 in", "LMR2-class", LMR2[1], LMR2[5],
                         ["lmr2", "lmr-flat", "n8-32-minor"], optic_x=LMR2[2] / 2),
    "tube_sm1l10": Spec(model=tube_sm1l10, title="SM1 lens tube, 1 in deep", cls="SM1L10-class",
                        anchors={"optic": Frame((TUBE_DEPTH / 2, 0.0, 0.0))},
                        sources=["sm1l10", "sm1-thread", "sm1-minor"]),
    "iris_sm1d12d": Spec(model=iris_sm1d12d, title="SM1 iris, 12 mm", cls="SM1D12D-class",
                         anchors={"optic": Frame((IRIS_T / 2, 0.0, 0.0))},
                         sources=["sm1d12d", "sm1-thread"]),
}


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
