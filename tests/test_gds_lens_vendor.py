"""The layout view's engine: GDS Lens 1.7.0 (MIT), its single-file esm build and its parse worker, vendored with its
licences; and the chip 3D view's three.js 0.186.0 (MIT), vendored with its licence."""

from __future__ import annotations

import hashlib
import re


def test_the_vendored_viewer_is_the_pinned_build():
    from optodraw.renderers.gds_lens import GDS_LENS_SHA256, GDS_LENS_VERSION, gds_lens_path

    path = gds_lens_path()
    assert GDS_LENS_VERSION == "1.7.0"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == GDS_LENS_SHA256
    assert 'customElements.define("gds-lens"' in path.read_text(encoding="utf-8")


def test_the_viewer_fetches_nothing():
    from optodraw.renderers.gds_lens import gds_lens_source

    src = gds_lens_source()
    assert "gds-lens-engine.wasm" not in src            # the esm build inlines its binary
    assert gds_lens_source() is src                     # read once


def test_the_vendored_parse_worker_is_the_pinned_build():
    from optodraw.renderers.gds_lens import GDS_LENS_WORKER_FILES, gds_lens_path, gds_lens_worker_source

    assert set(GDS_LENS_WORKER_FILES) == {"gds-lens-engine.js", "gds-lens-worker.js"}
    for name, sha in GDS_LENS_WORKER_FILES.items():
        assert hashlib.sha256((gds_lens_path().parent / name).read_bytes()).hexdigest() == sha, name
    assert gds_lens_worker_source() is gds_lens_worker_source()   # read once


def test_the_vendored_three_is_the_pinned_build():
    from optodraw.renderers.threejs_renderer import THREEJS_VERSION
    from optodraw.renderers.threejs_vendor import THREE_CORE_IMPORT, THREE_FILES, three_path, three_source

    assert THREEJS_VERSION == "0.186.0"
    assert set(THREE_FILES) == {"three.core.js", "three.module.js", "OrbitControls.js", "RoomEnvironment.js"}
    for name, sha in THREE_FILES.items():
        assert hashlib.sha256(three_path(name).read_bytes()).hexdigest() == sha, name
        assert not re.search(r"""from\s*['"]https?:""", three_source(name)), name
    assert three_source("three.module.js").count(THREE_CORE_IMPORT) == 2   # one import, one export from
    assert "from 'three'" in three_source("OrbitControls.js")             # later tasks rewrite this specifier
