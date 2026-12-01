"""A lab's real items in optodraw: ``Item``, the record of one item, which a part keeps as its ``item`` and the scene
file saves with the part; ``Inventory``, a lab's list of items, read from records, a JSON or CSV file or one GET of a
URL; the model map (``load_models``), one part and one size for every unit of a model; the part for an item
(``Inventory.part``, ``KINDS``, ``needs_item``); and the item data of a scene, which the
``Scene`` methods ``from_items``, ``items``, ``connections``, ``check_items`` and ``refresh_items`` give."""

from __future__ import annotations

import csv
import http.client
import io
import itertools
import json
import math
import re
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
# holder's own row (a mirror mount, a lens tube, a post). The values of an instrument kind hold a typical bench size,
# ``size_mm`` = (width, depth, height) in mm, round numbers of a usual case and not one maker's; the item's own size
# and its model's size come first (``Inventory.part``).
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
    "rotation mount": ("RotationStage", {}),
    "rotation stage": ("RotationStage", {}),
    "optical breadboard": ("Breadboard", {}),
    "laser": ("Laser", {}),
    "tunable laser": ("Laser", {}),
    "laser driver": ("LaserDriver", {"size_mm": (150.0, 250.0, 80.0)}),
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
    "optical spectrum analyzer": ("OSA", {"size_mm": (420.0, 450.0, 220.0)}),
    "oscilloscope": ("Oscilloscope", {"size_mm": (400.0, 150.0, 200.0)}),
    "function generator": ("WaveformGenerator", {"size_mm": (260.0, 300.0, 110.0)}),
    "smu": ("SMU", {"size_mm": (220.0, 350.0, 90.0)}),
    "power meter": ("OpticalPowerMeter", {"size_mm": (180.0, 80.0, 110.0)}),
    "power meter head": ("PowerMeter", {}),
    "fpga board": ("FPGABoard", {"size_mm": (150.0, 100.0, 25.0)}),
    "desktop pc": ("Computer", {"size_mm": (550.0, 350.0, 450.0)}),
    "single board computer": ("Equipment", {"size_mm": (90.0, 60.0, 20.0)}),
    "tec controller": ("LaserDriver", {"size_mm": (150.0, 250.0, 80.0)}),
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
CELL_GAP = 10.0      # the free space round the largest part in a cell of ``Scene.from_items``, in scene units (1 in)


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


