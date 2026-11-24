"""The post stack: TR-class posts, PH-class post holders, BA1S-class bases and the CF125-class clamping fork.

Each part stands on z = 0 with +Z up. A tapped hole is a plain bore at its thread's minor diameter.
"""

import build123d as bd
from cad import model

from _common import Frame, Spec

POST_DIA = 12.7                 # src: post-dia
POST_CHAMFER = 0.5              # src: post-chamfer
CROSS_HOLE = 3.2                # src: post-cross-hole
CROSS_HOLE_AT = 10.2            # src: post-cross-hole
BOTTOM_HOLE_DEPTH = 8.6         # src: post-holes
TOP_HOLE_DEPTH = 6.0            # src: post-top-depth
M4_MINOR = 3.242                # src: m4-minor
M6_MINOR = 4.917                # src: m6-minor
N8_32_MINOR = 3.306             # src: n8-32-minor
Q20_MINOR = 4.975               # src: quarter20-minor
M6_CLEARANCE = 6.6              # src: m6-clearance
Q20_CLEARANCE = 7.14            # src: quarter20-clearance
POSTS_M = (20, 30, 40, 50, 75, 100, 150)                     # src: post-lengths
POSTS_IN = ("0.5", "0.75", "1", "1.5", "2", "3", "4", "6")   # src: post-lengths

# Post holders by height: (height, bore depth from the top, thumbscrew axis below the top), each from its drawing.
PH_M = {20: (20.0, 14.0, 8.1), 30: (30.0, 23.9, 8.1), 40: (40.0, 33.9, 8.1), 50: (50.0, 43.2, 12.7),   # src: ph-series-m
        75: (75.0, 68.2, 12.7), 100: (100.0, 93.1, 12.7)}
PH_IN = {"1": (25.4, 19.4, 8.1), "1.5": (38.1, 32.0, 8.1), "2": (50.8, 43.2, 12.7), "3": (76.2, 69.3, 12.7),  # src: ph-series-in
         "4": (101.6, 94.7, 12.7)}
PH_OD = 25.0                    # src: ph-od
PH_BORE = 12.8                  # src: ph-bore
PH_KNOB_DIA, PH_KNOB_REACH = 14.5, 10.0     # src: ph-screw
PH_KNOB_THICK, PH_SHAFT = 6.0, 5.0          # src: ph-knob
PH_INSERT_PAST = 3.0            # src: ph-insert-min

BA_LENGTH, BA_WIDTH_M, BA_THICK_M = 58.4, 25.0, 10.0       # src: ba1s
BA_WIDTH_IN, BA_THICK_IN = 25.4, 9.5                        # src: ba1s-in
BA_SLOT_END, BA_HOLE_AT = 27.9, 45.7                        # src: ba1s-holes

CF_LENGTH, CF_WIDTH, CF_THICK, CF_OPENING = 73.8, 36.3, 11.2, 26.0   # src: cf125
CF_SLOT_FROM, CF_SLOT_TO = 31.5, 43.2                                  # src: cf125-slot
CF_HANDLE, CF_OPENING_AT = 22.0, 16.8                                  # src: cf125-shape

STEEL = "#c4c9cf"
BLACK = "#22272d"


