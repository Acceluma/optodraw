"""A lab's real items in optodraw: ``Item``, the record of one item, which a part keeps as its ``item`` and the scene
file saves with the part; ``Inventory``, a lab's list of items, read from records, a JSON or CSV file or one GET of a
URL; the part for an item (``Inventory.part``, ``KINDS``, ``needs_item``); and the item data of a scene, which the
``Scene`` methods ``from_items``, ``items``, ``connections``, ``check_items`` and ``refresh_items`` give."""

from __future__ import annotations

import csv
import http.client
import io
import json
import math
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Iterator, Mapping

from optodraw.core.component import NON_PART_TYPES, Component, Group
from optodraw.core.transform import Vec3

if TYPE_CHECKING:
    from optodraw.core.scene import Scene

_NO_CODE = "an item needs a code"

# The keys a record may use for each field, read in this order. Generic names only: a site with other field names
# maps them to these in its own code.
_KEYS: dict[str, tuple[str, ...]] = {
    "code": ("code",),
    "ref": ("ref", "id"),
    "name": ("name",),
    "manufacturer": ("manufacturer",),
    "model_number": ("model_number", "part_number"),
    "kind": ("kind", "type"),
    "category": ("category",),
    "status": ("status",),
    "url": ("url",),
}
_SIZE_KEYS = ("width_mm", "depth_mm", "height_mm")


@dataclass(frozen=True)
class Item:
    """One physical item of a lab's list: its ``code`` (unique in the list), the id of its record (``ref``, which
    stays when the code changes), its name, manufacturer, model number, kind, category, status and link, and its real
    size ``size_mm`` = (width, depth, height) in mm when the list gives one."""

    code: str
    ref: str = ""
    name: str = ""
    manufacturer: str = ""
    model_number: str = ""
    kind: str = ""
    category: str = ""
    status: str = ""
    url: str = ""
    size_mm: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if not self.code:
            raise ValueError(_NO_CODE)
        if self.size_mm is not None:
            try:                                    # a text such as "254" is no size: it would give 2, 5 and 4
                size = () if isinstance(self.size_mm, str) else tuple(float(v) for v in self.size_mm)
            except (TypeError, ValueError):
                size = ()
            if len(size) != 3 or not all(math.isfinite(v) and v > 0 for v in size):
                raise ValueError(f"item {self.code}: size_mm is (width, depth, height), three numbers in mm above 0, "
                                 f"not {self.size_mm!r}")
            object.__setattr__(self, "size_mm", size)

    def to_dict(self) -> dict[str, Any]:
        """The fields that are not empty, as the scene file keeps them."""

        data = {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) not in ("", None)}
        if "size_mm" in data:
            data["size_mm"] = list(data["size_mm"])
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Item:
        """The item of one record: a row of a list or the ``item`` of a part in a scene file. It reads the generic
        keys only (``_KEYS``, and the size as ``size_mm`` or ``width_mm``, ``depth_mm`` and ``height_mm``) and
        ignores any other key. A record with no code raises ValueError."""

        def first(keys: tuple[str, ...]) -> str:
            for key in keys:
                value = data.get(key)
                if value is not None and str(value).strip():
                    return str(value).strip()
            return ""

        size = data.get("size_mm")
        if size is None and any(data.get(key) not in (None, "") for key in _SIZE_KEYS):
            size = [data.get(key) for key in _SIZE_KEYS]
        return cls(**{name: first(keys) for name, keys in _KEYS.items()}, size_mm=size)


def as_item(value: Item | Mapping[str, Any]) -> Item:
    """``value`` as an ``Item``: one already, or a record (``Item.from_dict``)."""

    if isinstance(value, Item):
        return value
    if isinstance(value, Mapping):
        return Item.from_dict(value)
    raise TypeError(f"item= takes an Item or a dict, got {type(value).__name__}")


