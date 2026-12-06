"""The looks a model's bodies wear: each a named PBR material that the cad exporter writes into the GLB as a glTF
material of the same name, so the page, the studio render and the vector export all read one look from one file.

CAD environment only (bd_materials, threejs_materials). Colours are sRGB, 0 to 1.
"""

from bd_materials.finished import FinishedMaterial
from bd_materials.materials import glass, metals, plastics
from threejs_materials import PbrProperties

N_BK7 = 1.5168                  # src: n-bk7-index
LOOKS = {                       # src: looks
    "glass": {"color": [0.97, 0.99, 0.99], "metalness": 0.0, "roughness": 0.02, "transmission": 1.0, "ior": N_BK7},
    "ground_glass": {"color": [0.92, 0.94, 0.94], "metalness": 0.0, "roughness": 0.55, "transmission": 0.6,
                     "ior": N_BK7},
    "glass_dark": {"color": [0.2, 0.2, 0.21], "metalness": 0.0, "roughness": 0.03, "transmission": 0.5,
                   "ior": N_BK7},
    "coating_silver": {"color": [0.97, 0.96, 0.94], "metalness": 1.0, "roughness": 0.04},
    "coating_gold": {"color": [1.0, 0.78, 0.34], "metalness": 1.0, "roughness": 0.08},
    "coating_aluminum": {"color": [0.91, 0.92, 0.92], "metalness": 1.0, "roughness": 0.06},
    "coating_dielectric": {"color": [0.86, 0.9, 0.96], "metalness": 0.6, "roughness": 0.05},
    "anodized_black": {"color": [0.13, 0.145, 0.165], "metalness": 0.25, "roughness": 0.5},
    "steel": {"color": [0.78, 0.8, 0.82], "metalness": 1.0, "roughness": 0.32},
    "brass": {"color": [0.88, 0.75, 0.45], "metalness": 1.0, "roughness": 0.3},
    "chrome": {"color": [0.93, 0.94, 0.95], "metalness": 1.0, "roughness": 0.1},
    "chrome_satin": {"color": [0.86, 0.87, 0.88], "metalness": 1.0, "roughness": 0.24},
    "band_yellow": {"color": [0.95, 0.75, 0.1], "metalness": 0.0, "roughness": 0.45},
    "rubber": {"color": [0.08, 0.08, 0.09], "metalness": 0.0, "roughness": 0.85},
    "plastic_black": {"color": [0.07, 0.07, 0.08], "metalness": 0.0, "roughness": 0.6},
    "viewing_target": {"color": [0.78, 0.36, 0.3], "metalness": 0.0, "roughness": 0.8},
}
_PHYSICS = {
    "glass": lambda: glass.borosilicate().material, "ground_glass": lambda: glass.borosilicate().material,
    "glass_dark": lambda: glass.borosilicate().material,
    "coating_silver": lambda: metals.silver().material, "coating_gold": lambda: metals.gold().material,
    "coating_aluminum": lambda: metals.aluminum().material,
    "coating_dielectric": lambda: glass.borosilicate().material,
    "anodized_black": lambda: metals.aluminum().material, "steel": lambda: metals.stainless().material,
    "brass": lambda: metals.brass().material, "chrome": lambda: metals.stainless().material,
    "chrome_satin": lambda: metals.stainless().material, "band_yellow": lambda: plastics.nylon().material,
    "rubber": lambda: plastics.rubber().material,
    "plastic_black": lambda: plastics.nylon().material, "viewing_target": lambda: plastics.nylon().material,
}


def finished(name: str) -> FinishedMaterial:
    """The material of look ``name``."""

    if name not in LOOKS:
        raise KeyError(f"no look {name!r}; the looks are {', '.join(LOOKS)}")
    pbr = PbrProperties.from_dict({"id": name, "name": name, "source": "optodraw", "values": LOOKS[name]})
    return FinishedMaterial(_PHYSICS[name](), pbr=pbr)


def look(body, name: str):
    """Give ``body`` the look ``name``: its material, and its label when it has none. Returns the body."""

    body.material = finished(name)
    if not body.label:
        body.label = name
    return body


def paint_look(body, faces, name: str):
    """Give some faces of ``body`` the look ``name`` (a mirror's coated face, a lens's ground rim): one solid, no
    second body on its surface. Call it after the body's last operation. Returns the body."""

    from cad.build123d import paint

    return paint(body, list(faces), finished(name))
