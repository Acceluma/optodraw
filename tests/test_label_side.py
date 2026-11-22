"""A part's label beside it (left, right, below) as well as above: papers label a vertical path at its side."""

from __future__ import annotations


import re

import pytest

from optodraw import MZM, Mirror, Photodiode, Scene


def _one(side=None, angle=0):
    scene = Scene(width=80, height=60, platform="free_space")
    mirror = scene.add(Mirror(center=(0, 0), angle=angle, aperture=10, label="M1"))
    if side is not None:
        mirror.label_side = side
    return scene


def test_an_unknown_label_side_names_the_part():
    with pytest.raises(ValueError, match="M1.*label_side"):
        _one("middle").render_svg()




def test_a_top_label_sits_one_text_height_past_the_top_of_its_part_in_svg_and_tikz():
    """No floor that leaves a small part's label floating, and no fixed height that puts a tall part's label on
    its own drawing: the photodiode reaches 2.5 above its centre, the MZM's electrodes 15.39."""

    scene = Scene(width=80, height=60, platform="free_space")
    scene.add(Photodiode(center=(0, 10), label="PD"))
    scene.add(MZM(center=(0, -30), drive_style="gsg", label="MZM"))
    svg = scene.render_svg().as_svg()
    assert re.findall(r'y="(-?[\d.]+)"[^>]*>(PD|MZM)</text>', svg) == [("-5.5", "PD"), ("-18.39", "MZM")]
    tikz = scene.render_tikz()
    assert "[anchor=base] at (0.000,15.500) {PD}" in tikz and "[anchor=base] at (0.000,-11.610) {MZM}" in tikz
    small = scene.render_svg(font_size_pt=4.0).as_svg()       # a page export sets the text small: the gap follows
    assert re.findall(r'y="(-?[\d.]+)"[^>]*>PD</text>', small) == ["-4.0"]