# A part that is drawn as a symbol with its leads, and is a box on the bench: an item of it with a real size is an
# Equipment of that size with these ports (the symbol's own port names), so the bench is at true scale.
BOXED = {"FiberAmplifier": ("in:fiber", "out:fiber")}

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
            for key, kinds, what in (("params", Mapping, "a record of the part's values"),
                                     ("ports", (list, tuple), 'a list of "name:kind" texts')):
                if row.get(key) not in (None, "") and not isinstance(row[key], kinds):
                    raise InventoryError(f"row {number}: {key} is {what}, not {row[key]!r}")
            numbers[item.code] = number
            self._items[item.code] = item
            self._rows[item.code] = dict(row)

    @classmethod
    def load(cls, source: Any, models: Any = None, *, timeout: float = 10.0) -> Inventory:
        """Read an item list: a list of records, a record with an ``"items"`` list, the path of a ``.json`` or ``.csv``
        file, or an ``http(s)`` URL, read with one GET (``_get``: ``timeout`` seconds from the start, 50 MB at most,
        http and https only). A URL whose path ends in ``.csv`` gives CSV, any other gives JSON. A record's keys are
        those of ``Item.from_dict``; the row keeps the others (in a CSV, see ``_csv_records``). A relative ``look`` of
        a list file is in the list's folder. A list from a URL names no file on this computer, so a ``look`` of it
        that is not a URL is left out with one line in ``warnings``; a look that is a URL is not read either
        (``part``). ``models`` is the path of the model map (``load_models``), read first. A row with no code, a code
        twice, a source or a model map that could not be read, or a fault in the map raises InventoryError; a size
        that cannot be read gives the item no size and one line in ``warnings``."""

        models = {} if models is None else load_models(models)
        if isinstance(source, (Mapping, list, tuple)):
            inventory = cls(_records(source, "the item list"))
            inventory.models = models
            return inventory
        name = str(source)
        url = name.startswith(("http://", "https://"))
        as_csv = (urllib.parse.urlsplit(name).path if url else name).lower().endswith(".csv")
        try:
            if url:
                text = _get(name, timeout).decode("utf-8-sig")
            else:
                text = Path(name).expanduser().read_text(encoding="utf-8-sig")
            data = list(csv.DictReader(io.StringIO(text))) if as_csv else json.loads(text)
        except (OSError, ValueError, csv.Error, http.client.HTTPException) as error:
            raise InventoryError(f"could not read {name}: {error}") from error
        inventory = cls(_records(_csv_records(data, name) if as_csv else data, name), source=name)
        inventory.models = models
        for code, row in inventory._rows.items():
            look = row.get("look")
            if look and url and not _is_url(_look_path(look)):
                del row["look"]
                inventory.warnings.append(f"item {code}: a list from a URL names no file on this computer, so its look "
                                          f"{_look_path(look)!r} is not used")
            elif look and not url:
                row["look"] = _in_folder(look, Path(name).expanduser().parent)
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
        """The part for the item ``code``, with the item as its ``item`` and its name (or its code) as its label. Its
        type is the first of the row's ``part``, the ``part`` of its model in ``models``, the type of its kind in
        ``KINDS``, and ``Equipment``, so no item is refused. A type that optodraw does not have (a part of another
        optodraw line, or a ``user:`` part, as no part library is at hand here) or that is not a part
        (``NON_PART_TYPES``: a link, a mark, the grid, a group) gives an Equipment and one line in ``warnings``; so
        does a part that cannot be made from the row's values, as one row never stops a setup. The values are the
        kind's, then the model's ``params``, then the row's, then ``params``; a value of the model or the row that the
        part does not take (``_part_row``) is left out with one line in ``warnings``. The part takes the item's size
        (or the model's), the ports and the look when its registry row lists them; a look that is a URL is not read,
        so the part keeps its own look and ``warnings`` says so. ``item=`` raises TypeError: the part takes the item of
        its code."""

        from optodraw.registry import build_component, component_registry

        if "item" in params:
            raise TypeError(f"Inventory.part gives the part the item {code!r} of the list; it takes no item=")
        item, row = self[code], self._rows[code]
        model = self.models.get(item.model_number, {})
        name, values = row.get("part") or model.get("part"), {}
        if not name:
            kind = kind_for(item.kind)
            name, values = KINDS[kind] if kind else ("Equipment", {})
        values = dict(values)
        given = {**(model.get("params") or {}), **(row.get("params") or {})}
        spec, unknown = _part_row(name, given)
        if spec is None:
            self._warn(f"item {code}: optodraw has no part {name!r}, so it is an Equipment box")
            spec, values = component_registry()["Equipment"], {}
        else:
            for key in unknown:
                self._warn(f"item {code}: the part {spec.name} takes no {key!r}, so the value is left out")
            values.update({key: value for key, value in given.items() if key not in unknown})
        size, ports = item.size_mm or model.get("size_mm"), row.get("ports") or model.get("ports")
        if size and "size_mm" not in spec.parameters and spec.name in BOXED:
            spec, values = component_registry()["Equipment"], {"ports": BOXED[spec.name]}   # a box of its real size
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
        try:
            part = build_component(spec.name, item=item, **values)
        except Exception as error:              # a bad port, look or value of one row
            self._warn(f"item {code}: its part {spec.name!r} could not be made ({error}), so it is an Equipment box")
            values = {**({"size_mm": item.size_mm} if item.size_mm else {}), **params}
            part = build_component("Equipment", item=item, **values)
        if "label" not in values:               # set after the build: not every constructor takes a label
            part.label = item.name or item.code
        return part

    def _warn(self, text: str) -> None:
        """Add ``text`` to ``warnings`` once: ``part`` meets the same row each time it is called."""

        if text not in self.warnings:
            self.warnings.append(text)


def _part_row(name: Any, params: Mapping[str, Any]) -> tuple[Any, list[str]]:
    """The check of a part type and its values, for a row of the model map and a row of a list: the registry row of
    the part ``name`` (None when optodraw has no part of that name, or the type is not a part: ``NON_PART_TYPES``, a
    link, a mark, the grid, a group) and the keys of ``params`` that the part does not take. A part takes the values
    its registry row lists and the keywords every part takes (``center``, ``angle``, ``label`` and the common keys of
    ``optodraw.parts``), but not ``item`` and ``look``, which a row gives in their own keys."""

    from optodraw.parts import _COMMON_KEYS
    from optodraw.registry import component_registry

    name = str(name)
    spec = None if name in NON_PART_TYPES else component_registry().get(name)
    if spec is None:
        return None, []
    taken = {*spec.parameters, "center", "angle", "label", *_COMMON_KEYS} - {"item", "look"}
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
        raise InventoryError(f"the model map is a file, not the URL {name}")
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


