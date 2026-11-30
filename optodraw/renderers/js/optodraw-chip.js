// <optodraw-chip>: a chip on a web page, one tag. It shows the chip of `src` (a chip pack, or a raw GDS or OASIS file)
// in 3D through chip3d.js (mountChipView), with a toolbar (3D or 2D, the look: Colours or Materials, Fit, "Detail
// here", "Whole chip", the height scale, the layers toggle), a layer panel (show, colour, solo; a guessed height for
// a layer the stack gives none)
// and a 2D view in GDS Lens. A page holds one live 3D view: every other element shows "Show in 3D", and a press on it
// moves the live view there. The DOM is made with createElement and styled through adoptedStyleSheets and the
// CSSOM, so the element runs under a Content Security Policy without 'unsafe-inline'. A page loads it with
// <script type="module" src="optodraw-chip.js"></script> from the folder that copy_viewer_files (chip_view.py) writes.
import { mountChipView } from "./chip3d.js";

const NARROW = 640; // px: below this width the layer panel is a drawer over the stage
const MAX_SCALE = 50;
const THEMES = ["light", "dark"];
const PACK = /\.odchip$/i; // a src whose path ends in .odchip is a chip pack; any other name is a raw GDS or OASIS file
const LAYER_KEY = /^\d+\/\d+$/; // "L/D" is a layer; any other component key is a stack body
const HEX = /^#[0-9a-f]{6}$/i;
const SAID_STATES = new Set(["over-budget", "error", "stopped"]); // the view's states whose message the status shows

// The editor's colours (app/static/css/app.css :root); in dark, the 3D page's dark world (chip3d.js THEMES)
const LIGHT = `--od-panel: #ffffff; --od-surface: #f6f8fb; --od-canvas: #f5f7fb; --od-text: #141b2d;
  --od-text-2: #586173; --od-text-3: #939cab; --od-line: #e6e9f0; --od-accent: #2f5cff; --od-accent-hover: #244ae0;
  --od-danger: #e23b50; --od-shadow: 0 16px 40px -8px rgba(16, 24, 40, 0.18), 0 4px 10px -4px rgba(16, 24, 40, 0.1);
  color-scheme: light;`;
const DARK = `--od-panel: #1b2027; --od-surface: #232a33; --od-canvas: #13171c; --od-text: #f3f6fa;
  --od-text-2: #aab6c4; --od-text-3: #8592a1; --od-line: #3a434f; --od-accent: #2f5cff; --od-accent-hover: #4a71ff;
  --od-danger: #ff5c70; --od-shadow: 0 16px 40px -8px rgba(0, 0, 0, 0.55); color-scheme: dark;`;
