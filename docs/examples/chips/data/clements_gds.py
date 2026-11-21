"""Make clements_mesh.gds: the universal 9-mode rectangular mesh of Clements et al., Optica 3, 1460 (2016), Fig. 1b,
in the open gdsfactory generic PDK, for the docs and the paper's figures. It is not a tapeout: each MZI carries one
heater (the internal phase) whose contacts are not routed to pads. Made with gdsfactory 9.48.0; the docs read the
GDS file, so they need no gdsfactory. From the repository root:

    python docs/examples/chips/data/clements_gds.py
"""

from pathlib import Path

import gdsfactory as gf

N = 9                 # modes: N (N - 1) / 2 = 36 MZIs
PITCH = 40.0          # um between modes; the MZI cell is 56 um tall, so two in a column clear by 24 um
RUN = 100.0           # um of S-bend between columns


def clements_mesh() -> gf.Component:
    """Column k holds the MZIs on the mode pairs (k % 2, k % 2 + 1), (k % 2 + 2, ...), as in the docs cell
    chips/03-clements-mesh.py. Mode m enters at y = m * PITCH; the lower mode of a pair takes the MZI's lower ports
    (o1 in, o4 out), the upper mode its upper ports (o2 in, o3 out). Every route is an S-bend from port to port."""

    c = gf.Component("clements_mesh")
    mzi = gf.components.mzi2x2_2x2_phase_shifter()
    coupler = gf.components.edge_coupler_silicon()
    length = mzi.ports["o3"].center[0] - mzi.ports["o1"].center[0]
    step = length + RUN
    ends = {}                                         # mode -> the port its light leaves by, so far
    for mode in range(N):                             # the coupler's tip (o2) is the facet; o1 meets the waveguide
        ref = c << coupler
        ref.drotate(180)                              # the facet faces left
        ref.dmove((-RUN, mode * PITCH))
        ends[mode] = ref.ports["o1"]
    for column in range(N):
        for low in range(column % 2, N - 1, 2):
            ref = c << mzi
            ref.dmove((column * step - mzi.ports["o1"].center[0], (low + 0.5) * PITCH))
            for mode, port_in, port_out in ((low, "o1", "o4"), (low + 1, "o2", "o3")):
                gf.routing.route_single_sbend(c, ends[mode], ref.ports[port_in], cross_section="strip")
                ends[mode] = ref.ports[port_out]
    for mode in range(N):
        ref = c << coupler                            # the facet faces right
        ref.dmove((N * step, mode * PITCH))
        gf.routing.route_single_sbend(c, ends[mode], ref.ports["o1"], cross_section="strip")
    return c


if __name__ == "__main__":
    gf.gpdk.PDK.activate()
    mesh = clements_mesh()
    mesh.write_gds(Path(__file__).with_name("clements_mesh.gds"))
