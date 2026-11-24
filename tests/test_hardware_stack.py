"""Mounts and stacks: each optic on the smallest catalogue mount that holds it, stacks joined at their anchors."""

from __future__ import annotations

import pytest

from optodraw.hardware import catalog
from optodraw.hardware.stack import mount_for


def test_each_optic_takes_the_smallest_mount_that_holds_it():
    assert mount_for("mirror", 10.0) == "mount_km100"     # 25.4 mm
    assert mount_for("mirror", 4.0) == "mount_km05"
    assert mount_for("lens", 16.0) == "mount_lmr2"
    assert mount_for("mirror", 25.0) is None               # past 2 in: the present look stays


def test_every_mount_has_its_optic_and_post_anchors():
    models = catalog.models()
    for key in ("mount_km05", "mount_km100", "mount_km200", "mount_lmr05", "mount_lmr1", "mount_lmr2"):
        assert {"optic", "post_top"} <= set(models[key].anchors), key
    assert models["mount_km100"].anchors["optic"].origin[2] == pytest.approx(25.4)       # the drawing's optic centre