const CSS = `
:host {
  ${LIGHT}
  --od-font: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --od-mono: "SF Mono", ui-monospace, "JetBrains Mono", Menlo, Consolas, monospace;
  display: block; position: relative; height: 480px; box-sizing: border-box; overflow: hidden;
  border: 1px solid var(--od-line); border-radius: 11px; background: var(--od-panel); color: var(--od-text);
  font: 400 0.875rem/1.4 var(--od-font);
}
:host([theme="dark"]) { ${DARK} }
@media (prefers-color-scheme: dark) { :host(:not([theme="light"])) { ${DARK} } }
*, *::before, *::after { box-sizing: border-box; }
[hidden] { display: none !important; }
.frame { display: flex; flex-direction: column; height: 100%; }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 0.375rem; padding: 0.375rem 0.5rem;
  border-bottom: 1px solid var(--od-line); }
.spacer { flex: 1 1 0; }
button { font: 500 0.8125rem/1.25 var(--od-font); color: var(--od-text); background: var(--od-panel);
  border: 1px solid var(--od-line); border-radius: 6px; padding: 0.3125rem 0.75rem; white-space: nowrap;
  cursor: pointer; }
button:hover:not(:disabled) { background: var(--od-surface); }
button:disabled { color: var(--od-text-3); cursor: default; }
button[aria-pressed="true"], .primary { color: #ffffff; background: var(--od-accent); border-color: var(--od-accent); }
button[aria-pressed="true"]:hover:not(:disabled), .primary:hover:not(:disabled) { background: var(--od-accent-hover); }
:focus-visible { outline: 2px solid var(--od-accent); outline-offset: 2px; }
.switch { display: inline-flex; }
.switch button:first-child { border-radius: 6px 0 0 6px; }
.switch button:last-child { border-radius: 0 6px 6px 0; margin-left: -1px; }
.scale { display: inline-flex; align-items: center; gap: 0.375rem; color: var(--od-text-2); font-size: 0.8125rem; }
.scale input { width: 7rem; margin: 0; accent-color: var(--od-accent); }
.scale output { min-width: 2.25em; color: var(--od-text); font-variant-numeric: tabular-nums; }
.status { display: flex; align-items: center; gap: 0.5rem; margin: 0; padding: 0 0.75rem; font-size: 0.8125rem; }
.status:not(:empty) { padding: 0.375rem 0.75rem; border-bottom: 1px solid var(--od-line); }
.status:not(:empty)::before { content: ""; flex: none; width: 0.5rem; height: 0.5rem; border-radius: 50%;
  background: var(--od-accent); }
.status[data-state="error"]::before { background: var(--od-danger); }
.body { position: relative; display: flex; flex: 1 1 auto; min-height: 0; }
.stage { position: relative; flex: 1 1 auto; min-width: 0; background: var(--od-canvas); }
.view, gds-lens { position: absolute; inset: 0; }
.waiting { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 0.75rem; padding: 1rem; text-align: center; }
.file { margin: 0; color: var(--od-text-2); font: 0.8125rem/1.4 var(--od-mono); overflow-wrap: anywhere; }
.panel { display: none; flex: 0 0 auto; width: 17rem; max-width: 50%; overflow: auto; padding: 0.5rem;
  border-left: 1px solid var(--od-line); background: var(--od-panel); }
[data-panel-open] .panel { display: block; }
[data-narrow] .panel { position: absolute; top: 0; right: 0; bottom: 0; z-index: 3; width: min(18rem, 88%);
  max-width: none; box-shadow: var(--od-shadow); }
[data-narrow] .scale input { width: 5rem; }
.panel-head { display: flex; justify-content: flex-end; padding: 0 0.25rem 0.25rem; }
h3 { margin: 0.75rem 0.25rem 0.25rem; color: var(--od-text-2); font: 600 0.6875rem/1.3 var(--od-font);
  letter-spacing: 0.04em; text-transform: uppercase; }
ul { margin: 0; padding: 0; list-style: none; }
li { display: flex; align-items: center; gap: 0.5rem; padding: 0.25rem; border-radius: 6px; }
li:hover { background: var(--od-surface); }
.name { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
.key { flex: none; color: var(--od-text-2); font: 0.75rem/1.3 var(--od-mono); }
li button { padding: 0.1875rem 0.5rem; font-size: 0.75rem; }
input[type="checkbox"] { flex: none; width: 1rem; height: 1rem; margin: 0; accent-color: var(--od-accent); }
input[type="color"] { flex: none; width: 1.5rem; height: 1.5rem; padding: 0; border: 1px solid var(--od-line);
  border-radius: 4px; background: none; cursor: pointer; }
input[type="color"]::-webkit-color-swatch-wrapper { padding: 0; }
input[type="color"]::-webkit-color-swatch { border: none; border-radius: 3px; }
[data-mode="2d"] .only3d, [data-mode="3d"] .only2d { display: none !important; }
`;

let sheet = null; // one stylesheet for every element on the page
let live = null; // the element that holds the page's one live 3D view
const elements = new Set(); // the connected elements
let lensModule = null; // GDS Lens, imported on the first press of 2D on this page

function styleSheet() {
  if (!sheet) {
    sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS);
  }
  return sheet;
}

// an element `tag` with the attributes `attrs` (null and false left out, true as "") and the children
function make(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value !== null && value !== false) node.setAttribute(name, value === true ? "" : String(value));
  }
  node.append(...children);
  return node;
}

const URL_ATTRIBUTES = ["src", "detail", "gds", "stack"];
const NOT_STACK = "This file is not an optodraw stack JSON.";

// whether `url` reads as an address against the page's own
function parses(url) {
  try {
    new URL(url, document.baseURI);
    return true;
  } catch {
    return false;
  }
}

const pathOf = (url) => (parses(url) ? new URL(url, document.baseURI).pathname : "");
const fileName = (url) => pathOf(url).split("/").pop() || url;
// a parsed file in the Stack JSON's shape (chip_view.py stack_json): an object with a "layers" object, and "bodies"
// an array or absent
const isStack = (value) => Boolean(value) && typeof value === "object" && Boolean(value.layers)
  && typeof value.layers === "object" && !Array.isArray(value.layers)
  && (value.bodies === undefined || Array.isArray(value.bodies));
const covers = (area, [x0, y0, x1, y1]) => area[0] <= x0 && area[1] <= y0 && area[2] >= x1 && area[3] >= y1;
const labelOf = (key, name) => (name && name !== key ? `${name} (${key})` : key);
const escapeXml = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const messageOf = (err) => String((err && err.message) || err);

