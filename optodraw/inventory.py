"""A lab's real items in optodraw: ``Item``, the record of one item, which a part keeps as its ``item`` and the scene
file saves with the part; ``Inventory``, a lab's list of items, read from records, a JSON or CSV file or one GET of a
URL; the model map (``load_models``), one part and one size for every unit of a model; the part for an item
(``Inventory.part``, ``KINDS``, ``needs_item``); and the item data of a scene, which the
``Scene`` methods ``from_items``, ``items``, ``connections``, ``check_items`` and ``refresh_items`` give."""

from __future__ import annotations

import csv
import http.client
import io
import json
import math
import os
import re
import shutil
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING, Any, Container, Iterable, Iterator, Mapping

from optodraw.core.component import NON_PART_TYPES, Component, Group, port_owner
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
    size ``size_mm`` = (width, depth, height) in mm when the list gives one. Each text field is kept as text with no
    spaces at its ends: a code 5 is "5". A bad size raises ValueError."""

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
        for name in (f.name for f in fields(self) if f.name != "size_mm"):     # text, as a record of a list gives it
            value = getattr(self, name)
            object.__setattr__(self, name, "" if value is None else str(value).strip())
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
        if size in (None, "", [], ()):                     # an empty cell is no size, as for the three keys
            size = None
            if any(data.get(key) not in (None, "") for key in _SIZE_KEYS):
                size = [data.get(key) for key in _SIZE_KEYS]
        return cls(**{name: first(keys) for name, keys in _KEYS.items()}, size_mm=size)


def as_item(value: Item | Mapping[str, Any]) -> Item:
    """``value`` as an ``Item``: one already, or a record (``Item.from_dict``)."""

    if isinstance(value, Item):
        return value
    if isinstance(value, Mapping):
        return Item.from_dict(value)
    raise TypeError(f"item= takes an Item or a dict, got {type(value).__name__}")


# The part for an item of a kind: a kind in the normal form of ``kind_for`` to a registry type and its values. A kind
# with no part of its own in optodraw (a single-board computer) is an Equipment box. A row with a holder word is the
# holder's own row (a mirror mount, a lens tube, a post). No row holds a size: a part has a real size only when its item
# or its model gives one (``Inventory.part``), so a list with no sizes makes a compact figure of symbols.
KINDS: dict[str, tuple[str, dict[str, Any]]] = {
    "mirror": ("Mirror", {}),
    "mirror mount": ("KinematicMount", {}),
    "lens": ("Lens", {}),
    "lens tube": ("LensTube", {}),
    "post": ("OpticalPost", {}),
    "beamsplitter": ("BeamSplitter", {}),
    "waveplate": ("WavePlate", {}),
    "optical filter": ("Filter", {}),
    "diffraction grating": ("Grating", {}),
    "kinematic mount": ("KinematicMount", {}),
    "translation stage": ("TranslationStage", {}),
    "rotation mount": ("RotationStage", {"diameter": 8.0}),         # it holds one optic: a mount, not a stage
    "rotation stage": ("RotationStage", {}),
    "optical breadboard": ("Breadboard", {}),
    "laser": ("Laser", {}),
    "tunable laser": ("Laser", {}),
    "laser driver": ("LaserDriver", {}),
    "dc power supply": ("DCPowerSupply", {}),
    "power supply": ("DCPowerSupply", {}),
    "intensity modulator": ("FiberModulator", {}),
    "phase modulator": ("FiberModulator", {"modulation": "phase"}),
    "led": ("Lamp", {}),
    "edfa": ("FiberAmplifier", {}),
    "fiber amplifier": ("FiberAmplifier", {}),
    "fiber splitter": ("FiberCoupler", {}),
    "fiber coupler": ("FiberCoupler", {}),
    "polarization controller": ("PolarizationController", {}),
    "photodetector": ("AmplifiedPhotodetector", {}),
    "balanced photodetector": ("BalancedDetector", {}),
    "photodiode": ("Photodiode", {}),
    "camera": ("Camera", {}),
    "cmos camera": ("CMOSCamera", {}),
    "optical spectrum analyzer": ("OSA", {}),
    "oscilloscope": ("Oscilloscope", {}),
    "function generator": ("WaveformGenerator", {}),
    "smu": ("SMU", {}),
    "power meter": ("OpticalPowerMeter", {}),
    "power meter head": ("PowerMeter", {}),
    "fpga board": ("FPGABoard", {}),
    "desktop pc": ("Computer", {}),
    "single board computer": ("Equipment", {}),
    "tec controller": ("LaserDriver", {}),
}

# Words that name what holds, drives or connects a part, not the part: a mirror mount is no mirror.
HOLDER_WORDS = frozenset({"mount", "holder", "tube", "post", "probe", "driver", "cable", "goggles", "adapter", "clamp"})

# The spellings that ``kind_for`` reads as one: British as American, and a two-word name as the row's one word.
_SPELLINGS = (("fibre", "fiber"), ("polarisation", "polarization"), ("analyser", "analyzer"),
              ("beam splitter", "beamsplitter"), ("wave plate", "waveplate"))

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
LABEL_LETTERS = 28   # a longer name is cut for its part's label, so the labels of a full bench stay apart
LABEL_SIZE = 3.0     # the height of a 2D label's letters at the default font, in scene units
CELL_GAP = 10.0      # the free space between two parts on the shelves of ``shelves``, in scene units (1 in)
GRID = 10.0          # the editor's grid and the hole pitch of an imperial table, in scene units
# A part with a real size this tall (mm) or taller stands on the back shelves of ``scene_from_items``.
BACK_ROW_MM = 80.0   # on a bench the instruments stand behind the optics, and the 3D start view looks from the front
# The shelf widths that ``scene_from_items`` tries with no table, as shares of its first width
_SHELF_SHARES = tuple(1.0 + step / 10.0 for step in range(11))


def item_label(item: Item) -> str:
    """The label of the part of ``item``: its name, or its code. A name longer than ``LABEL_LETTERS`` is cut and ends
    in "…"; the item keeps the whole name."""

    text = item.name or item.code
    return text if len(text) <= LABEL_LETTERS else text[:LABEL_LETTERS - 1].rstrip() + "…"


def kind_for(text: str) -> str | None:
    """The row of ``KINDS`` for ``text`` (an item's kind), or None. The text is read in a normal form: lower case, "-"
    and "_" as a space, single spaces, and the spellings of ``_SPELLINGS`` ("Fibre" is "fiber", "Beam Splitter" is
    "beamsplitter"). A row matches as whole words, the longest row first ("tunable laser" before "laser"). A text with
    a holder word (``HOLDER_WORDS``) is not the optic or instrument it names: it takes only a row that holds a holder
    word too ("lens tube", not "lens"), and None when no such row matches."""

    plain = " ".join(str(text).lower().replace("-", " ").replace("_", " ").split())
    for spelling, row in _SPELLINGS:
        plain = plain.replace(spelling, row)
    rows = sorted(KINDS, key=len, reverse=True)
    if not HOLDER_WORDS.isdisjoint(plain.split()):
        rows = [row for row in rows if not HOLDER_WORDS.isdisjoint(row.split())]
    return next((row for row in rows if re.search(rf"\b{re.escape(row)}\b", plain)), None)


def vendor_part(model_number: str) -> tuple[str, dict[str, Any]] | None:
    """The vendor part of optodraw (``optodraw.components.vendor``) with the part number ``model_number``, as its type
    and its values, or None. Upper and lower case are one. A number that ends in "/M" (the metric version of a
    part) takes the part with no "/M" when optodraw has only that one: the two have one drawing."""

    from optodraw.components.vendor import FAMILIES

    wanted = str(model_number).strip().upper()
    for number in (wanted, wanted.removesuffix("/M")) if wanted else ():
        for family in FAMILIES:
            found = next((part for part in family.TABLE if str(part).upper() == number), None)
            if found is not None:
                return family.component_type, {"part": found}
    return None


# A part that is a box on the bench but is drawn as a symbol: a source, a detector or a camera (the registry category
# ``BOX_CATEGORY``), or a symbol with its leads (``BOXED``). An item of it with a real size is an Equipment of that
# size with the symbol's ports (``Inventory.part``), so the bench is at true scale. A vendor part (a type whose name
# starts with "Catalog") has its own true look and stays itself, as an optic does.
BOX_CATEGORY = "devices"
BOXED = frozenset({"FiberAmplifier", "FiberModulator", "CoincidenceCounter"})

# Values that the scene file keeps for every part and that a constructor may not take: a model or a row may give them in
# ``params``, and ``Inventory.part`` sets them after the part is made.
_SET_AFTER = ("beam_height", "flip_horizontal", "flip_vertical")

# Circuit symbols and drawing aids of a schematic: no lab item stands behind one.
SYMBOL_TYPES = frozenset({
    "ADCBlock", "Capacitor", "ElectricalIOBank", "Ground", "Inductor", "OpAmp", "ReceiverMacro", "Resistor",
    "SignalArrow", "SummingJunction", "TIABlock", "TransmitterMacro",
})


def needs_item(part: Component) -> bool:
    """True when a part of this type stands for an item of the lab's list, so a setup part of it with no item is a
    fault: a bench part, an instrument, and a use of an assembly (a saved rack can be one item). False for hardware
    (``HARDWARE_TYPES``) and for what is not a part (a link, a mark, the grid, a group). A device on a chip (a
    registry row on the ``on_chip`` platform; the chip itself, a ``GDSModel``, is an item) and a circuit symbol or a
    drawing aid (``SYMBOL_TYPES``) need no item; an RF module on the bench (an amplifier, a bias tee) does."""

    from optodraw.registry import component_registry

    name = part.component_type
    if name == "Assembly":
        return True
    if name in NON_PART_TYPES or name in HARDWARE_TYPES:
        return False
    if name in SYMBOL_TYPES:
        return False
    row = component_registry().get(name)
    return row is None or row.platform != "on_chip" or name == "GDSModel"


class InventoryError(ValueError):
    """A fault in an item list, or a list that could not be read: the text names the row, the code or the source."""


class Inventory:
    """A lab's list of items by code, in the order of the list; ``Inventory.load`` reads one. ``inventory[code]`` is
    the item (a KeyError names a code the list does not have), ``code in inventory`` asks for one, and
    ``iter(inventory)`` gives the items in list order. Each item keeps the row it came from (``row``), with the keys
    that ``Item`` does not keep: a row may name the item's ``part`` (a registry type), the part's ``params``, its
    ``ports`` (an Equipment's ``"name:kind"`` texts) and its ``look`` (the file of its 3D look), which ``part`` reads.
    ``models``, the model map (``load_models``), gives the same keys and a ``size_mm`` to every unit of a model by its
    model number. ``warnings`` collects what ``part`` could not do."""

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
                if str(error) == _NO_CODE:
                    raise InventoryError(f"row {number} has no code") from None
                # the other fault of a record is a size that cannot be read ("110 mm", a part of one): no size
                item = Item.from_dict({key: value for key, value in row.items() if key not in ("size_mm", *_SIZE_KEYS)})
                self.warnings.append(f"row {number}: {error}; the item has no size")
            if item.code in numbers:
                raise InventoryError(f"code {item.code} is in rows {numbers[item.code]} and {number}")
            kept = dict(row)
            for key, kinds, what in (("params", Mapping, "a record of the part's values"),
                                     ("ports", (list, tuple), 'a list of "name:kind" texts')):
                if kept.get(key) not in (None, "") and not isinstance(kept[key], kinds):
                    self.warnings.append(f"row {number}: {key} is {what}, not {kept.pop(key)!r}; the item has no {key}")
            numbers[item.code] = number
            self._items[item.code] = item
            self._rows[item.code] = kept

    @classmethod
    def load(cls, source: Any, models: Any = None, *, timeout: float = 10.0) -> Inventory:
        """Read an item list: a list of records, a record with an ``"items"`` list, the path of a ``.json`` or ``.csv``
        file, or an ``http(s)`` URL, read with one GET (``_get``: ``timeout`` seconds from the start, 50 MB at most,
        http and https only). A URL whose path ends in ``.csv`` gives CSV, any other gives JSON. A record's keys are
        those of ``Item.from_dict``; the row keeps the others (in a CSV, see ``_csv_records``). A relative ``look`` of
        a list file is in the list's folder. A list from a URL names no file on this computer, so a ``look`` of it
        that is not a URL and a ``source`` in its ``params`` (the file a part draws) are left out with one line in
        ``warnings``; a look that is a URL is not read either (``part``). ``models`` is the path of the model map (``load_models``), read first. A row with no code, a code
        twice, a source or a model map that could not be read, or a fault in the map raises InventoryError; a size
        that cannot be read gives the item no size and one line in ``warnings``, and so do ``params`` and ``ports`` of
        the wrong form. The ``source`` and the error texts show a URL as ``shown_url`` does."""

        models = {} if models is None else load_models(models)
        if isinstance(source, (Mapping, list, tuple)):
            inventory = cls(_records(source, "the item list"))
            inventory.models = models
            return inventory
        name = str(source)
        shown = shown_url(name)
        url = name.startswith(("http://", "https://"))
        if url and "@" in urllib.parse.urlsplit(name).netloc:
            raise InventoryError(f"could not read {shown}: optodraw sends no user name or password in a URL; a list "
                                 f"behind a login is given as a file")
        as_csv = (urllib.parse.urlsplit(name).path if url else name).lower().endswith(".csv")
        try:
            if url:
                text = _get(name, timeout).decode("utf-8-sig")
            else:
                text = Path(name).expanduser().read_text(encoding="utf-8-sig")
            data = list(csv.DictReader(io.StringIO(text))) if as_csv else json.loads(text)
        except (OSError, ValueError, csv.Error, http.client.HTTPException) as error:
            raise InventoryError(f"could not read {shown}: {str(error).replace(name, shown)}") from error
        inventory = cls(_records(_csv_records(data, shown) if as_csv else data, shown), source=shown)
        inventory.models = models
        for code, row in inventory._rows.items():
            look = row.get("look")
            if look and url and not _is_url(_look_path(look)):
                del row["look"]
                inventory.warnings.append(f"item {code}: a list from a URL names no file on this computer, so its look "
                                          f"{_look_path(look)!r} is not used")
            elif look and not url:
                row["look"] = _in_folder(look, Path(name).expanduser().parent)
            if url and "source" in (row.get("params") or {}):
                row["params"] = {key: value for key, value in row["params"].items() if key != "source"}
                inventory.warnings.append(f"item {code}: a list from a URL names no file on this computer, so its "
                                          f"source is not used")
        return inventory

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
        """The part for the item ``code``, with the item as its ``item`` and its name (or its code) as its label
        (``item_label``). Its type is the first of the row's ``part``, the ``part`` of its model in ``models``, the
        vendor part of optodraw that has its model number (``vendor_part``), the type of its kind in ``KINDS``, and
        ``Equipment``, so no item is refused. A type that optodraw does not have (a part
        of another optodraw line, or a ``user:`` part, as no part library is at hand here) or that is not a part
        (``NON_PART_TYPES``: a link, a mark, the grid, a group) gives an Equipment and one line in ``warnings``; so does
        a part that cannot be made from the row's values, as one row never stops a setup. The values are the kind's
        (also when the row or the model names the kind's part), then the model's ``params``, then the row's, then
        ``params``. The part takes the item's size (or the model's), the ports and the look when its registry row lists
        them. With a size, a part that takes no size and is a box on the bench (the registry category ``BOX_CATEGORY``
        or ``BOXED``, not a ``Catalog`` type) is an Equipment of that size with the ports of its symbol, their kinds as
        Equipment names them (a beam port is ``optical``), unless the row or the model gives ``ports``; any other such
        part (an optic) leaves the size out, with one line in ``warnings``. Then a value of the model or the row that
        this part does not take (``_part_row``) is left out with one line in ``warnings``. A look that is a URL is not
        read, so the part keeps its own look and ``warnings`` says so. ``item=`` raises TypeError: the part takes the
        item of its code."""

        from optodraw.components.instruments import PORT_KINDS
        from optodraw.registry import build_component, component_registry

        if "item" in params:
            raise TypeError(f"Inventory.part gives the part the item {code!r} of the list; it takes no item=")
        item, row = self[code], self._rows[code]
        model = self.models.get(item.model_number, {})
        kind = kind_for(item.kind)
        kind_name, kind_values = KINDS[kind] if kind else ("Equipment", {})
        name = row.get("part") or model.get("part")
        vendor = None if name else vendor_part(item.model_number)
        name = name or (vendor[0] if vendor else kind_name)
        values = dict(vendor[1]) if vendor else dict(kind_values) if name == kind_name else {}
        size, ports = item.size_mm or model.get("size_mm"), row.get("ports") or model.get("ports")
        spec, _ = _part_row(name, {})
        no_size = False
        if spec is None:
            self._warn(f"item {code}: optodraw has no part {name!r}, so it is an Equipment box")
            spec, values = component_registry()["Equipment"], {}
        elif size and "size_mm" not in spec.parameters:
            if (spec.category == BOX_CATEGORY or spec.name in BOXED) and not spec.name.startswith("Catalog"):
                words = {port_kind: word for word, port_kind in PORT_KINDS.items()}
                symbol = build_component(spec.name, **values).ports()
                values = {"ports": tuple(f"{port}:{words[found.kind]}" for port, found in symbol.items()
                                         if found.kind in words)}
                spec = component_registry()["Equipment"]          # a box of its real size
            else:
                no_size = True
        given = {**(model.get("params") or {}), **(row.get("params") or {})}
        for key in _part_row(spec.name, given)[1]:
            self._warn(f"item {code}: the part {spec.name} takes no {key!r}, so the value is left out")
            del given[key]
        values.update(given)
        if size and "size_mm" in spec.parameters:
            values["size_mm"] = tuple(size)
        if ports and "ports" in spec.parameters:
            values["ports"] = tuple(ports)
        look = row.get("look") or model.get("look")
        if _is_url(_look_path(look)):
            self._warn(f"item {code}: its look {_look_path(look)!r} is a URL, which optodraw does not read, so the "
                       f"part has its own look")
        elif look:
            values["look"] = look
        values.update(params)
        after = {key: values.pop(key) for key in _SET_AFTER if key in values}
        try:
            part = build_component(spec.name, item=item, **values)
            if after.get("beam_height") is not None:            # as the scene file sets it
                part.beam_height = float(after["beam_height"])
                if hasattr(part, "_scene_beam"):
                    part._scene_beam = False
            for flag in ("flip_horizontal", "flip_vertical"):
                if flag in after:
                    setattr(part, flag, bool(after[flag]))
        except Exception as error:              # a bad port, look or value of one row
            self._warn(f"item {code}: its part {spec.name!r} could not be made ({error}), so it is an Equipment box")
            values = {**({"size_mm": item.size_mm} if item.size_mm else {}), **params}
            part = build_component("Equipment", item=item, **values)
        else:
            if no_size:                         # only a part that was made leaves the size out: the Equipment takes it
                self._warn(f"item {code}: the part {spec.name} takes no size, so the size is left out")
        if "label" not in values:               # set after the build: not every constructor takes a label
            part.label = item_label(item)
        return part

    def _warn(self, text: str) -> None:
        """Add ``text`` to ``warnings`` once: ``part`` meets the same row each time it is called."""

        if text not in self.warnings:
            self.warnings.append(text)


def _part_row(name: Any, params: Mapping[str, Any]) -> tuple[Any, list[str]]:
    """The check of a part type and its values, for a row of the model map and a row of a list: the registry row of
    the part ``name`` (None when optodraw has no part of that name, or the type is not a part: ``NON_PART_TYPES``, a
    link, a mark, the grid, a group) and the keys of ``params`` that the part does not take. A part takes the values
    its registry row lists, the keywords every part takes (``center``, ``angle``, ``label`` and the common keys of
    ``optodraw.parts``) and the values set after it is made (``_SET_AFTER``), but not ``item`` and ``look``, which a
    row gives in their own keys."""

    from optodraw.parts import _COMMON_KEYS
    from optodraw.registry import component_registry

    name = str(name)
    spec = None if name in NON_PART_TYPES else component_registry().get(name)
    if spec is None:
        return None, []
    taken = {*spec.parameters, "center", "angle", "label", *_COMMON_KEYS, *_SET_AFTER} - {"item", "look"}
    return spec, [key for key in params if key not in taken]


def load_models(path: Any) -> dict[str, dict[str, Any]]:
    """Read a model map: the JSON file ``{model number: {"part": type, "params": {...}, "size_mm": [w, d, h], "ports":
    ["name:kind", ...], "look": path}}``, each key of a row optional, that gives every unit of a model the same part
    (``Inventory.part``). A relative ``look`` is in the map's folder; a look that is a URL is not read (``part``).
    Each row is checked before the map is used: its ``part`` is a part type of optodraw, each key of its ``params`` is
    a value that part takes (``_part_row``), a row with ``params`` names its part, its ``size_mm`` is three numbers in
    mm above 0 and its ``ports`` are ``"name:kind"`` texts (``parse_ports``, kept as a list of them). A fault, a URL
    (the map is a file) or a file that cannot be read raises InventoryError, with the model number and the key or the
    type in the text."""

    from optodraw.components.instruments import parse_ports, parse_size_mm

    name = str(path)
    if _is_url(name):
        raise InventoryError(f"the model map is a file, not the URL {shown_url(name)}")
    try:
        data = json.loads(Path(name).expanduser().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise InventoryError(f"could not read {name}: {error}") from error
    if not isinstance(data, Mapping):
        raise InventoryError(f"{name} is not a record of models by their model numbers")
    models = {}
    for number, row in data.items():
        if not isinstance(row, Mapping):
            raise InventoryError(f"model {number}: its row is not a record of named fields: {row!r}")
        model, part, params = dict(row), row.get("part"), row.get("params")
        if params not in (None, {}) and not isinstance(params, Mapping):
            raise InventoryError(f"model {number}: params is a record of the part's values, not {params!r}")
        if params and not part:
            raise InventoryError(f"model {number}: params are the values of a part, and the row names no part")
        if part:
            spec, unknown = _part_row(part, params or {})
            if spec is None:
                raise InventoryError(f"model {number}: {part!r} is not a part type of optodraw")
            if unknown:
                raise InventoryError(f"model {number}: the part {spec.name} takes no {', '.join(map(repr, unknown))}")
        try:
            if model.get("size_mm") not in (None, ""):
                model["size_mm"] = parse_size_mm(model["size_mm"], f"model {number}")
            if model.get("ports") not in (None, ""):
                kinds = parse_ports(model["ports"], f"model {number}")
                model["ports"] = [f"{port}:{kind}" for port, kind in kinds.items()]
        except ValueError as error:
            raise InventoryError(str(error)) from None
        if model.get("look"):
            model["look"] = _in_folder(model["look"], Path(name).expanduser().parent)
        models[str(number)] = model
    return models


def save_model_look(map_path: Any, model_number: str, source_file: Any) -> dict[str, Any]:
    """Keep the file ``source_file`` as the look of every unit of the model ``model_number`` in the model map
    ``map_path`` (``load_models``): a copy in the ``models`` folder beside the map, named by the model number made safe
    (``safe_id``) with the file's suffix, and the map's row of the model number with ``"look": "models/<name>"`` and its
    other keys as they were (a new row when the map has none, a new map when there is no map file). The new map passes
    the checks of ``load_models`` before it is written whole in place of the old one, through a temporary file. A map
    that cannot be read or has a fault raises InventoryError and changes nothing. Returns the row as the map holds
    it."""

    path = Path(str(map_path)).expanduser()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    except (OSError, ValueError) as error:
        raise InventoryError(f"could not read {map_path}: {error}") from error
    if not isinstance(data, dict):
        raise InventoryError(f"{map_path} is not a record of models by their model numbers")
    name = safe_id(model_number) + Path(str(source_file)).suffix.lower()
    old = data.get(model_number)
    row = {**(old if isinstance(old, Mapping) else {}), "look": f"models/{name}"}
    data[model_number] = row
    temporary: list[str] = []
    try:
        def _new_temp(parent: Path, suffix: str = "") -> tuple[int, Path]:
            # os.open with 0o666 lets the kernel apply the process umask atomically without mutating umask
            for _ in range(32):
                candidate = parent / f".tmp-{os.getpid()}-{os.urandom(6).hex()}{suffix}"
                try:
                    fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
                    temporary.append(str(candidate))
                    return fd, candidate
                except FileExistsError:
                    continue
            raise RuntimeError(f"Could not create a temporary file in {parent}")

        new_fd, new_path = _new_temp(path.parent, ".json")
        with os.fdopen(new_fd, "w", encoding="utf-8") as new:
            json.dump(data, new, indent=2, ensure_ascii=False)
            new.write("\n")
            new.flush()
            os.fsync(new.fileno())
        load_models(str(new_path))              # in the map's folder, so its looks are where the map's will be
        folder = path.parent / "models"
        folder.mkdir(exist_ok=True)
        kept_fd, kept_path = _new_temp(folder)
        with os.fdopen(kept_fd, "wb") as dst, open(source_file, "rb") as src:
            shutil.copyfileobj(src, dst)
        if path.exists():
            os.chmod(new_path, stat.S_IMODE(path.stat().st_mode))
        os.replace(kept_path, folder / name)
        os.replace(new_path, path)
    finally:
        for temp in temporary:
            Path(temp).unlink(missing_ok=True)
    return row


def _look_path(look: Any) -> Any:
    """The path of a look: the look itself, or the ``"path"`` of a look given as a record."""

    return look.get("path") if isinstance(look, Mapping) else look


def _is_url(path: Any) -> bool:
    return isinstance(path, str) and path.startswith(("http://", "https://"))


def shown_url(text: str) -> str:
    """``text`` as a source or an error text shows it: a URL without its user part, its query and its fragment, where a
    password or a key can stand; any other text (a file path) as it is."""

    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:                      # no URL that can be read: nothing to take out of it
        return text
    if not parts.netloc:
        return text
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", ""))


def _in_folder(look: Any, folder: Path) -> Any:
    """``look`` with a relative path taken from ``folder``. A URL, an absolute path or a look with no path text stays
    as it is."""

    path = _look_path(look)
    if not isinstance(path, str) or _is_url(path) or Path(path).expanduser().is_absolute():
        return look
    placed = str(folder / path)
    return {**look, "path": placed} if isinstance(look, Mapping) else placed


def _records(data: Any, source: str) -> Any:
    """The list of records in ``data``: the list itself, or the ``"items"`` list of a record."""

    if isinstance(data, Mapping):
        data = data.get("items")
    if not isinstance(data, (list, tuple)):
        raise InventoryError(f'{source} is not a list of items or a record with an "items" list')
    return data


def _csv_records(rows: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
    """The records of a CSV list: a row of empty cells (a spreadsheet adds them at the end) is left out, and a
    ``ports`` cell is one text of ``"name:kind"`` parts split at ";" or ",". A ``params`` column raises
    InventoryError: a cell is text, and a part's values are a record, which a JSON list gives."""

    records = []
    for row in rows:
        if "params" in row:
            raise InventoryError(f'{source}: a CSV list cannot have the column "params"; give the values of a part '
                                 f"in a JSON list")
        # a cell past the header's columns comes as a list, a cell missing at the end as None
        if not any((value if isinstance(value, str) else "".join(value or ())).strip() for value in row.values()):
            continue
        if row.get("ports"):
            row["ports"] = [port.strip() for port in row["ports"].replace(";", ",").split(",") if port.strip()]
        records.append(row)
    return records


_LIST_LIMIT = 50 * 2**20         # the largest answer an item list URL may give, in bytes (50 MB)


class _WebRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect handler that follows a redirect to ``http`` or ``https`` only, never to a file or an FTP server."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme not in ("http", "https"):
            raise urllib.error.HTTPError(newurl, code, f"{msg} - a redirect to {shown_url(newurl)}, which is not http "
                                         f"or https", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, timeout: float) -> bytes:
    """The answer to one GET of ``url``: over ``http`` or ``https`` only (the opener has no FTP or file handler, and a
    redirect to another scheme raises), read within ``timeout`` seconds from the start (each wait for the server is
    ``timeout`` at most too) and up to ``_LIST_LIMIT`` bytes. A late or a large answer raises OSError or ValueError.
    The name lookup of the host is not bounded by ``timeout``: a DNS server that does not answer can hold it longer."""

    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), urllib.request.UnknownHandler(), urllib.request.HTTPHandler(),
                    urllib.request.HTTPSHandler(), urllib.request.HTTPDefaultErrorHandler(), _WebRedirect(),
                    urllib.request.HTTPErrorProcessor()):
        opener.add_handler(handler)
    deadline, body = time.monotonic() + timeout, bytearray()
    with opener.open(url, timeout=timeout) as answer:                   # no data: a GET
        while chunk := answer.read1(1 << 16):
            body += chunk
            if len(body) > _LIST_LIMIT:
                raise ValueError(f"the answer is over {_LIST_LIMIT // 2**20} MB")
            if time.monotonic() > deadline:
                raise TimeoutError(f"the whole answer did not come in {timeout:g} s")
    return bytes(body)


