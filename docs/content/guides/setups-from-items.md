Build a lab setup from your list of real items. Each part keeps its item, and the scene gives back its items and
links as data.

## The list

A list is a CSV file or a JSON list of records. Each item needs its own `code`. optodraw also reads `name`,
`manufacturer`, `model_number`, `kind`, `category`, `status`, `url`, `width_mm`, `depth_mm`, `height_mm`, a `part`
type and `ports`, and skips columns it does not know.

```text
code,name,manufacturer,model_number,kind,status,width_mm,depth_mm,height_mm
OPT-1,Green laser,Acme,AL-532,Laser,in use,,,
OPT-5,Power supply,Acme,PS-30,DC Power Supply,in repair,250,300,120
```

## Build a setup

```python
from optodraw import Inventory, Scene

inventory = Inventory.load("items.csv")         # or a .json file, or an http(s) URL
scene = Scene.from_items(inventory, ["OPT-1", "OPT-2", "OPT-5"])
```

`Scene.from_items` puts one part per code on a table and connects nothing. A vendor `model_number` (`SM1L10`)
gives that vendor part. Otherwise the `kind` picks: "EDFA" gives a `FiberAmplifier`. Any other item is an `Equipment`, a box with the row's size and `ports`, such as
`"in:fiber"`. Every part takes `item=`. The example
`docs/examples/setups-from-items/01-setup.py` adds a fibre and a beam.

## What the scene gives back

- `scene.items()`: the item of each part.
- `scene.connections()`: a record for each route and beam hop. Each end names its item code, part id, part type
  and port.
- `scene.check_items(inventory)`: the faults as text, such as an item on two parts, a code not in the list, a
  retired item or a part with no item.
- `scene.refresh_items(inventory)`: each part takes its item as the list has it now.

## In the editor

| Setting | Value |
|---|---|
| `OPTODRAW_INVENTORY` | The list file, or an http(s) URL |
| `OPTODRAW_INVENTORY_MODELS` | The model map: one part, size and look per model number |
| `OPTODRAW_INVENTORY_LINK` | A link with `{code}` to an item's page |

```bash
OPTODRAW_INVENTORY=items.csv optodraw-gui
```

The palette has an Inventory group: a click adds an item's part. Add items, in the workspace menu, takes
pasted codes. The inspector shows a part's item. With no list set, nothing changes.