def _look_path(look: Any) -> Any:
    """The path of a look: the look itself, or the ``"path"`` of a look given as a record."""

    return look.get("path") if isinstance(look, Mapping) else look


def _is_url(path: Any) -> bool:
    return isinstance(path, str) and path.startswith(("http://", "https://"))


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
            raise urllib.error.HTTPError(newurl, code, f"{msg} - a redirect to {newurl}, which is not http or https",
                                         headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, timeout: float) -> bytes:
    """The answer to one GET of ``url``: over ``http`` or ``https`` only (the opener has no FTP or file handler, and a
    redirect to another scheme raises), read within ``timeout`` seconds from the start (each wait for the server is
    ``timeout`` at most too) and up to ``_LIST_LIMIT`` bytes. A late or a large answer raises OSError or ValueError."""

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


def scene_from_items(inventory: Inventory, codes: Iterable[str], *, table: Component | None = None,
                     title: str = "Setup", taken: Iterable[tuple[float, float, float, float]] = ()) -> Scene:
    """The scene of ``Scene.from_items``: ``table`` (or an ``OpticalTable`` made to fit) and the part of each item in
    rows on it, each part in a cell as wide and as deep as the largest part plus ``CELL_GAP``, by the centre of its
    box. The rows run along the table's x from its top left; with a table given, as many cells as its length holds,
    and the rows that its width does not hold run past its edge. A cell that meets one of the boxes ``taken``
    ``(x0, y0, x1, y1)`` (what stands on a given table already) is left out. A text as ``codes`` is one code; with no
    code, the table has its default size."""

    from optodraw.components.optics.optomech import OpticalTable
    from optodraw.core.scene import Scene
    from optodraw.layout import estimate_component_bounds

    parts, used = [], set()
    for code in dict.fromkeys([codes] if isinstance(codes, str) else codes):    # each item once, in the order given
        part = inventory.part(code)
        part._id = safe_id(code, used)
        used.add(part._id)
        parts.append(part)
    boxes = [estimate_component_bounds(part) for part in parts]
    cell_w = max((x1 - x0 for x0, _, x1, _ in boxes), default=0.0) + CELL_GAP
    cell_h = max((y1 - y0 for _, y0, _, y1 in boxes), default=0.0) + CELL_GAP
    if table is None:
        columns = max(math.ceil(math.sqrt(len(parts))), 1)
        table = (OpticalTable(length=columns * cell_w, width=max(math.ceil(len(parts) / columns), 1) * cell_h)
                 if parts else OpticalTable())
    else:
        columns = max(int(table.length // cell_w), 1)
    scene = Scene(title=title)
    scene.add(table)
    middle, busy = table.transform.position, [tuple(float(v) for v in box) for box in taken]
    left, top = middle.x - table.length / 2.0, middle.y + table.width / 2.0

    def free(cell: int) -> bool:
        row, column = divmod(cell, columns)
        x, y = left + column * cell_w, top - row * cell_h           # the cell's top left corner
        return not any(x < x1 and x0 < x + cell_w and y - cell_h < y1 and y0 < y for x0, y0, x1, y1 in busy)

    cell = -1
    for part, (x0, y0, x1, y1) in zip(parts, boxes):
        cell = next(index for index in itertools.count(cell + 1) if free(index))
        row, column = divmod(cell, columns)
        part.transform.position = Vec3(left + (column + 0.5) * cell_w - (x0 + x1) / 2.0,
                                       top - (row + 0.5) * cell_h - (y0 + y1) / 2.0, part.transform.position.z)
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
    whose copy changed. A label that still shows the old item's name (or code) takes the new one, and a ``size_mm``
    that is still the old item's size takes the new size. A part inside a use of an assembly keeps its copy: the
    assembly's definition holds it. A code the list does not have stays as it is."""

    changed = 0
    for node in _outside_uses(scene.root):
        old = node.item
        if old is None or old.code not in inventory or inventory[old.code] == old:
            continue
        new = inventory[old.code]
        if node.label == (old.name or old.code):
            node.label = new.name or new.code
        size = getattr(node, "size_mm", None)
        if new.size_mm is not None and size is not None and tuple(size) == old.size_mm:
            node.size_mm = new.size_mm
        node.item = new
        changed += 1
    return changed