def _outside_uses(group: Group) -> Iterator[Component]:
    """Every node in ``group`` but the ones inside a use of an assembly: the use's definition keeps those."""

    for node in group.children:
        yield node
        if isinstance(node, Group) and node.component_type != "Assembly":
            yield from _outside_uses(node)


def safe_id(code: str, taken: Container[str] = ()) -> str:
    """The id of the part for the item ``code``: the code with each character other than ``A-Z a-z 0-9 _ -`` as ``_``,
    so it is safe in a URL, and ``_1``, ``_2``... at the end while ``taken`` holds it. The item keeps its code."""

    base = re.sub(r"[^A-Za-z0-9_-]", "_", code)
    found, number = base, 0
    while found in taken:
        number += 1
        found = f"{base}_{number}"
    return found


_Box = tuple[float, float, float, float]


def shelves(boxes: Iterable[_Box], left: float, top: float, width: float, taken: Iterable[_Box] = (), *,
            anchors: Iterable[tuple[float, float]] | None = None,
            grid: tuple[float, float, float] = (0.0, 0.0, GRID)) -> list[tuple[float, float]]:
    """The layout of parts on shelves, the one rule of ``Scene.from_items`` and of the editor's Add items: the step
    ``(dx, dy)`` that takes each box ``(x0, y0, x1, y1)`` of ``boxes`` (a part's drawn box, y up) to its place, in the
    order given. The area runs from its top left ``(left, top)`` to the right over ``width`` and down with no end. The
    parts go left to right, with ``CELL_GAP`` between two neighbours and half of it inside the area's edges. A part
    that would pass the area's right edge starts a new shelf below: a shelf is as deep as its deepest part plus
    ``CELL_GAP``. A place that meets one of the boxes ``taken`` (what stands there already), or comes nearer to it than
    ``CELL_GAP``, is passed over: the part moves right past that box, then to a new shelf. A part wider than the area
    stands alone on its shelf. With ``anchors``, a point of each box (``part_anchor``: a part's first port), the part
    moves on, to the right and down by less than one pitch, until that point is on a point of ``grid`` =
    (x, y, pitch): one point of the grid and its pitch (``table_grid``)."""

    def onward(value: float, origin: float) -> float:          # how far ``value`` is before the next grid line
        rest = (origin - value) % grid[2]
        return 0.0 if grid[2] - rest < 1e-9 else rest

    boxes = list(boxes)
    points = list(anchors) if anchors is not None else [None] * len(boxes)
    busy = [tuple(float(v) for v in box) for box in taken]
    start, right = left + CELL_GAP / 2.0, left + width - CELL_GAP / 2.0
    x, y, depth, steps = start, top - CELL_GAP / 2.0, 0.0, []
    for (x0, y0, x1, y1), point in zip(boxes, points):
        w, d = x1 - x0, y1 - y0
        first = start + (onward(point[0] + start - x0, grid[0]) if point else 0.0)     # its leftmost place on a shelf
        while True:
            if point:
                x += onward(point[0] + x - x0, grid[0])
            drop = grid[2] - onward(point[1] + y - y1, grid[1]) if point else 0.0       # down to the grid line
            drop = 0.0 if grid[2] - drop < 1e-9 else drop
            if x > first + 1e-9 and x + w > right:              # past the right edge: a new shelf
                x, y, depth = start, y - depth - CELL_GAP, 0.0
                continue
            near = [b for b in busy if b[0] - CELL_GAP < x + w and x < b[2] + CELL_GAP
                    and b[1] - CELL_GAP < y - drop and y - drop - d < b[3] + CELL_GAP]
            if not near:
                break
            x = max(b[2] for b in near) + CELL_GAP
        steps.append((x - x0, y - drop - y1))
        x, depth = x + w + CELL_GAP, max(depth, d + drop)
    return steps