async function fetched(url) {
  const response = await fetch(url, { credentials: "same-origin" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response;
}

// The .lyp text that gives GDS Lens the 3D view's colours and the layers' names, as stack_to_lyp
// (optodraw/gds/lyp.py) writes it; null when no layer has a colour.
function lypText(colors, names) {
  const keys = Object.keys(colors).filter((key) => LAYER_KEY.test(key));
  if (!keys.length) return null;
  const rows = keys.map((key) => [
    " <properties>", `  <frame-color>${colors[key]}</frame-color>`, `  <fill-color>${colors[key]}</fill-color>`,
    "  <visible>true</visible>", `  <name>${escapeXml(names[key] || key)}</name>`, `  <source>${key}@1</source>`,
    " </properties>"].join("\n"));
  return `<?xml version="1.0" encoding="utf-8"?>\n<layer-properties>\n${rows.join("\n")}\n</layer-properties>\n`;
}

// The chip box [x0, y0, x1, y1] that GDS Lens's camera {zoom, panX, panY} shows on a canvas `width` x `height` CSS
// px: zoom is px per um and (panX, panY) the point at the canvas centre (gds-lens.js maps a canvas point to
// x = panX + (px - width / 2) / zoom, y = panY + (height / 2 - py) / zoom).
function cameraBox({ zoom, panX, panY }, width, height) {
  if (!(zoom > 0) || !width || !height) throw new Error("the 2D view shows no layout yet");
  const halfX = width / (2 * zoom), halfY = height / (2 * zoom);
  return [panX - halfX, panY - halfY, panX + halfX, panY + halfY];
}

// optodraw's GDS Lens host (gds-lens-host.js, a classic script): GDS Lens reads window.gdsLensHost when it loads and
// when a viewer mounts, so the host runs first; it starts the view with filled layers, as KLayout draws them, and
// reads no ?src= from the page's address. A page that set its own host keeps it.
function hostScript() {
  if (window.gdsLensHost) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = new URL("./gds-lens-host.js", import.meta.url).href;
    script.addEventListener("load", () => resolve());
    script.addEventListener("error", () => reject(new Error("could not load gds-lens-host.js")));
    document.head.append(script);
  });
}

function loadLens() {
  if (!lensModule) {
    lensModule = hostScript().then(() => import("./gds-lens.js"));
    lensModule.catch(() => { lensModule = null; }); // a failed load is tried again on the next press
  }
  return lensModule;
}

export class OptodrawChip extends HTMLElement {
  static get observedAttributes() {
    return ["src", "detail", "gds", "stack", "budget", "theme", "height-scale", "look"];
  }

  constructor() {
    super();
    this.view = null; // the live ChipView, or null
    this.settled = Promise.resolve(); // resolves when the view is idle after the last control action; never rejects
    this.mounted = null; // the last mount's promise: it resolves when that view is ready and its rows are built
    this.stack = null; // the Stack JSON of the stack attribute, or null: guessed heights
    this.stackReady = Promise.resolve(false); // true once the stack is in (or none is asked for)
    this.failed = false; // the stack did not load: no view starts until a reload
    this.detailBytes = null; // the detail pack's fetch, shared by the views of one load
    this.mode = "3d";
    this.lens = null; // the <gds-lens> of the 2D view, made on the first press of 2D
    this.lensReady = null;
    this.lensLoaded = false;
    this.colors = {}; // per component key, from the last rows: the swatches, and the 2D view's .lyp
    this.names = {};
    this.picked = new Map(); // key -> css: the colours the user picked for this chip, kept when the view is remade
    this.guesses = new Set(); // the keys the user gave a guessed height, kept when the view is remade
    this.invalid = null; // the URL attribute that does not read as an address, or null
    this.loads = 0; // the count of reloads: a fetch or an import of an older one starts nothing
    this.connected = false;
    this.narrow = null;
    this.panelOpen = true;
    this.attachShadow({ mode: "open" }).adoptedStyleSheets = [styleSheet()];
    this.makeDom();
    this.scheme = matchMedia("(prefers-color-scheme: dark)");
    this.onScheme = () => { if (!THEMES.includes(this.getAttribute("theme"))) this.remount(); };
    this.resizer = new ResizeObserver(([entry]) => this.layout(entry.contentRect.width));
  }

