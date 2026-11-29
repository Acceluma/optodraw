"""Bench the 3D chip viewer: the pack time at each thinning level, the page size and the time to the first picture.

    python scripts/bench_chip3d.py --out DIR                     # the 9- and 24-mode meshes and the dense chip
    python scripts/bench_chip3d.py --out DIR --modes 9 --skip-dense --rounds 1
    python scripts/bench_chip3d.py --out DIR --gds CHIP.gds [CHIP2.gds ...] [--stack NAME_OR_PATH]

Without ``--gds`` it benches generated chips: an MZI mesh for each ``--modes`` value with the bundled
``gdsfactory_generic`` stack, and a dense chip of ``--dense-points`` stored points with guessed heights, written under
DIR/dense and deleted at the end (about 100 MB at 12 million points). With ``--gds`` it benches only those files, with
``--stack`` (default: guessed heights). Each page loads ``--rounds`` times, one at a time, each in a fresh headless
browser with a fresh profile. DIR gets ``results.json``, written again after every chip, and ``<name>.png``, a
1600 x 1000 picture from the last round. Run it alone and on AC power: other work and battery power slow the browser.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import json
import platform
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]     # this checkout's optodraw and the test fixtures, from any folder

from gds_layout_fixtures import dense_chip_gds, mzi_mesh_gds  # noqa: E402

from optodraw.gds.chip_pack import TOLERANCES_UM, chip_pack, chip_packs, read_chip_pack  # noqa: E402
from optodraw.gds.chip_view import chip_html, stack_json  # noqa: E402
from optodraw.renderers.capture3d import _Pipe, find_chrome  # noqa: E402

SIZE = (1600, 1000)                 # the browser window and the picture, in pixels
TIMEOUT = 180.0                     # seconds a page load has to write its capture
TAPER_POINTS = 4643                 # the points of one dense_chip_gds taper at its default 4.2 nm step
PROBE = "document.getElementById('od-capture').value"


def power_source() -> str:
    """``"ac"`` or ``"battery"`` as ``pmset -g batt`` says on macOS, else ``"unknown"``."""
    if sys.platform != "darwin":
        return "unknown"
    try:
        text = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return "ac" if "'AC Power'" in text else "battery" if "'Battery Power'" in text else "unknown"


def machine() -> str:
    """The processor's name ("Apple M2") on macOS, else the machine type; never a host name."""
    if sys.platform == "darwin":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            name = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
            if name:
                return name
    return platform.machine()


def scrub(text: str) -> str:
    """``text`` with every absolute path cut to its last part, so an error names no user and no folder."""
    return re.sub(r"(?<![\w.~])(?:/[^\s'\":,;()]+)+", lambda found: Path(found.group()).name, text)


def level(gds: Path, tolerance: float) -> dict[str, Any]:
    """The cost and the size of one pack of ``gds`` at ``tolerance`` um: one timed ``chip_pack`` call, which reads
    the file again."""
    start = time.perf_counter()
    pack = chip_pack(gds, tolerance_um=tolerance)
    seconds = time.perf_counter() - start
    head = read_chip_pack(pack)
    return {"tolerance_um": tolerance, "seconds": round(seconds, 3), "bytes": len(pack),
            "points_out": head["stats"]["points_out"], "triangles_drawn": head["triangles"]["drawn"]}


def load_page(page: Path, browser: str, picture: Path | None) -> dict[str, Any]:
    """One load of ``page`` in a fresh headless browser with a fresh profile: the page's capture (``ok`` false with
    an ``error`` when none comes in ``TIMEOUT``), and a screenshot saved to ``picture`` when one is given."""
    # a browser helper may still write its profile while the folder goes
    with tempfile.TemporaryDirectory(prefix="od_bench_", ignore_cleanup_errors=True) as profile:
        pipe = _Pipe(browser, Path(profile), *SIZE)
        try:
            target = pipe.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = pipe.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            deadline, value = time.monotonic() + TIMEOUT, ""
            with contextlib.suppress(TimeoutError):          # a page busy building answers late or not at all
                # the window size counts the browser frame: fix the page itself at SIZE
                pipe.call("Emulation.setDeviceMetricsOverride",
                          {"width": SIZE[0], "height": SIZE[1], "deviceScaleFactor": 1, "mobile": False}, session)
                pipe.call("Page.navigate", {"url": page.as_uri()}, session, timeout=TIMEOUT)
                while not value and time.monotonic() < deadline:
                    time.sleep(0.25)
                    reply = pipe.call("Runtime.evaluate", {"expression": PROBE, "returnByValue": True}, session,
                                      timeout=max(deadline - time.monotonic(), 1.0))
                    value = reply.get("result", {}).get("value") or ""
            if value and picture is not None:
                time.sleep(0.5)
                with contextlib.suppress(TimeoutError, RuntimeError):      # no picture does not lose the capture
                    shot = pipe.call("Page.captureScreenshot", {"format": "png"}, session)["data"]
                    picture.write_bytes(base64.b64decode(shot))
        finally:
            pipe.close()
    return json.loads(value) if value else {"ok": False, "error": f"no capture in {TIMEOUT:g} s"}


