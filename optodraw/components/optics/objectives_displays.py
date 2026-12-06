"""Objectives displays free-space optics."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from optodraw.core.component import Component
from optodraw.core.ports import Port

from ._shared import (
    _MOUNT_BLACK,
    _cylinder_along_x,
    _knurl_teeth,
    _optical_metadata,
    _post_boss,
    _replica_mount,
    _ring_along_x,
    _set_common_free_space_fields,
    _through_ports,
)


# The colour line of an objective's magnification (ISO 8578, as Evident, Nikon and Zeiss print it): each colour from
# the magnification it starts at, so a 5x is red, a 50x light blue and a 63x cobalt blue.
BAND_COLOURS = ((1.0, "#1b1d21"), (1.6, "#8f969e"), (2.5, "#8a5a2b"), (4.0, "#d8343a"), (6.3, "#f08a24"),
                (10.0, "#f1c21b"), (16.0, "#7dbb42"), (25.0, "#2bb0a8"), (40.0, "#5aaee8"), (60.0, "#2453b8"),
                (100.0, "#f4f4f1"))

# Each style's side profile in mm, from the back of its thread (x = 0) to its front: per piece its finish and its
# outline (x, radius). The numbers are the CAD models' (cad/models/SOURCES.md: rms10x, rms10x-details, rms10x-band
# for "rms", the RMS10X drawing; my10x, my10x-details, my10x-front for "mitutoyo", the MY10X-803 drawing).
OBJECTIVE_SHAPES: dict[str, dict[str, Any]] = {
    "rms": {"length": 38.8, "drawn_length": 15.0, "thread": 4.5, "lens": 3.4, "pieces": (
        ("brass", ((0.0, 10.15), (4.5, 10.15))),
        ("chrome", ((4.5, 11.5), (4.8, 11.5), (4.8, 11.7), (5.1, 12.0), (24.5, 12.0))),
        ("band", ((24.5, 11.9), (25.7, 11.9))),
        ("chrome", ((25.7, 12.0), (33.4, 12.0), (37.4, 6.1), (37.4, 5.25), (38.5, 5.25), (38.8, 4.95))),
    )},
    "mitutoyo": {"length": 66.0, "drawn_length": 26.0, "thread": 5.0, "lens": 10.4, "grip": (27.8, 42.9, 17.0),
                 "pieces": (
        ("brass", ((0.0, 13.0), (4.2, 13.0), (4.2, 11.95), (5.0, 11.95))),
        ("satin", ((5.0, 15.1), (6.0, 16.1), (27.8, 16.1))),
        ("satin", ((27.8, 16.3), (28.5, 17.0), (42.2, 17.0), (42.9, 16.3))),
        ("satin", ((42.9, 16.1), (44.9, 16.1))),
        ("band", ((44.9, 15.95), (46.8, 15.95))),
        ("satin", ((46.8, 16.1), (64.0, 16.1), (66.0, 14.1), (66.0, 12.0))),
    )},
}
_FINISH_3D = {"brass": {"color": "#d9b45a", "preset": "brass", "metalness": 0.9, "roughness": 0.3},
              "chrome": {"color": "#eef0f2", "preset": "steel", "metalness": 1.0, "roughness": 0.1},
              "satin": {"color": "#dcdfe2", "preset": "steel", "metalness": 1.0, "roughness": 0.24}}
THREAD_PITCH = 25.4 / 36    # mm: the RMS thread is 0.800-36 and the Mitutoyo W26 x 0.706, the same pitch
_FINISH_2D = {"brass": ("#d4ac4a", "#8a6d1f"), "chrome": ("#e9ecef", "#6b7785"), "satin": ("#dde1e5", "#6b7785")}


def band_colour(magnification: float) -> str:
    """The colour line of an objective of ``magnification`` (``BAND_COLOURS``)."""

    m = float(magnification)
    return next((colour for start, colour in reversed(BAND_COLOURS) if m >= start - 1e-9), BAND_COLOURS[0][1])


@dataclass
class Objective(Component):
    """A microscope objective seen as the real one: a standard RMS objective (an Evident Plan N class: polished
    chrome, a brass RMS thread, a cone down to the nose) or, with ``style="mitutoyo"``, a long working distance
    M Plan Apo class (satin chrome, a brass W26 thread, a fluted grip ring, a wide front). A thin ring in the
    standard colour of its magnification (``band_colour``) goes round the barrel. On a post, a magnification with a
    catalogue CAD model (10x in both styles) stands in its catalogue mount; any other keeps this drawn objective.
    """

    component_type = "Objective"
    aperture: float = 10.0
    length: float = 15.0
    style: str = "rms"

    def __init__(self, center=(0, 0), angle=0, aperture=10.0, length=None,
                 working_distance=None, style="rms", **kwargs):
        if style not in OBJECTIVE_SHAPES:
            raise ValueError(f"style is one of {', '.join(OBJECTIVE_SHAPES)}, got {style!r}")
        self.style = style
        self.aperture = aperture
        self.length = float(OBJECTIVE_SHAPES[style]["drawn_length"] if length is None else length)
        self.accent_color = kwargs.get("accent_color", "#d7dce2")
        _set_common_free_space_fields(self, center, angle, kwargs, color="#b43b4b", opacity=1.0, material_preset="titanium")

        # Dynamically deduce magnification from the label if not explicitly provided
        self.magnification = kwargs.get("magnification", kwargs.get("mag", None))
        if self.magnification is None:
            self.magnification = 10  # default
            for mag_val in [100, 50, 20, 10, 5, 2]:
                if f"{mag_val}x" in self.label.lower():
                    self.magnification = mag_val
                    break
        self.magnification_color = kwargs.get("magnification_color", band_colour(self.magnification))

        # How far in front of the nose the focus sits. A catalogue objective
        # trades working distance for magnification -- a Mitutoyo M Plan Apo
        # goes 34 mm at 10x down to 6 mm at 100x, against a barrel of roughly
        # the same length throughout. The default follows that trend as a
        # fraction of the drawn body, clamped so neither end goes absurd; set it
        # explicitly for a specific part.
        self.working_distance = (
            float(working_distance) if working_distance
            else min(max(self.length * 6.0 / max(self.magnification, 1), self.length * 0.12), self.length * 0.9)
        )

    def physics_metadata(self) -> dict[str, Any]:
        return _optical_metadata(
            "objective",
            aperture=self.aperture,
            length=self.length,
            magnification=self.magnification,
            working_distance=self.working_distance,
            material_preset=self.material_preset,
        )

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data.update(
            aperture=self.aperture, length=self.length, style=self.style,
            magnification=self.magnification, working_distance=self.working_distance,
        )
        return data

    def optical_interfaces(self):
        """The focusing surface, at the nose, one working distance from focus.

        An objective is a strong lens, and it used to be invisible here: a
        bundle crossed a 100x objective without converging at all. The whole
        assembly collapses to one surface at the front element, so the focus
        lands a working distance in front of the nose -- which is where the
        sample goes, and where the catalogue measures it from."""

        from optodraw.core.raytrace import OpticalInterface

        half = self.aperture / 2.0
        front = self.length / 2.0
        return [OpticalInterface(
            p1=(front, -half), p2=(front, half),
            kind="lens", efl=self.working_distance, name="front element",
        )]

    def focus_point(self) -> tuple[float, float]:
        """Where the focus lands in the scene: one working distance in front of the nose. A sample placed here
        keeps a figure honest: trace it and the beam converges onto the sample instead of above it."""

        nose = self.world_port("out")
        heading = math.radians(float(nose.orientation_deg))
        distance = float(self.working_distance)
        return (round(float(nose.center.x) + math.cos(heading) * distance, 3),
                round(float(nose.center.y) + math.sin(heading) * distance, 3))

    def _shape(self) -> tuple[dict[str, Any], float, float]:
        """This style's profile, the drawing's scale (units per mm, the same along and across: the real proportions
        at ``length``) and the profile's x that sits on the part's origin."""

        shape = OBJECTIVE_SHAPES[self.style]
        return shape, self.length / shape["length"], shape["length"] / 2.0

    def geometry_2d(self) -> dict[str, Any]:
        """The objective's side view from its profile: the brass thread, the chrome barrel with a highlight along its
        top, the colour ring of its magnification and, on a Mitutoyo, the flutes of its grip ring."""

        shape, s, mid = self._shape()
        children: list[dict[str, Any]] = []
        for finish, outline in shape["pieces"]:
            top = [((x - mid) * s, -r * s) for x, r in outline]
            x0, x1 = top[0][0], top[-1][0]
            points = [(x0, 0.0), *top, (x1, 0.0)]
            points += [(x, -y) for x, y in reversed(points[1:-1])]
            fill, stroke = (self.magnification_color, "#1e293b") if finish == "band" else _FINISH_2D[finish]
            children.append({"type": "polygon", "points": [[round(x, 4), round(y, 4)] for x, y in points],
                             "fill": fill, "stroke": stroke, "stroke_width": 0.05, "role": finish})
            if finish in ("chrome", "satin"):          # the bright reflection a polished barrel shows along its top
                radius = max(r for _, r in outline)
                flat = [(x - mid) * s for x, r in outline if r == radius]   # the straight barrel, not its cone
                a, b = flat[0], flat[-1]
                children.append({"type": "rect", "cx": (a + b) / 2, "cy": radius * s * 0.45, "w": (b - a) * 0.98,
                                 "h": radius * s * 0.22, "fill": "#ffffff", "opacity": 0.55, "stroke": "none"})
            if finish == "brass":                       # the thread crests, at the thread's pitch
                r = outline[0][1] * s
                children += [{"type": "line", "x1": (x - mid) * s, "y1": -r, "x2": (x - mid) * s, "y2": r,
                              "stroke": "#8a6d1f", "stroke_width": 0.04}
                             for x in [THREAD_PITCH * (k + 0.5) for k in range(round(outline[1][0] / THREAD_PITCH))]]
        if "grip" in shape:                             # the flutes seen side on, 20 degrees apart round the ring
            g0, g1, radius = shape["grip"]
            for k in range(9):
                y = radius * s * math.cos(math.pi * (k + 0.5) / 9)
                children.append({"type": "line", "x1": (g0 - mid + 0.9) * s, "y1": y, "x2": (g1 - mid - 0.9) * s,
                                 "y2": y, "stroke": "#8f99a5", "stroke_width": 0.06})
        return {"type": "group", "children": children}

    def hardware(self) -> dict[str, Any] | None:
        """The CAD objective the 3D view draws on a post: the catalogue model of this style and magnification in its
        LMR1-class mount with its thread adapter, its nose at the output port, so the focus stays one working
        distance beyond it. None on a stage, past the 1 in class, or for a magnification with no catalogue model:
        the drawn objective stays."""

        from optodraw.hardware.stack import OBJECTIVES

        chosen = OBJECTIVES.get((self.style, self.magnification))
        mount = _replica_mount(self, chosen[0]) if chosen else None
        if mount is None:
            return None
        from optodraw.hardware import MM_PER_UNIT, catalog

        anchors = catalog.models()[chosen[1]].anchors
        reach = (anchors["nose"].origin[0] - anchors["optic"].origin[0]) / MM_PER_UNIT
        return {"mount": mount, "optic": [self.ports()["out"].center.x - reach, 0.0, 0.0], "body": chosen[1]}

    def geometry_3d(self) -> dict[str, Any]:
        """The drawn objective, from the same profile as the 2D: each piece a solid of revolution along the beam,
        the colour ring of its magnification, the front lens (and a Mitutoyo's black retaining ring) on the front
        face, and a black ring mount round the thread with a boss for its post."""

        if self.hardware():
            return {"shape": "group", "children": []}
        shape, s, mid = self._shape()
        band = {"color": self.magnification_color, "metalness": 0.0, "roughness": 0.45}
        children: list[dict[str, Any]] = []
        for finish, outline in shape["pieces"]:
            points = [[0.0, (outline[0][0] - mid) * s], *[[r * s, (x - mid) * s] for x, r in outline],
                      [0.0, (outline[-1][0] - mid) * s]]
            children.append({"shape": "lathe_profile", "points": points, "segments": 48, "role": finish,
                             "rotation": [0.0, 0.0, -math.pi / 2.0],
                             "material": band if finish == "band" else _FINISH_3D[finish]})
        if "grip" in shape:
            g0, g1, radius = shape["grip"]
            children += [{**tooth, "role": "flute"} for tooth in _knurl_teeth(
                radius * s, 18, x=((g0 + g1) / 2 - mid) * s, width=(g1 - g0 - 1.6) * s, color="#b9bfc6")]
        front, proud = (shape["length"] - mid) * s, 0.1 * s
        if self.style == "mitutoyo":
            children.append({**_ring_along_x(10.5 * s, 12.0 * s, proud * 2, _MOUNT_BLACK, x=front), "role": "retainer"})
        lens = {"color": "#262b31", "metalness": 0.0, "roughness": 0.05}      # dark glass, as the CAD look glass_dark
        children.append({**_cylinder_along_x(shape["lens"] * s, proud * 2, lens, position=[front, 0.0, 0.0]),
                         "role": "front_lens"})
        thread = shape["thread"] * s
        ring_r = max(r for _, outline in shape["pieces"] for _, r in outline) * s * 1.15
        x = (shape["thread"] / 2 - mid) * s
        children += [{**_ring_along_x(shape["pieces"][0][1][0][1] * s, ring_r, thread, _MOUNT_BLACK, x=x),
                      "role": "mount"},
                     _post_boss(ring_r, thread, x=x)]
        return {"shape": "group", "children": children, "post_at": [x, -ring_r * 1.12, 0.0]}


@dataclass
class SLM(Component):
    """Spatial light modulator with active-area and pixel metadata."""

    component_type = "SLM"
    active_width: float = 14.0
    active_height: float = 10.0
    pixel_pitch: float = 0.008
    resolution: tuple[int, int] = (1920, 1080)
    fill_factor: float = 0.92
    mode: str = "phase"

    def __init__(
        self,
        center=(0, 0),
        angle=0,
        active_width=14.0,
        active_height=10.0,
        pixel_pitch=0.008,
        resolution=(1920, 1080),
        fill_factor=0.92,
        mode="phase",
        **kwargs,
    ):
        self.active_width = active_width
        self.active_height = active_height
        self.pixel_pitch = pixel_pitch
        self.resolution = resolution
        self.fill_factor = fill_factor
        self.mode = mode
        self.phase_pattern = kwargs.get("phase_pattern", None)
        _set_common_free_space_fields(self, center, angle, kwargs, color="#223047", opacity=1.0, material_preset="glass", label="SLM")

    def geometry_2d(self) -> dict[str, Any]:
        frame_width = self.active_width + 2.0
        frame_height = self.active_height + 2.0
        children: list[dict[str, Any]] = [
            {"type": "rect", "cx": 0, "cy": 0, "w": frame_width, "h": frame_height, "fill": "#1f2937", "stroke": "#111827", "stroke_width": 0.08},
            {"type": "rect", "cx": 0, "cy": 0, "w": self.active_width, "h": self.active_height, "fill": "#334155", "stroke": "#93c5fd", "stroke_width": 0.08, "opacity": 0.95},
        ]
        for grid_index in range(1, 4):
            x_position = -self.active_width / 2.0 + self.active_width * grid_index / 4.0
            y_position = -self.active_height / 2.0 + self.active_height * grid_index / 4.0
            children.append({"type": "line", "x1": x_position, "y1": -self.active_height / 2.0, "x2": x_position, "y2": self.active_height / 2.0, "stroke": "#94a3b8", "stroke_width": 0.035, "opacity": 0.55})
            children.append({"type": "line", "x1": -self.active_width / 2.0, "y1": y_position, "x2": self.active_width / 2.0, "y2": y_position, "stroke": "#94a3b8", "stroke_width": 0.035, "opacity": 0.55})
        return {"type": "group", "children": children}

    def geometry_3d(self) -> dict[str, Any]:
        fw = self.active_width + 2.0
        fh = self.active_height + 2.0
        return {
            "shape": "group",
            "children": [
                # driver board / chassis behind the panel, up to the bezel's back face: inside it, they shared faces
                {"shape": "box", "width": 1.35, "height": fh, "depth": fw, "position": [-1.025, 0.0, 0.0], "material": {"color": "#16202c", "roughness": 0.5, "metalness": 0.2}},
                # bezel frame
                {"shape": "box", "width": 0.7, "height": fh, "depth": fw, "material": {"color": "#1f2937", "roughness": 0.42, "metalness": 0.22}},
                # active LCOS panel (emissive phase map, faces +x)
                {"shape": "box", "width": 0.16, "height": self.active_height, "depth": self.active_width, "position": [0.42, 0.0, 0.0], "material": {"color": "#334155", "roughness": 0.14, "metalness": 0.05, "emissive": "#1d4ed8", "emissiveIntensity": 0.12, "clearcoat": 0.5}},
                # cover glass
                {"shape": "box", "width": 0.05, "height": self.active_height * 1.02, "depth": self.active_width * 1.02, "position": [0.52, 0.0, 0.0], "material": {"color": "#bcd4ea", "opacity": 0.22, "transparent": True, "clearcoat": 0.8}},
                # ribbon cable + connector out the back of the chassis
                {"shape": "box", "width": 0.5, "height": fh * 0.3, "depth": fw * 0.3, "position": [-1.95, -fh * 0.2, 0.0], "material": {"color": "#3a3f47", "roughness": 0.6}},
            ],
        }

    def physics_metadata(self) -> dict[str, Any]:
        return _optical_metadata(
            "spatial_light_modulator",
            active_area=(self.active_width, self.active_height),
            pixel_pitch=self.pixel_pitch,
            resolution=self.resolution,
            fill_factor=self.fill_factor,
            mode=self.mode,
            phase_pattern=self.phase_pattern,
        )


SpatialLightModulator = SLM


@dataclass
class DMD(Component):
    """Digital micromirror device with active-area and tilt metadata."""

    component_type = "DMD"
    active_width: float = 14.0
    active_height: float = 10.0
    resolution: tuple[int, int] = (1024, 768)
    tilt_angle_deg: float = 12.0
    fill_factor: float = 0.9

    def __init__(self, center=(0, 0), angle=0, active_width=14.0, active_height=10.0, resolution=(1024, 768), tilt_angle_deg=12.0, fill_factor=0.9, **kwargs):
        self.active_width = active_width
        self.active_height = active_height
        self.resolution = resolution
        self.tilt_angle_deg = tilt_angle_deg
        self.fill_factor = fill_factor
        self.mirror_pitch_um = kwargs.get("mirror_pitch_um", 13.7)
        _set_common_free_space_fields(self, center, angle, kwargs, color="#334155", opacity=1.0, material_preset="steel", label=kwargs.get("label", "DMD"))

    def geometry_2d(self) -> dict[str, Any]:
        frame_w = self.active_width + 2.4
        frame_h = self.active_height + 2.4
        children = [
            {"type": "rect", "cx": 0.0, "cy": 0.0, "w": frame_w, "h": frame_h, "fill": "#111827", "stroke": "#020617", "stroke_width": 0.09},
            {"type": "rect", "cx": 0.0, "cy": 0.0, "w": self.active_width, "h": self.active_height, "fill": "#334155", "stroke": "#94a3b8", "stroke_width": 0.08},
        ]
        for idx in range(1, 5):
            x_pos = -self.active_width / 2.0 + self.active_width * idx / 5.0
            y_pos = -self.active_height / 2.0 + self.active_height * idx / 5.0
            children.append({"type": "line", "x1": x_pos, "y1": -self.active_height / 2.0, "x2": x_pos, "y2": self.active_height / 2.0, "stroke": "#64748b", "stroke_width": 0.03, "opacity": 0.65})
            children.append({"type": "line", "x1": -self.active_width / 2.0, "y1": y_pos, "x2": self.active_width / 2.0, "y2": y_pos, "stroke": "#64748b", "stroke_width": 0.03, "opacity": 0.65})
        return {"type": "group", "children": children}

    def geometry_3d(self) -> dict[str, Any]:
        fh, fw = self.active_height + 2.4, self.active_width + 2.4
        return {
            "shape": "group",
            "children": [
                # ceramic package body
                {"shape": "box", "width": 1.3, "height": fh, "depth": fw, "material": {"color": "#1a2230", "roughness": 0.42, "metalness": 0.2}},
                # micromirror array (the active surface): each mirror tilts by tilt_angle_deg, the array stays flat
                {"shape": "box", "width": 0.16, "height": self.active_height, "depth": self.active_width, "position": [0.7, 0.0, 0.0], "material": {"color": "#94a3b8", "roughness": 0.16, "metalness": 0.7, "clearcoat": 0.5}},
                # window frame on the package, round the tilted array, carrying the cover glass
                *[{"shape": "box", "width": 0.24, "height": h, "depth": d, "position": [0.75, y, z], "material": {"color": "#1a2230", "roughness": 0.42, "metalness": 0.2}}
                  for h, d, y, z in ((self.active_height * 1.06 + 1.0, 0.5, 0.0, self.active_width * 0.53 + 0.25),
                                     (self.active_height * 1.06 + 1.0, 0.5, 0.0, -self.active_width * 0.53 - 0.25),
                                     (0.5, self.active_width * 1.06, self.active_height * 0.53 + 0.25, 0.0),
                                     (0.5, self.active_width * 1.06, -self.active_height * 0.53 - 0.25, 0.0))],
                # sealed cover-glass window over the array
                {"shape": "box", "width": 0.06, "height": self.active_height * 1.06, "depth": self.active_width * 1.06, "position": [0.86, 0.0, 0.0], "material": {"color": "#bcd4ea", "opacity": 0.2, "transparent": True, "clearcoat": 0.8}},
                # driver board / heatsink behind
                {"shape": "box", "width": 0.7, "height": fh * 0.78, "depth": fw * 0.78, "position": [-0.85, 0.0, 0.0], "material": {"color": "#3a3f47", "roughness": 0.6, "metalness": 0.3}},
            ],
        }

    def ports(self) -> dict[str, Port]:
        return _through_ports(self.active_width + 2.4, self.active_height)

    def physics_metadata(self) -> dict[str, Any]:
        return _optical_metadata(
            "digital_micromirror_device",
            active_area=(self.active_width, self.active_height),
            resolution=self.resolution,
            tilt_angle_deg=self.tilt_angle_deg,
            fill_factor=self.fill_factor,
            mirror_pitch_um=self.mirror_pitch_um,
        )