  makeDom() {
    const button = (part, text, attrs = {}) => make("button", { type: "button", part, ...attrs }, text);
    const c = (this.controls = {
      mode3d: button("mode-3d", "3D", { "aria-pressed": "true", title: "Show the chip in 3D" }),
      mode2d: button("mode-2d", "2D", { "aria-pressed": "false" }),
      lookDistinct: button("look-distinct", "Colours", { "aria-pressed": "true",
                                                         title: "Every layer and body in a colour of its own" }),
      lookMaterials: button("look-materials", "Materials", { "aria-pressed": "false",
                                                             title: "The stack's colours and materials, lit" }),
      fit: button("fit", "Fit", { class: "only3d", title: "Frame the chip, or the area shown" }),
      detail: button("detail-here", "Detail here", { class: "only3d", title: "Show the area in view in full detail" }),
      whole: button("whole-chip", "Whole chip", { class: "only3d", title: "Show the whole chip again" }),
      area: button("area-3d", "3D of this area", { class: "only2d", title: "Show the area of the 2D view in 3D" }),
      layers: button("layers-toggle", "Layers", { class: "only3d", "aria-controls": "od-panel",
                                                  "aria-expanded": "true" }),
      showAll: button("show-all", "Show all", { title: "End solo and show every layer and body" }),
      show3d: button("show-3d", "Show in 3D", { class: "primary", "aria-describedby": "od-file" }),
    });
    this.slider = make("input", { type: "range", part: "height-scale", min: 1, max: MAX_SCALE, step: 1, value: 1,
                                  "aria-label": "Height scale" });
    this.scaleText = make("output", { part: "height-value" }, "1×");
    this.status = make("p", { part: "status", class: "status", role: "status" });
    this.holder = make("div", { part: "view", class: "view" });
    this.fileText = make("p", { class: "file", id: "od-file" });
    this.waiting = make("div", { part: "waiting", class: "waiting", hidden: true }, this.fileText, c.show3d);
    this.stage = make("div", { part: "stage", class: "stage" }, this.holder, this.waiting);
    this.groups = {};
    const group = (name, part, title) => {
      const list = make("ul", { "aria-labelledby": `od-${part}` });
      this.groups[name] = { section: make("section", { part, hidden: true }, make("h3", { id: `od-${part}` }, title),
                                          list), list };
      return this.groups[name].section;
    };
    this.panel = make("aside", { part: "panel", class: "panel only3d", id: "od-panel", "aria-label": "Layers" },
                      make("div", { class: "panel-head" }, c.showAll), group("layers", "group-layers", "Layers"),
                      group("stack", "group-stack", "Stack"),
                      group("noHeight", "group-no-height", "No height in this stack"));
    const scale = make("span", { class: "scale only3d" }, make("span", { "aria-hidden": "true" }, "Height"),
                       this.slider, this.scaleText);
    const toolbar = make("div", { part: "toolbar", class: "toolbar" },
                         make("div", { class: "switch", role: "group", "aria-label": "Mode" }, c.mode3d, c.mode2d),
                         make("div", { part: "look", class: "switch only3d", role: "group", "aria-label": "View" },
                              c.lookDistinct, c.lookMaterials),
                         c.fit, c.detail, c.whole, c.area, scale, make("span", { class: "spacer" }), c.layers);
    this.frame = make("div", { class: "frame", "data-mode": "3d", "data-panel-open": true }, toolbar, this.status,
                      make("div", { class: "body" }, this.stage, this.panel));
    this.shadowRoot.append(this.frame);

    c.mode3d.addEventListener("click", () => this.show3d());
    c.mode2d.addEventListener("click", () => this.track(this.show2d()));
    c.lookDistinct.addEventListener("click", () => this.setAttribute("look", "distinct"));
    c.lookMaterials.addEventListener("click", () => this.setAttribute("look", "materials"));
    c.fit.addEventListener("click", () => {
      this.view.fit();
      this.updateControls();
    });
    c.detail.addEventListener("click", () => this.detailHere());
    c.whole.addEventListener("click", () => this.track(this.view.showBox(null)));
    c.area.addEventListener("click", () => this.track(this.areaIn3d()));
    c.layers.addEventListener("click", () => this.setPanel(!this.panelOpen));
    c.showAll.addEventListener("click", () => this.showAll());
    c.show3d.addEventListener("click", () => this.track(this.takeLive().then((view) => {
      if (view) c.mode3d.focus(); // the pressed button is gone: focus goes to the 3D button over the new view
      return view && this.mounted;
    })));
    this.slider.addEventListener("input", () => this.setAttribute("height-scale", this.slider.value));
    this.panel.addEventListener("keydown", (event) => { // Escape closes the drawer
      if (event.key !== "Escape" || !this.narrow || !this.panelOpen) return;
      this.setPanel(false);
      c.layers.focus();
    });
    // the camera moved: "Detail here" follows the area in view
    for (const type of ["pointerup", "wheel", "keyup"]) {
      this.stage.addEventListener(type, () => this.updateControls(), { passive: true });
    }
  }

  connectedCallback() {
    this.connected = true;
    elements.add(this);
    this.scheme.addEventListener("change", this.onScheme);
    this.resizer.observe(this);
    this.applyScale();
    this.reload();
  }

