"""Plain shapes to build hardware from: a box, an upright cylinder, a plate with through holes and a tube along a
path, at their real size in mm, with no ports."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from optodraw.components.optics._shared import _set_common_free_space_fields, _transparent_material
from optodraw.core.component import Component
from optodraw.core.ports import Port
from optodraw.hardware import MM_PER_UNIT

_EDGE = "#27272a"                  # the 2D outline, as a table's edge
_EDGE_WIDTH = 0.12
_HOLE_2D = "#ffffff"               # a through hole in plan, as on a table
_HOLE_ANGLES = [2.0 * math.pi * k / 40 for k in range(40)]


@dataclass
class Shape(Component):
    """A plain shape at its real size in mm, with no ports. ``kind`` is ``"box"`` (``size_mm`` = width, depth,
    height), ``"cylinder"`` (diameter, height; upright), ``"plate"`` (width, depth, thickness, with ``holes`` as
    ``(x_mm, y_mm, diameter_mm)`` from its centre, cut through) or ``"tube"`` (outer diameter, along ``path``, the
    points ``(x_mm, y_mm, z_mm)`` from the part's centre). ``holes`` count for a plate only, ``path`` for a tube
    only. It stands on the table, with no post; a tube runs at the heights of its path."""

    component_type = "Shape"
    SIZES = {"box": ("width", "depth", "height"), "cylinder": ("diameter", "height"),
             "plate": ("width", "depth", "thickness"), "tube": ("outer diameter",)}
    KINDS = tuple(SIZES)
    lies_on_table = True

    def __init__(self, center=(0, 0), angle=0, kind="box", size_mm=(100.0, 100.0, 50.0), holes=(), path=(), **kwargs):
        if kind not in self.SIZES:
            raise ValueError(f"a Shape is one of {', '.join(self.KINDS)}, not {kind!r}")
        size = (float(size_mm),) if isinstance(size_mm, (int, float)) else tuple(float(v) for v in size_mm)
        names = self.SIZES[kind]
        if len(size) != len(names) or min(size) <= 0:
            raise ValueError(f"a {kind} takes size_mm = ({', '.join(names)}) in mm, each above 0, not {size_mm!r}")
        self.kind = kind
        self.size_mm = size
        self.holes = tuple(tuple(float(v) for v in hole) for hole in holes or ())
        self.path = tuple(tuple(float(v) for v in point) for point in path or ())
        numbers = (*size, *(v for hole in self.holes for v in hole), *(v for point in self.path for v in point))
        if not all(math.isfinite(v) for v in numbers):
            raise ValueError(f"a Shape takes finite numbers in mm, not {next(v for v in numbers if not math.isfinite(v))}")
        if kind == "plate":
            width, depth, _ = size
            for hole in self.holes:
                if (len(hole) != 3 or hole[2] <= 0 or abs(hole[0]) + hole[2] / 2.0 >= width / 2.0
                        or abs(hole[1]) + hole[2] / 2.0 >= depth / 2.0):
                    raise ValueError(f"a hole is (x_mm, y_mm, diameter_mm) inside the {width:g} x {depth:g} mm "
                                     f"plate, not {hole!r}")
        if kind == "tube" and (len(self.path) < 2 or any(len(point) != 3 for point in self.path)):
            raise ValueError(f"a tube runs along two or more points (x_mm, y_mm, z_mm), not {path!r}")
        _set_common_free_space_fields(self, center, angle, kwargs, color="#c3c8ce", opacity=1.0,
                                      material_preset="aluminum")

    def ports(self) -> dict[str, Port]:
        return {}

    def symbol_1d(self) -> tuple[str, dict[str, Any]]:
        # a shape has no symbol of its own and no ports: the portless platform symbol stands in for it
        return ("platform", {})

    def geometry_2d(self) -> dict[str, Any]:
        size = [v / MM_PER_UNIT for v in self.size_mm]
        if self.kind == "tube":
            return self._tube_2d(size[0] / 2.0)
        outline = {"fill": self.color, "stroke": _EDGE, "stroke_width": _EDGE_WIDTH, "opacity": self.opacity}
        if self.kind == "cylinder":
            return {"type": "circle", "cx": 0.0, "cy": 0.0, "r": size[0] / 2.0, **outline}
        children = [{"type": "rect", "cx": 0.0, "cy": 0.0, "w": size[0], "h": size[1], **outline}]
        if self.kind == "plate":
            children += [{"type": "circle", "cx": x / MM_PER_UNIT, "cy": y / MM_PER_UNIT, "r": d / MM_PER_UNIT / 2.0,
                          **outline, "fill": _HOLE_2D} for x, y, d in self.holes]
        return {"type": "group", "children": children}

    def _tube_2d(self, radius: float) -> dict[str, Any]:
        points = [(x / MM_PER_UNIT, y / MM_PER_UNIT) for x, y, _ in self.path]
        line = {"type": "polyline", "points": points, "linecap": "round", "linejoin": "round", "opacity": self.opacity}
        return {"type": "group", "children": [
            {**line, "stroke": _EDGE, "stroke_width": 2.0 * radius},
            {**line, "stroke": self.color, "stroke_width": max(2.0 * (radius - _EDGE_WIDTH), radius)},
            # the box of a polyline leaves out its width: a clear disc at each point (a round end or bend) gives the
            # layout and the label the tube's true box
            *({"type": "circle", "cx": x, "cy": y, "r": radius, "fill": "none", "stroke": "none"} for x, y in points),
        ]}

    def geometry_3d(self) -> dict[str, Any]:
        # the viewer's frame: x, y up, z = -y of the plan; each solid has its bottom at y = 0
        size = [v / MM_PER_UNIT for v in self.size_mm]
        material = _transparent_material(self.color, self.opacity, self.material_preset)
        if self.kind == "box":
            width, depth, height = size
            return {"shape": "box", "width": width, "height": height, "depth": depth,
                    "position": [0.0, height / 2.0, 0.0], "material": material}
        if self.kind == "cylinder":
            diameter, height = size
            return {"shape": "cylinder", "radius": diameter / 2.0, "height": height,
                    "position": [0.0, height / 2.0, 0.0], "material": material}
        if self.kind == "plate":
            hw, hd = size[0] / 2.0, size[1] / 2.0
            holes = [[((x + d / 2.0 * math.cos(t)) / MM_PER_UNIT, (y + d / 2.0 * math.sin(t)) / MM_PER_UNIT)
                      for t in _HOLE_ANGLES] for x, y, d in self.holes]
            # an extruded outline: (u, v) lands at (u, -v), so v is the plan's y
            return {"shape": "extruded_polygon", "points": [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)],
                    "holes": holes, "height": size[2], "material": material}
        # the viewers draw a smooth curve through the points, and a bare corner makes it swing out past both legs:
        # a point a short way before and after each corner holds the curve on the legs
        path, radius = self.path, self.size_mm[0] / 2.0

        def toward(corner, end):
            leg = math.dist(corner, end)
            near = min(radius, leg / 3.0) / leg if leg > 0 else 0.0
            return tuple(c + (e - c) * near for c, e in zip(corner, end))

        held = [path[0]]
        for before, corner, after in zip(path, path[1:], path[2:]):
            held += [toward(corner, before), corner, toward(corner, after)]
        held.append(path[-1])
        points = [[x / MM_PER_UNIT, z / MM_PER_UNIT, -y / MM_PER_UNIT] for x, y, z in held]
        # 16 rings a step keep a bend round; base_y: the path's heights count from y = 0, which the views stand on the
        # table top, as every other shape's bottom
        return {"shape": "tube_path", "points": points, "radius": size[0] / 2.0,
                "segments": max(32, 16 * (len(points) - 1)), "material": material, "base_y": 0.0}
