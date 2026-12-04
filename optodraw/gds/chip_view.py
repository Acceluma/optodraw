"""The browser 3D chip viewer. :func:`stack_json` gives the one form of a layer stack that its page reads, made from
every stack source optodraw accepts. :func:`chip_html` is the viewer in one HTML file: three.js, ``chip3d.js``
(renderers/js), the chip packs and the stack, with nothing fetched. It writes the view's ``info()`` into a hidden
``#od-capture`` input once the chip is drawn (``{"ok": false, "error": message}`` on a failure, whose message the
page also shows as text), for headless checks. :func:`copy_viewer_files` writes the viewer as plain static files
for any web site, where it also reads a raw GDS or OASIS file through GDS Lens's parse worker, and where one tag,
``<optodraw-chip>``, shows a chip with its controls. :func:`main` is the command that prepares such a site:
``python -m optodraw.gds.chip_view copy`` and ``pack``."""

from __future__ import annotations

import argparse
import base64
import html as _html
import json
import sys
import time
import warnings
from collections.abc import Mapping
from os import PathLike
from pathlib import Path
from typing import Any

from optodraw.gds.chip_packing import TRIANGLE_BUDGET, Source, chip_packs, read_chip_pack
from optodraw.gds.layout_view import LayoutPreview
from optodraw.gds.parsers import LayerStackSpec, load_layer_stack, parse_klayout_lyp, stack_wafer
from optodraw.gds.styles import (
    GDS_LAYER_PALETTE,
    coerce_scalar,
    get_gdsfactory_layer_styles,
    material_preset_from_layer_name,
    material_preset_from_name,
    normalize_layer_stack,
)
from optodraw import __version__
from optodraw.materials import material_catalog
from optodraw.renderers.gds_lens import (
    GDS_LENS_VERSION,
    gds_lens_host_source,
    gds_lens_path,
    gds_lens_source,
    gds_lens_worker_source,
)
from optodraw.renderers.threejs_vendor import THREE_CORE_IMPORT, three_path, three_source

_MATERIAL_KEYS = ("color", "metalness", "roughness", "opacity", "transmission", "ior")
# the page behind the view: the 3D page's dark world and the editor's canvas, and the text on each (chip3d.js THEMES)
_BACKGROUNDS = {"dark": "#13171c", "light": "#f5f7fb"}
_TEXT_COLORS = {"dark": "#aab6c4", "light": "#586173"}
_LOOKS = ("distinct", "materials")
# the way forward the one-file page names for a chip over the budget: the page itself has no area control
_AREA_HINT = "Make a page of a smaller cell (cell=), or use the <optodraw-chip> element or the optodraw editor."
_CHIP3D = Path(__file__).parents[1] / "renderers" / "js" / "chip3d.js"
_ELEMENT = Path(__file__).parents[1] / "renderers" / "js" / "optodraw-chip.js"

# The bare import specifiers of the copied viewer files and their relative paths in the copy's flat folder.
_BARE_IMPORTS = {
    "chip3d.js": (('"three"', '"./three.module.js"'),
                  ('"three/addons/controls/OrbitControls.js"', '"./OrbitControls.js"'),
                  ('"three/addons/environments/RoomEnvironment.js"', '"./RoomEnvironment.js"')),
    "OrbitControls.js": (("from 'three'", "from './three.module.js'"),),
    "RoomEnvironment.js": (("from 'three'", "from './three.module.js'"),),
}
_NOTICE = """These files are the 3D chip viewer of optodraw {optodraw}, written by optodraw.gds.copy_viewer_files.

They include three.js {three} (MIT licence, LICENSE-three.txt) and GDS Lens {lens} (MIT licence,
LICENSE-gds-lens.md), each under its licence. THIRD-PARTY-LICENSES-gds-lens.md lists the code that GDS Lens
bundles, with its licences. gds-lens-parse-worker.js is GDS Lens's gds-lens-engine.js, a newline, then
gds-lens-worker.js.

In three files the import specifiers are made relative: in chip3d.js, OrbitControls.js and RoomEnvironment.js,
"three" and the three/addons paths become "./three.module.js", "./OrbitControls.js" and "./RoomEnvironment.js", so
a page loads them from this folder without an import map. optodraw-chip.js is the <optodraw-chip> element (a page
loads it with <script type="module" src="optodraw-chip.js"></script>) and gds-lens-host.js is optodraw's GDS Lens
host, which the element loads before gds-lens.js for its 2D view; both are optodraw's own, as chip3d.js is. The other
files are unchanged copies.
"""

