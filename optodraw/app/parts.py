"""Editor-owned parts share the workspace content-addressed asset store."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile

from optodraw.assembly import AssemblyDefinition
from optodraw.parts import PartDefinition
from optodraw.parts.serialization import AssetStore, add_definition, read_definitions

# The catalogue name of an assembly in My parts is "assembly:<its name>". A user part's is "user:<group>/<name>" and a
# built-in part's has no colon, so the three never meet, whatever text an assembly's name holds.
ASSEMBLY = "assembly:"
_MAX_ASSEMBLY = 16 * 1024 * 1024      # an assembly file keeps the artwork of the user parts inside it


class EditorParts:
    """My parts of one workspace folder: each user part in ``.parts`` (its artwork in the shared asset store) and each
    assembly in ``.assemblies`` (its record as JSON), one file per name, named by the SHA-256 of the name."""

    def __init__(self, workspace_root):
        self.root = Path(workspace_root) / ".parts"
        self.assembly_root = Path(workspace_root) / ".assemblies"
        self.assets = AssetStore(Path(workspace_root) / ".assets")

    @staticmethod
    def _filename(name):
        return hashlib.sha256(name.encode("utf-8")).hexdigest() + ".json"

    def _files(self, folder, limit, pattern="*.json"):
        """Each file of ``folder`` that ``pattern`` matches with its JSON, after the checks of the folder, the count
        and the size."""

        if folder.is_symlink():
            raise ValueError("My parts folder cannot be a symlink")
        for count, path in enumerate(sorted(folder.glob(pattern))):
            if count >= 1000 or path.is_symlink() or path.stat().st_size > limit:
                raise ValueError(f"Invalid My parts file or size limit: {path.name}")
            yield path, json.loads(path.read_text(encoding="utf-8"))

    def definitions(self):
        result = {}
        for path, payload in self._files(self.root, 2*1024*1024):
            definitions = read_definitions(self.assets.hydrate(payload))
            if len(definitions) != 1:
                raise ValueError(f"My parts file needs one definition: {path.name}")
            definition = next(iter(definitions.values()))
            if path.name != self._filename(definition.name):
                raise ValueError(f"My parts filename does not match {definition.name}")
            result[definition.name] = definition
        return result

    def assemblies(self):
        """The assemblies in My parts, by name."""

        result = {}
        for path, record in self._files(self.assembly_root, _MAX_ASSEMBLY):
            definition = AssemblyDefinition.from_dict(record)
            if path.name != self._filename(definition.name):
                raise ValueError(f"My parts filename does not match {definition.name}")
            result[definition.name] = definition
        return result

    def get(self, name):
        try:
            return self.definitions()[name]
        except KeyError:
            raise KeyError(f"Unknown My part: {name}") from None

    def assembly(self, name):
        """The assembly ``name`` in My parts, read from its one file (the name's file name is the only pattern)."""

        for path, record in self._files(self.assembly_root, _MAX_ASSEMBLY, self._filename(name)):
            definition = AssemblyDefinition.from_dict(record)
            if path.name != self._filename(definition.name):
                raise ValueError(f"My parts filename does not match {definition.name}")
            return definition
        raise KeyError(f"Unknown My parts assembly: {name}")

    def save(self, definition: PartDefinition | AssemblyDefinition, replace: bool = False):
        """Keep a user part or an assembly under its name. A changed definition under a name that My parts holds
        already raises ValueError; with ``replace`` it takes that name's place."""

        assembly = isinstance(definition, AssemblyDefinition)
        previous = (self.assemblies() if assembly else self.definitions()).get(definition.name)
        if previous is not None and previous.digest == definition.digest:
            return definition
        if previous is not None and not replace:
            raise ValueError(f"{definition.name}: already registered; use a new name for the changed definition")
        if assembly:
            record = definition.to_dict()
            if len(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()) > _MAX_ASSEMBLY:
                raise ValueError(f"{definition.name}: the assembly is over the {_MAX_ASSEMBLY // 2**20} MiB that My "
                                 f"parts keeps")     # a larger file would stop My parts from listing anything
            self._write(self.assembly_root, definition.name, record)
        else:
            manifests, assets = {}, {}
            add_definition(definition, manifests, assets)
            self._write(self.root, definition.name,
                        self.assets.externalize({"part_definitions": manifests, "assets": assets}))
        return definition

    def _write(self, folder, name, payload):
        folder.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile("w", dir=folder, encoding="utf-8", delete=False)
        try:
            with handle:
                json.dump(payload, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(handle.name, folder / self._filename(name))
        finally:
            Path(handle.name).unlink(missing_ok=True)


def describe_part(definition):
    metadata = {p.name: {**p.to_dict(), "type": ("number" if p.type in {"int", "float"} else
                                                "text" if p.type == "string" else p.type),
                         "options": list(p.choices)} for p in definition.parameters}
    metadata.update(scale={"type": "number", "default": 1., "min": 1e-12},
                    variant={"type": "enum", "default": definition.default_variant,
                             "choices": [v.name for v in definition.variants]})
    return {"kind": "part", "name": definition.name, "display_name": definition.name.split("/", 1)[1],
            "category": "my_parts", "platform": definition.platform,
            "description": definition.description, "definition_hash": definition.digest,
            "parameters": ["scale", "variant", *[p.name for p in definition.parameters]],
            "param_meta": metadata}


def describe_assembly(definition: AssemblyDefinition):
    """An assembly in My parts as the palette and ``GET /api/parts`` list it: its name, its key and its shown ports."""

    shown = ", ".join(sorted(definition.ports)) or "none"
    return {"kind": "assembly", "name": definition.name, "display_name": definition.name, "category": "my_parts",
            "platform": "free_space", "description": f"Assembly. Shown ports: {shown}",
            "definition_hash": definition.digest, "ports": sorted(definition.ports)}
