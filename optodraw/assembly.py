"""An assembly: a scene kept as one part, with the ports of its inner parts that it shows. A scene file saves each
definition once, by digest, under ``"assemblies"``, and each use as a short record. When a use joins a scene, the
inner beams and routes join it too, owned by that use."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from functools import cached_property
from typing import TYPE_CHECKING, Any

from optodraw.core.component import LINK_TYPES, Component, Group
from optodraw.core.ports import Port
from optodraw.core.transform import Transform, Vec3

if TYPE_CHECKING:
    from optodraw.core.scene import Scene

# What a definition keeps of a scene spec: the parts, the links between them and the tables of the user parts and
# the nested assemblies they name. Not the title, the size or the metadata.
_SPEC_KEYS = ("components", "routes", "beams", "part_definitions", "assets", "assemblies")


def _named(name: str, error: Exception) -> ValueError:
    """``error`` as a ValueError that names the assembly it comes from."""

    message = error.args[0] if isinstance(error, KeyError) and error.args else str(error)
    return ValueError(f"assembly {name!r}: {message}")


def _whole_numbers(value: Any) -> Any:
    """``value`` with each float that is a whole number as an int: JSON from a browser has 20 where Python wrote 20.0."""

    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _whole_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_whole_numbers(item) for item in value]
    return value


@dataclass(frozen=True)
class AssemblyDefinition:
    """What an assembly is: its name, the scene spec of its parts, beams and routes (no title, size or metadata), and
    its shown ports, each shown name to an inner part id and a port name. A scene file saves it once, by digest."""

    name: str
    spec: dict
    ports: dict

    def __post_init__(self) -> None:
        try:
            ports = {str(shown): (str(part), str(port)) for shown, (part, port) in dict(self.ports).items()}
        except (TypeError, ValueError) as error:
            raise ValueError(f"assembly {self.name!r}: each shown port is a name and (part id, port name), "
                             f"not {self.ports!r}") from error
        object.__setattr__(self, "ports", ports)
        object.__setattr__(self, "spec", json.loads(json.dumps(self.spec)))   # plain JSON, as a file gives it back

    def to_dict(self) -> dict[str, Any]:
        """The record a scene file keeps under the digest."""

        return {"name": self.name, "spec": self.spec, "ports": {shown: list(end) for shown, end in self.ports.items()}}

    @cached_property
    def digest(self) -> str:
        """The first 16 hex characters of the SHA-256 of the record's canonical JSON (sorted keys, no spaces, a whole
        number written without a fraction, so a file that went through a browser keeps its key)."""

        payload = json.dumps(_whole_numbers(self.to_dict()), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    @classmethod
    def from_dict(cls, record: Any) -> AssemblyDefinition:
        """A definition from its record in a scene file."""

        name = record.get("name") if isinstance(record, dict) else None
        if not (isinstance(name, str) and isinstance(record.get("spec"), dict)
                and isinstance(record.get("ports"), dict)):
            raise ValueError(f"assembly {name!r}: a saved assembly has a name, a scene spec and its shown ports")
        return cls(name, record["spec"], record["ports"])


def read_assemblies(payload: dict[str, Any]) -> dict[str, AssemblyDefinition]:
    """The ``"assemblies"`` table of a scene file: each definition by its digest."""

    table = payload.get("assemblies") or {}
    if not isinstance(table, dict):
        raise ValueError("assemblies is an object of assembly definitions keyed by digest")
    return {digest: AssemblyDefinition.from_dict(record) for digest, record in table.items()}


class Assembly(Group):
    """A scene kept as one part: a group whose children are copies of the scene's parts, in the assembly's frame.
    ``ports`` maps a shown name to an inner ``(part id, port name)``; with None, each port of an inner part that no
    inner beam or route ends on is shown as ``"<part id>.<port>"``. Built from an :class:`AssemblyDefinition`, it
    takes the definition's name and ports unless given. ``z``, ``rotation_x`` and ``rotation_y`` lift and tilt it as
    one body. Added to a scene, it brings its inner beams and routes, owned by it (:func:`add_links`)."""

    component_type = "Assembly"

    def __init__(self, definition_or_scene: AssemblyDefinition | Scene, ports: dict | None = None, name: str = "",
                 center=(0, 0), angle: float = 0, **kwargs: Any):
        super().__init__(transform=Transform(position=self._parse_center(center),
                                             rotation_deg=Vec3(0.0, 0.0, float(angle))), **kwargs)
        if isinstance(definition_or_scene, AssemblyDefinition):
            name, spec = name or definition_or_scene.name, definition_or_scene.spec
            ports = definition_or_scene.ports if ports is None else ports
        else:
            from optodraw.schema import scene_to_spec

            saved = scene_to_spec(definition_or_scene)
            name, spec = name or definition_or_scene.title, {key: saved[key] for key in _SPEC_KEYS if key in saved}
        self._inner = self._build(name, spec)
        self.definition = AssemblyDefinition(name, spec, self._free_ports(spec) if ports is None else ports)
        for shown, (part_id, port) in self.definition.ports.items():
            part = self._inner.get(part_id)
            if part is None or port not in part.ports():
                raise ValueError(f"assembly {name!r} shows {shown!r} as {part_id}.{port}, which is no port of an "
                                 f"inner part")
        self._name_parts("")

    def _build(self, name: str, spec: dict[str, Any]) -> dict[str, Component]:
        """Load the inner scene, take its parts as children, and return every inner part by its inner id."""

        from optodraw.schema import _assign_component_ids, scene_from_spec

        try:
            inner = scene_from_spec(spec)
        except (KeyError, ValueError, TypeError, AttributeError) as error:    # a malformed record ("components": "x")
            raise _named(name, error) from error
        ids = _assign_component_ids(inner)
        parts = {ids[id(node)]: node for node in inner.walk() if id(node) in ids}
        for node in [node for node in inner.root.children if node.component_type not in LINK_TYPES]:
            self.add(node)
        return parts

    def _free_ports(self, spec: dict[str, Any]) -> dict[str, tuple[str, str]]:
        """Each port of an inner part (not of a part inside a nested assembly) that no inner beam or route ends on."""

        ends = [route.get(key) for route in spec.get("routes", []) for key in ("from", "to")]
        ends += [stop for beam in spec.get("beams", []) for stop in beam.get("path", [])]
        used = {tuple(end) for end in ends
                if isinstance(end, (list, tuple)) and len(end) == 2 and isinstance(end[0], str)}
        return {f"{part_id}.{port}": (part_id, port) for part_id, part in self._inner.items()
                if _outermost_use(part._parent, self) is None for port in part.ports() if (part_id, port) not in used}

    def _name_parts(self, use_id: str) -> None:
        """Give the use its id and each inner part the id ``"<use id>/<inner id>"``; no ids while the use has none."""

        self._id = use_id
        for inner_id, part in self._inner.items():
            part._id = f"{use_id}/{inner_id}" if use_id else ""

    def ports(self) -> dict[str, Port]:
        """The shown ports in the assembly's frame: each inner part's port, moved by the part's place in it."""

        shown = {}
        for name, (part_id, port) in self.definition.ports.items():
            part = self._inner[part_id]
            place, node = part.transform, part._parent
            while node is not self:
                place, node = node.transform.compose(place), node._parent
            shown[name] = replace(part.ports()[port].transformed(place), name=name)
        return shown

    def world_ports(self) -> dict[str, Port]:
        # each in one step from its inner part: a port turned out of the plane by both the part and the assembly keeps
        # its way, which two steps through a plane angle would lose
        return {name: replace(self._inner[part_id].world_port(port), name=name)
                for name, (part_id, port) in self.definition.ports.items()}

    @property
    def scene(self) -> Scene:
        """A new scene of the definition, to edit: its parts, beams and routes, where they stand in the assembly."""

        from optodraw.schema import scene_from_spec

        return scene_from_spec({**self.definition.spec, "title": self.definition.name})


