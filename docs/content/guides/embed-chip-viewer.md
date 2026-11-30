The chip viewer shows a chip in 3D inside any web page, with no build step and no internet at view time.

## Prepare

Install optodraw on the server and copy the viewer, with its licences, into the site once:

```bash
pip install optodraw
python -m optodraw.gds.chip_view copy static/optodraw-chip
```

Pack each chip when it is uploaded:

```bash
python -m optodraw.gds.chip_view pack chip.gds -o static/chips --stack gdsfactory_generic
```

This writes `chip.odchip` and `chip.stack.json`, and `chip.detail.odchip` for a chip too large to pack at
full detail. From Python, `chip_packs` gives the packs and `stack_json` gives the stack:

```python
import json
from pathlib import Path
from optodraw.gds import chip_packs, stack_json

packs = chip_packs("chip.gds")
for kind, data in packs.items():
    Path(f"static/chips/chip{'' if kind == 'overview' else '.' + kind}.odchip").write_bytes(data)
Path("static/chips/chip.stack.json").write_text(json.dumps(stack_json("gdsfactory_generic")))
```

## Embed

Put one script tag on the page, and one element for each chip:

```html
<script type="module" src="/static/optodraw-chip/optodraw-chip.js"></script>
<optodraw-chip src="/static/chips/chip.odchip" detail="/static/chips/chip.detail.odchip"
               gds="/static/chips/chip.gds" stack="/static/chips/chip.stack.json"></optodraw-chip>
```

`src` is the chip pack. `detail` adds Detail here, which builds the area in view from the detail pack. `gds`, the
raw file, adds the 2D view. `src` can also name a raw GDS file.

## The stack

`--stack` takes a bundled stack name, a stack YAML file or a KLayout `.lyp` file (see
[GDS layouts](/gds/)). With a `.lyp` file or no stack, the viewer guesses the heights and says so.

## What the server must allow

The viewer loads every file from the page's own origin. It needs no login and no internet. Packs work under
this policy:

```text
Content-Security-Policy: default-src 'self'; script-src 'self'; worker-src 'self'
```

A raw GDS file in the browser needs WebAssembly, so `script-src` must also allow `'wasm-unsafe-eval'`.
Without it, the viewer says that the policy blocks WebAssembly. The 2D view runs with no policy. GDS Lens's
code shows that it needs at least `'wasm-unsafe-eval'` in `script-src`, `blob:` in `worker-src` and inline
styles (`style-src 'self' 'unsafe-inline'`). This list is not tested under a policy.

## Limits

The view draws at most 8,000,000 triangles. A larger chip waits for an area: open 2D, frame the area and press
3D of this area. A page holds one live 3D view. Any other element shows Show in 3D, which moves the view
there.
