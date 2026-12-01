// Component palette: a searchable grid of component preview thumbnails.
// Previews are rendered server-side (/api/preview/<name>) and lazy-loaded as
// cards scroll into view, so opening the palette stays fast.

import { api } from "./api.js";

// Display names come from the catalog, which can carry imported or renamed
// parts; escape before any innerHTML use.
const esc = (s) =>
  String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Server previews render into the scene's fixed frame, so a 4-unit photodiode
// arrives as a dot — and preset scenes carry faint full-frame grids that would
// defeat a plain getBBox. Union only visible-enough shapes (client rects handle
// every nested transform), then refit the viewBox to that content.
export function fitSvgToContent(container, padFrac = 0.1, minOpacity = 0.25) {
  const svg = container.querySelector("svg");
  if (!svg) return;
  try {
    const svgRect = svg.getBoundingClientRect();
    if (!svgRect.width || !svgRect.height) return; // hidden — keep the server framing
    let u = null;
    for (const el of svg.querySelectorAll("path,rect,circle,ellipse,line,polyline,polygon,text")) {
      let o = 1;
      for (let n = el; n && n !== svg; n = n.parentNode) {
        const v = parseFloat(n.getAttribute?.("opacity"));
        if (!isNaN(v)) o *= v;
      }
      if (o < minOpacity) continue; // faint scene furniture (grids) isn't content
      const r = el.getBoundingClientRect();
      if (!r || (r.width === 0 && r.height === 0)) continue;
      u = u
        ? { left: Math.min(u.left, r.left), top: Math.min(u.top, r.top), right: Math.max(u.right, r.right), bottom: Math.max(u.bottom, r.bottom) }
        : { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
    }
    if (!u || u.right - u.left <= 0 || u.bottom - u.top <= 0) return;
    // map the client-space union back into viewBox units; the svg letterboxes
    // its viewBox inside the element box (preserveAspectRatio "meet"), so use
    // the uniform scale + centering offsets, not per-axis ratios
    const vb = svg.viewBox.baseVal;
    if (!vb || !vb.width || !vb.height) return;
    const s = Math.min(svgRect.width / vb.width, svgRect.height / vb.height);
    if (!s || !isFinite(s)) return;
    const ox = (svgRect.width - vb.width * s) / 2, oy = (svgRect.height - vb.height * s) / 2;
    const x = vb.x + (u.left - svgRect.left - ox) / s;
    const y = vb.y + (u.top - svgRect.top - oy) / s;
    const w = (u.right - u.left) / s, h = (u.bottom - u.top) / s;
    const pad = Math.max(w, h) * padFrac + 0.5;
    svg.setAttribute("viewBox", `${x - pad} ${y - pad} ${w + 2 * pad} ${h + 2 * pad}`);
    svg.removeAttribute("width");
    svg.removeAttribute("height");
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    svg.style.width = "100%";
    svg.style.height = "100%";
  } catch (_) { /* detached or unrenderable svg — keep the server framing */ }
}

// "AmplifiedPhotodetector" → "Amplified Photodetector"; acronyms (MZI, PMT) survive.
export function humanizeName(name) {
  return String(name)
    .replace(/_/g, " ")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2");
}

// Light paths (Beam / Route) aren't placed from the palette — they're drawn with
// the Route tool or the Links panel. Models (GDSModel / CustomModel) are created
// by the import flows (toolbar / ⌘K), not dropped bare from a palette card.
export const HIDDEN_CATEGORIES = new Set(["light_paths", "routing", "models"]);

const CATEGORY_TITLES = { my_parts: "My parts", on_chip: "on-chip" };
// The parts menu: sections in this order, and inside each the groups in the order the server lists them.
const SECTION_ORDER = ["My parts", "Free-space optics", "On-chip photonics", "Electronics", "Annotations"];
const GROUP_ORDER = {
  "Free-space optics": ["Sources", "Lenses & objectives", "Mirrors", "Beamsplitters", "Polarization", "Filters & apertures",
    "Prisms, gratings & modulators", "Fiber", "Detectors & cameras", "Cage system", "Mounts & hardware",
    "Tables & breadboards", "Samples & cryostats", "Other free-space parts"],
  "On-chip photonics": ["Waveguides", "Couplers & I/O", "Splitters & multiplexers", "Resonators & interferometers",
    "Modulators & phase shifters", "Lasers, sources & amplifiers", "Detectors & receivers", "Electronics on chip",
    "Substrate", "Other on-chip parts"],
  "Electronics": ["Circuit parts", "RF parts", "Receivers & transmitters", "Chips & boards", "Pads, probes & packaging",
    "Control", "Instruments", "Other electronics"],
};
const groupRank = (section, group) => {
  const order = GROUP_ORDER[section] || [];
  const i = order.indexOf(group);
  return i === -1 ? order.length : i;
};
// GUI-pointless entries: Grid duplicates the canvas grid toggle.
export const HIDDEN_COMPONENTS = new Set(["Grid"]);

// The Figure group: one entry per inset kind the editor makes with no code. `accept` asks for a file first; `of` names
// the kinds of the selected inset it is made from. A plot stays in Python: a plot is code and data.
export const FIGURE_ENTRIES = [
  { label: "Text", kind: "Text", icon: "i-doc" },
  { label: "Equation", kind: "Equation", icon: "i-sparkles" },
  { label: "Picture", kind: "Image", icon: "i-image", accept: ".png,.jpg,.jpeg,.tif,.tiff" },
  { label: "SVG file", kind: "SvgFile", icon: "i-image", accept: ".svg" },
  { label: "PDF file", kind: "PdfFile", icon: "i-doc", accept: ".pdf" },
  { label: "Scene inset", kind: "SceneView", icon: "i-layers" },
  { label: "Copy of this scene", kind: "SceneView", icon: "i-duplicate", copy: true },
  { label: "Timing", kind: "Timing", icon: "i-wave" },
  { label: "GDS view", kind: "GdsView", icon: "i-chip", accept: ".gds" },
  { label: "Section", kind: "SectionView", icon: "i-flip-v", of: ["GdsView"] },
  { label: "3D view", kind: "View3D", icon: "i-cube", of: ["GdsView", "SceneView"] },
];

// The inset sources that take a height as well as a width; the others keep their own shape.
export const FREE_SHAPES = new Set(["EmptyBox", "Plot"]);

// `onItem(row)`: a click on a row of the Inventory group, the lab's item list (GET /api/inventory).
export function createPalette({ listEl, searchEl, onAdd, onFigure, onItem }) {
  let catalog = {};
  let view = "2d";
  const previewCache = new Map();
  const collapsed = new Set(); // collapsed category names (persists across renders)
  // The last answer of the item list, null before the first. With no list set it says so, and the palette shows
  // nothing more and asks nothing more.
  let items = null;
  let itemsAsked = 0;          // a later answer wins over a slower earlier one
  let itemsTimer = null;

  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        loadPreview(entry.target);
      }
    },
    { root: listEl, rootMargin: "120px" },
  );

  async function loadPreview(card) {
    const name = card.dataset.name;
    const thumb = card.querySelector(".pi-thumb");
    if (!thumb || thumb.dataset.loaded) return;
    thumb.dataset.loaded = "1";
    try {
      const hash = card.dataset.definitionHash;
      const cacheKey = `${view}:${name}:${hash || ""}`;
      let svg = previewCache.get(cacheKey);
      if (!svg) { svg = (await api.preview(name, view, hash)).svg; previewCache.set(cacheKey, svg); }
      thumb.innerHTML = svg;
      fitSvgToContent(thumb);
    } catch (_) {
      thumb.textContent = "—";
    }
  }

  function render(filter = "") {
    const term = filter.trim().toLowerCase();
    const groups = {};
    for (const [name, info] of Object.entries(catalog)) {
      if (HIDDEN_COMPONENTS.has(name)) continue;
      const cat = info.category || "other";
      if (HIDDEN_CATEGORIES.has(cat)) continue; // light paths are drawn, not placed
      const hay = `${name} ${info.display_name || ""} ${info.description || ""}`.toLowerCase();
      if (term && !hay.includes(term)) continue;
      (groups[cat] ||= []).push([name, info]);
    }

    observer.disconnect();
    listEl.innerHTML = "";

    // A group title that folds its cards; collapse state is always honored, including while searching.
    const groupTitle = (cat, text, count, hidden = false, kind = "palette-group-title") => {
      const isCollapsed = collapsed.has(cat);
      const title = document.createElement("div");
      title.className = kind + (isCollapsed ? " collapsed" : "") + (hidden ? " is-hidden" : "");
      title.tabIndex = 0;
      title.setAttribute("role", "button");
      title.setAttribute("aria-expanded", String(!isCollapsed));
      title.innerHTML =
        `<svg class="ic ic-sm pg-caret"><use href="#i-caret"/></svg>` +
        `<span>${esc(text)}</span><span class="pg-count">${count}</span>`;
      const toggleCategory = () => {
        if (collapsed.has(cat)) collapsed.delete(cat); else collapsed.add(cat);
        render(searchEl.value || "");
      };
      title.addEventListener("click", toggleCategory);
      title.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleCategory(); }
      });
      listEl.appendChild(title);
      return isCollapsed;
    };
    // A section header: a bigger title that folds every group in it. While searching, sections stay open.
    const sectionTitle = (key, text, count) => groupTitle(key, text, count, false, "palette-section-title") && !term;
    const addCard = (shown, tip, thumb, add, isCollapsed) => {
      const card = document.createElement("div");
      card.className = "palette-item" + (isCollapsed ? " is-hidden" : "");
      card.tabIndex = isCollapsed ? -1 : 0;
      card.setAttribute("role", "button");
      card.setAttribute("aria-label", "Add " + shown);
      card.title = tip;
      card.innerHTML = `<div class="pi-thumb">${thumb}</div><div class="pi-name">${esc(shown)}</div>`;
      card.addEventListener("click", add);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); add(); }
      });
      listEl.appendChild(card);
      return card;
    };

    // The item list, above every other group: a row for each item the server's search found. The head gives the
    // list's error (the last good items stay below it), its warnings and Refresh.
    if (items?.configured) {
      const rows = items.items || [];
      const total = items.total ?? rows.length;
      if (!sectionTitle("section:Inventory", "Inventory", total)) {
        const group = document.createElement("div");
        group.className = "inv-group";
        const head = document.createElement("div");
        head.className = "inv-head";
        if (items.error) {
          const error = document.createElement("span");
          error.className = "inv-error";
          error.textContent = items.error;
          head.appendChild(error);
        }
        const warnings = items.warnings || [];
        if (warnings.length) {
          const note = document.createElement("span");
          note.textContent = warnings.length === 1 ? "1 warning" : `${warnings.length} warnings`;
          note.title = warnings.join("\n");
          head.appendChild(note);
        }
        const refresh = document.createElement("button");
        refresh.type = "button";
        refresh.className = "tb-btn tb-text";
        refresh.textContent = "Refresh";
        refresh.title = "Read the item list again";
        refresh.addEventListener("click", refreshItems);
        head.appendChild(refresh);
        group.appendChild(head);
        for (const row of rows) group.appendChild(itemRow(row));
        if (total > rows.length) {
          const more = document.createElement("div");
          more.className = "inv-more";
          more.textContent = `${total - rows.length} more: type to search`;
          group.appendChild(more);
        }
        listEl.appendChild(group);
      }
    }

    const figures = FIGURE_ENTRIES.filter((f) => !term || `${f.label} figure inset`.toLowerCase().includes(term));
    if (figures.length) {
      const isCollapsed = groupTitle("figure", "Figure", figures.length);
      for (const f of figures) {
        const tip = f.of ? `${f.label} of the selected inset` : `Add an inset: ${f.label}`;
        addCard(f.label, tip, `<svg class="ic"><use href="#${f.icon}"/></svg>`, () => onFigure(f), isCollapsed)
          .dataset.figure = f.label;
      }
    }

    // Sections (Free-space optics, On-chip photonics, Electronics...) each fold their groups (Lenses, Cage system...).
    // The server names both; a catalogue without them (an older server) falls back on the category.
    const sections = {};
    for (const items of Object.values(groups)) {
      for (const [name, info] of items) {
        const section = info.section || CATEGORY_TITLES[info.category] || String(info.category || "other").replace(/_/g, " ");
        const group = info.group || section;
        ((sections[section] ||= {})[group] ||= []).push([name, info]);
      }
    }
    const sectionRank = (s) => { const i = SECTION_ORDER.indexOf(s); return i === -1 ? SECTION_ORDER.length : i; };
    for (const section of Object.keys(sections).sort((a, b) => sectionRank(a) - sectionRank(b) || a.localeCompare(b))) {
      const byGroup = sections[section];
      const total = Object.values(byGroup).reduce((n, list) => n + list.length, 0);
      const sectionKey = `section:${section}`;
      const sectionCollapsed = sectionTitle(sectionKey, section, total);
      const groupNames = Object.keys(byGroup).sort((a, b) => groupRank(section, a) - groupRank(section, b) || a.localeCompare(b));
      for (const group of groupNames) {
        const single = groupNames.length === 1 && group === section;   // a section of one group needs no second title
        const groupKey = `${sectionKey}/${group}`;
        const isCollapsed = sectionCollapsed || (!single && groupTitle(groupKey, group, byGroup[group].length, sectionCollapsed));
        for (const [name, info] of byGroup[group].sort((a, b) => (a[1].display_name || humanizeName(a[0])).localeCompare(b[1].display_name || humanizeName(b[0])))) {
          const shown = info.display_name || humanizeName(name);
          const card = addCard(shown, info.description || shown, "", () => onAdd(name), isCollapsed);
          card.dataset.name = name;
          if (info.definition_hash) card.dataset.definitionHash = info.definition_hash;
          if (!isCollapsed) observer.observe(card); // only lazy-load visible thumbnails
        }
      }
    }
  }

  // One item of the list: its code, name and manufacturer, and a mark when a part of the scene holds it.
  function itemRow(row) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "ol-row inv-row";
    el.dataset.code = row.code;
    const known = [row.code, row.name, row.manufacturer, row.model_number].filter(Boolean).join(" · ");
    if (row.placed) el.dataset.placed = String(row.placed);
    el.title = `${known}\n${row.placed === true ? "In the scene, outside the part you have open"
      : row.placed ? "In the scene: click to select its part" : "Click to add its part"}`;
    el.setAttribute("aria-label", `${row.placed ? "Select" : "Add"} ${row.code} ${row.name || ""}`.trim());
    el.innerHTML = (row.placed ? `<svg class="ic ic-sm ol-glyph"><use href="#i-check"/></svg>` : "<span></span>")
      + `<span class="ol-name"><b>${esc(row.code)}</b> ${esc(row.name || "")}</span>`
      + `<span class="ol-sub">${esc(row.manufacturer || "")}</span>`;
    el.addEventListener("click", () => onItem(row));
    return el;
  }

  const ITEMS_SHOWN = 12;     // the rows of the Inventory group with no search typed

  // Ask the list for the items that the search as typed finds. A failed ask keeps the rows it had and shows why.
  async function loadItems() {
    const asked = ++itemsAsked;
    let answer;
    // with no search the group shows a short start of the list, so the part groups below stay near; a search
    // shows what it finds
    const q = searchEl.value.trim();
    try { answer = await api.items(q, q ? 0 : ITEMS_SHOWN); }
    catch (error) { answer = items && { ...items, error: error.message }; }
    if (asked !== itemsAsked || !answer) return;
    const shown = items?.configured;
    items = answer;
    if (shown || answer.configured) render(searchEl.value || "");
  }

  // The server reads the list again; a read that fails shows in the next answer's error.
  function refreshItems() {
    api.refreshItems().catch(() => null).then(loadItems);
  }

  // The row of the item `code`: from the last answer, else asked for by its code (an answer holds 200 rows at most).
  async function findItem(code) {
    if (!items?.configured) return null;
    const mine = (answer) => (answer?.items || []).find((row) => row.code === code) || null;
    return mine(items) || mine(await api.items(code).catch(() => null));
  }

  function setCatalog(data) {
    catalog = data || {};
    render(searchEl.value || "");
  }

  function setView(mode) {
    const next = mode === "1d" ? "1d" : "2d";
    if (view === next) return;
    view = next;
    render(searchEl.value || "");
  }

  searchEl.addEventListener("input", () => {
    render(searchEl.value);
    if (!items?.configured) return;
    clearTimeout(itemsTimer);
    itemsTimer = setTimeout(loadItems, 200);    // the list is asked once the typing pauses, not at every key
  });
  return { setCatalog, setView, loadItems, findItem, itemList: () => items };
}
