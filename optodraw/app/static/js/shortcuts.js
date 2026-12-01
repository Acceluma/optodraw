// The keyboard shortcuts panel: one table of the keys the editor and its 3D view handle, shown in the page's modal.
// The table follows the key handlers named in its comments: change a row when its handler changes.
import { openModal } from "./dialog.js";

// The handlers test ctrlKey or metaKey: a Mac user presses Cmd, everyone else Ctrl.
const MOD = /Mac|iPhone|iPad/.test(navigator.platform || "") ? "Cmd" : "Ctrl";
const MOUSE = new Set(["click", "drag"]);   // a mouse action in a key list: plain text, not a key cap

// keys: the ways to press it, each a list of keys held together ("Mod" is Cmd or Ctrl). view: the group it shows in.
const SHORTCUTS = [
  // app.js keydown; the 3D view sends the same keys to it (editor_bridge.js)
  { id: "help", view: "all", keys: [["?"]], does: "Show this list of keys" },
  { id: "palette", view: "all", keys: [["Mod", "K"]], does: "Open or close the command palette" },
  // cmdk.js
  { id: "palette-pick", view: "all", keys: [["Up"], ["Down"]], does: "In the command palette: choose a command" },
  { id: "palette-run", view: "all", keys: [["Enter"]], does: "In the command palette: run the chosen command" },
  // app.js keydown; the 3D view sends the same keys to it (editor_bridge.js)
  { id: "undo", view: "all", keys: [["Mod", "Z"]], does: "Undo" },
  { id: "redo", view: "all", keys: [["Mod", "Shift", "Z"], ["Mod", "Y"]], does: "Redo" },
  { id: "select-all", view: "all", keys: [["Mod", "A"]], does: "Select all parts" },
  { id: "copy", view: "all", keys: [["Mod", "C"]], does: "Copy the selected parts" },
  { id: "paste", view: "all", keys: [["Mod", "V"]], does: "Paste the copied parts" },
  { id: "duplicate", view: "all", keys: [["Mod", "D"]], does: "Duplicate the selected parts" },
  { id: "delete", view: "all", keys: [["Delete"], ["Backspace"]], does: "Delete the selection" },
  { id: "group", view: "all", keys: [["Mod", "G"]], does: "Group the selected parts (two or more)" },
  { id: "ungroup", view: "all", keys: [["Mod", "Shift", "G"]], does: "Ungroup the selected group" },
  { id: "outline-click", view: "all", keys: [["Shift", "click"], ["Mod", "click"]],
    does: "In the Outline: add a row to the selection, or take it out" },
  { id: "centre-xy", view: "all", keys: [["A"]],
    does: "Centre the other selected parts on the first one, in x and y" },
  { id: "centre-xz", view: "all", keys: [["S"]],
    does: "Centre the other selected parts on the first one, in x and height" },
  { id: "centre-yz", view: "all", keys: [["D"]],
    does: "Centre the other selected parts on the first one, in y and height" },
  { id: "nudge", view: "all", keys: [["Arrow keys"], ["Shift", "Arrow keys"]],
    does: "Move the selected parts 1 unit, or 10 units with Shift" },
  { id: "escape", view: "all", keys: [["Esc"]], does: "Let go of the selection, or leave the Route tool" },
  // dialog.js, cmdk.js, and app.js for the cross-section
  { id: "escape-close", view: "all", keys: [["Esc"]],
    does: "Close a box, this list, the command palette or the large cross-section" },
  { id: "box-enter", view: "all", keys: [["Enter"]], does: "In a box with a text field: confirm it" },
  // code_tab.js
  { id: "code-apply", view: "all", keys: [["Mod", "Enter"]], does: "In the Code tab: apply the text to the scene" },
  { id: "code-indent", view: "all", keys: [["Tab"]], does: "In the Code tab: indent by two spaces" },
  { id: "code-follow", view: "all", keys: [["Arrow keys"], ["Page Up"], ["Page Down"]],
    does: "In the Code tab: select the part at the cursor" },
  // canvas.js; view1d.js for the ports of the 1D view
  { id: "shift-click", view: "2d", keys: [["Shift", "click"]], does: "Add a part to the selection, or take it out" },
  { id: "marquee-add", view: "2d", keys: [["Shift", "drag"]],
    does: "From an empty place: add the parts in the box to the selection" },
  { id: "pan", view: "2d", keys: [["Space", "drag"]], does: "Pan the view" },
  { id: "turn-snap", view: "2d", keys: [["Shift"]],
    does: "Hold while you turn a part by its handle: turn in 15 degree steps (Snap on)" },
  { id: "port-key", view: "2d", keys: [["Enter"], ["Space"]],
    does: "On a port that has the focus: link from it or to it (Route tool, and the 1D view)" },
  // editor_bridge.js; app.js sends the handle keys in while the focus is outside the 3D view
  { id: "shift-click-3d", view: "3d", keys: [["Shift", "click"]],
    does: "Add a part to the selection, or take it out. The part you add gets the move handle, and A, S and D "
      + "centre on it" },
  { id: "move-3d", view: "3d", keys: [["M"], ["G"], ["T"]],
    does: "Move handle: move the part on the table, or lift it" },
  { id: "turn-vertical", view: "3d", keys: [["Z"], ["R"]], does: "Turn handle: turn the part about the vertical" },
  { id: "turn-x", view: "3d", keys: [["X"]], does: "Turn handle: turn the part about its own x axis, along its beam" },
  { id: "turn-y", view: "3d", keys: [["Y"]], does: "Turn handle: turn the part about its own y axis, across its beam" },
  { id: "free-turn", view: "3d", keys: [["Shift"]], does: "Hold while you turn: turn freely, not in 15 degree steps" },
];