# The part for an item of a kind: a kind word (lower case, single spaces) to a registry type and its values. A kind
# with no part of its own in optodraw (a single-board computer) is an Equipment box.
KINDS: dict[str, tuple[str, dict[str, Any]]] = {
    "mirror": ("Mirror", {}),
    "lens": ("Lens", {}),
    "beamsplitter": ("BeamSplitter", {}),
    "waveplate": ("WavePlate", {}),
    "optical filter": ("Filter", {}),
    "diffraction grating": ("Grating", {}),
    "kinematic mount": ("KinematicMount", {}),
    "translation stage": ("TranslationStage", {}),
    "rotation mount": ("RotationStage", {}),
    "optical breadboard": ("Breadboard", {}),
    "laser": ("Laser", {}),
    "tunable laser": ("Laser", {}),
    "laser driver": ("LaserDriver", {}),
    "edfa": ("FiberAmplifier", {}),
    "fiber amplifier": ("FiberAmplifier", {}),
    "fiber splitter": ("FiberCoupler", {}),
    "fiber coupler": ("FiberCoupler", {}),
    "polarization controller": ("PolarizationController", {}),
    "photodetector": ("AmplifiedPhotodetector", {}),
    "cmos camera": ("CMOSCamera", {}),
    "optical spectrum analyzer": ("OSA", {}),
    "oscilloscope": ("Oscilloscope", {}),
    "function generator": ("WaveformGenerator", {}),
    "smu": ("SMU", {}),
    "power meter head": ("PowerMeter", {}),
    "fpga board": ("FPGABoard", {}),
    "desktop pc": ("Computer", {}),
    "single-board computer": ("Equipment", {}),
    "tec controller": ("LaserDriver", {}),
}

# The hardware that holds or carries the parts of a setup: tables and plates, posts, mounts with no optic of their
# own, stages used as mounts, cage parts, tubes, adapters, clamps and brackets, and a drawn Shape. A lab does not list
# each one as an item. A mount drawn with its optic (a cage cube, a mirror mount with its mirror) is not here: the
# optic is an item.
HARDWARE_TYPES = frozenset({
    "OpticalTable", "Breadboard", "Baseplate",
    "OpticalPost", "KinematicMount", "PlatformMount", "TranslationStage", "RotationStage",
    "CageRods", "CatalogCageMount", "LensTube", "CatalogLensTube", "CatalogAdapter", "CatalogSleeve",
    "CatalogTableClamp", "CatalogHardware",
    "Shape",
})

_UNUSABLE = frozenset({"retired", "missing", "in_repair"})
CELL_GAP = 10.0      # the free space round the largest part in a cell of ``Scene.from_items``, in scene units (1 in)


def kind_for(text: str) -> str | None:
    """The kind word of ``KINDS`` that ``text`` (an item's kind) holds, in lower case with single spaces; the longest
    one when several do ("tunable laser" before "laser"); None when there is none."""

    plain = " ".join(str(text).lower().split())
    return next((word for word in sorted(KINDS, key=len, reverse=True) if word in plain), None)


def needs_item(part: Component) -> bool:
    """True when a part of this type stands for an item of the lab's list, so a setup part of it with no item is a
    fault. False for hardware (``HARDWARE_TYPES``) and for what is not a part (a link, a mark, the grid, a group); a
    use of an assembly is a part, as a saved rack can be one item."""

    name = part.component_type
    return name == "Assembly" or (name not in NON_PART_TYPES and name not in HARDWARE_TYPES)


class InventoryError(ValueError):
    """A fault in an item list, or a list that could not be read: the text names the row, the code or the source."""