# The start script. The two lines `const view = mountChipView(root, options);` and `capture(await view.ready);`
# stay together and alone: checks replace them to drive the view. `ms.page` is the time from the start of the
# navigation to the capture, so it holds the HTML parse, the module imports and the pack decode.
_START = """
const capture = (value) => {
  if (value && value.ms) value.ms.page = performance.now();
  document.getElementById("od-capture").value = JSON.stringify(value);
};
const decode = async (text) => { // base64 to an ArrayBuffer, natively where the browser can
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(text).buffer;
  const size = (text.length / 4) * 3 - (text.endsWith("==") ? 2 : text.endsWith("=") ? 1 : 0);
  try {
    const buffer = await (await fetch("data:application/octet-stream;base64," + text)).arrayBuffer();
    if (buffer.byteLength === size) return buffer; // a URL over the browser's length limit may give an empty body
  } catch (err) {
    // a browser that fetches no data: URL here: decode below
  }
  const raw = atob(text);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes.buffer;
};
const pack = (id) => { // a pack block's base64 text as an ArrayBuffer; the block leaves the page once read
  const node = document.getElementById(id);
  const text = node.textContent;
  node.remove();
  return decode(text);
};
try {
  const chip3d = await import("optodraw/chip3d"); // a dynamic import, so a failed load still reports
  const data = JSON.parse(document.getElementById("od-chip-data").textContent);
  const mountChipView = (container, options) => { // a view of this page stands at the page's height scale
    const view = chip3d.mountChipView(container, options);
    if (!view.dead) view.setZScale(data.heightScale); // a view whose WebGL start failed has no scene
    return view;
  };
  const root = document.getElementById("od-chip");
  const detail = document.getElementById("od-chip-detail") ? () => pack("od-chip-detail") : null;
  const options = { chip: await pack("od-chip-overview"), detail, stack: data.stack, theme: data.theme,
                    budget: data.budget, look: data.look, areaHint: data.areaHint };
  const view = mountChipView(root, options);
  capture(await view.ready);
} catch (err) {
  const error = String((err && err.message) || err);
  const note = document.createElement("p"); // in place of the view, which shows nothing when it cannot start
  note.className = "od-error";
  note.textContent = `The chip view could not start: ${error}`;
  document.getElementById("od-chip").replaceChildren(note);
  capture({ ok: false, error });
}
"""


