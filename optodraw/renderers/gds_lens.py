"""GDS Lens, the engine of the layout view: one self-contained ES module (GDSII and OASIS parsed by gdstk in
WebAssembly, drawn with WebGL2), vendored at a pinned version with its licences (see vendor/gds-lens/NOTICE).

This is the one place that names the version, so the editor, the notebook view and the one-file page load
the same file. Its parse worker (the engine and the worker script of the same package's inline-wasm build) reads a
GDS in the browser for the 3D chip view.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

GDS_LENS_VERSION = "1.7.0"
GDS_LENS_SHA256 = "56ce13fb77926de4374a1a1dfa617ccfe7d820d946f47f346b5e55fd2c94050c"
GDS_LENS_WORKER_FILES = {
    "gds-lens-engine.js": "0c8ba2bcb0e38978cbd24e9de93efa494beb4f07410e6da2ff87d401a06f47a0",
    "gds-lens-worker.js": "7013b44e55895839f8d749fc81dc6e46dc9432fadd8550aaddf612af2ecbdd38",
}


def gds_lens_path() -> Path:
    """The vendored `gds-lens.js` (the package's single-file esm build)."""

    return Path(__file__).parent / "js" / "vendor" / "gds-lens" / "gds-lens.js"


@lru_cache(maxsize=1)
def gds_lens_source() -> str:
    """The text of `gds-lens.js`, read once."""

    return gds_lens_path().read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def gds_lens_worker_source() -> str:
    """GDS Lens's parse worker as one classic worker script, read once: ``gds-lens-engine.js`` (gdstk in
    WebAssembly, the binary inline), a newline, then ``gds-lens-worker.js``. The engine text holds NUL bytes in its
    inline binary, so a page must serve it as a file or embed it escaped or in base64, never as raw text in a script
    element."""

    folder = gds_lens_path().parent
    engine = (folder / "gds-lens-engine.js").read_text(encoding="utf-8")
    return engine + "\n" + (folder / "gds-lens-worker.js").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def gds_lens_host_source() -> str:
    """optodraw's GDS Lens host (``js/gds_lens_host.js``): a classic script to run before ``gds-lens.js``."""

    return (Path(__file__).parent / "js" / "gds_lens_host.js").read_text(encoding="utf-8")