def post(length: float, top_minor: float, bottom_minor: float):
    """A post of ``length`` on z = 0: chamfered ends, a tapped hole in each, the cross hole for a driver."""

    body = bd.Cylinder(POST_DIA / 2, length, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body = bd.chamfer(body.edges().filter_by(bd.GeomType.CIRCLE), POST_CHAMFER)
    body -= bd.Cylinder(bottom_minor / 2, BOTTOM_HOLE_DEPTH, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body -= bd.Pos(0, 0, length) * bd.Cylinder(top_minor / 2, TOP_HOLE_DEPTH,
                                                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
    body -= bd.Pos(0, 0, CROSS_HOLE_AT) * bd.Rot(90, 0, 0) * bd.Cylinder(CROSS_HOLE / 2, POST_DIA * 1.2)
    body.label, body.color = "post", STEEL
    return body


def holder(size: tuple[float, float, float], bottom_minor: float):
    """A post holder on z = 0 of ``size`` (height, bore depth, thumbscrew axis below the top): the bore from the top,
    a tapped hole under it, the thumbscrew on +x."""

    height, depth, screw_at = size
    body = bd.Cylinder(PH_OD / 2, height, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body -= bd.Pos(0, 0, height) * bd.Cylinder(PH_BORE / 2, depth, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
    body -= bd.Cylinder(bottom_minor / 2, height - depth, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    shaft_len = PH_KNOB_REACH - PH_KNOB_THICK
    at = height - screw_at
    shaft = bd.Pos(PH_OD / 2 + shaft_len / 2 - 0.5, 0, at) * bd.Rot(0, 90, 0) * bd.Cylinder(PH_SHAFT / 2, shaft_len + 1.0)
    knob = bd.Pos(PH_OD / 2 + shaft_len + PH_KNOB_THICK / 2, 0, at) * bd.Rot(0, 90, 0) * \
        bd.Cylinder(PH_KNOB_DIA / 2, PH_KNOB_THICK)
    body = body + shaft + knob
    body.label, body.color = "holder", BLACK
    return body


def base(width: float, thick: float, clearance: float):
    """A slotted base on z = 0 with the post holder's hole at the origin: the slot runs toward -x."""

    hole_to_end = BA_LENGTH - BA_HOLE_AT
    plate = bd.Pos(-(BA_LENGTH / 2 - hole_to_end), 0, 0) * bd.Box(BA_LENGTH, width, thick,
                                                                  align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    plate -= bd.Cylinder(clearance / 2, thick, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    slot_len = BA_SLOT_END
    plate -= bd.Pos(-BA_HOLE_AT + slot_len / 2, 0, 0) * bd.Box(slot_len, clearance, thick,
                                                                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    plate.label, plate.color = "base", BLACK
    return plate


def fork():
    """A clamping fork on z = 0: the opening round a holder's foot at the origin, the handle and its slot toward -x."""

    handle_len = CF_LENGTH - CF_OPENING_AT - CF_OPENING / 2
    head = bd.Cylinder(CF_WIDTH / 2, CF_THICK, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    handle = bd.Pos(-handle_len / 2 - CF_OPENING / 4, 0, 0) * bd.Box(handle_len + CF_OPENING / 2, CF_HANDLE, CF_THICK,
                                                                       align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body = head + handle
    body -= bd.Cylinder(CF_OPENING / 2, CF_THICK, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body -= bd.Pos(CF_WIDTH / 2, 0, 0) * bd.Box(CF_WIDTH, CF_OPENING * 0.8, CF_THICK,
                                               align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    end = CF_OPENING_AT + CF_OPENING / 2 - CF_LENGTH                 # x of the handle's far end
    slot_len = CF_SLOT_TO - CF_SLOT_FROM
    body -= bd.Pos(end + CF_SLOT_FROM + slot_len / 2, 0, 0) * bd.Box(slot_len, M6_CLEARANCE, CF_THICK,
                                                                     align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body.label, body.color = "fork", STEEL
    return body


def post_light(length: float):
    """The vector export's post: the same outline (the chamfered cylinder) without the holes, which do not read at
    figure scale."""

    body = bd.Cylinder(POST_DIA / 2, length, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body = bd.chamfer(body.edges().filter_by(bd.GeomType.CIRCLE), POST_CHAMFER)
    body.label, body.color = "post", STEEL
    return body


def holder_light(size: tuple[float, float, float]):
    """The vector export's post holder: the same outline (body, bore, shaft and knob) without the hidden tapped
    hole underneath."""

    height, depth, screw_at = size
    body = bd.Cylinder(PH_OD / 2, height, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    body -= bd.Pos(0, 0, height) * bd.Cylinder(PH_BORE / 2, depth, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
    shaft_len = PH_KNOB_REACH - PH_KNOB_THICK
    at = height - screw_at
    shaft = bd.Pos(PH_OD / 2 + shaft_len / 2 - 0.5, 0, at) * bd.Rot(0, 90, 0) * bd.Cylinder(PH_SHAFT / 2, shaft_len + 1.0)
    knob = bd.Pos(PH_OD / 2 + shaft_len + PH_KNOB_THICK / 2, 0, at) * bd.Rot(0, 90, 0) * \
        bd.Cylinder(PH_KNOB_DIA / 2, PH_KNOB_THICK)
    body = body + shaft + knob
    body.label, body.color = "holder", BLACK
    return body


@model
def post_tr_m_20():
    return post(20, M4_MINOR, M6_MINOR)


@model
def post_tr_m_30():
    return post(30, M4_MINOR, M6_MINOR)


@model
def post_tr_m_40():
    return post(40, M4_MINOR, M6_MINOR)


@model
def post_tr_m_50():
    return post(50, M4_MINOR, M6_MINOR)


@model
def post_tr_m_75():
    return post(75, M4_MINOR, M6_MINOR)


@model
def post_tr_m_100():
    return post(100, M4_MINOR, M6_MINOR)


@model
def post_tr_m_150():
    return post(150, M4_MINOR, M6_MINOR)


@model
def post_tr_0p5in():
    return post(0.5 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_0p75in():
    return post(0.75 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_1in():
    return post(1 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_1p5in():
    return post(1.5 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_2in():
    return post(2 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_3in():
    return post(3 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_4in():
    return post(4 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def post_tr_6in():
    return post(6 * 25.4, N8_32_MINOR, Q20_MINOR)


@model
def holder_ph_m_20():
    return holder(PH_M[20], M6_MINOR)


@model
def holder_ph_m_30():
    return holder(PH_M[30], M6_MINOR)


@model
def holder_ph_m_40():
    return holder(PH_M[40], M6_MINOR)


@model
def holder_ph_m_50():
    return holder(PH_M[50], M6_MINOR)


@model
def holder_ph_m_75():
    return holder(PH_M[75], M6_MINOR)


@model
def holder_ph_m_100():
    return holder(PH_M[100], M6_MINOR)


@model
def holder_ph_1in():
    return holder(PH_IN["1"], Q20_MINOR)


@model
def holder_ph_1p5in():
    return holder(PH_IN["1.5"], Q20_MINOR)


@model
def holder_ph_2in():
    return holder(PH_IN["2"], Q20_MINOR)


@model
def holder_ph_3in():
    return holder(PH_IN["3"], Q20_MINOR)


@model
def holder_ph_4in():
    return holder(PH_IN["4"], Q20_MINOR)


@model
def base_ba1s_m():
    return base(BA_WIDTH_M, BA_THICK_M, M6_CLEARANCE)


@model
def base_ba1s():
    return base(BA_WIDTH_IN, BA_THICK_IN, Q20_CLEARANCE)


@model
def fork_cf125():
    return fork()


@model
def post_tr_m_20_light():
    return post_light(20)


@model
def post_tr_m_30_light():
    return post_light(30)


@model
def post_tr_m_40_light():
    return post_light(40)


@model
def post_tr_m_50_light():
    return post_light(50)


@model
def post_tr_m_75_light():
    return post_light(75)


@model
def post_tr_m_100_light():
    return post_light(100)


@model
def post_tr_m_150_light():
    return post_light(150)


@model
def post_tr_0p5in_light():
    return post_light(0.5 * 25.4)


@model
def post_tr_0p75in_light():
    return post_light(0.75 * 25.4)


@model
def post_tr_1in_light():
    return post_light(1 * 25.4)


@model
def post_tr_1p5in_light():
    return post_light(1.5 * 25.4)


@model
def post_tr_2in_light():
    return post_light(2 * 25.4)


@model
def post_tr_3in_light():
    return post_light(3 * 25.4)


@model
def post_tr_4in_light():
    return post_light(4 * 25.4)


@model
def post_tr_6in_light():
    return post_light(6 * 25.4)


@model
def holder_ph_m_20_light():
    return holder_light(PH_M[20])


@model
def holder_ph_m_30_light():
    return holder_light(PH_M[30])


@model
def holder_ph_m_40_light():
    return holder_light(PH_M[40])


@model
def holder_ph_m_50_light():
    return holder_light(PH_M[50])


@model
def holder_ph_m_75_light():
    return holder_light(PH_M[75])


@model
def holder_ph_m_100_light():
    return holder_light(PH_M[100])


@model
def holder_ph_1in_light():
    return holder_light(PH_IN["1"])


@model
def holder_ph_1p5in_light():
    return holder_light(PH_IN["1.5"])


@model
def holder_ph_2in_light():
    return holder_light(PH_IN["2"])


@model
def holder_ph_3in_light():
    return holder_light(PH_IN["3"])


@model
def holder_ph_4in_light():
    return holder_light(PH_IN["4"])


def _post_spec(fn, length, title, cls, sources):
    return Spec(model=fn, title=title, cls=cls, sources=sources, light=globals()[f"{fn.__name__}_light"],
                anchors={"top": Frame((0.0, 0.0, float(length))), "bottom": Frame((0.0, 0.0, 0.0))})


def _holder_spec(fn, size, cls, extra):
    height, depth, screw_at = size
    floor = height - depth
    return Spec(model=fn, title=f"Post holder, {height:g} mm", cls=cls, light=globals()[f"{fn.__name__}_light"],
                anchors={"bottom": Frame((0.0, 0.0, 0.0)), "bore_top": Frame((0.0, 0.0, height)),
                         "bore_floor": Frame((0.0, 0.0, floor)), "insert_max": Frame((0.0, 0.0, floor)),
                         "insert_min": Frame((0.0, 0.0, height - screw_at - PH_INSERT_PAST))},
                sources=[extra, "ph-od", "ph-bore", "ph-screw", "ph-knob", "ph-insert-min"])


def _base_spec(fn, width, thick, cls, key):
    return Spec(model=fn, title=f"Base, {BA_LENGTH} x {width} x {thick} mm", cls=cls,
                anchors={"bottom": Frame((0.0, 0.0, 0.0)), "top": Frame((0.0, 0.0, thick)),
                         "hole": Frame((0.0, 0.0, thick)), "slot": Frame((-BA_HOLE_AT + BA_SLOT_END / 2, 0.0, 0.0))},
                sources=[key, "ba1s-holes", "m6-clearance", "quarter20-clearance"])


METRIC = ["post-dia", "post-lengths", "post-cross-hole", "post-holes", "m4-minor", "m6-minor"]
IMPERIAL = ["post-dia", "post-lengths", "post-cross-hole", "post-holes", "n8-32-minor", "quarter20-minor"]
MODELS = {
    **{f"post_tr_m_{n}": _post_spec(globals()[f"post_tr_m_{n}"], n, f"Post, {n} mm, M4 top, M6 bottom",
                                    f"TR{n}/M-class", METRIC) for n in POSTS_M},
    **{f"post_tr_{i.replace('.', 'p')}in": _post_spec(globals()[f"post_tr_{i.replace('.', 'p')}in"], float(i) * 25.4,
                                                     f"Post, {i} in, 8-32 top, 1/4-20 bottom", f"TR{i}-class", IMPERIAL)
       for i in POSTS_IN},
    **{f"holder_ph_m_{n}": _holder_spec(globals()[f"holder_ph_m_{n}"], PH_M[n], f"PH{n}/M-class", "ph-series-m")
       for n in PH_M},
    **{f"holder_ph_{i.replace('.', 'p')}in": _holder_spec(globals()[f"holder_ph_{i.replace('.', 'p')}in"], PH_IN[i],
                                                         f"PH{i}-class", "ph-series-in") for i in PH_IN},
    "base_ba1s_m": _base_spec(base_ba1s_m, BA_WIDTH_M, BA_THICK_M, "BA1S/M-class", "ba1s"),
    "base_ba1s": _base_spec(base_ba1s, BA_WIDTH_IN, BA_THICK_IN, "BA1S-class", "ba1s-in"),
    "fork_cf125": Spec(model=fork_cf125, title="Clamping fork", cls="CF125-class",
                       anchors={"bottom": Frame((0.0, 0.0, 0.0)), "top": Frame((0.0, 0.0, CF_THICK)),
                                "slot": Frame((CF_OPENING_AT + CF_OPENING / 2 - CF_LENGTH + (CF_SLOT_FROM + CF_SLOT_TO) / 2,
                                               0.0, 0.0))},
                       sources=["cf125", "cf125-slot", "cf125-shape", "m6-clearance"]),
}


if __name__ == "__main__":
    for spec in MODELS.values():
        spec.model()