def _outermost_use(node: Component | None, top: Group | None) -> Assembly | None:
    """The outermost assembly that is ``node`` or holds it, below ``top``; None when there is none."""

    use = None
    while node is not None and node is not top:
        if isinstance(node, Assembly):
            use = node
        node = node._parent
    return use


def refuse_hidden_ports(anchors: Any, top: Group) -> None:
    """Refuse a beam or a route that ends on a port inside an assembly which the assembly does not show (a file edited
    by hand). ``top`` is the group the link belongs to: the scene's root, or the assembly that owns the link."""

    for anchor in anchors:
        if not (isinstance(anchor, tuple) and len(anchor) == 2 and isinstance(anchor[0], Component)):
            continue
        part, port = anchor
        use = _outermost_use(part, top)
        if use is None:
            continue
        shown = use.definition.ports
        if part is use:
            name, ok = str(port), port in shown
        else:
            inner = next((key for key, value in use._inner.items() if value is part), part.label)
            name, ok = f"{inner}.{port}", (inner, port) in shown.values()
        if not ok:
            raise ValueError(f"assembly {use.definition.name!r} does not show the port {name!r}; it shows "
                             f"{', '.join(sorted(shown)) or 'none'}")


def edited(definition: AssemblyDefinition, opened: dict[str, Any],
           spec: dict[str, Any]) -> tuple[AssemblyDefinition, frozenset[str]] | None:
    """``definition`` after an edit of its scene from the scene spec ``opened`` (as the editor opened it) to ``spec``,
    with the ids of the parts inside it (``"<use id>/<inner id>"`` for a part inside a nested use), or None when the
    edit changed no part, link or table: a scene's title, size and metadata are not part of an assembly. A shown port
    whose inner part and port are still there keeps its name; one that went is left out. Each port of a part new in
    the edit that no inner beam or route ends on is shown as ``"<part id>.<port>"``, as :class:`Assembly` shows the
    ports of a scene with no port list."""

    def kept(scene: dict[str, Any]) -> dict[str, Any]:
        return {key: scene[key] for key in _SPEC_KEYS if key in scene}

    if kept(spec) == kept(opened):
        return None
    before = Assembly(AssemblyDefinition(definition.name, kept(opened), {}))._inner
    after = Assembly(AssemblyDefinition(definition.name, kept(spec), {}))
    ports = {shown: (part, port) for shown, (part, port) in definition.ports.items()
             if part in after._inner and port in after._inner[part].ports()}
    for shown, end in after._free_ports(kept(spec)).items():
        if end[0] not in before:
            ports.setdefault(shown, end)
    return AssemblyDefinition(definition.name, kept(spec), ports), frozenset(after._inner)