def cell_box(part: Component) -> tuple[float, float, float, float]:
    """The room of ``part`` on a shelf: its drawn box, as wide as its label and with the label, so that two labels
    stay apart and a link has a free lane between the parts of one shelf and the labels of the next."""

    from optodraw.check import _label_box
    from optodraw.core.markup import text_width

    x0, y0, x1, y1 = part.drawn_box()
    if not part.label:
        return (x0, y0, x1, y1)
    spare = max(0.0, text_width(part.label, LABEL_SIZE) - (x1 - x0)) / 2.0
    _, low, _, high = _label_box(part, 8.0)                 # a scene's labels print at 8 pt
    return (x0 - spare, min(y0, low), x1 + spare, max(y1, high))


def part_anchor(part: Component) -> tuple[float, float]:
    """The point of ``part`` that the shelves put on the grid: its first port, or its middle when it has no port."""

    port = next(iter(part.world_ports().values()), None)
    at = port.center if port is not None else part.world_position
    return (at.x, at.y)


def table_grid(table: Component | None) -> tuple[float, float, float]:
    """The grid of ``shelves`` on ``table``: one of its holes and their pitch, so a part's port stands over a hole.
    With no table, a table with no holes or a turned table, it is the editor's grid: ``GRID`` from the origin."""

    grid = getattr(table, "_hole_grid", None)
    if grid is None or table.transform.rotation_deg.z % 360.0:
        return (0.0, 0.0, GRID)
    cols, rows, x, y, _ = grid()
    if not cols or not rows:
        return (0.0, 0.0, GRID)
    return (table.world_position.x + x, table.world_position.y + y, table.hole_pitch)


