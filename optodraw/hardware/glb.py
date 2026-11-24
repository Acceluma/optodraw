"""Read the triangles of a GLB (binary glTF 2.0) or an STL file with numpy alone.

Node transforms are applied; units are left as the file holds them (glTF: metres, y up), so the caller scales.
This module imports nothing from optodraw, so ``cad/build_models.py`` loads it by its path in the CAD environment.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

_TYPES = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTH = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}


@dataclass
class Mesh:
    vertices: np.ndarray                         # (n, 3) float64
    faces: np.ndarray                            # (m, 3) int64, indices into vertices
    face_colors: list[str] = field(default_factory=list)     # one sRGB hex per face
    face_metalness: list[float] = field(default_factory=list)   # glTF metallicFactor, per face
    face_roughness: list[float] = field(default_factory=list)   # glTF roughnessFactor, per face


def _bytes_and_name(source: str | Path | bytes) -> tuple[bytes, str]:
    if isinstance(source, (bytes, bytearray)):
        return bytes(source), "the data"
    return Path(source).read_bytes(), str(source)


def _node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=float).reshape(4, 4).T          # glTF stores columns first
    x, y, z, w = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    out = np.eye(4)
    out[:3, :3] = turn * np.array(node.get("scale", [1.0, 1.0, 1.0]))
    out[:3, 3] = node.get("translation", [0.0, 0.0, 0.0])
    return out


def _accessor(gltf: dict, binary: bytes, index: int) -> np.ndarray:
    accessor = gltf["accessors"][index]
    view = gltf["bufferViews"][accessor["bufferView"]]
    kind, width = _TYPES[accessor["componentType"]], _WIDTH[accessor["type"]]
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    item = np.dtype(kind).itemsize * width
    stride = view.get("byteStride", item)
    raw = np.frombuffer(binary, dtype=np.uint8, count=stride * (accessor["count"] - 1) + item, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(accessor["count"], item), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(kind).reshape(accessor["count"], width)


def _surface(gltf: dict, primitive: dict) -> tuple[str, float, float]:
    """The colour (sRGB hex), metalness and roughness of a primitive, as three.js reads its glTF material."""

    if "material" not in primitive:
        return "#999999", 1.0, 1.0                   # glTF's defaults for a primitive with no material
    pbr = gltf["materials"][primitive["material"]].get("pbrMetallicRoughness", {})
    return _color(pbr), float(pbr.get("metallicFactor", 1.0)), float(pbr.get("roughnessFactor", 1.0))


def _color(pbr: dict) -> str:
    rgba = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])
    srgb = [c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in rgba[:3]]   # linear to sRGB
    return "#" + "".join(f"{round(min(max(c, 0.0), 1.0) * 255):02x}" for c in srgb)


def read_glb(source: str | Path | bytes) -> Mesh:
    """The triangles of a GLB file, its node transforms applied, in the file's own units and axes."""

    data, name = _bytes_and_name(source)
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"{name} is not a GLB file (binary glTF 2.0)")
    length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + length])
    binary = b""
    if len(data) >= 28 + length:
        binary_length = struct.unpack_from("<I", data, 20 + length)[0]
        binary = data[28 + length:28 + length + binary_length]
    vertices, faces, colors, metal, rough = [], [], [], [], []
    count = 0

    def walk(index: int, parent: np.ndarray) -> None:
        nonlocal count
        node = gltf["nodes"][index]
        here = parent @ _node_matrix(node)
        for primitive in gltf["meshes"][node["mesh"]]["primitives"] if "mesh" in node else []:
            if primitive.get("mode", 4) != 4:
                continue                         # points and lines draw no surface
            points = _accessor(gltf, binary, primitive["attributes"]["POSITION"]).astype(float)
            points = points @ here[:3, :3].T + here[:3, 3]
            if "indices" in primitive:
                tris = _accessor(gltf, binary, primitive["indices"]).astype(np.int64).reshape(-1, 3)
            else:
                tris = np.arange(len(points), dtype=np.int64).reshape(-1, 3)
            vertices.append(points)
            faces.append(tris + count)
            color, metalness, roughness = _surface(gltf, primitive)
            colors.extend([color] * len(tris))
            metal.extend([metalness] * len(tris))
            rough.extend([roughness] * len(tris))
            count += len(points)
        for child in node.get("children", []):
            walk(child, here)

    for root in gltf["scenes"][gltf.get("scene", 0)]["nodes"]:
        walk(root, np.eye(4))
    if not vertices:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
    return Mesh(np.concatenate(vertices), np.concatenate(faces), colors, metal, rough)


def read_stl(source: str | Path | bytes, color: str = "#999999") -> Mesh:
    """The triangles of a binary or ASCII STL file, in its own units."""

    data, name = _bytes_and_name(source)
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + 50 * count:         # binary: a header, a count, 50 bytes a triangle
            rows = np.frombuffer(data, dtype=np.uint8, count=50 * count, offset=84).reshape(count, 50)
            points = np.ascontiguousarray(rows[:, 12:48]).view("<f4").reshape(-1, 3).astype(float)
            return Mesh(points, np.arange(3 * count, dtype=np.int64).reshape(-1, 3), [color] * count, [0.0] * count,
                        [1.0] * count)
    text = data.decode("ascii", errors="replace")
    if not text.lstrip().startswith("solid"):
        raise ValueError(f"{name} is not an STL file")
    points = np.array([[float(v) for v in line.split()[1:4]] for line in text.splitlines()
                       if line.strip().startswith("vertex")], dtype=float).reshape(-1, 3)
    count = len(points) // 3
    return Mesh(points, np.arange(len(points), dtype=np.int64).reshape(-1, 3), [color] * count, [0.0] * count,
                [1.0] * count)
