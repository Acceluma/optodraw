The chip viewer shows a chip in 3D on any web page, with no build step and no internet at view time.

## Prepare

On the server, install optodraw, copy the viewer and pack each chip:

```bash
pip install optodraw
python -m optodraw.gds.chip_view copy static/optodraw-chip
python -m optodraw.gds.chip_view pack chip.gds -o static/chips --stack gdsfactory_generic
```

This writes `chip.odchip`, `chip.stack.json` with `--stack`, and `chip.detail.odchip` when the overview is
coarser than 0.002 um.

```python
import json
from pathlib import Path
from optodraw.gds import chip_packs, stack_json

Path("static/chips").mkdir(parents=True, exist_ok=True)
packs = chip_packs("chip.gds")
Path("static/chips/chip.odchip").write_bytes(packs["overview"])
if "detail" in packs:
    Path("static/chips/chip.detail.odchip").write_bytes(packs["detail"])
Path("static/chips/chip.stack.json").write_text(json.dumps(stack_json("gdsfactory_generic")))
```

## Embed

Add the script tag and an element per chip:

```html
<script type="module" src="/static/optodraw-chip/optodraw-chip.js"></script>
<optodraw-chip src="/static/chips/chip.odchip" detail="/static/chips/chip.detail.odchip"
               gds="/static/chips/chip.gds" stack="/static/chips/chip.stack.json"></optodraw-chip>
```

`src` is the chip pack or a raw GDS file. With `detail`, Detail here builds the area from the detail pack. For 2D,
name the raw file in `gds`. Leave out an attribute whose file is missing. `look="materials"` starts in
Materials.

## The stack

`--stack` takes a bundled name, a YAML file or a `.lyp`; `--lyp` adds `.lyp` names and colours, as does the
`lyp` attribute. With no heights, the viewer guesses and says so.

Edit, in the layer panel, sets a layer's name, height and material. Download stack saves a YAML file that
`--stack` reads. `element.stack` holds the stack; a `stack-change` event carries it after each edit.

## What the server must allow

Every file comes from the page's origin, so the site's login applies. Packs work under this policy:

```text
Content-Security-Policy: default-src 'self'; script-src 'self'; worker-src 'self'
```

A raw GDS file in the browser needs `'wasm-unsafe-eval'` in `script-src`. From GDS Lens's code (not tested),
2D also needs `blob:` in `script-src` and `worker-src`, `data:` in `font-src` and
`style-src 'self' 'unsafe-inline'`.

## Limits

The view draws at most 8,000,000 triangles; `budget` changes that. `pack` thins the overview to `--budget`
(at most the view's limit), so a large chip shows whole. A raw GDS `src` over the limit, or a pack over it at
1 um, shows its outline: zoom in and press Detail here, or zoom in on 2D and press 3D. One 3D view is live on a
page; Show in 3D moves it.
