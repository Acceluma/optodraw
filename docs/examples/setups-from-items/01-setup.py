# A setup from a made-up item list: a laser and its detector, an amplifier and a splitter, a power supply
import tempfile
from pathlib import Path

from optodraw import Beam, Inventory, OpticalTable, Scene

# the list as a spreadsheet saves it, made-up items of a made-up maker; a JSON list of records reads the same way
folder = tempfile.TemporaryDirectory()          # removed when Python exits
items = Path(folder.name) / "items.csv"
items.write_text("""\
code,name,manufacturer,model_number,kind,status,width_mm,depth_mm,height_mm
OPT-1,Green laser,Acme,AL-532,Laser,in use,,,
OPT-2,Detector,Acme,AD-10,Photodetector,in use,,,
OPT-3,Amplifier,Acme,AF-20,EDFA,in use,,,
OPT-4,Splitter,Acme,FS-50,Fiber Splitter,in use,,,
OPT-5,Power supply,Acme,PS-30,DC Power Supply,in repair,250,300,120
""")
inventory = Inventory.load(items)
# one part per item on a 30 x 20 in table (10 units = 1 in), not connected yet: the tall supply stands at the back,
# the other parts in a row in front of it
scene = Scene.from_items(inventory, ["OPT-1", "OPT-2", "OPT-3", "OPT-4", "OPT-5"],
                         table=OpticalTable(length=300, width=200))
table, laser, detector, amplifier, splitter, supply = scene.root.children
detector.transform.position.y = laser.transform.position.y      # a row lines up its tops; this puts it on the beam
scene.route((amplifier, "out"), (splitter, "in1"), kind="fiber")
scene.add(Beam((laser, "out"), (detector, "in"), wavelength=laser.wavelength))
print(scene.check_items(inventory))             # the power supply is in repair
for link in scene.connections():                # each end: the item code, the part id, the part type and the port
    print(link)
scene.fit_frame(margin=10)
scene
