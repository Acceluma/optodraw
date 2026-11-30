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
put the raw file beside the packs and name it in `gds`. Leave out `detail`, `stack` or `gds` when the site
lacks its file; the element fails on a missing file.

## The stack

`--stack` takes a bundled name, a YAML file or a KLayout `.lyp`. With a `.lyp` or no stack, the viewer
guesses the heights and says so.

## What the server must allow

Every file comes from the page's origin, with no login or internet. Packs work under this policy:

```text
Content-Security-Policy: default-src 'self'; script-src 'self'; worker-src 'self'
```

A raw GDS file in the browser needs `'wasm-unsafe-eval'` in `script-src`, or the viewer says the policy blocks
WebAssembly. The 2D view was run only with no policy. From GDS Lens's code, it needs at least
`'wasm-unsafe-eval'` and `blob:` in `script-src`, `blob:` in `worker-src`, `data:` in `font-src` and
`style-src 'self' 'unsafe-inline'`. This list is not tested under a policy.

## Limits

The view's limit is 8,000,000 triangles; `budget` and `--budget` change it. `pack` thins the overview to
fit, so a large chip shows whole, less detailed. A raw GDS `src`, or a pack over the limit at 1 um, waits
for an area: press Detail here, or 3D of this area in 2D. A page holds one live 3D view, and Show in 3D on
another element moves it.
