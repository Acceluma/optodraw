"""The editor's item list (``optodraw.inventory``): the routes of the palette's Inventory group and of Add items.

The list is the editor's, not a scene's. Three settings, read from the environment each time a route asks, set it up:
``OPTODRAW_INVENTORY`` (the list: a JSON or CSV file, or an http(s) URL), ``OPTODRAW_INVENTORY_MODELS`` (the model map
file) and ``OPTODRAW_INVENTORY_LINK`` (an http(s) link with ``{code}`` for each item). With no list set, the editor
reads nothing. The list loads the first time a route asks for it and on Refresh, within ``LOAD_TIMEOUT``; a source that
does not answer, or any other fault of the load, gives its error in the list answer beside the last good list, and every
other route works. No request names what to read."""

from __future__ import annotations

import os
import threading
from typing import Any, NamedTuple
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from optodraw.inventory import Inventory, InventoryError, load_models, shown_url

router = APIRouter(prefix="/inventory")

LOAD_TIMEOUT = 5.0      # seconds: a list source that does not answer must not hold the editor


class Settings(NamedTuple):
    """The editor's item list settings as the environment has them now; an empty one is not set."""

    source: str         # OPTODRAW_INVENTORY: the list, a file or an http(s) URL
    models: str         # OPTODRAW_INVENTORY_MODELS: the model map file
    link: str           # OPTODRAW_INVENTORY_LINK: a link with {code}, given back with each item


def settings() -> Settings:
    """The three settings, read now."""

    return Settings(*(os.environ.get(name, "").strip() for name in
                      ("OPTODRAW_INVENTORY", "OPTODRAW_INVENTORY_MODELS", "OPTODRAW_INVENTORY_LINK")))


class _Loaded(NamedTuple):
    """One read of the list: the settings it was read for, the list (the last good one of these settings when this
    read failed, None when there is none) and why the read failed, and the registry type of each item's part."""

    key: tuple[str, str]
    inventory: Inventory | None
    error: str | None
    parts: dict[str, str]


_lock = threading.Lock()
_loaded: _Loaded | None = None


def _load(wanted: Settings, *, again: bool = False) -> _Loaded | None:
    """The list of ``wanted`` with its model map, read now when it was not read for these settings (or with
    ``again``), else as it was read; None with no list set. A list or a model map that cannot be read, a map with a
    fault, or any other error of the load keeps its error until the next Refresh, beside the last good list of these
    settings (none on a first load). Each item's part is built once here, for its type: a request builds none."""

    global _loaded
    if not wanted.source:
        return None
    key = (wanted.source, wanted.models)
    with _lock:
        current = _loaded
        if not again and current is not None and current.key == key:
            return current
        last = current if current is not None and current.key == key else _Loaded(key, None, None, {})
    try:
        inventory = Inventory.load(wanted.source, models=wanted.models or None, timeout=LOAD_TIMEOUT)
        parts = {item.code: inventory.part(item.code).component_type for item in inventory}
    except Exception as error:          # a fault of the list or the map is the list answer's error, not a 500
        text = (str(error) if isinstance(error, InventoryError)
                else f"could not load {shown_url(wanted.source)}: {error}")
        updated = last._replace(error=text)
    else:
        updated = _Loaded(key, inventory, None, parts)
    with _lock:
        _loaded = updated
        return _loaded


def loaded_inventory() -> Inventory | None:
    """The last good list the editor has read for the settings as they are now, or None (no list set, none read yet,
    or none that could be read). It reads nothing."""

    wanted = settings()
    with _lock:
        state = _loaded
    if not wanted.source or state is None or state.key != (wanted.source, wanted.models):
        return None
    return state.inventory


def reload_models() -> None:
    """Read the model map of the loaded list again, after the editor changed the map: the list stays as it was read. A
    map that cannot be read now is the list answer's error, as on a load. With no list or no map loaded it reads
    nothing."""

    global _loaded
    wanted = settings()
    with _lock:
        state = _loaded
        if not wanted.models or state is None or state.inventory is None or state.key != (wanted.source, wanted.models):
            return
        try:
            new_models = load_models(wanted.models)
            state.inventory.models = new_models
            parts = {item.code: state.inventory.part(item.code).component_type for item in state.inventory}
        except InventoryError as error:
            _loaded = state._replace(error=str(error))
        else:
            _loaded = state._replace(error=None, parts=parts)


def _answer(wanted: Settings, state: _Loaded | None, q: str = "", limit: int = 200) -> dict[str, Any]:
    """The list answer: the source (a URL as ``shown_url`` shows it), the error of the last read (None when it was
    read), the ``warnings`` (the list's, and why the link setting is not used: it must start with http:// or https://
    and hold ``{code}``), ``models`` (True when a model map is set) and the first ``limit`` items of the last good list
    that ``q`` finds (``Inventory.search``), in list order, with ``total``, the number of items it finds. Each item has
    the type of its part, ``placed`` and, with the link setting, its ``link``. ``placed`` is the id of the part of the
    open scene that holds the item at any depth, True when only a part of an outer level holds it (the page or an open
    assembly around: ``EditorSession.held_items``), and None when no part holds it."""

    if state is None:
        return {"configured": False, "source": "", "error": None, "items": []}
    link, warnings = wanted.link, []
    if link and not (link.startswith(("http://", "https://")) and "{code}" in link):
        link = ""
        warnings.append("OPTODRAW_INVENTORY_LINK is not used: it must start with http:// or https:// and hold {code}")
    models = {"models": True} if wanted.models else {}
    if state.inventory is None:
        return {"configured": True, "source": shown_url(wanted.source), "error": state.error, "items": [],
                "warnings": warnings, **models}
    from .api import _session

    held = _session().held_items()
    found = state.inventory.search(q)
    items = []
    for item in found[:limit]:
        placed = (held[item.code] or True) if item.code in held else None
        row = {**item.to_dict(), "part": state.parts[item.code], "placed": placed}
        if link:
            row["link"] = link.replace("{code}", quote(item.code, safe=""))
        items.append(row)
    return {"configured": True, "source": state.inventory.source, "error": state.error, "items": items,
            "total": len(found), "warnings": [*state.inventory.warnings, *warnings], **models}


@router.get("")
def list_items(q: str = "", limit: int = Query(200, ge=1, le=1000)) -> dict[str, Any]:
    """The first ``limit`` items of the editor's list that ``q`` finds (the list is read the first time it is asked
    for), or why there are none."""

    wanted = settings()
    return _answer(wanted, _load(wanted), q, limit)


@router.post("/refresh")
def refresh_items() -> dict[str, Any]:
    """Read the list again; the answer is the list answer."""

    wanted = settings()
    return _answer(wanted, _load(wanted, again=True))


class AddBody(BaseModel):
    codes: list[str]


@router.post("/add")
def add_items(body: AddBody) -> dict[str, Any]:
    """Add the parts of the items ``codes`` to the open scene in one edit (``EditorSession.add_items``): the scene
    payload with ``added`` (the new ids), ``unknown`` and ``placed`` (codes)."""

    from .api import _session, _svg_payload

    state = _load(settings())
    if state is None:
        raise HTTPException(status_code=400, detail="the editor has no item list: set OPTODRAW_INVENTORY to a list "
                                                    "file or URL")
    if state.inventory is None:
        raise HTTPException(status_code=400, detail=state.error)
    session = _session()
    try:
        result = session.add_items(state.inventory, body.codes)
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {**result, **_svg_payload(session)}