def _back_first(boxes: list[_Box], back: list[bool], left: float, top: float, width: float,
                anchors: list[tuple[float, float]], grid: tuple[float, float, float]) -> list[tuple[float, float]]:
    """The steps of ``shelves`` for ``boxes``, in their order: the boxes that ``back`` marks on the back shelves, from
    ``top``, and the others on the shelves in front of them, each group in the order given."""

    steps: dict[int, tuple[float, float]] = {}
    for row in ([i for i, at_back in enumerate(back) if at_back], [i for i, at_back in enumerate(back) if not at_back]):
        steps.update(zip(row, shelves([boxes[i] for i in row], left, top, width,
                                      anchors=[anchors[i] for i in row], grid=grid)))
        if row:                     # the next shelves start one gap in front of these
            top = min(boxes[i][1] + steps[i][1] for i in row) - CELL_GAP / 2.0
    return [steps[i] for i in range(len(boxes))]


def scene_from_items(inventory: Inventory, codes: Iterable[str], *, table: Component | None = None,
                     title: str = "Setup") -> Scene:
    """The scene of ``Scene.from_items``: the part of each item, each once in the order given, on ``shelves``. A part
    with a real size at least ``BACK_ROW_MM`` tall stands on the back shelves (the top of the plan) and the others on
    the shelves in front of them, each group in the order given; the scene keeps the parts in the order given. A part's
    place is as wide as its label, so no label runs into the next. On ``table`` the shelves start at the top left of its
    drawn box and are as wide as it. With no table, the layout tries a few widths (``_SHELF_SHARES`` of the width that a
    bench of about 3 by 2 for the parts' total area needs, at least the widest part) and keeps the one whose box is
    nearest to 3 by 2; an ``OpticalTable`` at the origin holds them all, centred under them. A text as ``codes`` is one
    code; with no code, the table has its default size."""

    from optodraw.components.optics.optomech import OpticalTable
    from optodraw.core.scene import Scene

    parts, used = [], set()
    for code in dict.fromkeys([codes] if isinstance(codes, str) else codes):    # each item once, in the order given
        part = inventory.part(code)
        part._id = safe_id(code, used)
        used.add(part._id)
        parts.append(part)
    boxes = [cell_box(part) for part in parts]
    sizes_mm = [getattr(part, "size_mm", None) for part in parts]          # a Shape's size can have fewer values
    back = [size is not None and len(size) == 3 and size[2] >= BACK_ROW_MM for size in sizes_mm]
    anchors, grid = [part_anchor(part) for part in parts], table_grid(table)
    if table is not None:
        x0, y0, x1, y1 = table.drawn_box()
        steps = _back_first(boxes, back, x0, y1, x1 - x0, anchors, grid)
    elif parts:
        sizes = [(x1 - x0 + CELL_GAP, y1 - y0 + CELL_GAP) for x0, y0, x1, y1 in boxes]
        first = max(math.sqrt(1.5 * sum(w * d for w, d in sizes)), *(w for w, _ in sizes))
        best = None
        for share in _SHELF_SHARES:         # shelves leave room free, so the first width gives a deeper bench
            tried = _back_first(boxes, back, 0.0, 0.0, first * share, anchors, grid)
            placed = [(x0 + dx, y0 + dy, x1 + dx, y1 + dy) for (x0, y0, x1, y1), (dx, dy) in zip(boxes, tried)]
            box = (min(b[0] for b in placed), min(b[1] for b in placed),
                   max(b[2] for b in placed), max(b[3] for b in placed))
            miss = abs(math.log(max(box[2] - box[0], 1e-9) / max(box[3] - box[1], 1e-9) / 1.5))
            if best is None or miss < best[0]:
                best = (miss, tried, box)
        _, steps, (x0, y0, x1, y1) = best
        # the table at the origin with a hole under each port: the parts move by whole steps of the grid, and the
        # table has an odd number of holes each way, so that one is at its middle
        middle = (round((x0 + x1) / 2.0 / GRID) * GRID, round((y0 + y1) / 2.0 / GRID) * GRID)
        steps = [(dx - middle[0], dy - middle[1]) for dx, dy in steps]
        holes = [2 * math.ceil((max(high - at, at - low) + CELL_GAP / 2.0) / GRID - 1e-9) + 1
                 for low, high, at in ((x0, x1, middle[0]), (y0, y1, middle[1]))]
        table = OpticalTable(length=holes[0] * GRID, width=holes[1] * GRID)
    else:
        table, steps = OpticalTable(), []
    scene = Scene(title=title)
    scene.add(table)
    for part, (dx, dy) in zip(parts, steps):
        at = part.transform.position
        part.transform.position = Vec3(at.x + dx, at.y + dy, at.z)
        scene.add(part)
    return scene