def bench(record: dict[str, Any], gds: Path, stack: Any, args: argparse.Namespace, browser: str) -> None:
    """Fill ``record`` for the chip ``gds``: its packs, the size of its page, and the page's capture over
    ``args.rounds`` loads (the median times and every round's first picture time)."""
    record["gds_bytes"] = gds.stat().st_size
    start = time.perf_counter()
    packs = chip_packs(gds)                                 # cached on the path: chip_html below reuses these packs
    record["packs_seconds"] = round(time.perf_counter() - start, 3)     # what a page build pays: every level tried
    head = read_chip_pack(packs["overview"])
    record.update(overview=head["tolerance_um"], over_budget=head["over_budget"])
    if "detail" in packs:
        record["detail_bytes"] = len(packs["detail"])
    record["levels"] = [level(gds, tolerance) for tolerance in TOLERANCES_UM if tolerance <= record["overview"]]
    captures = []
    with tempfile.TemporaryDirectory(prefix="od_bench_") as folder:   # the page can be over 100 MB: not kept
        page = Path(folder) / "page.html"
        chip_html(gds, stack, title=record["name"], filename=page, theme=args.theme)
        record["page_bytes"] = page.stat().st_size
        for n in range(args.rounds):
            picture = args.out / f"{record['name']}.png" if n == args.rounds - 1 else None
            capture = load_page(page, browser, picture)
            if not capture.get("ok"):
                record["error"] = scrub(str(capture.get("error")
                                            or f"the page stopped in the state {capture.get('state')}"))
                return
            captures.append(capture)
    record["ms"] = {key: statistics.median(c["ms"][key] for c in captures)
                    for key in ("page", "first", "build", "load")}
    record["page_rounds"] = [c["ms"]["page"] for c in captures]      # from navigation start to the first chip frame
    record.update({key: captures[-1][key] for key in ("drawCalls", "triangles", "tolerance", "fill")})
    record["ok"] = True


def write(results: dict[str, Any], out: Path) -> None:
    """``results`` as ``out/results.json``. The file is replaced whole, so a stop during the write keeps the last
    one. It holds no path: a record's only free text is its error, which ``scrub`` cut."""
    text = json.dumps(results, indent=2)
    temp = out / "results.json.tmp"
    temp.write_text(text + "\n", encoding="utf-8")
    temp.replace(out / "results.json")


def summary(record: dict[str, Any]) -> str:
    """One progress line: the name, the overview level, the seconds for all its packs, the page size, the first
    picture time."""
    parts = [record["name"]]
    if "levels" in record:
        parts.append(f"overview {record['overview']:g} um, packs {record['packs_seconds']:.2f} s")
    if "page_bytes" in record:
        parts.append(f"page {record['page_bytes'] / 1e6:.1f} MB")
    parts.append(f"first picture {record['ms']['page']:.0f} ms from page start" if record["ok"]
                 else f"error: {record['error']}")
    return ", ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="the folder for results.json and the pictures")
    parser.add_argument("--gds", type=Path, nargs="+", help="bench only these GDS or OASIS files")
    parser.add_argument("--stack", help="the layer stack of the --gds files, a bundled name or a file "
                                        "(default: guessed heights)")
    parser.add_argument("--modes", type=int, nargs="+", default=[9, 24], help="the generated MZI meshes, by modes")
    parser.add_argument("--dense-points", type=int, default=12_000_000,
                        help="the stored points of the generated dense chip")
    parser.add_argument("--skip-dense", action="store_true", help="no generated dense chip")
    parser.add_argument("--theme", choices=("dark", "light"), default="dark")
    parser.add_argument("--rounds", type=int, default=3, help="page loads a chip; the times are their median")
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))    # a stopped run still removes its dense chip and folders
    for path in args.gds or []:
        if not path.is_file():
            parser.error(f"--gds: no file {path}")
    if args.stack is not None:
        if not args.gds:
            parser.error("--stack applies to --gds files only")
        try:
            stack_json(args.stack)
        except Exception as error:
            parser.error(f"--stack: {error}")
    if min(args.modes) < 2 or args.dense_points < 1 or args.rounds < 1:
        parser.error("--modes needs 2 or more; --dense-points and --rounds need 1 or more")
    names = [path.stem for path in args.gds] if args.gds else args.modes
    if len(set(names)) != len(names):
        parser.error("two chips with one name (the same file stem or --modes value): each needs its own picture")
    browser = find_chrome(required=False)
    if not browser:
        parser.error("no Chrome, Chromium or Edge found for the page loads")

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    dense = out / "dense"
    if args.gds:
        jobs = [(path.stem, path.resolve, args.stack) for path in args.gds]
    else:
        jobs = [(f"mzi_mesh_{m}", lambda m=m: mzi_mesh_gds(out / f"mzi_mesh_{m}", modes=m), "gdsfactory_generic")
                for m in args.modes]
        if not args.skip_dense:
            cells = max(1, round(args.dense_points / (4 * TAPER_POINTS)))
            jobs.append(("dense", lambda: dense_chip_gds(dense, cells=cells, copies=6, tapers_per_cell=4), None))

    power = power_source()
    if power == "battery":
        print("on battery power: browser times may be high", file=sys.stderr)
    results: dict[str, Any] = {"machine": machine(), "power": power, "chrome": Path(browser).name,
                               "date": datetime.date.today().isoformat(), "chips": []}
    try:
        for name, make, stack in jobs:
            record: dict[str, Any] = {"name": name, "ok": False}
            results["chips"].append(record)
            (out / f"{name}.png").unlink(missing_ok=True)      # no picture from an older run stands for this one
            try:
                bench(record, make(), stack, args, browser)
            except Exception as error:                         # a chip that fails is recorded; the next one runs
                record["error"] = scrub(f"{type(error).__name__}: {error}")
            write(results, out)
            print(summary(record), flush=True)
    finally:
        if not args.gds and not args.skip_dense:
            (dense / "dense_chip.gds").unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                dense.rmdir()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
