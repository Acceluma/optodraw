// chip3d: a chip in 3D with three.js, from a chip pack (optodraw/gds/chip_packing.py) or GDS Lens's parse result, and a
// layer stack (optodraw/gds/chip_view.py, stack_json). The data functions (readPack, fromLensResult, guessStack,
// guessLayer, layerEdit, coverKeys, triangleCount, oklab, fromOklab, readable, colorDistance, distinctColors) are pure; loadChip
// reads a pack or a raw GDS/OASIS file (through GDS Lens's parse worker); buildChip turns chip data into three.js
// meshes and knows no DOM; mountChipView is the view in a page. Frame: GDS (x, y, z) is three.js (x, z, -y), as the 3D
// page's extruded polygons after rotateX(-PI / 2).
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export const GDS_PALETTE = ["#0b7285", "#f08c6d", "#d4af37", "#5c7cfa", "#2b8a3e", "#e8590c", "#c2255c", "#495057"];

const TRIANGLE_BUDGET = 8_000_000;
const GUESS_STEP = 0.3;
const GUESS_THICKNESS = 0.22;
const COVER_SHARE = 0.5; // a layer whose fill covers more of the chip's box than this is a cover layer
const COVER_OPACITY = 0.35;
// The preview look ("distinct"): unlit materials with a fixed shade per face (layerGeometry), a colour per layer
// and body at least MIN_DISTANCE apart by colorDistance, and the stack's bodies see-through (a film after the first,
// box2 and on, as the box).
const MIN_DISTANCE = 0.08;
// The fixed shade as a vertex colour byte, linear (three.js applies no transfer to a vertex colour): a top face 1,
// a bottom face 0.55, a wall 0.74 + 0.12 nx + 0.08 ny (wallShade).
const TOP_SHADE = 255;
const BOTTOM_SHADE = Math.round(0.55 * 255);
const LIGHTNESS_WEIGHT = 0.3; // two colours of one hue that differ only in lightness count as close
// the preview's OKLab lightness band: a darker colour is lost on the dark world, a lighter one on the light canvas
const LIGHTNESS_BAND = [0.5, 0.88];
const BODY_OPACITY = { substrate: 0.3, box: 0.16, cladding: 0.1 };
// A layer at least this opaque writes depth, so it hides what is behind it (a mostly solid layer); a fainter one, and
// every body (BODY_OPACITY), is see-through.
const SOLID_OPACITY = 0.5;
// 16 colours round the hue circle, light and dark in turn, at least 0.099 apart by colorDistance and at least 0.11
// from white and from either page background, none a grey, each in LIGHTNESS_BAND (to the hex rounding)
export const DISTINCT_PALETTE = ["#ff95bf", "#aa3043", "#ff8a60", "#7f5a3e", "#fab52a", "#858000", "#9adf70",
                                 "#00804a", "#00eac5", "#116f7f", "#00d4ff", "#1461bc", "#9fbaff", "#695989",
                                 "#d495ff", "#973786"];
const ISOMETRIC = new THREE.Vector3(0.75, 0.62, 1.0).normalize(); // the 3D page's isometric camera
const FILL_SHARE = 0.85; // the start view: the chip's projected box fills this share of the canvas's limiting axis
// The 3D page's light: the key, fill and rim lights of its "studio" preset (threejs_renderer.py
// _LIGHTING_PRESET_CONFIGS), each placed along its direction at the chip's size.
const LIGHTS = [
  { color: 0xffffff, intensity: 1.8, direction: [30, 50, 40] },
  { color: 0xfff6e8, intensity: 1.0, direction: [-20, 25, -20] },
  { color: 0xdde9ff, intensity: 0.65, direction: [10, 18, 32] },
];
// Backgrounds: the 3D page's dark world and the editor's canvas (app.css --canvas-bg). The hemisphere, ambient,
// exposure and room map strength are the 3D page's WORLDS.dark and WORLDS.light, which its applyWorld sets over the
// preset's values.
const THEMES = {
  dark: { background: "#13171c", text: "#aab6c4", panel: "#1b2027", line: "#3a434f", ink: "#f3f6fa",
          hemiSky: "#aab6c4", hemiGround: "#0d1014", hemi: 0.62, ambient: "#9fb0c4", ambientIntensity: 0.36,
          env: 0.5, exposure: 1.28 },
  light: { background: "#f5f7fb", text: "#586173", panel: "#ffffff", line: "#e6e9f0", ink: "#141b2d",
           hemiSky: "#ffffff", hemiGround: "#d8dee6", hemi: 0.6, ambient: "#ffffff", ambientIntensity: 0.3,
           env: 0.4, exposure: 1.0 },
};
const PAGE_COLORS = [THEMES.light.background, THEMES.dark.background];
const FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";
const ACCENT = "#2f5cff"; // the editor's accent (app.css --accent): the progress bar and a pressed button
// the names of the looks on screen (the view's switch, the element's toolbar)
const LOOK_NAMES = { distinct: "Colours", materials: "Materials" };
const SLICE_MS = 12; // a build yields to the page after this much work: a click is handled within a frame
const TRUNCATED = "the chip pack is truncated";
const PACK_MAGIC = "ODCHIP01";
// the parse worker that copy_viewer_files (chip_view.py) writes next to this module; a data: module has no neighbours
const WORKER_URL = /^https?:$/.test(new URL(import.meta.url).protocol)
  ? new URL("./gds-lens-parse-worker.js", import.meta.url) : null;

const stopped = () => new DOMException("stopped", "AbortError");
const grouped = (n) => n.toLocaleString("en-US");
const isBytes = (value) => value instanceof ArrayBuffer || ArrayBuffer.isView(value);
// an ArrayBuffer, or a typed array, as a Uint8Array over the same bytes
const byteView = (buffer) => (ArrayBuffer.isView(buffer)
  ? new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength) : new Uint8Array(buffer));

// ---- data ----------------------------------------------------------------------------------------------------

/** A chip pack (an ArrayBuffer, or a typed array over its bytes) as ChipData; the arrays are views of the bytes. */
export function readPack(buffer) {
  const own = byteView(buffer);
  const bytes = own.byteOffset % 4 ? own.slice() : own; // a Float32Array view needs a 4-byte aligned offset
  if (bytes.length < 12) throw new Error(TRUNCATED);
  if (String.fromCharCode(...bytes.subarray(0, 8)) !== PACK_MAGIC) {
    throw new Error("not an optodraw chip pack: the first 8 bytes are not ODCHIP01");
  }
  const length = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength).getUint32(8, true);
  if (12 + length > bytes.length || (12 + length) % 4 !== 0) throw new Error(TRUNCATED);
  const header = JSON.parse(new TextDecoder().decode(bytes.subarray(12, 12 + length)));
  if (header.format !== "optodraw-chip") throw new Error("not an optodraw chip pack: its format is not optodraw-chip");
  if (header.version !== 1) throw new Error(`chip pack version ${header.version}: this viewer reads version 1`);
  const body = bytes.byteOffset + 12 + length;
  const bodyLength = bytes.length - 12 - length;
  const array = ([offset, count, kind]) => {
    if (kind !== "f32" && kind !== "u32") {
      throw new Error(`unknown array kind ${kind} in the chip pack (known: f32, u32)`);
    }
    const fits = Number.isInteger(offset) && Number.isInteger(count) && offset >= 0 && count >= 0
      && offset % 4 === 0 && offset + 4 * count <= bodyLength;
    if (!fits) throw new Error(TRUNCATED);
    return kind === "f32" ? new Float32Array(bytes.buffer, body + offset, count)
      : new Uint32Array(bytes.buffer, body + offset, count);
  };
  const layers = (list) => list.map((l) => ({
    key: l.key, fill: array(l.fill), rings: array(l.rings), starts: array(l.starts),
  }));
  return {
    units: header.units, top: header.top, bbox: header.bbox, tolerance: header.tolerance_um ?? null,
    overBudget: Boolean(header.over_budget), layers: layers(header.layers),
    groups: header.groups.map((g) => ({
      cell: g.cell, bbox: g.bbox, placements: array(g.placements), layers: layers(g.layers),
    })),
  };
}

/** GDS Lens's parse result (the `gdsResult` message of its worker) as ChipData; the worker does not thin, so
 * `tolerance` is null. A layer's `outlineRanges` holds pairs (start, count): ring r is the `count` x, y points of
 * `outlineVertices` from point `start`, the closing point not repeated. The worker writes the pairs contiguous and
 * in order, so `rings` is `outlineVertices` itself; pairs in any other layout are copied into ring order. The
 * worker flattens a light cell into the top-level layers and sends only a heavy cell as a group, whose
 * `instances` are the placements in ChipData's order. */
export function fromLensResult(result) {
  if (result.ok === false || !result.layers) throw new Error(result.error || "GDS Lens sent no layers");
  const b = result.bbox;
  return {
    units: "um", top: result.root || result.topCells?.[0] || "", bbox: [b.minX, b.minY, b.maxX, b.maxY],
    tolerance: null, overBudget: false, layers: lensLayers(result.layers),
    groups: (result.instanceGroups ?? []).map((group) => {
      const layers = lensLayers(group.layers);
      return { cell: group.cell, bbox: ringBox(layers), placements: group.instances, layers };
    }),
  };
}

// The layers of a GDS Lens layer list that draw something (a text-only layer has no fill and no rings).
function lensLayers(list) {
  return list.map(lensLayer).filter((layer) => layer.fill.length || layer.rings.length);
}

function lensLayer(layer) {
  const ranges = layer.outlineRanges, points = layer.outlineVertices;
  const count = ranges.length / 2;
  const starts = new Uint32Array(count + 1);
  let inOrder = true;
  for (let r = 0; r < count; r++) {
    if (ranges[2 * r] !== starts[r]) inOrder = false;
    starts[r + 1] = starts[r] + ranges[2 * r + 1];
  }
  let rings = points;
  if (!inOrder || 2 * starts[count] !== points.length) {
    rings = new Float32Array(2 * starts[count]);
    for (let r = 0; r < count; r++) {
      const from = 2 * ranges[2 * r];
      rings.set(points.subarray(from, from + 2 * ranges[2 * r + 1]), 2 * starts[r]);
    }
  }
  return { key: `${layer.layer}/${layer.datatype}`, fill: layer.fillVertices, rings, starts };
}

