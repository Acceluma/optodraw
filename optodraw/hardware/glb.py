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
    face_looks: list[str] = field(default_factory=list)         # the glTF material's name, per face ("" with none)
    face_transmission: list[float] = field(default_factory=list)   # KHR_materials_transmission factor, per face
    face_parts: list[int] = field(default_factory=list)         # the glTF primitive a face is in, in file order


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


def _surface(gltf: dict, primitive: dict) -> tuple[str, float, float, str, float]:
    """The colour (sRGB hex), metalness, roughness, name and transmission of a primitive, as three.js reads its glTF
    material."""

    if "material" not in primitive:
        return "#999999", 1.0, 1.0, "", 0.0          # glTF's defaults for a primitive with no material
    material = gltf["materials"][primitive["material"]]
    pbr = material.get("pbrMetallicRoughness", {})
    through = material.get("extensions", {}).get("KHR_materials_transmission", {}).get("transmissionFactor", 0.0)
    return (_color(pbr), float(pbr.get("metallicFactor", 1.0)), float(pbr.get("roughnessFactor", 1.0)),
            str(material.get("name", "")), float(through))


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
    vertices, faces, colors, metal, rough, names, through, parts = [], [], [], [], [], [], [], []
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
            color, metalness, roughness, name, transmission = _surface(gltf, primitive)
            colors.extend([color] * len(tris))
            metal.extend([metalness] * len(tris))
            rough.extend([roughness] * len(tris))
            names.extend([name] * len(tris))
            through.extend([transmission] * len(tris))
            parts.extend([len(vertices) - 1] * len(tris))
            count += len(points)
        for child in node.get("children", []):
            walk(child, here)

    for root in gltf["scenes"][gltf.get("scene", 0)]["nodes"]:
        walk(root, np.eye(4))
    if not vertices:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
    return Mesh(np.concatenate(vertices), np.concatenate(faces), colors, metal, rough, names, through, parts)


def read_stl(source: str | Path | bytes, color: str = "#999999") -> Mesh:
    """The triangles of a binary or ASCII STL file, in its own units."""

    data, name = _bytes_and_name(source)
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + 50 * count:         # binary: a header, a count, 50 bytes a triangle
            rows = np.frombuffer(data, dtype=np.uint8, count=50 * count, offset=84).reshape(count, 50)
            points = np.ascontiguousarray(rows[:, 12:48]).view("<f4").reshape(-1, 3).astype(float)
            return Mesh(points, np.arange(3 * count, dtype=np.int64).reshape(-1, 3), [color] * count, [0.0] * count,
                        [1.0] * count, [""] * count, [0.0] * count, [0] * count)
    text = data.decode("ascii", errors="replace")
    if not text.lstrip().startswith("solid"):
        raise ValueError(f"{name} is not an STL file")
    points = np.array([[float(v) for v in line.split()[1:4]] for line in text.splitlines()
                       if line.strip().startswith("vertex")], dtype=float).reshape(-1, 3)
    count = len(points) // 3
    return Mesh(points, np.arange(len(points), dtype=np.int64).reshape(-1, 3), [color] * count, [0.0] * count,
                [1.0] * count, [""] * count, [0.0] * count, [0] * count)