  disconnectedCallback() {
    this.connected = false;
    elements.delete(this);
    this.scheme.removeEventListener("change", this.onScheme);
    this.resizer.disconnect();
    this.loads++;
    this.release();
    this.dropLens();
  }

  attributeChangedCallback(name, old, value) {
    if (!this.connected || old === value) return;
    if (name === "height-scale") this.applyScale();
    else if (name === "look") this.applyLook();
    else if (name === "theme" || name === "budget") this.remount();
    else this.reload(); // src, detail, gds, stack
  }

  // ---- the attributes ----

  theme() {
    const own = this.getAttribute("theme");
    return THEMES.includes(own) ? own : this.scheme.matches ? "dark" : "light";
  }

  look() {
    return this.getAttribute("look") === "materials" ? "materials" : "distinct";
  }

  budget() {
    const value = Number(this.getAttribute("budget"));
    return value > 0 ? value : undefined; // undefined: the view's own default
  }

  heightScale() {
    const value = Math.round(Number(this.getAttribute("height-scale")));
    return Number.isFinite(value) ? Math.min(MAX_SCALE, Math.max(1, value)) : 1;
  }

  // the raw GDS or OASIS file for 2D: the gds attribute, or src when it names no chip pack
  rawFile() {
    if (this.invalid) return null;
    const gds = this.getAttribute("gds"), src = this.getAttribute("src");
    return gds || (src && !PACK.test(pathOf(src)) ? src : null);
  }

  // the view's detail source: the detail pack's bytes, fetched once per load on the view's first use
  detailSource() {
    const url = this.getAttribute("detail");
    return url ? () => (this.detailBytes ??= fetched(url).then((response) => response.arrayBuffer())) : null;
  }

  applyScale() {
    const scale = this.heightScale();
    this.slider.value = String(scale);
    this.scaleText.textContent = `${scale}×`;
    if (this.view && !this.view.dead) this.view.setZScale(scale);
  }

  // the look attribute changed: the live view takes it in place (its "look" event redraws the swatches); a view
  // mounted later takes it from the attribute; the view's own look, copied in by its "look" event, needs no call
  applyLook() {
    const view = this.view;
    if (view && !view.dead && view.look !== this.look()) this.track(view.setLook(this.look()));
    this.updateControls();
  }

  // ---- the live view ----

  // a new chip, detail pack, stack or raw file: the views are dropped and the element starts again
  reload() {
    const load = ++this.loads;
    this.release();
    this.dropLens();
    this.mode = "3d";
    this.stack = null;
    this.failed = false;
    this.detailBytes = null;
    this.picked = new Map();
    this.guesses = new Set();
    this.invalid = URL_ATTRIBUTES.find((name) => this.hasAttribute(name) && !parses(this.getAttribute(name))) || null;
    if (this.invalid) {
      this.failed = true; // no view and no "Show in 3D"
      this.say(`This address is not valid: ${this.invalid}`, "error");
      this.render();
      this.stackReady = Promise.resolve(false);
      this.track(null);
      return;
    }
    const src = this.hasAttribute("src");
    this.say(src ? "" : "No chip: give the src attribute a chip pack or a GDS file");
    if (src && (!live || live === this)) live = this; // the first connected element with a source is live
    this.render();
    this.stackReady = this.fetchStack(load);
    this.track(this.stackReady.then((ok) => {
      if (!ok || load !== this.loads || live !== this || this.view) return null;
      this.mounted = this.mount();
      return this.mounted;
    }));
  }

  // the Stack JSON of the stack attribute into this.stack; false when the fetch failed or the file is no Stack JSON
  // (the status says which), or when a newer reload came first
  async fetchStack(load) {
    const url = this.getAttribute("stack");
    if (!url) return true;
    let stack = null, problem = null;
    try {
      const response = await fetched(url);
      stack = await response.json().catch(() => null); // a file that is no JSON is no Stack JSON either
      if (!isStack(stack)) problem = NOT_STACK;
    } catch (err) {
      problem = `Could not load the stack ${fileName(url)}: ${messageOf(err)}`;
    }
    if (load !== this.loads) return false;
    if (problem) {
      this.failed = true;
      if (live === this) live = null;
      this.say(problem, "error");
      this.render();
      return false;
    }
    this.stack = stack;
    return true;
  }

