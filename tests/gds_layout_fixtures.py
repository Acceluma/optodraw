"""GDS files for the layout view tests: the docs device (straight_pn with its via stack to M3 and PADOPEN), a file
with two top cells, and generated chips for the 3D chip view (an MZI mesh, dense tapers, placed and arrayed cells)."""

from __future__ import annotations

from pathlib import Path


def docs_device_gds(folder: Path) -> Path:
    import gdstk

    lib = gdstk.Library()
    cell = lib.new_cell("straight_pn")
    pads = [((0, 1), (20, 11)), ((0, -11), (20, -1))]
    contacts = [((x - 0.35, y - 0.35), (x + 0.35, y + 0.35)) for x in range(2, 20, 2) for y in (-9, -7, -5, -3, 3, 5, 7, 9)]
    shapes = {(1, 0): [((0, -0.25), (20, 0.25))], (3, 0): [((0, -3.5), (20, 3.5))] + pads,
              (20, 0): [((0, -8), (20, 0))], (21, 0): [((0, 0), (20, 8))], (24, 0): [((0, -8), (20, -1))],
              (25, 0): [((0, 1), (20, 8))], (40, 0): contacts, (41, 0): pads, (44, 0): contacts, (45, 0): pads,
              (43, 0): contacts, (49, 0): pads, (46, 0): [((1.5, 2.5), (18.5, 9.5)), ((1.5, -9.5), (18.5, -2.5))]}
    for (layer, datatype), rects in shapes.items():
        for a, b in rects:
            cell.add(gdstk.rectangle(a, b, layer=layer, datatype=datatype))
    path = Path(folder) / "straight_pn.gds"
    lib.write_gds(str(path))
    return path


def two_tops_gds(folder: Path) -> Path:
    import gdstk

    lib = gdstk.Library()
    lib.new_cell("A").add(gdstk.rectangle((0, 0), (10, 2), layer=1))
    lib.new_cell("B").add(gdstk.rectangle((0, 0), (4, 4), layer=2), gdstk.rectangle((5, 0), (9, 4), layer=2))
    path = Path(folder) / "two_tops.gds"
    lib.write_gds(str(path))
    return path


def _write_gds(lib, folder: Path, name: str) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    lib.write_gds(path, max_points=0)  # gdstk fractures polygons above max_points (default 199); 0 keeps each whole
    return path


def mzi_mesh_gds(folder: Path, modes: int = 9, step_nm: float = 4.0) -> Path:
    """A Clements-style mesh of ``modes * (modes - 1) // 2`` references to one cell ``mzi`` in ``top``. ``mzi`` has two
    0.5 um wide 1/0 arms (each a hairpin: straight, a 180 degree bend with a point every ``step_nm`` of arc length,
    straight), two 47/0 heaters and two 49/0 pads. A die outline on 99/0, a layer with no height in the generic
    stack, is drawn in ``top`` itself."""
    import gdstk
    import numpy as np

    r, y = 2.5, 1.0  # bend radius and the height of the arm's first straight
    theta = np.linspace(-np.pi / 2, np.pi / 2, int(np.ceil(np.pi * r * 1000 / step_nm)) + 1)
    bend, centre = np.c_[np.cos(theta), np.sin(theta)], np.array([40.0, y + r])
    arm = np.concatenate([centre + (r + 0.25) * bend, [(0, y + 2 * r + 0.25), (0, y + 2 * r - 0.25)],
                          centre + (r - 0.25) * bend[::-1], [(0, y + 0.25), (0, y - 0.25)]])
    lib = gdstk.Library()
    mzi = lib.new_cell("mzi").add(gdstk.Polygon(arm, layer=1), gdstk.Polygon(arm * (1, -1), layer=1))
    mzi.add(*(gdstk.rectangle(a, b, layer=layer) for layer, a, b in [
        (47, (5, 5.5), (50, 6.5)), (47, (5, -6.5), (50, -5.5)), (49, (46, 2), (56, 12)), (49, (46, -12), (56, -2))]))
    top = lib.new_cell("top")
    top.add(*(gdstk.Reference(mzi, (60 * k, 15 * (i + 0.5))) for k in range(modes) for i in range(k % 2, modes - 1, 2)))
    (x0, y0), (x1, y1) = top.bounding_box()
    top.add(gdstk.rectangle((x0 - 10, y0 - 10), (x1 + 10, y1 + 10), layer=99))
    return _write_gds(lib, folder, "mzi_mesh.gds")


