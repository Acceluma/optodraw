# A 20-mode processor on its test bench, after Taballione et al., Quantum 7, 1071 (2023), Fig. 2 (CC BY 4.0): a laser,
# a 1 x 20 fibre switch, the processor with a fibre array at each edge, and a photodiode on each output. As the source
# does, it draws four of the 20 channels and dots for the rest. The processor is the rectangular mesh above with all
# 20 modes, in an inset joined to its die
from optodraw import ChipSubstrate, FiberArray, FiberSwitch, Laser, Note, Page, Photodiode, Scene, ZoomLink

M, SHOWN = 20, 4
bench = Scene(title="Processor bench", platform="mixed")
laser = bench.add(Laser(center=(-48, 0), wavelength=1550, label="Laser", label_side="top"))
switch = bench.add(FiberSwitch(center=(-28, 0), outputs=SHOWN, length=24, label="1×20 FS", label_side="top"))
chip = bench.add(ChipSubstrate(center=(10, 0), length=12, width=8, chamfer=1, opacity=1.0, label="QPP",
                               label_side="top"))
left, _, right, _ = chip.drawn_box()
arrays = [bench.add(FiberArray(center=(left - 0.76, 0), count=SHOWN)),           # the polished faces meet the die
          bench.add(FiberArray(center=(right + 0.76, 0), angle=180, count=SHOWN))]
bench.route((laser, "out"), (switch, "in"), kind="fiber")
for k in range(1, SHOWN + 1):
    detector = bench.add(Photodiode(center=(36, (k - (SHOWN + 1) / 2) * 3.0), label="PDs" if k == SHOWN else "",
                                    label_side="top"))
    bench.route((switch, f"o{k}"), (arrays[0], f"f{k}"), kind="fiber", path_type="smooth")
    # the turned array numbers its fibres from the top: the top fibre feeds the top detector, so none cross
    bench.route((arrays[1], f"f{SHOWN + 1 - k}"), (detector, "in"), kind="fiber", path_type="smooth")
for array in arrays:
    bench.leave_open(array, *[f"o{k}" for k in range(1, SHOWN + 1)])             # the faces meet the chip's couplers
for x in (-11, 10, 36):                                                          # the channels not drawn
    bench.add(Note("...", center=(x, -9), angle=90))
bench.fit_frame(margin=3)
processor = clements(M)
for part in processor.walk():
    if type(part).__name__ == "EdgeCoupler":
        part.label = ""                                                      # 20 mode numbers would overlap
assert sum(type(p).__name__ == "MZI" for p in processor.walk()) == M * (M - 1) // 2 == 190
page = Page(width_mm=160)
(top,) = page.row([bench])
(inset,) = page.row([processor])
page.add(ZoomLink(top, chip, inset))
page