class Inventory:
    """A lab's list of items by code, in the order of the list; ``Inventory.load`` reads one. ``inventory[code]`` is
    the item (a KeyError names a code the list does not have), ``code in inventory`` asks for one, and
    ``iter(inventory)`` gives the items in list order. Each item keeps the row it came from (``row``), with the keys
    that ``Item`` does not keep: a row may name the item's ``part`` (a registry type), the part's ``params``, its
    ``ports`` (an Equipment's ``"name:kind"`` texts) and its ``look`` (the file of its 3D look), which ``part`` reads.
    ``models`` maps a model number to the same keys for every unit of that model. ``warnings`` collects what ``part``
    could not do."""

    def __init__(self, rows: Iterable[Mapping[str, Any]], *, source: str = "the item list") -> None:
        self.source = source
        self.models: dict[str, dict[str, Any]] = {}
        self.warnings: list[str] = []
        self._items: dict[str, Item] = {}
        self._rows: dict[str, dict[str, Any]] = {}
        numbers: dict[str, int] = {}
        for number, row in enumerate(rows, start=1):        # row 1 is the first item: in a CSV, under the header
            if not isinstance(row, Mapping):
                raise InventoryError(f"row {number} is not a record of named fields: {row!r}")
            try:
                item = Item.from_dict(row)
            except ValueError as error:
                raise InventoryError(f"row {number} has no code" if str(error) == _NO_CODE
                                     else f"row {number}: {error}") from None
            if item.code in numbers:
                raise InventoryError(f"code {item.code} is in rows {numbers[item.code]} and {number}")
            for key, kinds, what in (("params", Mapping, "a record of the part's values"),
                                     ("ports", (list, tuple), 'a list of "name:kind" texts')):
                if row.get(key) not in (None, "") and not isinstance(row[key], kinds):
                    raise InventoryError(f"row {number}: {key} is {what}, not {row[key]!r}")
            numbers[item.code] = number
            self._items[item.code] = item
            self._rows[item.code] = dict(row)

    @classmethod
    def load(cls, source: Any, *, timeout: float = 10.0) -> Inventory:
        """Read an item list: a list of records, a record with an ``"items"`` list, the path of a ``.json`` or ``.csv``
        file, or an ``http(s)`` URL, read with one GET that waits ``timeout`` seconds at most (a URL whose path ends in
        ``.csv`` gives CSV, any other gives JSON). A record's keys are those of ``Item.from_dict``; the row keeps the
        others. A row with no code, a code twice or a source that could not be read raises InventoryError."""

        if isinstance(source, (Mapping, list, tuple)):
            return cls(_records(source, "the item list"))
        name = str(source)
        url = name.startswith(("http://", "https://"))
        as_csv = (urllib.parse.urlsplit(name).path if url else name).lower().endswith(".csv")
        try:
            if url:
                with urllib.request.urlopen(name, timeout=timeout) as answer:       # no data: a GET
                    text = answer.read().decode("utf-8-sig")
            else:
                text = Path(name).expanduser().read_text(encoding="utf-8-sig")
            data = list(csv.DictReader(io.StringIO(text))) if as_csv else json.loads(text)
        except (OSError, ValueError, csv.Error, http.client.HTTPException) as error:
            raise InventoryError(f"could not read {name}: {error}") from error
        return cls(_records(data, name), source=name)

    def __getitem__(self, code: str) -> Item:
        try:
            return self._items[code]
        except KeyError:
            raise KeyError(f"no item {code!r} in {self.source}") from None

    def __contains__(self, code: object) -> bool:
        return code in self._items

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Item]:
        return iter(self._items.values())

    def row(self, code: str) -> dict[str, Any]:
        """A copy of the row of the item ``code`` as the list gives it, with the keys that ``Item`` does not keep."""

        return dict(self._rows[self[code].code])

    def search(self, text: str) -> list[Item]:
        """The items that hold every word of ``text``, in any case, in their code, name, manufacturer, model number or
        kind, in list order."""

        words = text.lower().split()
        found = []
        for item in self:
            known = " ".join((item.code, item.name, item.manufacturer, item.model_number, item.kind)).lower()
            if all(word in known for word in words):
                found.append(item)
        return found

    def part(self, code: str, **params: Any) -> Component:
        """The part for the item ``code``, with the item as its ``item`` and its name (or its code) as its label. Its
        type is the first of the row's ``part``, the ``part`` of its model in ``models``, the type of its kind in
        ``KINDS``, and ``Equipment``, so no item is refused. A type that optodraw does not have (a part of another
        optodraw line, or a ``user:`` part, as no part library is at hand here) gives an Equipment and one line in
        ``warnings``. The values are the kind's, then the model's ``params``, then the row's, then ``params``; the
        part takes the item's size (or the model's), the ports and the look when its registry row lists them."""

        from optodraw.registry import build_component, component_registry

        item, row = self[code], self._rows[code]
        model = self.models.get(item.model_number, {})
        name, values = row.get("part") or model.get("part"), {}
        if not name:
            kind = kind_for(item.kind)
            name, values = KINDS[kind] if kind else ("Equipment", {})
        values = dict(values)
        registry = component_registry()
        spec = registry.get(name)
        if spec is None:
            warning = f"item {code}: optodraw has no part {name!r}, so it is an Equipment box"
            if warning not in self.warnings:
                self.warnings.append(warning)
            spec, values = registry["Equipment"], {}
        else:
            values.update(model.get("params") or {})
            values.update(row.get("params") or {})
        size, ports = item.size_mm or model.get("size_mm"), row.get("ports") or model.get("ports")
        if size and "size_mm" in spec.parameters:
            values["size_mm"] = tuple(size)
        if ports and "ports" in spec.parameters:
            values["ports"] = tuple(ports)
        if row.get("look") or model.get("look"):
            values["look"] = row.get("look") or model.get("look")
        values.update(params)
        part = build_component(spec.name, item=item, **values)
        if "label" not in values:               # set after the build: not every constructor takes a label
            part.label = item.name or item.code
        return part