// [x0, y0, x1, y1] of the layers' ring points: a group's own box, in the cell's frame
function ringBox(layers) {
  const box = [Infinity, Infinity, -Infinity, -Infinity];
  for (const { rings } of layers) {
    for (let i = 0; i < rings.length; i += 2) {
      box[0] = Math.min(box[0], rings[i]); box[1] = Math.min(box[1], rings[i + 1]);
      box[2] = Math.max(box[2], rings[i]); box[3] = Math.max(box[3], rings[i + 1]);
    }
  }
  return box;
}

/** A stack for `keys` with guessed heights: sorted by layer then datatype, the i-th at zmin 0.3 i, 0.22 thick. */
export function guessStack(keys) {
  const layers = {};
  sortKeys(keys).forEach((key, i) => {
    layers[key] = { name: key, zmin: GUESS_STEP * i, thickness: GUESS_THICKNESS, material: null,
                    color: GDS_PALETTE[i % GDS_PALETTE.length], opacity: 1, visible: true };
  });
  return { name: "guessed", units: "um", heights: "guessed", layers, materials: {} };
}

/** A new stack with `key` 0.22 thick, 0.1 above the top of the highest layer with a height, marked guessed. */
export function guessLayer(stack, key) {
  const tops = Object.values(stack.layers).filter(hasHeight).map((layer) => layer.zmin + layer.thickness);
  const zmin = tops.length ? Math.max(...tops) + 0.1 : 0;
  const old = stack.layers[key] || { name: key, material: null, opacity: 1, visible: true,
                                     color: GDS_PALETTE[Object.keys(stack.layers).length % GDS_PALETTE.length] };
  return { ...stack, layers: { ...stack.layers, [key]: { ...old, zmin, thickness: GUESS_THICKNESS, guessed: true } } };
}

/** The edit that setLayer takes: `name` (text; empty gives the key back), `zmin` (a number, um), `thickness` (a
 * number above 0, um) and `material` (a preset name, or null), each optional; throws a TypeError on any other. */
export function layerEdit(values) {
  const edit = {};
  for (const [name, value] of Object.entries(values || {})) {
    if (name === "name" && typeof value === "string") edit.name = value.trim() || null;
    else if (name === "zmin" && Number.isFinite(value)) edit.zmin = value;
    else if (name === "thickness" && Number.isFinite(value) && value > 0) edit.thickness = value;
    else if (name === "material" && (value === null || typeof value === "string")) edit.material = value || null;
    else throw new TypeError(`setLayer: ${name} cannot be ${JSON.stringify(value)}`);
  }
  return edit;
}

/** The OKLab [L, a, b] of a CSS colour (anything THREE.Color reads), from its linear sRGB components with the
 * published OKLab matrices. */
export function oklab(css) {
  const { r, g, b } = new THREE.Color(css); // linear sRGB: THREE.Color holds the working colour space
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
          1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
          0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}

const labDistance = (p, q) => Math.hypot(LIGHTNESS_WEIGHT * (p[0] - q[0]), p[1] - q[1], p[2] - q[2]);
const hexColor = (color) => `#${new THREE.Color(color).getHexString()}`; // a CSS colour or a THREE.Color

// the linear sRGB [r, g, b] of OKLab [L, a, b], not clipped (the published OKLab inverse matrices)
function linearRgb([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
          -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
          -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}

/** The "#rrggbb" of OKLab [L, a, b], the inverse of oklab: linear sRGB as THREE.Color's working colour, which
 * getHexString turns into sRGB and rounds. */
export function fromOklab(lab) {
  return hexColor(new THREE.Color().setRGB(...linearRgb(lab)));
}

/** `css` as "#rrggbb" with its OKLab lightness moved into [minL, maxL] and its a and b kept (the same hue and
 * colourfulness). Where that leaves the sRGB gamut, a and b shrink by one factor until every channel is in 0..1:
 * clipping a channel would turn the hue. A colour already in the band comes back as it is. */
export function readable(css, { minL = LIGHTNESS_BAND[0], maxL = LIGHTNESS_BAND[1] } = {}) {
  const [L, a, b] = oklab(css);
  if (L >= minL && L <= maxL) return hexColor(css);
  const l = Math.min(Math.max(L, minL), maxL);
  const inside = (k) => linearRgb([l, k * a, k * b]).every((c) => c >= 0 && c <= 1);
  let k = 1;
  if (!inside(k)) { // bisect the factor between 0 (a grey of lightness l, always inside) and 1
    let out = 1;
    k = 0;
    for (let i = 0; i < 12; i++) {
      const mid = (k + out) / 2;
      if (inside(mid)) k = mid;
      else out = mid;
    }
  }
  return fromOklab([l, k * a, k * b]);
}

/** The preview's distance of two CSS colours: OKLab with the lightness difference weighted 0.3,
 * sqrt((0.3 dL)^2 + da^2 + db^2), so two colours of one hue count as close and two greys always collide. */
export function colorDistance(a, b) {
  return labDistance(oklab(a), oklab(b));
}

/** One "#rrggbb" per entry of `entries` ([{color: css or null}], in draw order). An entry's colour first takes a
 * lightness in `band` ([minL, maxL], see readable; null leaves it as it is). The entry keeps that colour when it
 * lies at least `minDistance` (colorDistance) from every colour given before it; else it takes the colour of
 * DISTINCT_PALETTE farthest from those (the largest distance to the nearest of them). With more entries than the
 * palette can keep apart, that pick lies nearer than `minDistance`: the rule then gives colours as far apart as it
 * can. The colours of `avoid` (the two page backgrounds) count as given from the start. */
export function distinctColors(entries,
                               { minDistance = MIN_DISTANCE, avoid = PAGE_COLORS, band = LIGHTNESS_BAND } = {}) {
  const given = avoid.map((css) => [css, oklab(css)]); // [css, OKLab] pairs; a component never matches the page
  const nearest = (lab) => Math.min(...given.map(([, other]) => labDistance(lab, other)));
  for (const { color } of entries) {
    const css = color && band ? readable(color, { minL: band[0], maxL: band[1] }) : color;
    const own = css ? [hexColor(css), oklab(css)] : null;
    if (own && nearest(own[1]) >= minDistance) {
      given.push(own);
      continue;
    }
    let best = null;
    for (const css of DISTINCT_PALETTE) {
      const lab = oklab(css);
      const distance = nearest(lab);
      if (!best || distance > best.distance) best = { pick: [css, lab], distance };
    }
    given.push(best.pick);
  }
  return given.slice(avoid.length).map(([css]) => css);
}

/** The layer keys whose fill (every placement counted) covers more than half of the chip's box: a die or
 * floorplan rectangle, which would hide the chip if a guess put it on top. */
export function coverKeys(chip) {
  const [x0, y0, x1, y1] = chip.bbox;
  const whole = (x1 - x0) * (y1 - y0);
  if (!(whole > 0)) return [];
  const area = new Map();
  const add = (key, value) => area.set(key, (area.get(key) || 0) + value);
  for (const layer of chip.layers) add(layer.key, fillArea(layer.fill));
  for (const cell of chip.groups) {
    const p = cell.placements;
    let copies = 0; // the sum of the placements' area scales
    for (let o = 0; o < p.length; o += 6) copies += Math.abs(p[o] * p[o + 3] - p[o + 1] * p[o + 2]);
    for (const layer of cell.layers) add(layer.key, fillArea(layer.fill) * copies);
  }
  return sortKeys([...area].filter(([, value]) => value > COVER_SHARE * whole).map(([key]) => key));
}

function fillArea(fill) {
  let twice = 0;
  for (let o = 0; o < fill.length; o += 6) {
    twice += Math.abs((fill[o + 2] - fill[o]) * (fill[o + 5] - fill[o + 1])
                      - (fill[o + 4] - fill[o]) * (fill[o + 3] - fill[o + 1]));
  }
  return twice / 2;
}

/** The triangles buildChip makes for these options: 2 f + 2 n per ring set (f fill triangles, n ring points),
 * times its kept placements. */
export function triangleCount(chip, stack, { hidden = new Set(), box = null } = {}) {
  let total = 0;
  for (const { layer, cell } of drawnEntries(chip, stack, hidden)) {
    if (cell) {
      total += placementCount(cell, box) * (2 * (layer.fill.length / 6) + 2 * (layer.rings.length / 2));
    } else {
      const kept = keptCounts(layer, box);
      total += 2 * kept.fill + 2 * kept.edges;
    }
  }
  return total;
}

const keyParts = (key) => key.split("/").map(Number);
const keyOrder = (a, b) => keyParts(a)[0] - keyParts(b)[0] || keyParts(a)[1] - keyParts(b)[1];
const sortKeys = (keys) => [...new Set(keys)].sort(keyOrder);
const hasHeight = (layer) => Boolean(layer) && Number.isFinite(layer.zmin) && Number.isFinite(layer.thickness);
const chipKeys = (chip) => [...chip.layers, ...chip.groups.flatMap((g) => g.layers)].map((layer) => layer.key);

// every layer entry (a top-level layer, or a cell's layer with its cell) that has a height and is not hidden
function drawnEntries(chip, stack, hidden) {
  const all = [...chip.layers.map((layer) => ({ layer, cell: null })),
               ...chip.groups.flatMap((cell) => cell.layers.map((layer) => ({ layer, cell })))];
  return all.filter(({ layer }) => !hidden.has(layer.key) && hasHeight(stack.layers[layer.key]));
}

// The stack the view draws. A "stack" stack is the stack's own, with each chip layer that has no height listed in
// noHeight. With no stack, or a "guessed" one (a .lyp keeps its names and colours), every chip layer gets the
// guessStack height, except that the cover layers come first (below the rest, see-through) and the others keep
// their order and spacing above them.
function resolveStack(chip, stack) {
  const keys = sortKeys(chipKeys(chip));
  if (stack && stack.heights !== "guessed") {
    const noHeight = keys.filter((key) => !hasHeight(stack.layers[key]));
    return { stack: { ...stack, layers: { ...stack.layers } }, noHeight, guessed: false, cover: [] };
  }
  const guess = guessStack(keys).layers;
  const cover = coverKeys(chip);
  const layers = {};
  [...cover, ...keys.filter((key) => !cover.includes(key))].forEach((key, i) => {
    const own = { ...guess[key], ...(stack ? stack.layers[key] : null) };
    layers[key] = { ...own, zmin: GUESS_STEP * i, thickness: GUESS_THICKNESS, guessed: true };
    if (cover.includes(key)) layers[key].opacity = Math.min(own.opacity ?? 1, COVER_OPACITY);
  });
  return { stack: { ...(stack || guessStack([])), layers }, noHeight: [], guessed: true, cover };
}

// The stack in the preview's colours: distinctColors over the chip's layers with a height in key order, hidden ones
// too (so that hiding a layer changes no other colour), then over the bodies, bottom first. The layers come first,
// so each keeps its stack colour where the rule allows; a body takes what is left.
function distinctStack(stack, keys) {
  const drawn = keys.filter((key) => hasHeight(stack.layers[key]));
  const colors = distinctColors([...drawn.map((key) => stack.layers[key]), ...stack.bodies]);
  const layers = { ...stack.layers };
  drawn.forEach((key, i) => { layers[key] = { ...layers[key], color: colors[i] }; });
  return { ...stack, layers, bodies: stack.bodies.map((body, i) => ({ ...body, color: colors[drawn.length + i] })) };
}

// a new stack with `css` as the colour of the layer or the body `key`, when the stack holds one
function painted(stack, key, css) {
  const layers = stack.layers[key] ? { ...stack.layers, [key]: { ...stack.layers[key], color: css } } : stack.layers;
  return { ...stack, layers, bodies: stack.bodies.map((body) => (body.key === key ? { ...body, color: css } : body)) };
}

// ---- loading -------------------------------------------------------------------------------------------------

/** ChipData from `source`: a URL (a string or a URL, fetched with the page's own credentials), an ArrayBuffer or a
 * typed array. A chip pack is read here. Other bytes (a GDS or OASIS file) go to GDS Lens's parse worker, started
 * from `workerUrl` (by default gds-lens-parse-worker.js next to this module). The worker gets the bytes
 * transferred: a fetched file's own buffer, or a copy of the caller's bytes, which stay usable. `onProgress` gets
 * `{phase, done, total}` from the worker. When `signal` aborts, the fetch and the worker end at once and the
 * promise rejects with an AbortError. */
export async function loadChip(source, { signal = null, onProgress = null, workerUrl = WORKER_URL } = {}) {
  try {
    const bytes = await sourceBytes(source, signal);
    if (signal && signal.aborted) throw stopped();
    if (String.fromCharCode(...byteView(bytes).subarray(0, 8)) === PACK_MAGIC) return readPack(bytes);
    if (!workerUrl) throw new Error("this page has no parse worker: give it a chip pack");
    try { // GDS Lens's worker compiles WebAssembly; a page whose policy blocks it gets GDS Lens's misleading error
      new WebAssembly.Module(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0])); // the empty module: magic and version
    } catch (err) {
      throw new Error("This page's content security policy blocks WebAssembly, which reading a GDS file in the "
                      + "browser needs. Allow 'wasm-unsafe-eval' in script-src, or give the viewer a chip pack.",
                      { cause: err });
    }
    const fileData = bytes === source ? byteView(bytes).slice().buffer : bytes;
    return fromLensResult(await parseInWorker(fileData, { signal, onProgress, workerUrl }));
  } catch (err) {
    throw signal && signal.aborted ? stopped() : err;
  }
}

