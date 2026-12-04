The chip viewer shows a chip in 3D on any web page, with no build step and no internet at view time.

## Prepare

On the server, install optodraw, copy the viewer once and pack each chip:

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
name the raw file in `gds`. Leave out `detail`, `stack` or `gds` when its file is missing. The toolbar switches
between the Colours and Materials views; `look="materials"` starts in Materials.

## The stack

`--stack` takes a bundled name, a YAML file or a KLayout `.lyp`. With a `.lyp` or no stack, the viewer
guesses the heights and says so.

A process often has both files. `--stack process.yaml --lyp process.lyp` (in Python, `stack_json(stack, lyp=...)`
and `chip_html(gds, stack, lyp=...)`) takes the heights and the materials from the stack file, and the names, the
colours and the hidden layers from the `.lyp`. A layer that only the `.lyp` holds is listed with no height.

## What the server must allow

Every file comes from the page's origin, so the site's login applies. Packs work under this policy:

```text
Content-Security-Policy: default-src 'self'; script-src 'self'; worker-src 'self'
```

A raw GDS file in the browser needs `'wasm-unsafe-eval'` in `script-src`, or the viewer says the policy blocks
WebAssembly. The 2D view was run only with no policy. From GDS Lens's code, it needs at least
`'wasm-unsafe-eval'` and `blob:` in `script-src`, `blob:` in `worker-src`, `data:` in `font-src` and
`style-src 'self' 'unsafe-inline'`.

## Limits

The view draws at most 8,000,000 triangles; `budget` changes that. `pack` thins the overview to fit
`--budget`, so a large chip shows whole, coarser; keep `--budget` at or below the view's limit. A raw GDS
`src` over the limit, or a pack over it at 1 um, shows its outline: zoom in and press Detail here, or, with
`gds`, 3D of this area in 2D. One 3D view is live on a page; Show in 3D moves it.
