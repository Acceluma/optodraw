"""The hole cells of optical tables and breadboards: one square of the top skin with one tapped hole.

The 3D view repeats a cell over the table's grid, so a table of any size shows real holes for the cost of one
small mesh. A tapped hole is drawn as a plain bore at the thread's minor diameter, with the chamfer at its mouth.
"""

import build123d as bd
from cad import model

from _common import Frame, Spec

METRIC_PITCH = 25.0             # src: grid-metric-pitch
M6_MINOR = 4.917                # src: m6-minor
IMPERIAL_PITCH = 25.4           # src: grid-imperial-pitch
Q20_MINOR = 4.975               # src: quarter20-minor
SKIN = 4.8                      # src: table-skin
MOUTH_CHAMFER = 0.5             # src: hole-chamfer
STEEL = "#b9bec4"


def hole_cell(pitch: float, bore: float, skin: float, chamfer: float):
    """A ``pitch`` square of skin, top face at z = 0, with one hole through it on the z axis."""

    plate = bd.Box(pitch, pitch, skin, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
    plate = plate - bd.Cylinder(bore / 2.0, skin, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
    mouth = plate.edges().filter_by(bd.GeomType.CIRCLE).sort_by(bd.Axis.Z)[-1]
    plate = bd.chamfer(mouth, chamfer)
    plate.label = "cell"
    plate.color = STEEL
    return plate


@model
def table_cell_m6_25():
    return hole_cell(METRIC_PITCH, M6_MINOR, SKIN, MOUTH_CHAMFER)


@model
def table_cell_q20_1in():
    return hole_cell(IMPERIAL_PITCH, Q20_MINOR, SKIN, MOUTH_CHAMFER)


# A lab table repeats its cell thousands of times: 30 segments round the bore (12 degrees) keep the hole round to
# the eye at a third of the triangles of the default mesh.
MODELS = {
    "table_cell_m6_25": Spec(
        model=table_cell_m6_25, title="Metric table hole cell (M6 on 25 mm)", cls="metric optical table",
        anchors={"top": Frame((0.0, 0.0, 0.0)), "hole": Frame((0.0, 0.0, 0.0))},
        sources=["grid-metric-pitch", "m6-minor", "table-skin", "hole-chamfer"], fine={"tolerance": 0.05, "angle": 12}),
    "table_cell_q20_1in": Spec(
        model=table_cell_q20_1in, title="Imperial table hole cell (1/4-20 on 1 in)", cls="imperial optical table",
        anchors={"top": Frame((0.0, 0.0, 0.0)), "hole": Frame((0.0, 0.0, 0.0))},
        sources=["grid-imperial-pitch", "quarter20-minor", "table-skin", "hole-chamfer"], fine={"tolerance": 0.05, "angle": 12}),
}


if __name__ == "__main__":
    table_cell_m6_25()
    table_cell_q20_1in()
