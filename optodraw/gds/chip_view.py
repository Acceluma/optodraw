"""The browser 3D chip viewer. :func:`stack_json` gives the one form of a layer stack that its page reads, made from
every stack source optodraw accepts."""

from __future__ import annotations

from collections.abc import Mapping
from os import PathLike
from pathlib import Path
from typing import Any

from optodraw.gds.parsers import LayerStackSpec, load_layer_stack, parse_klayout_lyp
from optodraw.gds.styles import (
    GDS_LAYER_PALETTE,
    coerce_scalar,
    get_gdsfactory_layer_styles,
    material_preset_from_layer_name,
    material_preset_from_name,
    normalize_layer_stack,
)
from optodraw.materials import material_catalog

_MATERIAL_KEYS = ("color", "metalness", "roughness", "opacity", "transmission", "ior")


def stack_json(stack: Any = None) -> dict[str, Any] | None:
    """The layer stack as the JSON-safe dict the chip viewer reads: per ``"L/D"`` key the layer's name, ``zmin`` and
    ``thickness`` in um (None when the stack gives none), material preset, colour, opacity and visibility, and the
    catalogue look of each preset the layers use. ``stack`` is a bundled stack name, a stack file (.yaml, .yml,
    .json, .lyt, or a .lyp, whose heights the browser guesses), a :class:`LayerStackSpec`, a mapping of layer
    styles, or a gdsfactory ``LayerStack``. None gives None."""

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

    layers: dict[str, dict[str, Any]] = {}
    # the keys GDSModel._resolve_layer_style reads (fill, z_offset, preset), so the 3D page and this viewer agree
    for index, ((layer, datatype), style) in enumerate(sorted(normalize_layer_stack(dict(styles)).items())):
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
    used = sorted({entry["material"] for entry in layers.values()} & catalog.keys())
    materials = {preset: {k: catalog[preset][k] for k in _MATERIAL_KEYS if k in catalog[preset]} for preset in used}
    return {"name": name, "units": "um", "heights": heights, "layers": layers, "materials": materials}
