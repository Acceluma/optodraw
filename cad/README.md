# CAD models

## Models optodraw draws (`cad/models/`)

Lab hardware (table hole cells, posts, holders, mounts) is modelled in build123d with the text-to-cad `cad`
library and drawn by optodraw from the exported GLB files:

1. One script per family in `cad/models/`; each declares `MODELS = {id: Spec(...)}` (`_common.py`) with the
   model's anchors (where other parts join it, in mm, +Z up) and its source keys.
2. Every dimension is a module constant with `# src: <key>`, and `SOURCES.md` has the row for that key.
3. `cad run cad/build_models.py` (all) or `cad run cad/build_models.py <word>` (the ids that contain it) writes
   `optodraw/assets/models/<id>.glb`, `<id>.lod.glb` and `manifest.json`. Commit them: optodraw never imports
   build123d. The cad server must be running (`cad server start`).

## Reference scripts

Note (2026-11-23): `km100_mount.py` assumed a 38.1 mm square plate; the KM100 drawing gives a 49.9 mm outline
(`SOURCES.md`, `km100-outline`). The replicas in `cad/models/` follow the drawings.

These older scripts **measure** real hardware so that the primitive shapes optodraw still draws for other parts
are proportioned correctly, rather than guessed by eye.

The workflow:

1. Model the part to catalogue dimensions with `build123d` (mm).
2. Print the ratios optodraw actually needs — everything relative to the optic
   diameter, since components are parameterised by `aperture`.
3. Encode those ratios as class constants on the component, with the source
   noted, so the drawn part scales correctly at any aperture.

`km100_mount.py` — a Ø1in kinematic mirror mount. Its ratios feed
`Periscope._PLATE`, `_FRONT_T`, `_PLATE_GAP`, `_BACK_T`, `_ADJ_R`, `_KNOB_D`
and `_KNOB_T`. Eyeballing them had the mount 3.6x too shallow with pinhead
adjusters.

Requires `build123d` (pulls the OpenCascade kernel). It is a development
dependency for authoring components — optodraw itself does not import it.

`post_assembly.py` — Ø1/2in post, post holder and pedestal base. Its ratios feed
the renderer's `OPTIC_UNIT`/`POST_R`/`HOLDER_R`/`PED_BASE_R` constants and the
mounting-hole pitch on boards. All of that mounting hardware was ~4x too small
against the optics it carries.