def _in_frame(link: dict[str, Any], frame: Transform) -> dict[str, Any]:
    """An inner beam or route spec with its plain coordinates (a route's points and waypoints, a beam's coordinate
    stops) moved from the assembly's frame into the scene's. Its ends on parts follow the parts."""

    def moved(value: Any) -> Any:
        if not (isinstance(value, list) and len(value) in (2, 3)
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)):
            return value
        point = frame.apply_to_point(Vec3(*value) if len(value) == 3 else Vec3(value[0], value[1], 0.0))
        return [float(point.x), float(point.y)] + ([float(point.z)] if len(value) == 3 else [])

    def moved_step(step: Any) -> Any:       # a waypoint {"x", "y"} of a route, as the page writes it
        if not (isinstance(step, dict) and "x" in step and "y" in step):
            return step
        x, y = moved([step["x"], step["y"]])
        return {**step, "x": x, "y": y}

    if isinstance(link.get("steps"), list):
        link = {**link, "steps": [moved_step(step) for step in link["steps"]]}
    key = "points" if "points" in link else "path"
    return {**link, key: [moved(value) for value in link[key]]} if key in link else link


def add_links(scene: Scene, component: Component) -> None:
    """Add to ``scene`` the inner beams and routes of each assembly in ``component`` (itself, in a group, or nested in
    another assembly), bound to the inner parts of that use and owned by it: the scene draws them once, saves them
    only in the definition, and drops them with the use."""

    from optodraw.schema import _add_beam_from_spec, _add_route_from_spec

    nodes = [component, *component.walk()] if isinstance(component, Group) else [component]
    for use in [node for node in nodes if isinstance(node, Assembly)]:
        frame = use.world_transform
        try:
            for index, route in enumerate(use.definition.spec.get("routes", [])):
                named = {**route, "id": route.get("id") or f"route{index}"}
                _add_route_from_spec(scene, _in_frame(named, frame), dict(use._inner), owner=use)
            for index, beam in enumerate(use.definition.spec.get("beams", [])):
                named = {**beam, "id": beam.get("id") or f"beam{index}"}
                _add_beam_from_spec(scene, _in_frame(named, frame), dict(use._inner), owner=use)
        except (KeyError, ValueError, TypeError) as error:
            raise _named(use.definition.name, error) from error
