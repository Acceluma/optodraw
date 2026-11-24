"""Lab hardware from CAD models: tables, posts, mounts and the user's own vendor files.

The models are built with build123d scripts in ``cad/models`` and shipped as GLB files with a manifest in
``optodraw/assets/models``; optodraw reads them and never needs a CAD kernel. The 3D view keeps 10 units = 1 in.
"""

MM_PER_UNIT = 2.54          # the 3D view's unit: a Ø1 in optic is 10 units