def stack_json(stack: Any = None, lyp: str | PathLike | None = None) -> dict[str, Any] | None:
    """The layer stack as the JSON-safe dict the chip viewer reads: per ``"L/D"`` key the layer's name, ``zmin`` and
    ``thickness`` in um (None when the stack gives none), material preset, colour, opacity and visibility; the
    ``bodies`` under and over the layers, bottom first (see :func:`_bodies`); and the catalogue look of each preset
    the layers and bodies use. ``stack`` is a bundled stack name, a stack file (.yaml, .yml, .json, .lyt, or a .lyp,
    whose heights the browser guesses), a :class:`LayerStackSpec`, a mapping of layer styles, or a gdsfactory
    ``LayerStack``. Only a :class:`LayerStackSpec` (from a name or a file too) has bodies. None gives None.

    ``lyp`` is a KLayout .lyp file to read beside ``stack``, for a process that has both: each layer keeps the height
    and the material of ``stack`` and takes the name, the colour and the visibility of the .lyp. A .lyp entry with
    no name keeps the name of ``stack``. A layer that only the .lyp holds is listed with no height. With no
    ``stack``, the .lyp is the stack."""

    if stack is None:
        stack, lyp = lyp, None
    if stack is None:
        return None
    name, heights = "stack", "stack"
    if isinstance(stack, (str, PathLike)):
        path = Path(stack)
        name = path.stem
        if path.suffix.lower() == ".lyp" and path.is_file():
            # a .lyp holds colours and names, no heights; a hidden layer stays listed, switched off
            heights, stack = "guessed", parse_klayout_lyp(path, include_hidden=True)
        else:
            stack = load_layer_stack(stack)
    if isinstance(stack, LayerStackSpec):
        name, styles = stack.name or name, stack.styles
    elif isinstance(stack, Mapping):
        styles = stack
    elif hasattr(stack, "layers"):                                   # a gdsfactory LayerStack
        styles = get_gdsfactory_layer_styles(layer_stack=stack, aux_layer_depths={})     # only its own layers
        if not styles:
            raise TypeError(f"stack_json: a {type(stack).__name__} holds no gdsfactory layer levels")
    else:
        raise TypeError(f"stack_json: a {type(stack).__name__} is not a layer stack")

    styles = normalize_layer_stack(dict(styles))
    for spec, look in ({} if lyp is None else parse_klayout_lyp(lyp, include_hidden=True)).items():
        own = styles.get(spec)
        if own is None:
            styles[spec] = look                                      # no height: the viewer offers a guess
            continue
        if look["name"] == f"L{spec[0]}/{spec[1]}" and own.get("name"):
            look = {**look, "name": own["name"]}                     # the parser's stand-in for an entry with no name
        styles[spec] = {k: v for k, v in own.items() if k != "fill"} | {k: look[k] for k in ("name", "color", "visible")}

    layers: dict[str, dict[str, Any]] = {}
    # the keys GDSModel._resolve_layer_style reads (fill, z_offset, preset), so the 3D page and this viewer agree
    for index, ((layer, datatype), style) in enumerate(sorted(styles.items())):
        key = f"{layer}/{datatype}"
        label = str(style.get("name") or key)
        zmin = coerce_scalar(style.get("z_offset"))
        opacity = coerce_scalar(style.get("opacity"))
        layers[key] = {
            "name": label,
            "zmin": coerce_scalar(style.get("zmin")) if zmin is None else zmin,
            "thickness": coerce_scalar(style.get("thickness")),
            "material": (style.get("material_preset") or style.get("preset")
                         or material_preset_from_name(style.get("material")) or material_preset_from_layer_name(label)),
            "color": style.get("fill") or style.get("color") or GDS_LAYER_PALETTE[index % len(GDS_LAYER_PALETTE)],
            "opacity": 1.0 if opacity is None else opacity,
            "visible": style.get("visible") is not False,
        }
    catalog = material_catalog()
    bodies = _bodies(stack, catalog) if isinstance(stack, LayerStackSpec) else []
    used = sorted({entry["material"] for entry in [*layers.values(), *bodies]} & catalog.keys())
    materials = {preset: {k: catalog[preset][k] for k in _MATERIAL_KEYS if k in catalog[preset]} for preset in used}
    return {"name": name, "units": "um", "heights": heights, "layers": layers, "bodies": bodies,
            "materials": materials}


