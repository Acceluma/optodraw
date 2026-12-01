"""A lab's real items in optodraw: ``Item``, the record of one item, which a part keeps as its ``item`` and the scene
file saves with the part."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Any, Mapping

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
            raise ValueError("an item needs a code")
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
