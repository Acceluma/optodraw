"""The default run stays short, on every system of the CI: it holds no test that drives a browser and no test of the
slow list. The run before a merge (``OPTODRAW_FULL=1``) keeps them all."""

from __future__ import annotations

import os
from pathlib import Path


def test_the_default_run_holds_no_browser_test_and_no_listed_test(request):
    if "1" in (os.environ.get("OPTODRAW_FULL"), os.environ.get("OPTODRAW_SLOW")):
        return
    listed = set(Path(__file__).with_name("slow_tests.txt").read_text(encoding="utf-8").splitlines())
    held = [item.nodeid for item in request.session.items
            if item.nodeid in listed
            or any(str(mark.kwargs.get("reason", "")).startswith("needs Chrome") for mark in item.iter_markers("skipif"))]
    assert not held, f"{len(held)} slow tests are in the default run, the first: {held[0]}"