def scene_connections(scene: Scene) -> list[dict[str, Any]]:
    """The links of ``scene`` as data, the contract with a site: a row for each route and a row for each hop of a beam
    (a beam through N anchors gives N - 1 rows), ``{"kind", "from", "to", "label"}``. The kind is ``"fiber"``,
    ``"electrical"`` or ``"free_space"``: a beam is ``"free_space"``; a route of kind fiber or electrical keeps it, a
    wire bond is ``"electrical"``, and any other route takes the kind of its end ports (a fiber port ``"fiber"``, an
    electrical port ``"electrical"``, a beam port ``"free_space"``). Only a route with no such port to read (a route
    by points, a waveguide on a chip) reports its own kind as it is (``"waveguide"``). An end is ``{"item": code or
    None, "part": id, "type": part type, "port": name or None}``, with the id the scene file gives; an end at a bare
    point has ``"part": None`` and ``"point": [x, y]``. An end on a port that an assembly shows is the assembly's use,
    with the item of the use or, when the use has none, of the inner part behind the port. A beam or a route that a
    use brought is inside that part, and a ray that Trace draws (``traced_from``) is the light of its source: neither
    gives a row."""

    from optodraw.core.beam import Beam, FocusingBeam
    from optodraw.core.routing import Route
    from optodraw.schema import _assign_component_ids

    ids = _assign_component_ids(scene)

    def end(anchor: Any, port: Any = None) -> dict[str, Any]:
        if isinstance(anchor, (tuple, list)) and len(anchor) == 2 and isinstance(anchor[0], Component):
            anchor, port = anchor                           # a (part, port) pair: the part as given, not resolved
        if isinstance(anchor, Component):
            holder = anchor if anchor.item is not None or port is None else port_owner(anchor, str(port))[0]
            return {"item": None if holder.item is None else holder.item.code,
                    "part": ids.get(id(anchor)) or anchor._id or anchor.label, "type": anchor.component_type,
                    "port": None if port is None else str(port)}
        point = anchor.as_tuple() if isinstance(anchor, Vec3) else anchor
        return {"item": None, "part": None, "type": None, "port": None, "point": [float(point[0]), float(point[1])]}

    def route_kind(route: Route) -> str:
        if route.kind in ("fiber", "electrical", "wirebond"):
            return "electrical" if route.kind == "wirebond" else route.kind
        for part, port in ((route.start_component, route.start_port), (route.end_component, route.end_port)):
            if part is not None and port is not None:
                owner, name = port_owner(part, str(port))
                found = owner.ports().get(name)
                if found is not None and found.kind in ("fiber", "electrical", "free_space"):
                    return found.kind
        return route.kind

    rows: list[dict[str, Any]] = []
    for node in scene.walk():
        if getattr(node, "owner", None) is not None or getattr(node, "traced_from", None):
            continue
        if isinstance(node, Route):
            points = node.resolve_points()
            ends = [end(node.start_component, node.start_port) if node.start_component is not None else end(points[0]),
                    end(node.end_component, node.end_port) if node.end_component is not None else end(points[-1])]
            kind = route_kind(node)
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
    setup = None if codes is None else {codes} if isinstance(codes, str) else set(codes)     # a text is one code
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
    whose copy changed. A label that still shows the old item's name (or code) takes the new one. A ``size_mm`` takes
    the new item's size when it is still the size the old item gave it: the old item's size, or with none the size of
    its model in ``inventory.models``, or no size at all. A part with no look of its own takes the look of its model
    in ``inventory.models`` (a file, not a URL), also when its item did not change. A part inside a use of an assembly
    keeps its copy: the assembly's definition holds it. A code the list does not have stays as it is."""

    from optodraw.hardware.vendor import as_vendor

    changed = 0
    for node in _outside_uses(scene.root):
        old = node.item
        if old is None or old.code not in inventory:
            continue
        new = inventory[old.code]
        look = inventory.models.get(new.model_number, {}).get("look")
        if node.look is not None or not look or _is_url(_look_path(look)):
            look = None
        if new == old and look is None:
            continue
        if look is not None:
            node.look = as_vendor(look)
        if node.label == item_label(old):
            node.label = item_label(new)
        size = getattr(node, "size_mm", None)
        given = old.size_mm or inventory.models.get(old.model_number, {}).get("size_mm")
        if (new.size_mm is not None and hasattr(node, "size_mm")
                and (tuple(size) if size else None) == (tuple(given) if given else None)):
            node.size_mm = new.size_mm
        node.item = new
        changed += 1
    return changed
