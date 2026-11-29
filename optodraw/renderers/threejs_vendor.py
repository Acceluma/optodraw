"""three.js for the chip 3D view: the two published ES modules (``three.module.js``, which imports
``three.core.js``), ``OrbitControls.js`` and ``RoomEnvironment.js``, vendored unchanged with the licence (see
vendor/three/NOTICE).

The version is ``THREEJS_VERSION`` in ``threejs_renderer``; this module pins each file by its sha256, so every page
that embeds three.js reads the same files.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

THREE_FILES = {
    "three.core.js": "9edde002b066a9a05676a6127f67735b62baf399bdea529f2f7e31657da769e6",
    "three.module.js": "9052042d676cb0fdc1ddfefe193053f34b7ac0513a616fdac4535d49987812ea",
    "OrbitControls.js": "3d79d07ecb686b4e5d93232eedab255331c1beef711e13164eaa1f68655a5f2b",
    "RoomEnvironment.js": "55f466192cc84298755a424c5e040345006b2ee1455589b3b54126c2ea4123f4",
}
THREE_CORE_IMPORT = "'./three.core.js'"  # how three.module.js names the core: in one import and one export


def three_path(name: str) -> Path:
    """The vendored three.js file ``name``, a key of ``THREE_FILES``."""

    THREE_FILES[name]  # a name outside the pinned set raises KeyError
    return Path(__file__).parent / "js" / "vendor" / "three" / name


@lru_cache(maxsize=None)
def three_source(name: str) -> str:
    """The text of the vendored three.js file ``name``, read once per name."""

    return three_path(name).read_text(encoding="utf-8")
