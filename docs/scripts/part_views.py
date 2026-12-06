"""Each part's 1D, 2D and 3D pictures for the parts page, at the part's default size.

The 1D and 2D drawings come from every site build (a few seconds). The 3D pictures need Chrome and take about
eight minutes, so git keeps them in ``docs/public/parts-3d``, as it keeps the hero's; run this again with ``--3d``
when the 3D look of a part changes:

    python docs/scripts/part_views.py         # the 1D and 2D drawings and docs/src/data/part-views.json
    python docs/scripts/part_views.py --3d    # the 3D pictures as well
"""

from __future__ import annotations

import json
import sys
import tempfile
import warnings
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1]
DRAWN = DOCS / "public" / "parts"
SOLID = DOCS / "public" / "parts-3d"
CAMERA = (0.75, -1.0, 0.55)


def draw(name: str, out: Path = DRAWN, solid: bool = False) -> list[str]:
    """Write the part's 1D and 2D drawings to ``out`` (and with ``solid`` its 3D picture); return its views."""

    from optodraw.notebook_1d import render_notebook_1d
    from optodraw.registry import build_component
    from optodraw.symbols.schematic import build_schematic

    try:
        scene = build_component(name).preview_scene(padding=2.0).fit_frame(2.0, grid=1.0)   # the frame round the drawing
    except TypeError:                                         # a part that needs a file (GDSModel, CustomModel)
        return []
    if not (scene.width and scene.height):                    # a link with no ends yet (Beam, Route) draws nothing
        return []
    out.mkdir(parents=True, exist_ok=True)
    views = []
    if build_schematic(scene).items:                          # annotations have no 1D symbol
        (out / f"{name}-1d.svg").write_text(render_notebook_1d(scene), encoding="utf-8")
        views.append("1d")
    scene.render_svg(str(out / f"{name}-2d.svg"))
    views.append("2d")
    picture = SOLID / f"{name}.webp"
    if solid:
        _picture(scene, picture)
    return views + ["3d"] if picture.exists() else views


def _picture(scene, picture: Path) -> None:
    """The 3D view on a clear background as a small WebP; none for a part with nothing to show in 3D."""

    from PIL import Image

    with tempfile.TemporaryDirectory() as folder:
        png = Path(folder) / "view.png"
        scene.render_3d_image(str(png), engine="viewer", background="none", width=240, height=180, scale=1.0,
                              camera=CAMERA)
        image = Image.open(png)
        if image.getchannel("A").getbbox() is None:
            picture.unlink(missing_ok=True)
            return
        picture.parent.mkdir(parents=True, exist_ok=True)
        image.save(picture, quality=82, method=6)


def main(solid: bool) -> dict[str, list[str]]:
    warnings.simplefilter("ignore")
    from optodraw.registry import component_registry

    views = {name: draw(name, solid=solid) for name, spec in sorted(component_registry().items()) if spec.creatable}
    out = DOCS / "src" / "data" / "part-views.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(views, indent=1) + "\n", encoding="utf-8")
    return views


if __name__ == "__main__":
    shown = main("--3d" in sys.argv)
    print(f"{len(shown)} parts, {sum('3d' in v for v in shown.values())} with a 3D picture")