def _records(data: Any, source: str) -> Any:
    """The list of records in ``data``: the list itself, or the ``"items"`` list of a record."""

    if isinstance(data, Mapping):
        data = data.get("items")
    if not isinstance(data, (list, tuple)):
        raise InventoryError(f'{source} is not a list of items or a record with an "items" list')
    return data


def _outside_uses(group: Group) -> Iterator[Component]:
    """Every node in ``group`` but the ones inside a use of an assembly: the use's definition keeps those."""

    for node in group.children:
        yield node
        if isinstance(node, Group) and node.component_type != "Assembly":
            yield from _outside_uses(node)


def scene_from_items(inventory: Inventory, codes: Iterable[str], *, table: Component | None = None,
                     title: str = "Setup") -> Scene:
    """The scene of ``Scene.from_items``: ``table`` (or an ``OpticalTable`` made to fit) and the part of each item in
    rows on it, each part in a cell as wide and as deep as the largest part plus ``CELL_GAP``, by the centre of its
    box. The rows run along the table's x from its top left; with a table given, as many cells as its length holds,
    and the rows that its width does not hold run past its edge."""

    from optodraw.components.optics.optomech import OpticalTable
    from optodraw.core.scene import Scene
    from optodraw.layout import estimate_component_bounds

    parts, used = [], set()
    for code in dict.fromkeys(codes):                       # each item once, in the order given
        part = inventory.part(code)
        base = re.sub(r"[^A-Za-z0-9_-]", "_", code)         # the item keeps its code; the id is safe in a URL
        part._id, number = base, 0
        while part._id in used:
            number += 1
            part._id = f"{base}_{number}"
        used.add(part._id)
        parts.append(part)
    boxes = [estimate_component_bounds(part) for part in parts]
    cell_w = max((x1 - x0 for x0, _, x1, _ in boxes), default=0.0) + CELL_GAP
    cell_h = max((y1 - y0 for _, y0, _, y1 in boxes), default=0.0) + CELL_GAP
    if table is None:
        columns = max(math.ceil(math.sqrt(len(parts))), 1)
        table = OpticalTable(length=columns * cell_w, width=max(math.ceil(len(parts) / columns), 1) * cell_h)
    else:
        columns = max(min(int(table.length // cell_w), len(parts)), 1)
    rows = max(math.ceil(len(parts) / columns), 1)
    scene = Scene(title=title)
    scene.add(table)
    middle = table.transform.position
    for index, (part, (x0, y0, x1, y1)) in enumerate(zip(parts, boxes)):
        row, column = divmod(index, columns)
        x = middle.x + (column + 0.5 - columns / 2.0) * cell_w - (x0 + x1) / 2.0
        y = middle.y + (rows / 2.0 - row - 0.5) * cell_h - (y0 + y1) / 2.0
        part.transform.position = Vec3(x, y, part.transform.position.z)
        scene.add(part)
    return scene


def scene_connections(scene: Scene) -> list[dict[str, Any]]:
    """The links of ``scene`` as data, the contract with a site: a row for each route and a row for each hop of a beam
    (a beam through N anchors gives N - 1 rows), ``{"kind", "from", "to", "label"}``, kind ``"free_space"`` for a
    beam and the route's own kind for a route. An end is ``{"item": code or None, "part": id, "type": part type,
    "port": name or None}``, with the id the scene file gives; an end at a bare point has ``"part": None`` and
    ``"point": [x, y]``. An end on a port that an assembly shows is the assembly's use; a beam or a route that a use
    brought is inside that part and gives no row."""

    from optodraw.core.beam import Beam, FocusingBeam
    from optodraw.core.routing import Route
    from optodraw.schema import _assign_component_ids

    ids = _assign_component_ids(scene)

    def end(anchor: Any, port: Any = None) -> dict[str, Any]:
        if isinstance(anchor, (tuple, list)) and len(anchor) == 2 and isinstance(anchor[0], Component):
            anchor, port = anchor                           # a (part, port) pair: the part as given, not resolved
        if isinstance(anchor, Component):
            return {"item": None if anchor.item is None else anchor.item.code,
                    "part": ids.get(id(anchor)) or anchor._id or anchor.label, "type": anchor.component_type,
                    "port": None if port is None else str(port)}
        point = anchor.as_tuple() if isinstance(anchor, Vec3) else anchor
        return {"item": None, "part": None, "type": None, "port": None, "point": [float(point[0]), float(point[1])]}

    rows: list[dict[str, Any]] = []
    for node in scene.walk():
        if getattr(node, "owner", None) is not None:
            continue
        if isinstance(node, Route):
            points = node.resolve_points()
            ends = [end(node.start_component, node.start_port) if node.start_component is not None else end(points[0]),
                    end(node.end_component, node.end_port) if node.end_component is not None else end(points[-1])]
            kind = node.kind
        elif isinstance(node, (Beam, FocusingBeam)):
            anchors = node.anchors if isinstance(node, Beam) else (node.anchor1, node.anchor2)
            ends = [end(anchor) for anchor in anchors]
            kind = "free_space"
        else:
            continue
        rows += [{"kind": kind, "from": a, "to": b, "label": node.label} for a, b in zip(ends, ends[1:])]
    return rows


def check_scene_items(scene: Scene, inventory: Inventory, codes: Iterable[str] | None = None) -> list[str]:
    """The faults of the items of ``scene`` against ``inventory``, for each code in scene order: an item on two parts
    or more, a code the list does not have, an item whose status in the list is retired, missing or in repair, and,
    with ``codes`` (the items of one setup), an item that is not one of them. Then each part that needs an item
    (``needs_item``) and has none: a use of an assembly is one part, which an item on it or inside it covers."""

    from optodraw.schema import _assign_component_ids

    ids = _assign_component_ids(scene)

    def name(node: Component) -> str:
        return ids.get(id(node)) or node._id or node.label or node.component_type

    holders: dict[str, list[str]] = {}
    for node in scene.walk():
        if node.item is not None:
            holders.setdefault(node.item.code, []).append(name(node))
    setup = None if codes is None else set(codes)
    found = []
    for code, parts in holders.items():
        if len(parts) > 1:
            found.append(f"item {code} is on {len(parts)} parts: {', '.join(parts)}")
        if code not in inventory:
            found.append(f"item {code} is not in the item list")
        elif "_".join(inventory[code].status.lower().replace("-", " ").split()) in _UNUSABLE:
            found.append(f"item {code} has the status {inventory[code].status}")
        if setup is not None and code not in setup:
            found.append(f"item {code} is not one of the setup's items")
    for node in _outside_uses(scene.root):
        held = node.item is not None or (node.component_type == "Assembly"
                                         and any(inner.item is not None for inner in node.walk()))
        if needs_item(node) and not held:
            found.append(f"part {name(node)} ({node.component_type}) has no item")
    return found


def refresh_scene_items(scene: Scene, inventory: Inventory) -> int:
    """Give each part of ``scene`` the item of its code as ``inventory`` has it now, and return the number of parts
    whose copy changed. A label that still shows the old item's name (or code) takes the new one. A part inside a use
    of an assembly keeps its copy: the assembly's definition holds it. A code the list does not have stays as it is."""

    changed = 0
    for node in _outside_uses(scene.root):
        old = node.item
        if old is None or old.code not in inventory or inventory[old.code] == old:
            continue
        new = inventory[old.code]
        if node.label == (old.name or old.code):
            node.label = new.name or new.code
        node.item = new
        changed += 1
    return changed