const VIEWS = [["all", "All views"], ["2d", "2D"], ["3d", "3D"]];

const element = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

function rowFor({ id, keys, does }) {
  const row = element("div", null, "sc-row");
  row.dataset.shortcut = id;
  const cell = element("dt", null, "sc-keys");
  keys.forEach((combo, i) => {
    if (i) cell.append(" or ");
    combo.forEach((key, j) => {
      if (j) cell.append("+");
      cell.append(element(MOUSE.has(key) ? "span" : "kbd", key === "Mod" ? MOD : key));
    });
  });
  row.append(cell, element("dd", does, "sc-does"));
  return row;
}

export function showShortcuts() {
  return openModal((card, close) => {
    card.classList.add("shortcuts-modal");
    card.setAttribute("aria-label", "Keyboard shortcuts");
    card.append(element("div", "Keyboard shortcuts", "od-modal-head"));
    const body = element("div", null, "od-modal-body shortcuts-body");
    body.tabIndex = 0;                            // the list scrolls from the keyboard too
    for (const [view, title] of VIEWS) {
      const group = element("section");
      group.dataset.view = view;
      const list = element("dl", null, "sc-list");
      for (const shortcut of SHORTCUTS) if (shortcut.view === view) list.append(rowFor(shortcut));
      group.append(element("h3", title, "sc-group"), list);
      body.append(group);
    }
    // GDS Lens owns the keys inside the Layout view (app.js passes them by) and lists them itself
    body.append(element("p", "The Layout view has its own keys. In that view, open Display, then Keyboard Shortcuts.",
                        "sc-note"));
    const foot = element("div", null, "od-modal-foot");
    const done = element("button", "Close", "od-btn od-primary");
    done.type = "button";
    done.addEventListener("click", () => close(null));
    foot.append(done);
    card.append(body, foot);
    // a key pressed in the list stays in it, so the scene behind does not change; Esc and Tab reach the box first
    card.addEventListener("keydown", (event) => event.stopPropagation());
  });
}