def _linear(color: str) -> list[float]:
    """An sRGB hex colour as glTF's linear base colour factor."""

    srgb = [int(color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb] + [1.0]


def write_glb(mesh: Mesh, path: str | Path) -> Path:
    """Write ``mesh`` as a GLB file, one primitive a look (colour, metalness, roughness), its numbers as they are."""

    if not len(mesh.faces):
        raise ValueError(f"{path}: the mesh has no triangles")
    count = len(mesh.faces)
    looks: dict[tuple, list[int]] = {}
    for row, look in enumerate(zip(mesh.face_colors or ["#999999"] * count, mesh.face_metalness or [0.0] * count,
                                   mesh.face_roughness or [1.0] * count)):
        looks.setdefault(look, []).append(row)
    points = np.asarray(mesh.vertices, dtype="<f4")
    blobs = [points.tobytes()]
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(blobs[0]), "target": 34962}]
    accessors = [{"bufferView": 0, "componentType": 5126, "count": len(points), "type": "VEC3",
                  "min": points.min(axis=0).tolist(), "max": points.max(axis=0).tolist()}]
    materials, primitives = [], []
    for (color, metalness, roughness), rows in looks.items():
        blob = np.asarray(mesh.faces, dtype="<u4")[rows].tobytes()        # 4 bytes an index: views stay aligned
        views.append({"buffer": 0, "byteOffset": sum(map(len, blobs)), "byteLength": len(blob), "target": 34963})
        accessors.append({"bufferView": len(views) - 1, "componentType": 5125, "count": 3 * len(rows), "type": "SCALAR"})
        materials.append({"pbrMetallicRoughness": {"baseColorFactor": _linear(color), "metallicFactor": float(metalness),
                                                   "roughnessFactor": float(roughness)}})
        primitives.append({"attributes": {"POSITION": 0}, "indices": len(accessors) - 1, "material": len(materials) - 1})
        blobs.append(blob)
    binary = b"".join(blobs)
    gltf = {"asset": {"version": "2.0", "generator": "optodraw"}, "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0}], "meshes": [{"primitives": primitives}], "materials": materials,
            "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(binary)}]}
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    data = (b"glTF" + struct.pack("<II", 2, 28 + len(text) + len(binary)) + struct.pack("<I", len(text)) + b"JSON"
            + text + struct.pack("<I", len(binary)) + b"BIN\0" + binary)
    Path(path).write_bytes(data)
    return Path(path)


def quantize_normals(path: str | Path) -> None:
    """Store each float normal of a GLB file as three signed bytes (KHR_mesh_quantization), in place: a third of the
    bytes, and three.js and Blender read it with no decoder. Positions and indices stay as they are."""

    data = Path(path).read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + length])
    binary = data[28 + length:28 + length + struct.unpack_from("<I", data, 20 + length)[0]]
    chunks = [binary[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]] for v in gltf["bufferViews"]]
    users = [a.get("bufferView") for a in gltf["accessors"]]
    normals = {p["attributes"]["NORMAL"] for m in gltf["meshes"] for p in m["primitives"] if "NORMAL" in p["attributes"]}
    for index in normals:
        accessor = gltf["accessors"][index]
        if accessor["componentType"] != 5126:
            continue
        view = accessor["bufferView"]
        if users.count(view) > 1:
            raise ValueError(f"{path}: a normal shares its buffer view, which this step does not rewrite")
        packed = np.zeros((accessor["count"], 4), np.int8)          # 4 bytes a row: vertex data stays aligned
        packed[:, :3] = np.clip(np.round(_accessor(gltf, binary, index) * 127), -127, 127)
        chunks[view] = packed.tobytes()
        gltf["bufferViews"][view]["byteStride"] = 4
        accessor.update(componentType=5120, normalized=True, byteOffset=0)
        accessor.pop("min", None), accessor.pop("max", None)
    out = b""
    for view, chunk in zip(gltf["bufferViews"], chunks):
        out += b"\0" * (-len(out) % 4)
        view.update(byteOffset=len(out), byteLength=len(chunk))
        out += chunk
    out += b"\0" * (-len(out) % 4)
    gltf["buffers"][0]["byteLength"] = len(out)
    for key in ("extensionsUsed", "extensionsRequired"):
        gltf[key] = sorted({*gltf.get(key, []), "KHR_mesh_quantization"})
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    Path(path).write_bytes(b"glTF" + struct.pack("<II", 2, 28 + len(text) + len(out)) + struct.pack("<I", len(text))
                           + b"JSON" + text + struct.pack("<I", len(out)) + b"BIN\0" + out)


def fill_materials(path: str | Path, color: str = "#999999") -> None:
    """Give each primitive of a GLB file that names no material one matte ``color``, in place, as an STL file draws.
    glTF's default material is a white metal, which shows no shape under a light. The mesh is kept as it is."""

    data = Path(path).read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + length])
    plain = [p for mesh in gltf.get("meshes", []) for p in mesh["primitives"] if "material" not in p]
    if not plain:
        return
    gltf.setdefault("materials", []).append({"pbrMetallicRoughness": {
        "baseColorFactor": _linear(color), "metallicFactor": 0.0, "roughnessFactor": 1.0}})
    for primitive in plain:
        primitive["material"] = len(gltf["materials"]) - 1
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    rest = data[20 + length:]                                        # the binary chunk as it is
    Path(path).write_bytes(b"glTF" + struct.pack("<II", 2, 20 + len(text) + len(rest)) + struct.pack("<I", len(text))
                           + b"JSON" + text + rest)