  // the view in the stage, from the loaded `chip` (a rebuild) or from the src attribute; the promise resolves
  // when the view is ready and the rows are built
  mount(chip = null) {
    live = this;
    this.clearPanel();
    const view = mountChipView(this.holder, {
      ...(chip ? { chip } : { source: this.getAttribute("src") }),
      detail: this.detailSource(), stack: this.stack, theme: this.theme(), look: this.look(), budget: this.budget(),
      lookSwitch: false, // the toolbar holds the switch
      // a chip over the budget: the ways to an area that this element has (2D needs the raw file)
      areaHint: this.rawFile() ? "Zoom in and press Detail here, or use 2D and 3D of this area."
        : "Zoom in and press Detail here.",
    });
    this.view = view;
    if (!view.dead) view.setZScale(this.heightScale()); // a view whose WebGL start failed has no scene
    view.addEventListener("state", ({ detail }) => this.onState(view, detail));
    view.addEventListener("progress", ({ detail }) => { if (this.view === view) this.emit("progress", detail); });
    view.addEventListener("look", () => { // from any caller: the swatches show the look's colours
      if (this.view !== view) return;
      // a page's own view.setLook too: else a press on the button the stale attribute names would change nothing
      if (this.look() !== view.look) this.setAttribute("look", view.look);
      this.renderPanel();
      this.updateControls();
    });
    this.onState(view, { state: view.state, message: view.status.textContent }); // what the constructor said
    this.render();
    return view.ready.then(() => {
      if (this.view !== view) return;
      this.renderPanel();
      this.updateControls();
      this.emit("ready", view.info());
    }, (err) => { if (this.view === view) this.say(messageOf(err), "error"); });
  }

  // theme or budget changed: the live view is made again from the chip it loaded, with no new fetch, and the user's
  // state comes back: the look, hidden layers and bodies, solo, the area and its detail, guessed heights and picked
  // colours (the mount sets the height scale)
  remount() {
    const old = this.view;
    if (!old) return;
    const chip = old.chip; // null while it still loads: the new view loads the file again, and nothing is kept
    const kept = chip && { keys: [...old.keys, ...old.stack.bodies.map((body) => body.key)], look: old.look,
                           hidden: new Set(old.hidden), solo: old.solo, box: old.box, detail: old.info().detail };
    old.dispose();
    this.view = null;
    this.mounted = this.mount(chip);
    this.track(Promise.all([this.mounted, kept && this.restore(kept)]));
  }

  // The kept state on the new view, through its own controls: they act on a view that loads or builds, and
  // the rows built at "ready" show it. Resolves when the view is idle again.
  restore({ keys, look, hidden, solo, box, detail }) {
    const view = this.view;
    if (view.dead) return null;
    let job = view.look === look ? null : view.setLook(look); // a page's own setLook call outlives the remount too
    for (const key of this.guesses) job = view.guess(key);
    for (const key of keys) if (view.hidden.has(key) !== hidden.has(key)) job = view.setHidden(key, hidden.has(key));
    if (solo !== null) job = view.setSolo(solo);
    for (const [key, css] of this.picked) view.setColor(key, css);
    if (box) job = view.showBox(box, { detail });
    return job;
  }

  // this element takes the page's live view, after its current stack is in (a stack attribute changed during the
  // wait is waited for too); the view, or null when the stack failed
  async takeLive() {
    let load, ok;
    do {
      load = this.loads;
      ok = await this.stackReady;
    } while (load !== this.loads);
    if (!ok || !this.connected) return null;
    if (!this.view) {
      if (live && live !== this) live.release();
      this.mode = "3d";
      this.mounted = this.mount();
    }
    return this.view;
  }

  // the view is given up: dispose() frees its renderer, its worker and its WebGL context
  release() {
    if (this.view) this.view.dispose();
    this.view = null;
    if (live === this) live = null;
    this.clearPanel();
    this.render();
  }

  waits() { // the stage shows "Show in 3D"
    return this.connected && this.mode === "3d" && !this.view && !this.failed && this.hasAttribute("src")
      && live !== this;
  }

  onState(view, { state, message }) {
    if (this.view !== view) return;
    const empty = state === "ready" && !view.keys.length; // the view's "This file holds no shapes."
    this.say(SAID_STATES.has(state) || empty ? message : "", state);
    this.emit("statechange", { state, message });
    // after the view's own step: it sends "ready" before it frames the camera, which "Detail here" reads
    queueMicrotask(() => this.updateControls());
  }

  // ---- the controls ----

  detailHere() {
    const area = this.view.groundArea();
    if (!area) return;
    if (this.hasAttribute("detail") && !this.detailBytes) this.say("Loading the detail pack");
    this.track(this.view.showBox(area));
  }

  show3d() {
    if (this.mode === "3d") return;
    this.mode = "3d";
    this.render();
    if (!this.view && this.hasAttribute("src")) this.track(this.takeLive().then((view) => view && this.mounted));
  }