def _bodies(spec: LayerStackSpec, catalog: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The wafer of ``spec`` (:func:`stack_wafer`, the one the cross-section reads) as the viewer's bodies, bottom
    first: the substrate (key ``substrate``), each film (``box``, ``box2``, ...; the first is the buried oxide) and
    the fill over the highest film (``cladding``), each with its ``zmin`` and ``thickness`` in um, material preset
    and that preset's catalogue colour (None when it has none), and ``source``: "explicit" when the stack file gives
    its oxide envelope, "derived" when the parser worked it out from the layers. A body that is not thicker than 0
    is left out, and a stack whose oxide envelope is only the default has none."""

    if spec.oxide_source == "default":
        return []
    wafer = stack_wafer(spec)
    top = max((film.zmin + film.thickness for film in wafer.films),
              default=wafer.substrate.zmin + wafer.substrate.thickness)
    parts = [("substrate", "Substrate", wafer.substrate.name, wafer.substrate.material, wafer.substrate.zmin,
              wafer.substrate.thickness)]
    parts += [("box" if i == 0 else f"box{i + 1}", "Buried oxide" if i == 0 else "Film", film.name, film.material,
               film.zmin, film.thickness) for i, film in enumerate(wafer.films)]
    parts.append(("cladding", "Cladding", "", wafer.fill.material, top, wafer.fill.top - top))
    bodies = []
    for key, label, own, material, zmin, thickness in parts:
        preset = material_preset_from_name(material)
        if key == "box" and preset != "sio2":
            label = "Film"                            # the first film is a buried oxide only when it is an oxide
        named = own and own.lower() != label.lower()
        bodies.append({
            "key": key, "name": (own if label == "Film" else f"{label} ({own})") if named else label,
            "zmin": round(float(zmin), 6), "thickness": round(float(thickness), 6), "material": preset,
            "color": catalog.get(preset, {}).get("color") if preset else None, "source": spec.oxide_source,
        })
    return [body for body in bodies if body["thickness"] > 0]


def _base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _script_json(value: Any) -> str:
    """JSON for a ``<script>`` block with every ``<`` escaped (JSON.parse reads it back), so no string in the data,
    such as ``</script`` or ``<!--<script``, can change where the block ends."""
    return json.dumps(value).replace("<", "\\u003c")


def _module_url(source: str) -> str:
    return "data:text/javascript;base64," + _base64(source.encode("utf-8"))


def _import_map() -> str:
    """The page's import map: three.js, OrbitControls and chip3d.js as data: URLs. A data: module has no base URL
    for ``'./three.core.js'``, so three.module.js names its core by the bare ``'three/core'``."""
    module = three_source("three.module.js")
    if module.count(THREE_CORE_IMPORT) != 2:
        raise RuntimeError(f"three.module.js names {THREE_CORE_IMPORT} {module.count(THREE_CORE_IMPORT)} times, "
                           "not 2 (one import, one export)")
    imports = {
        "three": _module_url(module.replace(THREE_CORE_IMPORT, "'three/core'")),
        "three/core": _module_url(three_source("three.core.js")),
        "three/addons/controls/OrbitControls.js": _module_url(three_source("OrbitControls.js")),
        "three/addons/environments/RoomEnvironment.js": _module_url(three_source("RoomEnvironment.js")),
        "optodraw/chip3d": _module_url(_CHIP3D.read_text(encoding="utf-8")),
    }
    return _script_json({"imports": imports})


def chip_html(source: Source, stack: Any = None, *, lyp: str | PathLike | None = None, cell: str | None = None,
              title: str = "Chip",
              filename: str | PathLike | None = None, detail: bool = False, budget: int = TRIANGLE_BUDGET,
              theme: str = "dark", look: str = "distinct", height_scale: float = 1.0) -> str:
    """A one-file page that shows the GDS or OASIS chip ``source`` (a path or its bytes) in 3D, with nothing fetched.

    ``stack`` is any stack :func:`stack_json` reads; None guesses every layer's height. ``lyp`` is a KLayout .lyp
    file whose names and colours go on the layers of ``stack`` (:func:`stack_json`). ``cell`` draws that cell as
    the top. ``budget`` is the triangle budget of the overview pack and of the view. A chip over it even at the
    coarsest level gives a ``RuntimeWarning``; the page then shows only the chip's outline and a message that names
    the ways forward, because the page has no control that chooses an area. The detail pack, made when the overview
    is coarser than 0.002 um, is embedded only when ``detail`` is True, for a script added to the page: the page
    itself has no control that reads it. ``theme`` is ``"dark"`` or ``"light"``. ``look`` is ``"distinct"``, the
    Colours view, where every layer and body has a flat colour of its own, or ``"materials"``, the Materials view:
    the stack's colours and the catalogue's materials. ``height_scale``, from 0.1 to 100, draws every height that
    many times taller, so that thin films show; 1 is the true height. The page is returned, and written to
    ``filename`` when one is given."""

    if theme not in _BACKGROUNDS:
        raise ValueError(f"theme must be one of: {', '.join(_BACKGROUNDS)}")
    if look not in _LOOKS:
        raise ValueError(f"look must be one of: {', '.join(_LOOKS)}")
    try:
        scale = float(height_scale)
    except (TypeError, ValueError):
        scale = float("nan")
    if not 0.1 <= scale <= 100:
        raise ValueError(f"height_scale must be a number from 0.1 to 100, not {height_scale!r}")
    packs = chip_packs(source, cell=cell, budget=budget)
    header = read_chip_pack(packs["overview"])
    if header["over_budget"]:
        warnings.warn(f"chip_html: the chip is over the triangle budget of {budget:,} "
                      f"({header['triangles']['drawn']:,} triangles drawn), so the page shows only its outline. "
                      f"{_AREA_HINT}", RuntimeWarning, stacklevel=2)
    names = ("overview", "detail") if detail and "detail" in packs else ("overview",)
    data = _script_json({"stack": stack_json(stack, lyp), "theme": theme, "budget": budget, "look": look,
                         "heightScale": scale, "areaHint": _AREA_HINT})
    # a pack block holds plain base64 text (no "<" in it); the start script reads it, then removes the block
    blocks = "".join(f'<script type="text/plain" id="od-chip-{name}">{_base64(packs[name])}</script>\n'
                     for name in names)
    page = (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_html.escape(title)}</title>"
        f"<style>html, body {{ margin: 0; height: 100%; background: {_BACKGROUNDS[theme]}; }}"
        " #od-chip { width: 100vw; height: 100vh; }"
        f" .od-error {{ margin: 0; padding: 16px; color: {_TEXT_COLORS[theme]};"
        " font: 14px/1.4 -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }</style>\n"
        f'<script type="importmap">{_import_map()}</script>\n</head><body>\n'
        '<div id="od-chip"></div>\n<input type="hidden" id="od-capture" value="">\n'
        f'<script type="application/json" id="od-chip-data">{data}</script>\n{blocks}'
        f'<script type="module">{_START}</script>\n</body></html>\n'
    )
    if filename is not None:
        Path(filename).write_text(page, encoding="utf-8")
    return page


def _relative_imports(name: str, text: str) -> str:
    """The text of the viewer file ``name`` with each of its bare import specifiers made relative; each specifier
    must appear exactly once, so a changed file fails here and not in the browser."""

    for old, new in _BARE_IMPORTS.get(name, ()):
        if text.count(old) != 1:
            raise RuntimeError(f"{name} holds the import specifier {old} {text.count(old)} times, not once: "
                               "the copied viewer would keep a bare import")
        text = text.replace(old, new)
    return text


def copy_viewer_files(folder: str | PathLike) -> list[Path]:
    """The chip viewer as plain static files in ``folder`` (made when missing), for any web site: ``chip3d.js``, the
    element ``optodraw-chip.js``, the three.js modules, ``gds-lens.js``, optodraw's GDS Lens host as
    ``gds-lens-host.js``, GDS Lens's parse worker as ``gds-lens-parse-worker.js``, the licences and a ``NOTICE.txt``.
    The bare imports of ``chip3d.js`` and the three.js addons are made relative, so a page needs no import map:
    ``import { mountChipView } from "./chip3d.js"``, or one tag, ``<optodraw-chip src="chip.odchip">``, after
    ``<script type="module" src="optodraw-chip.js"></script>``. A second call writes the same files. Returns the
    written paths."""

    from optodraw.renderers.threejs_renderer import THREEJS_VERSION  # here: the renderer's imports reach this package

    lens = gds_lens_path().parent
    texts = {
        "chip3d.js": _CHIP3D.read_text(encoding="utf-8"),
        "optodraw-chip.js": _ELEMENT.read_text(encoding="utf-8"),
        **{name: three_source(name) for name in ("three.module.js", "three.core.js", "OrbitControls.js",
                                                 "RoomEnvironment.js")},
        "gds-lens.js": gds_lens_source(),
        "gds-lens-host.js": gds_lens_host_source(),
        "gds-lens-parse-worker.js": gds_lens_worker_source(),
        "LICENSE-three.txt": (three_path("three.module.js").parent / "LICENSE").read_text(encoding="utf-8"),
        "LICENSE-gds-lens.md": (lens / "LICENCE.md").read_text(encoding="utf-8"),
        "THIRD-PARTY-LICENSES-gds-lens.md": (lens / "THIRD-PARTY-LICENSES.md").read_text(encoding="utf-8"),
        "NOTICE.txt": _NOTICE.format(optodraw=__version__, three=THREEJS_VERSION, lens=GDS_LENS_VERSION),
    }
    texts = {name: _relative_imports(name, text) for name, text in texts.items()}   # a failed check writes no file
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, text in texts.items():
        path = folder / name
        path.write_text(text, encoding="utf-8", newline="")  # newline="": LF on every OS
        paths.append(path)
    return paths


def chip_preview(source: Source, stack: Any = None, *, width: int = 900, height: int = 600,
                 **kwargs: Any) -> LayoutPreview:
    """The page of :func:`chip_html` (which takes ``kwargs``) in a notebook cell, ``width`` x ``height`` pixels."""

    return LayoutPreview(chip_html(source, stack, **kwargs), width=width, height=height)


def _fail(message: str) -> int:
    print(f"chip_view: {message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    """The command ``python -m optodraw.gds.chip_view`` that prepares a web site for the viewer. ``copy FOLDER``
    writes the viewer's files (:func:`copy_viewer_files`). ``pack CHIP`` writes the chip packs of :func:`chip_packs`
    as ``<stem>.odchip`` and ``<stem>.detail.odchip``, and with ``--stack`` (and ``--lyp``) its Stack JSON (:func:`stack_json`) as
    ``<stem>.stack.json``, into ``-o DIR`` or the chip's own folder; it removes an older ``<stem>.detail.odchip``
    there when the new packs have no detail level. Each prints the files it wrote with their sizes. Returns 0, or 2
    (with one line on stderr) when no command is given, the folder is a file, or the chip, its cell or the stack does
    not load; a ``--budget`` below 1 is an argument error."""

    parser = argparse.ArgumentParser(prog="python -m optodraw.gds.chip_view",
                                     description="Prepare a web site for the optodraw chip viewer.")
    commands = parser.add_subparsers(dest="command", metavar="{copy,pack}")
    copy = commands.add_parser("copy", help="write the viewer's static files into FOLDER")
    copy.add_argument("folder", metavar="FOLDER")
    pack = commands.add_parser("pack", help="write the chip packs of a GDS or OASIS file")
    pack.add_argument("chip", metavar="CHIP")
    pack.add_argument("-o", dest="out", metavar="DIR", help="the folder for the files (default: the chip's folder)")
    pack.add_argument("--cell", metavar="NAME", help="the cell to draw as the top")
    pack.add_argument("--stack", metavar="NAME_OR_PATH",
                      help="a bundled stack name or a stack file (.yaml, or a KLayout .lyp) for <stem>.stack.json")
    pack.add_argument("--lyp", metavar="PATH",
                      help="a KLayout .lyp whose names and colours go on the layers of --stack")
    pack.add_argument("--budget", type=int, default=TRIANGLE_BUDGET, metavar="N",
                      help=f"the triangle budget of the overview pack (default: {TRIANGLE_BUDGET:,})")
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return 2
    if args.command == "copy":
        if Path(args.folder).is_file():
            return _fail(f"{args.folder} is a file, not a folder")
        sizes = {path.name: path.stat().st_size for path in copy_viewer_files(args.folder)}
        for name, size in sizes.items():
            print(f"{name}: {size / 1000:,.1f} kB")
        print(f"total: {sum(sizes.values()) / 1000:,.1f} kB in {len(sizes)} files")
        return 0

    if args.budget < 1:
        pack.error("--budget must be 1 or more")
    chip = Path(args.chip)
    out = Path(args.out) if args.out else chip.parent
    if out.is_file():                                                 # these checks come before the long read
        return _fail(f"-o: {out} is a file, not a folder")
    try:
        stack = stack_json(args.stack, args.lyp)
    except Exception as err:      # any cause (no such stack, bad YAML, a broken .lyp or .lyt, an unreadable file)
        first = (str(err) or type(err).__name__).splitlines()[0]
        named = " with ".join(filter(None, [args.stack, args.lyp]))
        return _fail(f"--stack: could not load {named}: {first}")
    start = time.perf_counter()
    try:
        packs = chip_packs(chip, cell=args.cell, budget=args.budget)
    except FileNotFoundError:
        return _fail(f"no chip file {chip}")
    except ValueError as err:                                         # the file has no cell of that name
        return _fail(str(err))
    seconds = time.perf_counter() - start
    out.mkdir(parents=True, exist_ok=True)
    for kind, data in packs.items():
        path = out / f"{chip.stem}{'' if kind == 'overview' else '.' + kind}.odchip"
        path.write_bytes(data)
        header = read_chip_pack(data)
        over = ", over the budget" if header["over_budget"] else ""
        print(f"{path.name}: {len(data) / 1000:,.1f} kB, tolerance {header['tolerance_um']:g} um, "
              f"{header['triangles']['drawn']:,} triangles drawn{over}")
    stale = out / f"{chip.stem}.detail.odchip"
    if "detail" not in packs and stale.is_file():
        stale.unlink()                         # else "Detail here" would build an older chip's geometry
        print(f"{stale.name}: removed, the new packs have no detail level")
    if stack is not None:
        path = out / f"{chip.stem}.stack.json"
        path.write_text(json.dumps(stack, separators=(",", ":")), encoding="utf-8")
        print(f"{path.name}: {path.stat().st_size / 1000:,.1f} kB")
    print(f"{seconds:.2f} s to read and pack {chip.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