async function sourceBytes(source, signal) {
  if (isBytes(source)) return source;
  if (typeof source !== "string" && !(source instanceof URL)) {
    throw new TypeError("loadChip reads a URL, an ArrayBuffer or a typed array");
  }
  const response = await fetch(source, { credentials: "same-origin", signal });
  if (!response.ok) {
    const name = new URL(source, location.href).pathname.split("/").pop() || String(source);
    throw new Error(`could not load ${name}: HTTP ${response.status}`);
  }
  return response.arrayBuffer();
}

// GDS Lens's parse result of `fileData` (transferred); the worker is terminated when the promise settles
async function parseInWorker(fileData, { signal, onProgress, workerUrl }) {
  const worker = await startWorker(workerUrl, signal);
  let abort = null;
  try {
    return await new Promise((resolve, reject) => {
      abort = () => {
        worker.terminate();
        reject(stopped());
      };
      if (signal) signal.addEventListener("abort", abort);
      if (signal && signal.aborted) return abort();
      worker.onmessage = ({ data }) => {
        if (data.type === "gdsProgress") {
          if (onProgress) onProgress({ phase: data.phase, done: data.current, total: data.total });
        } else if (data.type === "gdsResult") {
          if (data.ok) resolve(data);
          else reject(new Error(`GDS Lens could not read this file: ${data.error}`));
        }
      };
      worker.onerror = (event) => reject(new Error(event.message || "the parse worker failed"));
      worker.postMessage({ type: "parse", fileData, root: null }, [fileData]);
    });
  } finally {
    if (signal) signal.removeEventListener("abort", abort);
    worker.onmessage = worker.onerror = null;
    worker.terminate();
  }
}

// GDS Lens's parse worker, running: from `url`; when that start fails, from a blob URL of the script's text, then
// from a data URL of it. The worker's script posts a log message as it starts (gds-lens-worker.js), so the file
// goes only to a worker that runs, and a failed start loses nothing.
async function startWorker(url, signal) {
  let text = null; // the script's text, fetched once, on the first fallback
  const script = () => (text ??= fetch(url, { credentials: "same-origin", signal }).then((response) => {
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.text();
  }));
  const fromBlob = async () => URL.createObjectURL(new Blob([await script()], { type: "text/javascript" }));
  const fromData = async () => `data:text/javascript;base64,${base64(await script())}`;
  const starts = [async () => String(url), fromBlob, fromData];
  let failure = null;
  for (const start of starts) {
    let address = null;
    try {
      address = await start();
      return await running(address, signal);
    } catch (err) {
      if (signal && signal.aborted) throw err;
      failure = err;
    } finally {
      // only the blob URL made here, not a caller's: a running worker keeps its script
      if (start === fromBlob && address) URL.revokeObjectURL(address);
    }
  }
  throw new Error(`could not start the parse worker: ${failure.message}`);
}

// a worker from `address`, once it posts its first message; it rejects when the constructor throws, when the
// worker fails first, or when `signal` aborts
function running(address, signal) {
  return new Promise((resolve, reject) => {
    if (signal && signal.aborted) return reject(stopped());
    const worker = new Worker(address);
    const end = (error) => {
      worker.onmessage = worker.onerror = null;
      if (signal) signal.removeEventListener("abort", abort);
      if (!error) return resolve(worker);
      worker.terminate();
      return reject(error);
    };
    const abort = () => end(stopped());
    if (signal) signal.addEventListener("abort", abort);
    worker.onmessage = () => end(null);
    worker.onerror = (event) => end(new Error(event.message || "the parse worker did not start"));
  });
}

