# browser: no (the cross-section engine needs shapely and PyYAML, which the browser Python does not load)
# The same mesh as a GDS in the open gdsfactory generic PDK, made for this page by data/clements_gds.py and not a
# fabricated chip: one heater on each MZI, its contacts not routed to pads. The die in 3D and a cut across a heater
from pathlib import Path

from optodraw.gds import cross_section, load_gds_layout

layout = load_gds_layout(Path("docs/examples/chips/data/clements_mesh.gds"))
heaters = [poly for r in layout.layer_records if tuple(r.spec) == (47, 0) for poly in r.polygons]   # HEATER layer
columns = {round(min(x for x, _ in poly)) for poly in heaters}
assert (len(heaters), len(columns)) == (N * (N - 1) // 2, N)          # 36 MZIs in 9 columns, as in Fig. 1b
die, model = layout.build_scene(title="Clements mesh, GDS")
# the cut: across the heater arm of the first MZI in column 1, at x = 145 um
xs = cross_section(layout, "gdsfactory_generic", ((145, 32), (145, 53)))
assert xs.check() == [], xs.check()
assert not xs.regions["HEATER"].is_empty                                # the cut crosses the heater
xs.svg()
