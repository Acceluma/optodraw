# Light through the mesh: in at mode 1, out at mode 5, set by the heater powers (a model value: pi per 20 mW)
from optodraw.animation_engine import spectrum
from optodraw.animation_engine.ids import scene_ids
from optodraw.animation_engine.inputs import InputSignal

sid = scene_ids(scene)
mzis = {(round(p.world_position.x / STEP), round(p.world_position.y / PITCH + (N - 2) / 2)): sid[id(p)]
        for p in scene.walk() if type(p).__name__ == "MZI"}            # (column, lower mode) -> the MZI's id
# up one mode in columns 1 to 4 (0 mW, the cross state), then straight on at mode 5 (20 mW, the bar state)
heaters = {f"heater:{mzis[(k, k)]}": 0.0 for k in range(4)}
heaters |= {f"heater:{mzis[(k, 4 - k % 2)]}": 20.0 for k in range(4, N)}
light = ["port:edgecoupler1:f1"]                                      # in at mode 1
scene.metadata["animation"] = {"look": "field", "inputs": light, "params": heaters}   # crests on the lit path
power = spectrum(scene, start_nm=1550, stop_nm=1550, points=1, params=heaters,
                 inputs=[InputSignal(port) for port in light]).power
out = {port: float(p[0]) for port, p in power.items() if p[0] > 1e-6}
assert out.get(f"edgecoupler{N + 5}:f1", 0.0) > 0.99 * sum(out.values()), out    # it all leaves at mode 5
scene