function base64(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

// ---- the box: [x0, y0, x1, y1] in chip microns ---------------------------------------------------------------
// A triangle, a wall edge or a placed cell is kept when its bounding box meets the box; the clipping planes then
// cut what sticks out (a vertex test would drop a long waveguide whose ends both lie outside the box).

function spanMeets(box, xa, xb, ya, yb) {
  return Math.min(xa, xb) <= box[2] && Math.max(xa, xb) >= box[0]
    && Math.min(ya, yb) <= box[3] && Math.max(ya, yb) >= box[1];
}

function triangleKept(fill, t, box) {
  const o = 6 * t;
  return spanMeets(box, Math.min(fill[o], fill[o + 2], fill[o + 4]), Math.max(fill[o], fill[o + 2], fill[o + 4]),
                   Math.min(fill[o + 1], fill[o + 3], fill[o + 5]), Math.max(fill[o + 1], fill[o + 3], fill[o + 5]));
}

const edgeKept = (rings, a, b, box) => spanMeets(box, rings[2 * a], rings[2 * b], rings[2 * a + 1], rings[2 * b + 1]);

function forEachEdge(starts, visit) { // visit(a, b, r): the edge from point a to point b of ring r
  for (let r = 0; r + 1 < starts.length; r++) {
    const first = starts[r], end = starts[r + 1];
    for (let i = first; i < end; i++) visit(i, i + 1 < end ? i + 1 : first, r);
  }
}

function keptCounts(layer, box) {
  if (!box) return { fill: layer.fill.length / 6, edges: layer.rings.length / 2 };
  let fill = 0, edges = 0;
  for (let t = 0; t < layer.fill.length / 6; t++) if (triangleKept(layer.fill, t, box)) fill++;
  forEachEdge(layer.starts, (a, b) => { if (edgeKept(layer.rings, a, b, box)) edges++; });
  return { fill, edges };
}

// A placed cell is kept when its placed bbox meets the box. Each of x' = a x + c y + tx and y' = b x + d y + ty is
// a sum of one term in x and one in y, so its range over the cell's bbox is the sum of the two terms' ranges.
function placementKept(cell, i, box) {
  if (!box) return true;
  const p = cell.placements, o = 6 * i, bb = cell.bbox;
  const a = p[o], b = p[o + 1], c = p[o + 2], d = p[o + 3], tx = p[o + 4], ty = p[o + 5];
  const ax0 = a * bb[0], ax1 = a * bb[2], cy0 = c * bb[1], cy1 = c * bb[3];
  const bx0 = b * bb[0], bx1 = b * bb[2], dy0 = d * bb[1], dy1 = d * bb[3];
  return spanMeets(box,
                   Math.min(ax0, ax1) + Math.min(cy0, cy1) + tx, Math.max(ax0, ax1) + Math.max(cy0, cy1) + tx,
                   Math.min(bx0, bx1) + Math.min(dy0, dy1) + ty, Math.max(bx0, bx1) + Math.max(dy0, dy1) + ty);
}

function placementCount(cell, box) {
  let count = 0;
  for (let i = 0; i < cell.placements.length / 6; i++) if (placementKept(cell, i, box)) count++;
  return count;
}

function boxPlanes([x0, y0, x1, y1]) { // world planes keep x0 <= x <= x1 and y0 <= -z <= y1
  return [new THREE.Plane(new THREE.Vector3(1, 0, 0), -x0), new THREE.Plane(new THREE.Vector3(-1, 0, 0), x1),
          new THREE.Plane(new THREE.Vector3(0, 0, -1), -y0), new THREE.Plane(new THREE.Vector3(0, 0, 1), y1)];
}

// ---- meshes --------------------------------------------------------------------------------------------------

// The outward unit normal [nx, ny] in the GDS frame of the wall on the edge from a to b of a counter-clockwise ring
// (the chip pack stores them so): (by - ay, ax - bx) points out of the shape. A zero-length edge counts as a wall that
// faces +x. layerGeometry turns the normal round for a clockwise ring (GDS Lens keeps a raw file's turn).
function outwardNormal(ax, ay, bx, by) {
  const length = Math.hypot(bx - ax, by - ay);
  return length ? [(by - ay) / length, (ax - bx) / length] : [1, 0];
}

// -1 for each clockwise ring (its signed area, the shoelace sum, is negative), else 1; each ring's points are taken
// from its first point, which keeps the sum exact on a small ring far from the origin
function ringTurns(rings, starts) {
  const turns = new Int8Array(Math.max(starts.length - 1, 0));
  for (let r = 0; r + 1 < starts.length; r++) {
    const first = starts[r], end = starts[r + 1], x0 = rings[2 * first], y0 = rings[2 * first + 1];
    let twice = 0;
    for (let i = first + 1; i + 1 < end; i++) {
      twice += (rings[2 * i] - x0) * (rings[2 * i + 3] - y0) - (rings[2 * i + 2] - x0) * (rings[2 * i + 1] - y0);
    }
    turns[r] = twice < 0 ? -1 : 1;
  }
  return turns;
}

// the shade byte of a wall with the outward normal (nx, ny); a mirrored placement turns its shade round
const wallShade = (nx, ny) => Math.round(255 * Math.min(Math.max(0.74 + 0.12 * nx + 0.08 * ny, 0.5), 1));

// One layer entry from z0 to z1 as a non-indexed geometry: the top fill at z1, the bottom fill at z0, two wall
// triangles on every ring edge. `normal` holds each face's outward normal (the lit look's shaders and an ambient
// occlusion pass read it), `color` each vertex's fixed shade (TOP_SHADE, BOTTOM_SHADE, wallShade), which only the
// "distinct" look reads. Null when the box keeps nothing.
function layerGeometry(layer, z0, z1, box) {
  const { fill, rings, starts } = layer;
  const kept = keptCounts(layer, box);
  const triangles = 2 * kept.fill + 2 * kept.edges;
  if (triangles === 0) return null;
  const pos = new Float32Array(triangles * 9);
  const shade = new Uint8Array(triangles * 9); // 3 a vertex as pos, so the last k vertices are [n - 3 k, n)
  const normal = new Int8Array(triangles * 9);
  let n = 0;
  const put = (x, y, z) => { pos[n++] = x; pos[n++] = z; pos[n++] = -y; };
  const mark = (k, grey, x, y, z) => { // the last k vertices: their shade and their normal (x, y, z) in bytes
    shade.fill(grey, n - 3 * k, n);
    for (let i = n - 3 * k; i < n; i += 3) { normal[i] = x; normal[i + 1] = y; normal[i + 2] = z; }
  };
  for (let t = 0; t < fill.length / 6; t++) {
    if (box && !triangleKept(fill, t, box)) continue;
    const o = 6 * t;
    put(fill[o], fill[o + 1], z1); put(fill[o + 2], fill[o + 3], z1); put(fill[o + 4], fill[o + 5], z1);
    mark(3, TOP_SHADE, 0, 127, 0);
    put(fill[o], fill[o + 1], z0); put(fill[o + 4], fill[o + 5], z0); put(fill[o + 2], fill[o + 3], z0);
    mark(3, BOTTOM_SHADE, 0, -127, 0);
  }
  const turns = ringTurns(rings, starts);
  forEachEdge(starts, (a, b, r) => {
    if (box && !edgeKept(rings, a, b, box)) return;
    const ax = rings[2 * a], ay = rings[2 * a + 1], bx = rings[2 * b], by = rings[2 * b + 1];
    put(ax, ay, z0); put(bx, by, z0); put(bx, by, z1);
    put(ax, ay, z0); put(bx, by, z1); put(ax, ay, z1);
    const [ux, uy] = outwardNormal(ax, ay, bx, by), nx = turns[r] * ux, ny = turns[r] * uy;
    mark(6, wallShade(nx, ny), Math.round(127 * nx), 0, Math.round(-127 * ny)); // three z is -y
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geometry.setAttribute("normal", new THREE.BufferAttribute(normal, 3, true)); // normalized: 127 reads as 1
  geometry.setAttribute("color", new THREE.BufferAttribute(shade, 3, true)); // normalized: 255 reads as 1
  geometry.computeBoundingBox();
  geometry.boundingSphere = geometry.boundingBox.getBoundingSphere(new THREE.Sphere()); // spares a second scan
  return geometry;
}

// The material of a layer or a body. In the "distinct" look it is unlit and not tone mapped: the colour on screen is
// the listed colour times the geometry's shade, whatever the scene's lights, room map and exposure (a page that draws
// through an OutputPass still tone maps the whole frame there). In the "materials" look it takes the catalogue's
// metalness and roughness of its preset.
function layerMaterial(spec, materials, planes, look) {
  const preset = (spec.material && materials[spec.material]) || {};
  const opacity = spec.opacity ?? 1;
  const common = {
    color: spec.color || preset.color || GDS_PALETTE[0],
    opacity,
    transparent: opacity < 1,
    depthWrite: opacity >= SOLID_OPACITY, // a see-through layer must not hide the layers behind it
    side: THREE.DoubleSide, // a mirrored placement turns its faces round
    clippingPlanes: planes,
  };
  if (look === "distinct") return new THREE.MeshBasicMaterial({ ...common, vertexColors: true, toneMapped: false });
  return new THREE.MeshStandardMaterial({
    ...common,
    metalness: preset.metalness ?? 0.1,
    roughness: preset.roughness ?? 0.6,
    vertexColors: false, // the geometry's shade is the preview's
    // the face normal from the screen: it faces the camera on a mirrored copy too, whose turned winding would flip
    // the geometry's normal under DoubleSide
    flatShading: true,
  });
}

// a placement [a, b, c, d, tx, ty] (x' = a x + c y + tx, y' = b x + d y + ty) in the three.js frame
function placementMatrix(p, i, matrix) {
  const o = 6 * i;
  return matrix.set(p[o], 0, -p[o + 2], p[o + 4], 0, 1, 0, 0, -p[o + 1], 0, p[o + 3], -p[o + 5], 0, 0, 0, 1);
}

function placedMesh(geometry, material, cell, box, copies) {
  const mesh = new THREE.InstancedMesh(geometry, material, copies);
  const matrix = new THREE.Matrix4();
  for (let i = 0, j = 0; i < cell.placements.length / 6; i++) {
    if (placementKept(cell, i, box)) mesh.setMatrixAt(j++, placementMatrix(cell.placements, i, matrix));
  }
  mesh.computeBoundingBox(); // the union of every copy's box: frustum culling and info() read it
  mesh.boundingSphere = mesh.boundingBox.getBoundingSphere(new THREE.Sphere());
  return mesh;
}

// a top-level layer as one Mesh (box-filtered by triangle), a cell's layer as one InstancedMesh (by placement)
function entryMesh(layer, cell, spec, box, material) {
  const z0 = spec.zmin, z1 = spec.zmin + spec.thickness;
  if (!cell) {
    const geometry = layerGeometry(layer, z0, z1, box);
    return geometry && new THREE.Mesh(geometry, material());
  }
  const copies = placementCount(cell, box);
  const geometry = copies ? layerGeometry(layer, z0, z1, null) : null;
  return geometry && placedMesh(geometry, material(), cell, box, copies);
}

// The stack's bodies as see-through boxes over the chip's bbox, each with userData {key, body: true}. The bodies
// under the layers draw before the see-through layers, bottom first, and the cladding after them: so a see-through
// layer shows over the buried oxide and under the cladding when the chip is seen from above.
function makeBodies(stack, [x0, y0, x1, y1], { look, planes }) {
  return stack.bodies.map((body, i) => {
    const geometry = new THREE.BoxGeometry(x1 - x0, body.thickness, y1 - y0)
      .translate((x0 + x1) / 2, body.zmin + body.thickness / 2, -(y0 + y1) / 2);
    const mesh = new THREE.Mesh(geometry, bodyMaterial(body, stack, planes, look));
    mesh.renderOrder = body.key === "cladding" ? 1 : i - stack.bodies.length;
    mesh.userData = { key: body.key, body: true };
    return mesh;
  });
}

function bodyMaterial(body, stack, planes, look) {
  const spec = { ...body, opacity: BODY_OPACITY[body.key] ?? BODY_OPACITY.box };
  const material = layerMaterial(spec, stack.materials || {}, planes, look);
  material.vertexColors = false; // a box has no shade: a see-through slab reads by its edges
  return material;
}

function disposeMeshes(meshes) {
  for (const mesh of meshes) {
    mesh.removeFromParent();
    mesh.geometry.dispose();
    mesh.material.dispose();
    mesh.dispose(); // an InstancedMesh frees its instance matrices here
  }
}

// The page's turn (input, a frame, its messages and timers), then the caller's, through a MessageChannel message:
// a normal task, so the page's other tasks take turns with the build, and no clamp of about 4 ms as a nested
// setTimeout has (that made a chip of hundreds of cells wait seconds). Not scheduler.yield(): in Chrome its
// continuation runs before tasks of normal priority, so a page message that aborts a build waited for its end.
function breathe() {
  return new Promise((resolve) => {
    const channel = new MessageChannel();
    channel.port1.onmessage = () => {
      channel.port1.close();
      resolve();
    };
    channel.port2.postMessage(null);
  });
}

/** The chip's layers with a height in `stack` and not in `hidden`, as a Group of meshes, each with
 * userData.key; one material per layer key. It yields to the page before the first layer entry and then after each
 * SLICE_MS of work; when `signal` is aborted it disposes what it built and throws an AbortError. `zScale` is the
 * group's height scale. `look`
 * "distinct" makes every material unlit in the stack's colours with the geometry's fixed shade (the view first
 * gives the stack distinct colours, through distinctColors); "materials" takes the catalogue's look of each layer's
 * preset. */
export async function buildChip(chip, stack, {
  zScale = 1, hidden = new Set(), box = null, materials = stack.materials || {}, look = "distinct", signal = null,
  onProgress = null,
} = {}) {
  const group = new THREE.Group();
  group.scale.set(1, zScale, 1);
  const todo = drawnEntries(chip, stack, hidden);
  const planes = box ? boxPlanes(box) : null;
  const byKey = new Map();
  let yielded = -Infinity; // the time of the last yield: the first entry waits for one, so nothing builds at once
  try {
    for (let i = 0; i < todo.length; i++) {
      if (performance.now() - yielded >= SLICE_MS) {
        await breathe();
        yielded = performance.now();
      }
      if (signal && signal.aborted) throw stopped();
      const { layer, cell } = todo[i];
      const spec = stack.layers[layer.key];
      const material = () => {
        if (!byKey.has(layer.key)) byKey.set(layer.key, layerMaterial(spec, materials, planes, look));
        return byKey.get(layer.key);
      };
      const mesh = entryMesh(layer, cell, spec, box, material);
      if (mesh) {
        mesh.userData.key = layer.key;
        group.add(mesh);
      }
      if (onProgress) onProgress(i + 1, todo.length);
    }
  } catch (err) {
    disposeMeshes([...group.children]);
    throw err;
  }
  return group;
}

/** Each layer mesh of `group` (a buildChip group) takes the material of `look` for `stack`, made as buildChip makes
 * it: one material per layer key, shared by that key's meshes, with the clipping planes the group was built with.
 * The materials it replaces are disposed. Both looks draw the same geometry, so nothing is built again. A body
 * keeps its material. */
export function relook(group, stack, { look = "distinct", materials = stack.materials || {} } = {}) {
  const byKey = new Map();
  group.traverse((mesh) => {
    if (!mesh.isMesh || mesh.userData.body) return;
    const key = mesh.userData.key, old = mesh.material;
    if (!byKey.has(key)) byKey.set(key, layerMaterial(stack.layers[key], materials, old.clippingPlanes, look));
    mesh.material = byKey.get(key);
    old.dispose();
  });
}

// ---- the camera ----------------------------------------------------------------------------------------------

function boxCorners(box) {
  const corners = [];
  for (const x of [box.min.x, box.max.x]) {
    for (const y of [box.min.y, box.max.y]) {
      for (const z of [box.min.z, box.max.z]) corners.push(new THREE.Vector3(x, y, z));
    }
  }
  return corners;
}

// the box [x0, y0, x1, y1] in normalised device coordinates (-1 to 1) of the points as the camera sees them
function projectedBox(camera, points) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const p = new THREE.Vector3();
  for (const point of points) {
    p.copy(point).project(camera);
    x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x);
    y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y);
  }
  return [x0, y0, x1, y1];
}