  // 2D: GDS Lens, made on the first press, with the 3D view's colours; the 3D view is kept unless another element
  // waits for the live view
  async show2d() {
    const raw = this.rawFile();
    if (!raw || (this.mode === "2d" && this.lensReady)) return; // a press in 2D after a failed load tries again
    this.mode = "2d";
    if (this.view && [...elements].some((other) => other !== this && other.waits())) this.release();
    this.render();
    if (!this.lensReady) {
      const made = (this.lensReady = this.makeLens(raw));
      made.catch(() => { if (this.lensReady === made) this.dropLens(); }); // the next press of 2D tries again
    }
    const lens = await this.lensReady;
    const lyp = lypText(this.colors, this.names);
    if (lens && lens === this.lens && lyp) await lens.setLyp("optodraw.lyp", lyp);
  }

  // GDS Lens in the stage with the raw file loaded; null when a reload came first
  async makeLens(raw) {
    const load = this.loads;
    await loadLens();
    if (load !== this.loads) return null;
    const lens = (this.lens = make("gds-lens", { part: "lens" }));
    this.stage.append(lens);
    this.render();
    try {
      await lens.load(raw);
    } catch (err) {
      if (lens === this.lens) throw err;
      return null;
    }
    this.lensLoaded = lens === this.lens;
    this.updateControls();
    return lens;
  }

  dropLens() {
    if (this.lens) {
      this.lens.remove(); // GDS Lens parks its viewer here; destroy() then frees it
      this.lens.destroy().catch(() => {});
    }
    this.lens = null;
    this.lensReady = null;
    this.lensLoaded = false;
  }

  // "3D of this area": the area the 2D view shows, as a box in 3D
  async areaIn3d() {
    const lens = this.lens;
    const camera = await lens.getCamera();
    const canvas = (lens.shadowRoot && lens.shadowRoot.getElementById("glCanvas")) || lens;
    const box = cameraBox(camera, canvas.clientWidth, canvas.clientHeight);
    this.mode = "3d";
    this.render();
    const view = this.view || (await this.takeLive());
    if (view) await view.showBox(box);
  }

  showAll() {
    const view = this.view;
    let job = view.setSolo(null);
    for (const key of [...view.hidden]) job = view.setHidden(key, false);
    this.markRows();
    this.track(job);
  }

  solo(key) {
    const view = this.view;
    this.track(view.setSolo(view.solo === key ? null : key));
    this.markRows();
  }

  setPanel(open) {
    this.panelOpen = open;
    this.frame.toggleAttribute("data-panel-open", open);
    this.controls.layers.setAttribute("aria-expanded", String(open));
  }

  // wide, the panel opens beside the stage; narrow, it is a drawer that starts closed
  layout(width) {
    const narrow = width < NARROW;
    if (narrow === this.narrow) return;
    this.narrow = narrow;
    this.frame.toggleAttribute("data-narrow", narrow);
    this.setPanel(!narrow);
  }

  // ---- what the element shows ----

  render() {
    this.frame.dataset.mode = this.mode;
    this.holder.hidden = this.mode !== "3d" || !this.view;
    this.waiting.hidden = !this.waits();
    this.fileText.textContent = this.hasAttribute("src") ? fileName(this.getAttribute("src")) : "";
    if (this.lens) this.lens.hidden = this.mode !== "2d";
    this.updateControls();
  }

  updateControls() {
    const view = this.view, c = this.controls, raw = this.rawFile();
    c.mode3d.setAttribute("aria-pressed", String(this.mode === "3d"));
    c.mode2d.setAttribute("aria-pressed", String(this.mode === "2d"));
    c.mode2d.disabled = !raw;
    c.mode2d.title = raw ? "Show the layout in 2D" : "2D needs the GDS or OASIS file: give it in the gds attribute";
    const look = view && !view.dead ? view.look : this.look();
    c.lookDistinct.setAttribute("aria-pressed", String(look === "distinct"));
    c.lookMaterials.setAttribute("aria-pressed", String(look === "materials"));
    const area = view ? view.groundArea() : null;
    c.fit.disabled = !view;
    // over the budget, a press asks for the area in view even when it is the whole chip: the view then says to zoom
    // in more
    c.detail.disabled = !area || (covers(area, view.chip.bbox) && view.state !== "over-budget");
    c.whole.disabled = !(view && view.box);
    c.area.disabled = !this.lensLoaded || !this.hasAttribute("src");
    c.layers.disabled = !view;
    c.showAll.disabled = !view;
  }

  say(text, state = "") {
    this.status.textContent = text;
    this.status.dataset.state = state;
  }

  emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
  }

  track(promise) {
    this.settled = Promise.resolve(promise).then(() => {}, (err) => this.say(messageOf(err), "error"));
  }

  // ---- the layer panel ----

  // the rows from the view's stack and info(): every chip layer with a height, the stack's bodies, and the layers
  // with no height in this stack
  renderPanel() {
    const view = this.view;
    if (!view || !view.stack) return;
    const { colors, noHeight } = view.info();
    // a component that is not drawn (hidden, or over the budget) has no colour in info(): the stack's is the one
    const own = (spec) => (spec && HEX.test(spec.color) ? spec.color.toLowerCase() : "#000000");
    const nameOf = (key) => (view.stack.layers[key] && view.stack.layers[key].name) || key;
    const layers = view.keys.filter((key) => !noHeight.includes(key));
    const bodies = view.stack.bodies;
    this.names = {};
    this.colors = {};
    for (const key of layers) {
      this.names[key] = nameOf(key);
      this.colors[key] = colors[key] || own(view.stack.layers[key]);
    }
    for (const body of bodies) {
      this.names[body.key] = body.name || body.key;
      this.colors[body.key] = colors[body.key] || own(body);
    }
    this.fillGroup("layers", layers.map((key) => this.componentRow(key)));
    // a body's key says nothing more than its name; what a reader needs is whether the stack file gave its heights
    const note = (body) => (body.source === "derived" ? "derived" : "");
    this.fillGroup("stack", bodies.map((body) => this.componentRow(body.key, note(body))));
    this.fillGroup("noHeight", noHeight.map((key) => this.guessRow(key, nameOf(key))));
  }

  clearPanel() {
    for (const name of Object.keys(this.groups)) this.fillGroup(name, []);
  }

  fillGroup(name, rows) {
    const { section, list } = this.groups[name];
    list.replaceChildren(...rows);
    section.hidden = !rows.length;
  }

  // a layer or a body: shown or hidden, its colour, its name and key, and Solo
  componentRow(key, note = null) {
    const view = this.view, name = this.names[key], label = labelOf(key, name);
    const show = make("input", { type: "checkbox", part: "show", "aria-label": `Show ${label}` });
    show.checked = !view.hidden.has(key);
    show.addEventListener("change", () => this.track(this.view.setHidden(key, !show.checked)));
    const color = make("input", { type: "color", part: "color", "aria-label": `Colour of ${label}` });
    color.value = this.colors[key];
    color.addEventListener("input", () => {
      this.colors[key] = color.value;
      this.picked.set(key, color.value);
      this.view.setColor(key, color.value);
    });
    const solo = make("button", { type: "button", part: "solo", "aria-label": `Solo ${label}`,
                                  "aria-pressed": String(view.solo === key) }, "Solo");
    solo.addEventListener("click", () => this.solo(key));
    const text = note === null ? this.rowText(key, name) : this.bodyText(name, note);
    return make("li", { part: "row", "data-key": key }, show, color, ...text, solo);
  }

  guessRow(key, name) {
    const guess = make("button", { type: "button", part: "guess",
                                   "aria-label": `Guess height of ${labelOf(key, name)}` }, "Guess height");
    guess.addEventListener("click", () => {
      const view = this.view;
      this.guesses.add(key);
      this.track(view.guess(key).then(() => {
        if (this.view !== view) return;
        this.renderPanel();
        // the pressed button went with the old rows: focus the row of this key, now a layer with a height
        const row = [...this.panel.querySelectorAll('[part~="row"]')].find((node) => node.dataset.key === key);
        const control = row && (row.querySelector('[part~="show"]') || row.querySelector('[part~="guess"]'));
        if (control) control.focus();
      }));
    });
    return make("li", { part: "row", "data-key": key }, ...this.rowText(key, name), guess);
  }

  bodyText(name, note) { // a body: its name, and "derived" when the stack file did not give its heights
    const spans = [make("span", { class: "name" }, name)];
    const why = "The stack file gives no oxide heights: these come from its layers.";
    if (note) spans.push(make("span", { class: "key", title: why }, note));
    return spans;
  }

  rowText(key, name) { // the name, then the key; a name that is the key, once
    if (!name || name === key) return [make("span", { class: "name" }, key)];
    return [make("span", { class: "name" }, name), make("span", { class: "key" }, key)];
  }

  // the checkboxes and the Solo buttons as the view has them
  markRows() {
    for (const row of this.panel.querySelectorAll('[part~="row"]')) {
      const key = row.dataset.key;
      const show = row.querySelector('[part~="show"]'), solo = row.querySelector('[part~="solo"]');
      if (show) show.checked = !this.view.hidden.has(key);
      if (solo) solo.setAttribute("aria-pressed", String(this.view.solo === key));
    }
  }
}

if (!customElements.get("optodraw-chip")) customElements.define("optodraw-chip", OptodrawChip);
