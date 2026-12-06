# Catalogue hardware on a metric table: each post stands on a hole, each part in its catalogue mount
from optodraw import Beam, Iris, Laser, Lens, LensTube, OpticalTable, Photodiode, Scene

scene = Scene(title="A bench of catalogue hardware", platform="free_space")
table = scene.add(OpticalTable(length=180, width=60, holes="metric"))      # M6 holes on a 25 mm pitch
laser = scene.add(Laser(wavelength=532), on=(table, 4, 2))
iris = scene.add(Iris(), on=(table, 7, 2))
tube = scene.add(LensTube(length=10), on=(table, 10, 2))                    # an SM1 lens tube in its clamp
lens = scene.add(Lens(focal_length=50, form="plano"), on=(table, 13, 2))   # a plano-convex lens, f = 50 mm
diode = scene.add(Photodiode(), on=(table, 16, 2))
scene.add(Beam.through(laser, iris, tube, lens, diode, wavelength=532, width=0.6))
scene.fit_frame(margin=4)
scene