const boxList = (box) => [box.min.x, box.min.y, box.min.z, box.max.x, box.max.y, box.max.z];

// the larger of the projected box's width and height as shares of the canvas's width and height
const projectedFill = ([x0, y0, x1, y1]) => Math.max((x1 - x0) / 2, (y1 - y0) / 2);

function aim(camera, target, direction, distance) {
  camera.position.copy(target).addScaledVector(direction, distance);
  camera.lookAt(target);
  camera.updateMatrixWorld();
}

// The camera pose at which the 8 corners of `box`, seen along `direction`, fill `share` of the canvas on its limiting
// axis and are centred on both: {target, distance, near, far}, the target on the view axis at the depth of the box's
// centre, and the depths of the nearest and the farthest corner. A corner at depth z and offset x from the eye
// projects to x / (z tan): each side of the frustum narrowed to `share` bounds the eye by a plane through the
// outermost corner, so the eye's depth is exact, and every corner lies in front of it. On each axis the eye then
// moves to the point where the outermost corners lie at equal distances from the screen centre: they lie at other
// depths, so this is a bisection. (A projection scaled by distance in rounds diverged on a long chip, whose corners
// lie at very different depths.)
function frameBox(camera, box, direction, share) {
  const corners = boxCorners(box.getSize(new THREE.Vector3()).length() > 0 ? box : box.clone().expandByScalar(0.5));
  aim(camera, box.getCenter(new THREE.Vector3()), direction, 1); // the camera's axes for this direction
  const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
  const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
  const forward = direction.clone().normalize().negate();
  const tanY = Math.tan((Math.PI / 360) * camera.fov) * share, tanX = tanY * camera.aspect;
  let mR = -Infinity, mL = -Infinity, mU = -Infinity, mD = -Infinity;
  for (const corner of corners) {
    const x = corner.dot(right), y = corner.dot(up), z = corner.dot(forward);
    mR = Math.max(mR, x - tanX * z); mL = Math.max(mL, -x - tanX * z);
    mU = Math.max(mU, y - tanY * z); mD = Math.max(mD, -y - tanY * z);
  }
  const back = Math.min(-(mR + mL) / (2 * tanX), -(mU + mD) / (2 * tanY)); // the eye's depth along `forward`
  const depths = corners.map((corner) => corner.dot(forward) - back);
  const size = Math.max(...depths) - Math.min(...depths) || 1;
  const centred = (axis) => {
    const points = corners.map((corner, i) => [corner.dot(axis), Math.max(depths[i], 1e-9 * size)]);
    const spread = (s) => {
      let hi = -Infinity, lo = Infinity;
      for (const [v, z] of points) {
        hi = Math.max(hi, (v - s) / z);
        lo = Math.min(lo, (v - s) / z);
      }
      return hi + lo; // falls as s grows: 0 where the corners are centred
    };
    let lo = Math.min(...points.map(([v]) => v)), hi = Math.max(...points.map(([v]) => v));
    for (let i = 0; i < 60; i++) {
      const mid = (lo + hi) / 2;
      if (spread(mid) > 0) lo = mid;
      else hi = mid;
    }
    return (lo + hi) / 2;
  };
  const eye = right.clone().multiplyScalar(centred(right)).addScaledVector(up, centred(up))
    .addScaledVector(forward, back);
  const distance = Math.max(box.getCenter(new THREE.Vector3()).sub(eye).dot(forward), 1e-9 * size);
  const target = eye.clone().addScaledVector(forward, distance);
  aim(camera, target, forward.clone().negate(), distance);
  return { target, distance, near: Math.min(...depths), far: Math.max(...depths) };
}

const HORIZON = 1e9; // um: a corner ray past the horizon sees the ground this far off along its heading

// The box [x0, y0, x1, y1] in chip microns of the ground (the world plane y = 0) that `camera` (its matrices
// current) sees, clamped to `bbox`: the box of the points where the four corner rays of its frustum meet the plane;
// a ray past the horizon counts as reaching it far off along its heading. Null when no corner ray meets the plane,
// or when the box misses `bbox`.
function groundBox(camera, [x0, y0, x1, y1]) {
  const eye = new THREE.Vector3().setFromMatrixPosition(camera.matrixWorld);
  const xs = [], ys = [];
  let meets = false;
  for (const [u, v] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
    const ray = new THREE.Vector3(u, v, 0.5).unproject(camera).sub(eye);
    const t = -eye.y / ray.y;
    let point = null;
    if (t > 0 && Number.isFinite(t)) {
      point = eye.clone().addScaledVector(ray, t);
      meets = true;
    } else if (ray.x || ray.z) {
      point = eye.clone().addScaledVector(new THREE.Vector3(ray.x, 0, ray.z).normalize(), HORIZON);
    }
    if (point) {
      xs.push(point.x);
      ys.push(-point.z);
    }
  }
  if (!meets) return null;
  const box = [Math.max(x0, Math.min(...xs)), Math.max(y0, Math.min(...ys)),
               Math.min(x1, Math.max(...xs)), Math.min(y1, Math.max(...ys))];
  return box[0] < box[2] && box[1] < box[3] ? box : null;
}

// ---- the view ------------------------------------------------------------------------------------------------

const BUSY = new Set(["loading", "building"]);
const NO_SHAPES = "This file holds no shapes.";
// the way forward the "over-budget" message names when the host gives no areaHint
const AREA_HINT = "Show a smaller area of the chip.";

const lookError = (look) => new Error(`unknown look ${look}: use "distinct" or "materials"`);

// The view. Events: "state" (detail {state, message}) on each state change, "progress" (detail {done, total})
// after each layer entry of a build, and (detail {phase, done, total}) from the parse worker while a file loads,
// "look" (detail {look}) when setLook changes the look.
class ChipView extends EventTarget {
  constructor(container, { source = null, chip = null, detail = null, stack = null, theme = "dark",
                           budget = TRIANGLE_BUDGET, workerUrl, look = "distinct", lookSwitch = true,
                           areaHint = AREA_HINT } = {}) {
    super();
    const page = THEMES[theme];
    if (!page) throw new Error(`unknown theme ${theme}: use "dark" or "light"`);
    if (!Object.hasOwn(LOOK_NAMES, look)) throw lookError(look);
    this.look = look;
    this.page = page; // the theme's colours
    this.started = performance.now();
    this.ms = { load: null, build: null, first: null };
    this.budget = budget; // the gate: a build that would show more triangles waits for an area
    this.areaHint = areaHint; // the gate's advice for the whole chip: the way to an area that this view's host has
    this.outline = null; // the chip's bbox on the ground while the gate shows nothing
    this.loader = null; // the running load's AbortController
    this.guesses = new Set(); // the keys guess() named while the chip loaded
    this.edits = new Map(); // key -> the values setLayer got while the chip loaded
    this.unhidden = new Set(); // the keys setHidden showed while the chip loaded: the stack's visible false yields
    this.picked = new Map(); // key -> css: every colour setColor got, laid over the colours of either look
    this.state = "loading";
    this.chip = null;
    this.shownChip = null; // the chip the build, the gate and info() read: the overview, or the detail chip in a box
    this.detailSource = detail; // ChipData, a pack's bytes, or a function that gives one (or a Promise of one)
    this.detailPromise = null;
    this.boxRequest = 0; // the last showBox call: a detail chip that arrives late must not undo a newer call
    // the stack of each look: "materials" with the stack's own colours, "distinct" with the preview's (distinctStack)
    this.stacks = null;
    this.stack = null; // the stack the view draws: that of its look, with the picked colours
    this.keys = [];
    this.box = null;
    this.solo = null;
    this.hidden = new Set();
    this.stopped = new Set(); // the keys a Stop left unbuilt: built again when a call names one or asks for an area
    this.noHeight = [];
    this.guessed = false;
    this.cover = [];
    this.controller = null; // the running build's AbortController
    this.building = new Set(); // the keys the running build makes
    this.job = null; // the last build's promise
    this.fitted = false;
    this.moved = false; // the user moved the camera since the last fit
    this.frame = 0;
    this.settled = false;
    this.dead = false;
    this.ready = new Promise((resolve, reject) => { this.resolveReady = resolve; this.rejectReady = reject; });
    this.makeDom(container, page, lookSwitch);
    try {
      this.makeScene(page);
    } catch (err) {
      if (this.renderer) this.renderer.dispose();
      this.root.remove();
      this.dead = true;
      this.state = "error";
      this.settled = true;
      this.rejectReady(err);
      return;
    }
    if (source !== null) this.job = this.load(source, stack, workerUrl);
    else this.start(chip, stack);
  }