def dense_chip_gds(folder: Path, cells: int = 3, copies: int = 6, tapers_per_cell: int = 4, step_nm: float = 4.2,
                   tiny: bool = True) -> Path:
    """A chip of dense outlines: ``cells`` cells in ``top``, each with ``tapers_per_cell`` 8 um tapers on 1/0 (0.5 um to
    3 um wide) and placed ``copies`` times. All four edges of a taper have a point every ``step_nm`` (4643 points a
    taper at 4.2 nm) and a sine ripple of 4 nm amplitude and 50 nm period: thinning at 2 nm keeps the ripple (about
    860 points), thinning at 10 nm removes it (5 points). With ``tiny``, a 3 nm square on 1/0 sits in ``top`` away from
    the cells."""
    import gdstk
    import numpy as np

    def ripple(s):
        return 0.004 * np.sin(2 * np.pi * s / 0.05)

    def edge(length):
        return np.linspace(0, length, round(length * 1000 / step_nm) + 1)

    x = edge(8.0)
    half = 0.25 + 1.25 * x / 8 + ripple(x)
    right, left = edge(3.0)[1:-1], edge(0.5)[1:-1]
    taper = np.concatenate([np.c_[x, half], np.c_[8 + ripple(right), 1.5 - right],
                            np.c_[x[::-1], -half[::-1]], np.c_[-ripple(left), left - 0.25]])
    lib = gdstk.Library()
    top = lib.new_cell("top")
    for c in range(cells):
        cell = lib.new_cell(f"taper{c}")
        cell.add(*(gdstk.Polygon(taper + (0, 4 * t), layer=1) for t in range(tapers_per_cell)))
        top.add(*(gdstk.Reference(cell, (10 * j, 4 * tapers_per_cell * c)) for j in range(copies)))
    if tiny:
        top.add(gdstk.rectangle((-5, -5), (-4.997, -4.997), layer=1))
    return _write_gds(lib, folder, "dense_chip.gds")


def placed_gds(folder: Path) -> Path:
    """Two references in ``top`` to one L-shaped cell ``L`` whose outline has the vertex (10, 4): one at (100, 0) turned
    90 degrees, one at (0, 50) reflected about the x axis and magnified 2. The vertex lands at (96, 10) and (20, 42)."""
    import math

    import gdstk

    lib = gdstk.Library()
    shape = lib.new_cell("L").add(gdstk.Polygon([(0, 0), (10, 0), (10, 4), (4, 4), (4, 12), (0, 12)], layer=1))
    lib.new_cell("top").add(gdstk.Reference(shape, (100, 0), rotation=math.pi / 2),
                            gdstk.Reference(shape, (0, 50), magnification=2, x_reflection=True))
    return _write_gds(lib, folder, "placed.gds")


def array_gds(folder: Path, columns: int = 3000, rows: int = 3000) -> Path:
    """One array reference (AREF) in ``top`` of ``columns`` x ``rows`` copies of a 0.1 um square cell on 1/0, at 1 um
    pitch."""
    import gdstk

    lib = gdstk.Library()
    dot = lib.new_cell("dot").add(gdstk.rectangle((0, 0), (0.1, 0.1), layer=1))
    lib.new_cell("top").add(gdstk.Reference(dot, columns=columns, rows=rows, spacing=(1, 1)))
    return _write_gds(lib, folder, "array.gds")


def capture_over_http(html: str, folder: Path, timeout: float = 90.0) -> str:
    """Serve ``html`` from ``folder`` on 127.0.0.1 and return what the page writes into ``#od-capture``: a page
    opened from file:// cannot start GDS Lens's worker in Chrome, a page from any web origin can."""

    (Path(folder) / "page.html").write_text(html, encoding="utf-8")
    return serve_and_capture(folder, timeout=timeout)


def serve_and_capture(folder: Path, page: str = "page.html", headers: dict[str, str] | None = None,
                      timeout: float = 90.0) -> str:
    """Serve ``folder`` on 127.0.0.1, with ``headers`` added to every response, open ``page`` in Chrome and return
    what it writes into ``#od-capture`` ("" when nothing comes within ``timeout`` seconds)."""

    import functools
    import http.server
    import threading
    import time

    from optodraw.renderers.capture3d import _Pipe, find_chrome

    folder = Path(folder)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            super().end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pipe = _Pipe(find_chrome(), folder / "profile", 900, 600)
    try:
        target = pipe.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        session = pipe.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        pipe.call("Page.navigate", {"url": f"http://127.0.0.1:{server.server_address[1]}/{page}"}, session)
        deadline, value = time.monotonic() + timeout, ""
        while time.monotonic() < deadline and not value:
            time.sleep(0.25)
            value = pipe.call("Runtime.evaluate", {"expression": "document.getElementById('od-capture').value",
                                                   "returnByValue": True}, session).get("result", {}).get("value") or ""
        return value
    finally:
        pipe.close()
        server.shutdown()
        server.server_close()