  // The root, the progress bar, the status line and the top right corner: Stop while a build runs, then (with
  // `lookSwitch`) the switch of the two looks, so neither covers the other.
  makeDom(container, page, lookSwitch) {
    // styles through the CSSOM's properties, which a Content Security Policy without 'unsafe-inline' allows
    this.root = document.createElement("div");
    Object.assign(this.root.style, { position: "relative", width: "100%", height: "100%", overflow: "hidden",
                                     background: page.background });
    this.bar = document.createElement("div");
    this.bar.setAttribute("role", "progressbar");
    this.bar.setAttribute("aria-label", "Building the chip");
    this.bar.setAttribute("aria-valuemin", "0");
    this.bar.setAttribute("aria-valuemax", "100");
    Object.assign(this.bar.style, { position: "absolute", left: "0", top: "0", height: "3px", width: "0",
                                    background: ACCENT });
    const button = (text) => {
      const node = document.createElement("button");
      node.type = "button";
      node.textContent = text;
      Object.assign(node.style, { padding: "5px 12px", font: `500 12px ${FONT}`, color: page.ink,
                                  background: page.panel, border: `1px solid ${page.line}`, borderRadius: "7px",
                                  cursor: "pointer" });
      return node;
    };
    this.stopButton = button("Stop");
    this.stopButton.id = "od-stop";
    this.stopButton.addEventListener("click", () => this.stop());
    this.corner = document.createElement("div");
    Object.assign(this.corner.style, { position: "absolute", right: "12px", top: "12px", display: "flex",
                                       alignItems: "center", gap: "8px" });
    this.corner.append(this.stopButton);
    this.lookButtons = null;
    if (lookSwitch) {
      const group = document.createElement("div");
      group.id = "od-look";
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", "View");
      group.style.display = "flex";
      this.lookButtons = {};
      for (const [look, name] of Object.entries(LOOK_NAMES)) {
        const node = (this.lookButtons[look] = button(name));
        node.addEventListener("click", () => this.setLook(look));
        group.append(node);
      }
      const [first, last] = group.children; // one segmented control: square inner corners, one shared border
      Object.assign(first.style, { borderTopRightRadius: "0", borderBottomRightRadius: "0" });
      Object.assign(last.style, { borderTopLeftRadius: "0", borderBottomLeftRadius: "0", marginLeft: "-1px" });
      this.corner.append(group);
      this.showLook();
    }
    this.status = document.createElement("div");
    this.status.setAttribute("role", "status");
    Object.assign(this.status.style, { position: "absolute", left: "12px", bottom: "10px", font: `12px ${FONT}`,
                                       color: page.text, pointerEvents: "none" });
    container.appendChild(this.root);
  }

  // the switch's buttons as the look is: the pressed one in the accent colour
  showLook() {
    if (!this.lookButtons) return;
    const page = this.page;
    for (const [look, node] of Object.entries(this.lookButtons)) {
      const on = look === this.look;
      node.setAttribute("aria-pressed", String(on));
      Object.assign(node.style, on ? { color: "#ffffff", background: ACCENT, borderColor: ACCENT }
        : { color: page.ink, background: page.panel, borderColor: page.line });
    }
  }

  makeScene(page) {
    try {
      this.renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true }); // as the 3D page
    } catch (err) {
      throw new Error("this browser gave no WebGL context", { cause: err });
    }
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.renderer.toneMappingExposure = page.exposure;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.localClippingEnabled = true; // the box's planes
    const canvas = this.renderer.domElement;
    Object.assign(canvas.style, { display: "block", width: "100%", height: "100%" });
    this.root.append(canvas, this.bar, this.corner, this.status);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(page.background);
    this.scene.add(new THREE.HemisphereLight(page.hemiSky, page.hemiGround, page.hemi));
    this.scene.add(new THREE.AmbientLight(page.ambient, page.ambientIntensity));
    this.lights = LIGHTS.map(({ color, intensity, direction }) => {
      const light = new THREE.DirectionalLight(color, intensity); // no shadows: their cost grows with the chip
      light.userData.direction = new THREE.Vector3(...direction).normalize();
      light.position.copy(light.userData.direction);
      this.scene.add(light, light.target);
      return light;
    });
    this.environment = null;
    this.setRoom(this.look === "materials");
    this.chipGroup = new THREE.Group();
    this.scene.add(this.chipGroup);
    this.camera = new THREE.PerspectiveCamera(50, 1, 0.01, 1000);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.zoomToCursor = true;
    this.controls.addEventListener("change", () => this.requestDraw());
    this.controls.addEventListener("start", () => { this.moved = true; });
    this.resizer = new ResizeObserver(() => this.resize());
    this.resizer.observe(this.root);
    this.resize();
  }

  // The 3D page's room map, made as that page makes it, while `on` (the "materials" look); the preview has none, so
  // its colours read as given (a material's envMapIntensity does not reach scene.environment: the renderer sets
  // scene.environmentIntensity). Off frees it.
  setRoom(on) {
    if (on === Boolean(this.environment)) return;
    if (on) {
      const room = new RoomEnvironment();
      const pmrem = new THREE.PMREMGenerator(this.renderer);
      this.environment = pmrem.fromScene(room, 0.04);
      pmrem.dispose();
      room.dispose();
      this.scene.environment = this.environment.texture;
      this.scene.environmentIntensity = this.page.env;
    } else {
      this.scene.environment = null;
      this.environment.dispose();
      this.environment = null;
    }
  }

  // the chip from `source` through loadChip, then the start a given chip has; Stop and dispose() end the load
  async load(source, stack, workerUrl) {
    const loader = (this.loader = new AbortController());
    const since = performance.now();
    this.setState("loading");
    let chip;
    try {
      chip = await loadChip(source, { signal: loader.signal, workerUrl,
                                      onProgress: ({ phase, done, total }) => this.progress(done, total, phase) });
    } catch (err) {
      if (!loader.signal.aborted) {
        this.loader = null;
        this.fail(err);
      }
      return;
    }
    if (loader.signal.aborted) return; // stopped after the chip came
    this.loader = null;
    this.start(chip, stack, since);
  }

  start(chip, stack, since = performance.now()) {
    try {
      const data = isBytes(chip) ? readPack(chip) : chip;
      this.ms.load = performance.now() - since;
      this.keys = sortKeys(chipKeys(data));
      const resolved = resolveStack(data, stack);
      const own = { ...resolved.stack, bodies: resolved.stack.bodies ?? [] }; // an older Stack JSON has no bodies
      this.stacks = { materials: own, distinct: distinctStack(own, this.keys) };
      this.noHeight = resolved.noHeight;
      this.guessed = resolved.guessed;
      this.cover = resolved.cover;
      for (const key of this.keys) {
        const layer = own.layers[key];
        // not built until it is shown
        if (layer && layer.visible === false && !this.unhidden.has(key)) this.hidden.add(key);
      }
      for (const key of this.guesses) this.guessHeight(key);
      for (const [key, values] of this.edits) if (this.keys.includes(key)) this.editLayer(key, values);
      this.stack = this.lookStack(this.look);
      // set in the same step as the build (or the gate) below: until then refresh() only waits
      this.chip = this.shownChip = data;
    } catch (err) {
      this.fail(err);
      return;
    }
    this.build();
  }

  /** The detail chip as ChipData (null when the page holds none), read once, on the first call. */
  detailChip() {
    if (!this.detailPromise) {
      const source = this.detailSource;
      this.detailPromise = Promise.resolve()
        .then(() => (typeof source === "function" ? source() : source))
        .then((value) => (isBytes(value) ? readPack(value) : value ?? null));
    }
    return this.detailPromise;
  }

  shown(key) {
    return this.solo !== null ? key === this.solo : !this.hidden.has(key);
  }

  layerMeshes() {
    return this.chipGroup.children.filter((mesh) => !mesh.userData.body);
  }

  bodyMeshes() { // bottom first
    return this.chipGroup.children.filter((mesh) => mesh.userData.body);
  }

  builtKeys() {
    return new Set(this.layerMeshes().map((mesh) => mesh.userData.key));
  }

  missing() {
    const built = this.builtKeys();
    return this.keys.filter((key) => this.shown(key) && hasHeight(this.stack.layers[key]) && !built.has(key)
                                     && !this.stopped.has(key));
  }

  build() {
    this.job = this.runBuild();
    return this.job;
  }

  async runBuild() {
    if (this.controller) this.controller.abort(); // this build also makes what that one had left
    this.controller = null;
    this.building = new Set();
    if (this.gate()) return;
    this.addBodies();
    const controller = (this.controller = new AbortController());
    this.building = new Set(this.missing());
    const hidden = new Set(this.keys.filter((key) => !this.building.has(key)));
    const start = performance.now();
    this.setState("building");
    const { stack, look } = this;
    let group;
    try {
      group = await buildChip(this.shownChip, stack, { hidden, box: this.box, look, signal: controller.signal,
                                                       onProgress: (done, total) => this.progress(done, total) });
    } catch (err) {
      if (err.name !== "AbortError") this.fail(err);
      return;
    }
    if (controller.signal.aborted) { // stopped or replaced after the last layer entry
      disposeMeshes([...group.children]);
      return;
    }
    // a look or a colour that came during the build: the new meshes take it, as the built ones did
    if (this.stack !== stack || this.look !== look) relook(group, this.stack, { look: this.look });
    for (const mesh of [...group.children]) {
      mesh.visible = this.shown(mesh.userData.key);
      this.chipGroup.add(mesh);
    }
    this.controller = null;
    this.building = new Set();
    if (this.ms.build === null) this.ms.build = performance.now() - start;
    this.showReady();
  }

  // The stack's bodies, made with the first build that passes the gate (a chip with no shapes has none). They are
  // not counted, and Stop and a new box keep them: showBox sets their clipping planes.
  addBodies() {
    if (!this.keys.length || this.bodyMeshes().length) return;
    const planes = this.box && boxPlanes(this.box);
    for (const mesh of makeBodies(this.stack, this.chip.bbox, { look: this.look, planes })) {
      mesh.visible = this.shown(mesh.userData.key);
      this.chipGroup.add(mesh);
    }
  }

  // "ready": the state, then the frame (the start view on the first one), then `ready` settles
  showReady() {
    this.setState("ready");
    this.setOutline(false);
    if (this.fitted) this.draw();
    else this.fit();
    if (this.ms.first === null) this.ms.first = performance.now() - this.started;
    this.settle();
  }

  // The budget gate, before every build and on a refresh that leaves "over-budget". When what the view would show
  // (the shown layers, built or to build, in the box) needs more triangles than the budget, or a pack that Python
  // marked over the budget is asked for whole, it builds nothing and sets "over-budget": the message names the way
  // forward (areaHint for the whole chip), the chip's outline shows, and the camera frames the chip or the box as
  // fit() does, so the user can zoom in and groundArea() gives an area. True when it did.
  gate() {
    const built = this.builtKeys();
    const hidden = new Set(this.keys.filter((key) => !this.shown(key) || (this.stopped.has(key) && !built.has(key))));
    const need = triangleCount(this.shownChip, this.stack, { hidden, box: this.box });
    if (need <= this.budget && (this.box || !this.shownChip.overBudget)) return false;
    const limit = grouped(this.budget);
    const needs = `needs ${grouped(need)} triangles; the limit is ${limit}.`;
    let message = `This chip ${needs} ${this.areaHint}`;
    if (this.box) message = `This area ${needs} Zoom in more and try again.`;
    else if (need <= this.budget) message = `This chip is over the triangle limit of ${limit}. ${this.areaHint}`;
    this.setState("over-budget", message);
    this.setOutline(true);
    if (this.fitted) this.draw();
    else this.fit();
    this.settle();
    return true;
  }

  // The chip's bbox as a rectangle on the ground (height 0), in the accent colour, which reads on both page
  // backgrounds: what the gate shows in place of the chip. Not a layer or a body, so it is not in the chip group.
  setOutline(on) {
    if (on === Boolean(this.outline)) return;
    if (on) {
      const [x0, y0, x1, y1] = this.chip.bbox; // three z is -y
      const corners = new THREE.Float32BufferAttribute([x0, 0, -y0, x1, 0, -y0, x1, 0, -y1, x0, 0, -y1], 3);
      const geometry = new THREE.BufferGeometry().setAttribute("position", corners);
      this.outline = new THREE.LineLoop(geometry, new THREE.LineBasicMaterial({ color: ACCENT, toneMapped: false }));
      this.scene.add(this.outline);
    } else {
      this.outline.removeFromParent();
      this.outline.geometry.dispose();
      this.outline.material.dispose();
      this.outline = null;
    }
  }

  // resolves when no build runs: the last one ended (ready, stopped or failed) and no newer one started
  async idle() {
    let job;
    while (job !== this.job) {
      job = this.job;
      await job;
    }
  }

  // show what the controls ask for: build what is shown and missing, else frame or draw
  refresh() {
    if (!this.chip) return this.idle();
    for (const mesh of this.chipGroup.children) mesh.visible = this.shown(mesh.userData.key);
    if (this.missing().some((key) => !this.building.has(key))) {
      this.build();
    } else if (!this.controller && (BUSY.has(this.state) || this.state === "over-budget")) {
      // a replaced build left nothing to make, or every layer left to show is built: the gate decides
      if (!this.gate()) this.showReady();
    } else if (!this.fitted && !this.controller) {
      this.fit();
    } else {
      this.draw();
    }
    this.showStatus();
    return this.idle();
  }

  setBar(percent) {
    this.bar.style.width = `${percent}%`;
    this.bar.setAttribute("aria-valuenow", String(percent));
  }

  // a build's layer entries, or with `phase` the parse worker's steps
  progress(done, total, phase = null) {
    this.setBar(total ? Math.round((100 * done) / total) : 0);
    this.status.textContent = phase ? `Reading the file: ${phase}`
      : `Building the chip: ${done} of ${total} layer sets`;
    this.dispatchEvent(new CustomEvent("progress", { detail: phase ? { phase, done, total } : { done, total } }));
  }

  setState(state, message = null) {
    this.state = state;
    const busy = BUSY.has(state);
    this.stopButton.style.display = busy ? "" : "none";
    this.bar.style.display = busy ? "" : "none";
    if (busy) this.setBar(0);
    const text = message ?? this.summary();
    this.status.textContent = text;
    this.dispatchEvent(new CustomEvent("state", { detail: { state, message: text } }));
  }

  showStatus() { // "error" and "over-budget" keep their message
    if (this.state === "ready" || this.state === "stopped") this.status.textContent = this.summary();
  }

  summary() {
    if (BUSY.has(this.state)) return this.state === "loading" ? "Loading the chip" : "Building the chip";
    if (!this.chip) return this.state === "stopped" ? "Stopped before the file was read" : "";
    if (!this.keys.length) return NO_SHAPES;
    const drawn = this.triangles(), planned = this.plannedTriangles();
    const layers = [...this.builtKeys()].filter((key) => this.shown(key)).length;
    let text = `${layers} layers, ${grouped(drawn)} triangles drawn`;
    if (planned > drawn) text += ` of ${grouped(planned)} planned`;
    if (this.state === "stopped") text = `Stopped: ${text}`;
    if (this.guessed) text += ", heights guessed";
    if (this.noHeight.length) text += `; no height in this stack: ${this.noHeight.join(", ")}`;
    return text;
  }

  fail(err) {
    this.controller = null;
    this.building = new Set();
    this.setState("error", String((err && err.message) || err));
    this.settle(err);
  }

  settle(error = null) {
    if (this.settled) return;
    this.settled = true;
    if (error) this.rejectReady(error);
    else if (this.state === "over-budget") this.resolveReady({ ...this.info(), ok: false }); // not a Stop
    else this.resolveReady(this.state === "ready" ? this.info() : { ...this.info(), ok: false, stopped: true });
  }

  // the planned count of the layers that are built and shown
  triangles() {
    if (!this.chip) return 0;
    const built = this.builtKeys();
    const hidden = new Set(this.keys.filter((key) => !(built.has(key) && this.shown(key))));
    return triangleCount(this.shownChip, this.stack, { hidden, box: this.box });
  }

  // the planned count of the layers that are shown, built or not
  plannedTriangles() {
    const hidden = new Set(this.keys.filter((key) => !this.shown(key)));
    return triangleCount(this.shownChip, this.stack, { hidden, box: this.box });
  }

  /** The triangles and meshes of the shown layers, counted from the meshes' own geometry. */
  built() {
    let triangles = 0, meshes = 0;
    for (const mesh of this.layerMeshes()) {
      if (!this.shown(mesh.userData.key)) continue;
      triangles += (mesh.geometry.attributes.position.count / 3) * (mesh.isInstancedMesh ? mesh.count : 1);
      meshes++;
    }
    return { triangles, meshes };
  }

  draw() {
    this.renderer.render(this.scene, this.camera);
  }

  requestDraw() {
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => { this.frame = 0; this.draw(); });
  }

  resize() {
    const width = this.root.clientWidth, height = this.root.clientHeight;
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    if (this.fitted && !this.moved) this.fit(); // the start view keeps the chip framed until the user moves it
    else this.draw();
  }

  // ---- the controls ----

  stop() {
    if (this.loader) {
      this.loader.abort(); // ends the fetch and the parse worker
      this.loader = null;
    } else if (this.controller) {
      this.controller.abort();
      this.controller = null;
      this.building = new Set();
      const built = this.builtKeys();
      for (const key of this.keys) if (!built.has(key)) this.stopped.add(key);
    } else {
      return;
    }
    this.setState("stopped");
    this.settle();
  }

  // The world box of the shown layers (with the height scale), or of the shown bodies when no layer is drawn (a
  // thick substrate would push the devices out of the centre), cut to the box's columns when a box is shown, or
  // the pack's bbox at height 0 when nothing is drawn.
  worldBox() {
    this.chipGroup.updateMatrixWorld(true);
    const box = new THREE.Box3();
    for (const meshes of [this.layerMeshes(), this.bodyMeshes()]) {
      for (const mesh of meshes) if (this.shown(mesh.userData.key)) box.union(new THREE.Box3().setFromObject(mesh));
      if (!box.isEmpty()) break;
    }
    if (box.isEmpty()) {
      const [x0, y0, x1, y1] = this.chip.bbox;
      box.set(new THREE.Vector3(x0, 0, -y1), new THREE.Vector3(x1, 0, -y0));
    }
    if (!this.box) return box;
    const [x0, y0, x1, y1] = this.box;
    const columns = new THREE.Box3(new THREE.Vector3(x0, box.min.y, -y1), new THREE.Vector3(x1, box.max.y, -y0));
    return box.intersect(columns).isEmpty() ? columns : box;
  }

  fit() {
    if (!this.chip) return; // still loading: the first build frames the chip
    const box = this.worldBox();
    const { target, distance, near, far } = frameBox(this.camera, box, ISOMETRIC, FILL_SHARE);
    const size = Math.max(box.getSize(new THREE.Vector3()).length(), 1);
    // with the logarithmic depth buffer this range keeps 0.2 um layers apart on a 10 mm chip; both planes hold every
    // corner of the box from here
    this.camera.near = Math.min(size * 5e-6, near / 2);
    this.camera.far = Math.max((distance + size) * 50, 2 * far);
    this.camera.updateProjectionMatrix();
    this.controls.target.copy(target);
    this.controls.minDistance = size * 5e-5;
    this.controls.maxDistance = (distance + size) * 20;
    this.controls.update();
    for (const light of this.lights) { // a directional light shines from its position to its target
      light.target.position.copy(target);
      light.position.copy(target).addScaledVector(light.userData.direction, size);
    }
    this.fitted = true;
    this.moved = false;
    this.draw();
  }

  setHidden(key, hidden) {
    if (hidden) this.hidden.add(key);
    else {
      this.hidden.delete(key);
      this.stopped.delete(key);
      if (!this.chip) this.unhidden.add(key);
    }
    return this.refresh();
  }

  setSolo(key) {
    this.solo = key ?? null;
    if (this.solo !== null) this.stopped.delete(this.solo);
    return this.refresh();
  }

  setColor(key, css) {
    this.picked.set(key, css); // kept in both looks; while the chip loads, start() lays it over the stack
    if (!this.chip) return;
    this.stack = painted(this.stack, key, css);
    for (const mesh of this.chipGroup.children) if (mesh.userData.key === key) mesh.material.color.set(css);
    this.draw();
    this.showStatus();
  }

  // the stack of `look` with the colours setColor picked laid over it
  lookStack(look) {
    let stack = this.stacks[look];
    for (const [key, css] of this.picked) stack = painted(stack, key, css);
    return stack;
  }

  /** The look `look`, "distinct" (the preview) or "materials", in place: the layer meshes (through relook) and the
   * bodies take the look's materials, and no geometry is built or freed; the room map is there in "materials"
   * only; the colours are the look's, with the ones setColor picked over them. While the chip loads, start() takes
   * the look; a running build's meshes take it when they land; after a Stop, what is built takes it. It sends a
   * "look" event and resolves when the view is idle; another value rejects; the look the view has resolves at once.
   * On a view whose WebGL start failed, or after dispose(), it does nothing and resolves. */
  setLook(look) {
    if (!Object.hasOwn(LOOK_NAMES, look)) return Promise.reject(lookError(look));
    if (this.dead) return this.idle();
    if (look === this.look) return Promise.resolve();
    this.look = look;
    this.setRoom(look === "materials");
    if (this.chip) {
      this.stack = this.lookStack(look);
      relook(this.chipGroup, this.stack, { look });
      for (const mesh of this.bodyMeshes()) {
        const old = mesh.material;
        const body = this.stack.bodies.find((each) => each.key === mesh.userData.key);
        mesh.material = bodyMaterial(body, this.stack, old.clippingPlanes, look);
        old.dispose();
      }
    }
    this.showLook();
    this.dispatchEvent(new CustomEvent("look", { detail: { look } }));
    this.draw();
    this.showStatus();
    return this.idle();
  }

  setZScale(s) {
    this.chipGroup.scale.y = s; // the build's meshes go into this group, so a scale set while loading holds
    if (this.chip) this.draw();
  }

  // The area `box` (null: the whole chip). With `detail` and a detail source, the box is built from the detail chip,
  // which is read first (after the overview, whose layers it must hold); the view keeps showing what it has until
  // then. A later showBox call, or dispose(), drops a detail chip that comes after it.
  showBox(box, { detail = true } = {}) {
    const request = ++this.boxRequest;
    if (!box || !detail || this.detailSource === null) return this.applyBox(box, null);
    const job = Promise.all([this.detailChip(), this.chip ? null : this.job])
      .then(([chip]) => {
        // not returned: when it builds nothing, applyBox's idle() waits for this.job, which is this promise
        if (request === this.boxRequest && !this.dead && this.chip) this.applyBox(box, chip && this.sameLayers(chip));
      })
      .catch((err) => {
        if (request !== this.boxRequest || this.dead) return;
        if (this.controller) this.controller.abort(); // a build that ended later would hide the error under "ready"
        this.fail(err);
      });
    this.job = job; // idle() waits for it, then for the build it starts
    return job.then(() => this.idle());
  }

  // the box and the chip it is built from (null: the overview), set in one step with the build or the gate
  applyBox(box, detail) {
    if (this.controller) this.controller.abort();
    this.controller = null;
    this.building = new Set();
    disposeMeshes(this.layerMeshes());
    this.stopped = new Set(); // a new area is a new request: an earlier Stop does not hold its layers back
    this.box = box ? [...box] : null;
    this.shownChip = detail || this.chip;
    for (const mesh of this.bodyMeshes()) mesh.material.clippingPlanes = this.box && boxPlanes(this.box);
    this.fitted = false; // the next build, or refresh, frames the box or the whole chip again
    return this.refresh();
  }

  // `chip` when it holds the overview's layer keys: the stack, the controls and Stop work by those keys
  sameLayers(chip) {
    const keys = sortKeys(chipKeys(chip));
    if (keys.join() !== this.keys.join()) {
      throw new Error(`the detail pack holds the layers ${keys.join(", ") || "none"}, the chip `
                      + `${this.keys.join(", ") || "none"}: make both packs from one file`);
    }
    return chip;
  }

  /** The part of the chip's plane (height 0) that the camera sees now, [x0, y0, x1, y1] in chip microns clamped to
   * the chip's bbox; null when the view sees none of it, or before the chip has loaded. */
  groundArea() {
    if (!this.chip) return null;
    this.camera.updateMatrixWorld();
    return groundBox(this.camera, this.chip.bbox);
  }

  guess(key) {
    if (!this.chip) this.guesses.add(key); // still loading: start() guesses it
    else if (this.guessHeight(key)) return this.refresh();
    return this.idle();
  }

  // a guessed height for `key` when the stack gives it none, in the stacks of both looks; false when it has one
  guessHeight(key) {
    if (!this.noHeight.includes(key)) return false;
    // above the highest placed layer that this chip holds, not above the stack's other layers
    const { materials } = this.stacks;
    const layer = guessLayer({ ...materials, layers: this.held(materials) }, key).layers[key];
    this.editLayer(key, { zmin: layer.zmin, thickness: layer.thickness, guessed: true });
    this.guessed = true;
    return true;
  }

  /** The name, the bottom `zmin` and the `thickness` (um) and the material preset of the chip layer `key`, any of
   * them, in the stacks of both looks. A new height or material builds the layer again; a layer with no height
   * leaves noHeight once it has both numbers. While the chip loads, start() takes them. Resolves when the view is
   * idle; a value of the wrong kind, or a key that the loaded chip does not hold, rejects. */
  setLayer(key, values) {
    let edit;
    try {
      edit = layerEdit(values);
    } catch (err) {
      return Promise.reject(err);
    }
    if (!this.chip) {
      this.edits.set(key, { ...this.edits.get(key), ...edit });
      return this.idle();
    }
    if (!this.keys.includes(key)) return Promise.reject(new Error(`this chip has no layer ${key}`));
    if (this.editLayer(key, edit)) {
      disposeMeshes(this.layerMeshes().filter((mesh) => mesh.userData.key === key));
      this.building.delete(key); // a running build makes it from the old stack: refresh starts one that replaces it
    }
    return this.refresh();
  }

  // `values` on the layer `key` in both looks' stacks; true when its meshes must be built again
  editLayer(key, values) {
    const { materials, distinct } = this.stacks;
    const old = materials.layers[key] || { name: key, material: null, opacity: 1, visible: true,
                                           color: GDS_PALETTE[Object.keys(materials.layers).length % GDS_PALETTE.length] };
    const layer = { ...old, ...values, name: values.name === null ? key : values.name ?? old.name };
    if (!values.guessed && ("zmin" in values || "thickness" in values)) delete layer.guessed; // the user's numbers
    // the preview's colour: the one it has, else one apart from the colours in use (picked ones too)
    const shown = this.lookStack("distinct");
    const used = [...Object.values(this.held(shown)).filter(hasHeight), ...shown.bodies];
    const own = distinct.layers[key];
    const color = own && hasHeight(own) ? own.color : distinctColors([...used, layer]).pop();
    const add = (stack, value) => ({ ...stack, layers: { ...stack.layers, [key]: value } });
    this.stacks = { materials: add(materials, layer), distinct: add(distinct, { ...layer, color }) };
    this.stack = this.lookStack(this.look);
    if (hasHeight(layer)) this.noHeight = this.noHeight.filter((k) => k !== key);
    this.stopped.delete(key);
    return ["zmin", "thickness", "material"].some((name) => layer[name] !== old[name]);
  }

  // the layers of `stack` that this chip holds
  held(stack) {
    return Object.fromEntries(this.keys.filter((k) => stack.layers[k]).map((k) => [k, stack.layers[k]]));
  }

  info() {
    const meshes = this.layerMeshes();
    const shown = meshes.filter((mesh) => this.shown(mesh.userData.key));
    this.chipGroup.updateMatrixWorld(true);
    const boxes = {};
    for (const mesh of shown) {
      const box = new THREE.Box3().setFromObject(mesh); // an InstancedMesh's box holds every copy
      const key = mesh.userData.key;
      boxes[key] = boxes[key] ? boxes[key].union(box) : box;
    }
    const bbox = {};
    for (const [key, b] of Object.entries(boxes)) bbox[key] = boxList(b);
    const bodies = this.bodyMeshes().filter((mesh) => this.shown(mesh.userData.key));
    const bodyBox = {}, colors = {};
    for (const mesh of bodies) bodyBox[mesh.userData.key] = boxList(new THREE.Box3().setFromObject(mesh));
    for (const mesh of [...shown, ...bodies]) colors[mesh.userData.key] = hexColor(mesh.material.color);
    const unlit = meshes.length ? meshes[0].material.isMeshBasicMaterial === true : this.look === "distinct";
    return {
      ok: this.state === "ready", state: this.state, layers: sortKeys(Object.keys(boxes)), noHeight: [...this.noHeight],
      look: this.look, shading: unlit ? "fixed" : "lit", colors,
      bodies: bodies.map((mesh) => mesh.userData.key), bodyBox,
      guessed: this.guessed, cover: [...this.cover], meshes: meshes.length,
      instancedMeshes: meshes.filter((mesh) => mesh.isInstancedMesh).length,
      drawCalls: this.renderer.info.render.calls, triangles: this.triangles(),
      tolerance: this.shownChip ? this.shownChip.tolerance : null,
      detail: Boolean(this.shownChip && this.shownChip !== this.chip),
      overBudget: this.state === "over-budget" || Boolean(this.shownChip && this.shownChip.overBudget),
      ms: { ...this.ms }, bbox, sides: meshes.map((mesh) => mesh.material.side), fill: this.fill(),
      clippingPlanes: meshes.length ? (meshes[0].material.clippingPlanes || []).length : 0,
    };
  }

  fill() {
    if (!this.chip) return 0;
    this.camera.updateMatrixWorld();
    return projectedFill(projectedBox(this.camera, boxCorners(this.worldBox())));
  }

  dispose() {
    if (this.dead) return;
    this.dead = true;
    if (this.loader) this.loader.abort();
    this.loader = null;
    if (this.controller) this.controller.abort();
    this.controller = null;
    if (!this.settled) {
      this.state = "stopped";
      this.settle();
    }
    if (this.frame) cancelAnimationFrame(this.frame);
    this.resizer.disconnect();
    this.controls.dispose();
    this.setOutline(false);
    disposeMeshes([...this.chipGroup.children]);
    if (this.environment) this.environment.dispose(); // the "materials" look's room map
    this.renderer.dispose();
    this.renderer.forceContextLoss(); // free the context now: a page holds only a few
    this.root.remove();
  }
}

/** The chip view in `container`: `source` (anything loadChip reads, with `workerUrl` for a raw file) or `chip`
 * (ChipData or a pack's bytes), drawn with `stack` (Stack JSON, or null for guessed heights); `detail` is ChipData,
 * a pack's bytes, or a function that gives one (or a Promise of one), read on first use. A build that would show
 * more than `budget` triangles waits in "over-budget" for an area (showBox): the view frames the chip's outline,
 * and its message for the whole chip ends with `areaHint`, plain text that names the way to an area in the host
 * page (by default "Show a smaller area of the chip."). `look` is "distinct", the preview
 * (every layer and body unlit, each in a colour of its own, see distinctColors, with a fixed shade per face that no
 * light or exposure changes), or "materials" (the stack's colours and the catalogue's materials); both draw the
 * stack's bodies. setLook changes the look in place; the view's own switch (id od-look, "Colours" and "Materials",
 * top right) calls it, and `lookSwitch` false leaves the switch out. Its `ready` resolves with info() after the
 * first frame with the chip, or with ok false after a Stop or in "over-budget". */
export function mountChipView(container, options) {
  return new ChipView(container, options);
}
