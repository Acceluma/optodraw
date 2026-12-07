
const odChipPacks = JSON.parse(document.getElementById('od-chips').textContent);   // key: base64, then its ChipData
document.getElementById('od-chips').remove();
const odChipList = [];     // {id, json, geo, label, holder, gen, done, stop, ready}: the holders, built or building
let odChipGen = 0;         // the build of the scene that takes holders now
let odChipLook = null;     // "materials" while the photoreal render runs or shows, else null
// a chip's look: the photoreal render's, then the user's chip view (odChipUserLook), then its record's own
const odChipLookOf = (geo) => odChipLook || odChipUserLook || geo.look;
let odChipItems = null;    // the items of the last rebuild, and the light it was given (the editor sends it later):
let odChipLight = { light: undefined, pending: false };   // a chip that comes in later builds the scene with them
let odChipRefit = false;   // a chip came in after the last build of the scene: the scene builds round it again
let odChipEarly = [];      // the editor's messages during the first build: of its rebuilds, the last and what follows
// a GLB export holds the chips as plain meshes: a look change or a colour edit waits for its undo, which else would
// put back meshes whose material a relook of the plain ones freed
let odChipFile = false;
window.addEventListener('message', (e) => {
  const d = e.data || {};
  if (odChipEarly && String(d.type).startsWith('optodraw-')) {
    const stale = (m) => m.type === 'optodraw-rebuild' || m.type === 'optodraw-light';
    if (d.type === 'optodraw-rebuild') odChipEarly = odChipEarly.filter((m) => !stale(m));
    odChipEarly.push(d);
  }
  if (d.type === 'optodraw-rebuild' || d.type === 'optodraw-light') {
    odChipLight = { light: d.light || null, pending: !!d.pending };
  }
});
// After the first build and the editor bridge's start (it listens now): each early message again, delivered at once
// and in order, so a message that came after them cannot come first (the editor sends no rebuild again on
// 'optodraw-ready', and an order it sends 300 ms after the page's load event can come during the build)
function odChipsReplay() {
  const early = odChipEarly;
  odChipEarly = null;                    // this listener keeps none of them a second time
  for (const d of early) window.dispatchEvent(new MessageEvent('message', { data: d }));
}
function odChipData(key) {
  let data = odChipPacks[key];
  if (typeof data === 'string') {
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(data) : Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
    data = odChipPacks[key] = readPack(bytes);
  }
  return data;
}
// the preview's colours as the chip viewer gives them (chip3d.js distinctStack): every layer with a height, hidden
// ones too, in the stack's key order, keeps its own colour where distinctColors allows
function odDistinctStack(stack) {
  const drawn = Object.keys(stack.layers).filter((key) => Number.isFinite(stack.layers[key].zmin)
                                                         && Number.isFinite(stack.layers[key].thickness));
  const colors = distinctColors(drawn.map((key) => stack.layers[key]));
  const layers = { ...stack.layers };
  drawn.forEach((key, i) => { layers[key] = { ...layers[key], color: colors[i] }; });
  return { ...stack, layers };
}
const odChipLookStack = (geo, look) => (look === 'distinct' ? odDistinctStack(geo.stack) : geo.stack);
// what a record's meshes are made from: any other change (a colour, an opacity, a preset) only changes materials
const odChipShape = (geo) => JSON.stringify([geo.chip, geo.z_scale, Object.entries(geo.stack.layers)
  .map(([key, layer]) => [key, layer.zmin, layer.thickness, layer.visible])]);
// the parts of an assembly share its componentId: each keeps its own chip by its sid
const odChipId = (item) => (item.inner ? null : item.componentId) || item.sid || JSON.stringify(item.geometry);
function odChipPlace(holder, geo) {      // the holder: file microns to the part's own frame
  const t = geo.transform, s = t.scale;
  holder.scale.set(s, 1, s);
  holder.position.set(-t.origin[0] * s - t.shift[0], 0, t.origin[1] * s + t.shift[1]);
}
function odChipDispose(root) {           // a highlighted mesh gets its own material back first, and all of it goes
  const meshes = [];
  root.traverse((o) => { if (o.isMesh) meshes.push(o); });
  for (const mesh of meshes) {
    odHighlightMaterial(mesh, false);
    mesh.removeFromParent(); mesh.geometry.dispose(); mesh.material.dispose(); mesh.dispose();
  }
  root.removeFromParent();               // an emptied group stays in no holder, and so in no GLB
}
// A built chip in another look or in its record's new colours. A highlighted mesh gives its highlight back, takes its
// new material and is highlighted again: the editor's selection keeps the same meshes and leaks no material.
function odChipRelook(chip, geo, look) {
  const lit = [];
  chip.traverse((o) => { if (o.isMesh && odHighlightOriginals.has(o)) lit.push(o); });
  for (const mesh of lit) odHighlightMaterial(mesh, false);
  relook(chip, odChipLookStack(geo, look), { look });
  for (const mesh of lit) odHighlightMaterial(mesh, true);
}
// The chip of a holder in the page's look. The meshes the holder has stay drawn until the new ones are in; a newer
// build of the holder stops this one.
function odChipBuild(entry) {
  const { geo, label, holder } = entry;
  entry.stop.abort();
  const stop = entry.stop = new AbortController();
  entry.done = false;
  if (!(geo.chip in odChipPacks)) {      // a part the editor added from a file this page lacks: the server's page has it
    location.reload();
    return entry.ready = Promise.resolve();
  }
  const look = odChipLookOf(geo);
  const stack = odChipLookStack(geo, look);
  const hidden = new Set(Object.keys(stack.layers).filter((key) => stack.layers[key].visible === false));
  entry.ready = Promise.resolve()
    .then(() => {
      const data = odChipData(geo.chip);
      if (data.overBudget && !holder.userData.odChip.overBudget) {
        holder.userData.odChip.overBudget = true;
        console.warn((label || 'a GDS part') + ': its chip pack is over the triangle budget; the page draws all '
                     + triangleCount(data, stack, { hidden }).toLocaleString('en-US') + ' triangles');
      }
      return buildChip(data, stack, { zScale: geo.z_scale, hidden, look, signal: stop.signal });
    })
    .then((chip) => {
      if (stop.signal.aborted) return odChipDispose(chip);
      entry.done = true;
      chip.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });   // as every mesh
      liftToTable(chip, BOARD_TOP);    // as the polygons were lifted, before they had a parent
      const now = odChipLookOf(geo);                 // the look can have changed while it built
      if (now !== look) odChipRelook(chip, geo, now);
      for (const old of [...holder.children]) odChipDispose(old);
      holder.add(chip);
      Object.assign(holder.userData.odChip, { look: now, error: null });
      odChipRefit = true;
      odChipLanded();
      if (window.odWake) window.odWake();          // a still view draws nothing: the chip that came in asks for a frame
    }, (err) => {
      if (stop.signal.aborted) return;
      entry.done = true;
      const message = (label ? label + ': ' : '') + 'the 3D chip did not build: ' + ((err && err.message) || err);
      holder.userData.odChip.error = message;
      if (OD_CAPTURE) throw new Error(message);   // the capture ends with the message, not with a picture short of a part
      reportError(new Error(message));            // and the rest of the scene draws
      odChipLanded();
    });
  return entry.ready;
}
// A build ended after the first build of the scene: once every chip is in, the scene builds round them again; else
// #od-chip-info says what there is
function odChipLanded() {
  if (odChipItems && !odChipsRefit()) odChipsSettled();
}
function odNewChip(geo, item, id) {
  const holder = new THREE.Group();
  odChipPlace(holder, geo);
  holder.userData.odChip = { look: null, error: null, overBudget: false };
  const entry = { id, json: JSON.stringify(geo), geo, label: item.label, holder, gen: -1, done: false,
                  stop: new AbortController() };
  odChipList.push(entry);
  odChipBuild(entry);
  return entry;
}
function odChipGroup(geo, item) {        // the 'chip' shape: the part's own holder, never a cached template
  const json = JSON.stringify(geo), id = odChipId(item);
  let entry = odChipList.find((c) => c.gen !== odChipGen && c.id === id);
  if (!entry) entry = odNewChip(geo, item, id);
  else if (entry.json !== json) {
    const materialsOnly = entry.done && entry.holder.children.length && odChipShape(entry.geo) === odChipShape(geo);
    Object.assign(entry, { geo, json, label: item.label });
    odChipPlace(entry.holder, geo);
    if (!materialsOnly) odChipBuild(entry);
    else if (odChipFile) entry.holder.userData.odChip.look = null;   // the export's undo gives it the new colours
    else {
      const look = odChipLookOf(geo);
      for (const chip of entry.holder.children) odChipRelook(chip, geo, look);
      entry.holder.userData.odChip.look = look;
    }
  }
  entry.gen = odChipGen;
  return entry.holder;
}
async function odChipsPrepare(data) {
  const parts = odExpandSceneData(data).filter((item) => item.geometry && item.geometry.shape === 'chip');
  await Promise.all(parts.map((item) => odNewChip(item.geometry, item, odChipId(item)).ready));
  odChipRefit = false;                   // the first build of the scene stands round them
  odChipLookButton();
}
function odChipsBefore(data) {           // a rebuild: the holders leave the old scene undisposed, for the new one to take
  // the tour first gives back the materials its see-through copies replaced: a colour edit below frees them (the
  // light's build at the end of the rebuild ends the tour in any case)
  if (window.odLight) window.odLight.control('tour', false);
  odChipItems = data;
  odChipGen++;
  for (const entry of odChipList) entry.holder.removeFromParent();
}
function odChipsAfter() {                // and those it did not take go
  for (const entry of odChipList.filter((c) => c.gen !== odChipGen)) {
    entry.stop.abort();
    odChipDispose(entry.holder);
    odChipList.splice(odChipList.indexOf(entry), 1);
  }
  if (odChipList.every((c) => c.done)) odChipRefit = false;   // this build of the scene stands round every chip
  odChipsSettled();
}
// Once every chip is in after a chip came in: the scene builds again round them, with the same items and light, as
// the first build did after its chips (the die, a cable's climb, __odChipBox and the light read the chip's box). The
// chips are taken as they are, so this builds no chip. True when it ran.
function odChipsRefit() {
  if (!odChipRefit || !odChipItems || odChipList.some((c) => !c.done)) return false;
  odRebuild(odChipItems, odChipLight.light, odChipLight.pending);
  if (window.__odHighlightAgain) window.__odHighlightAgain();
  if (window.odWake) window.odWake();
  return true;
}
// Each built chip in `only`, else in its look (odChipLookOf), after a change of the photoreal render's look or the
// user's. The meshes stay, so the frame, the box and the editor's selection do; a chip that still builds takes its
// look when it comes in. While a GLB export holds the chips it does nothing: the export's undo calls it again.
function odChipsRelook(only = null) {
  odChipLookButton();
  if (odChipFile) return;
  for (const entry of odChipList) {
    const look = only || odChipLookOf(entry.geo), own = entry.holder.userData.odChip;
    if (!entry.holder.children.length || own.look === look) continue;
    for (const chip of entry.holder.children) odChipRelook(chip, entry.geo, look);
    own.look = look;
  }
  // the interactive page's authoring colour and opacity and its sidebar highlight sit on the materials
  if (typeof applyAuthoringState === 'function') Object.keys(authoringState).forEach((id) => applyAuthoringState(id));
  if (typeof applySelectionHighlight === 'function' && selectedComponentId) {
    applySelectionHighlight(selectedComponentId);
  }
  if (window.odWake) window.odWake();
  odChipsSettled();
}
// the photoreal render's look: "materials" while it runs or shows (a render takes the stack's materials), null after
function odChipsLook(look) {
  if (odChipLook === look) return;
  odChipLook = look;
  odChipsRelook();
}
// the chip view the user chose (the toolbar button, the editor's View menu): null for each record's own look,
// "distinct" or "materials"
function odChipsUserLook(look) {
  if (odChipUserLook === look) return;
  odChipUserLook = look;
  odChipsRelook();
}
// the chip view the user sees outside a photoreal render: the user's, else the first record's
const odChipShownLook = () => odChipUserLook || (odChipList.length ? odChipList[0].geo.look : 'distinct');
// The toolbar's chip view button (a page in the editor has none), a toggle named "Materials": pressed in the
// Materials view. A photoreal render does not press it: it shows the user's own choice.
function odChipLookButton() {
  document.getElementById('btn-chip-look')?.setAttribute('aria-pressed', String(odChipShownLook() === 'materials'));
}
document.getElementById('btn-chip-look')?.addEventListener('click', () => {
  odChipsUserLook(odChipShownLook() === 'materials' ? 'distinct' : 'materials');
});
// The chips' meshes as plain ones while a GLB is written, in the "materials" look: a model file is a rendering, so it
// holds the stack's lit materials (no unlit extension, no face shades as vertex colours). An instanced mesh needs an
// extension that many tools do not read, and an Int8 normal needs KHR_mesh_quantization: each mesh gives its place to
// one mesh in its material, with every copy's matrix in its positions and its normals turned by the copy's normal
// matrix as Float32. A mirrored copy (a matrix with a negative determinant) turns each triangle's winding round, so
// its vertices go in the order 0, 2, 1: a model viewer would else light that copy inside out. Returns the function
// that puts them back in the page's look.
function odChipsFlatten() {
  odChipsRelook('materials');
  odChipFile = true;
  const meshes = [], matrix = new THREE.Matrix4(), turn = new THREE.Matrix3(), v = new THREE.Vector3();
  for (const entry of odChipList) entry.holder.traverse((o) => { if (o.isMesh) meshes.push(o); });
  const flats = meshes.map((mesh) => {
    const { position, normal } = mesh.geometry.attributes;
    const n = position.count, copies = mesh.isInstancedMesh ? mesh.count : 1;
    const pos = new Float32Array(3 * n * copies), nor = new Float32Array(3 * n * copies);
    for (let c = 0; c < copies; c++) {
      if (mesh.isInstancedMesh) mesh.getMatrixAt(c, matrix); else matrix.identity();
      turn.getNormalMatrix(matrix);
      const mirrored = matrix.determinant() < 0;
      for (let i = 0, o = 3 * c * n; i < n; i++, o += 3) {
        const j = mirrored ? i + [0, 1, -1][i % 3] : i;   // the geometry is non-indexed: 3 vertices a triangle
        v.fromBufferAttribute(position, j).applyMatrix4(matrix).toArray(pos, o);
        v.fromBufferAttribute(normal, j).applyNormalMatrix(turn).toArray(nor, o);
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geometry.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    const flat = new THREE.Mesh(geometry, mesh.material), parent = mesh.parent;
    flat.position.copy(mesh.position); flat.quaternion.copy(mesh.quaternion); flat.scale.copy(mesh.scale);
    flat.castShadow = mesh.castShadow; flat.receiveShadow = mesh.receiveShadow;
    flat.userData = { ...mesh.userData };
    parent.remove(mesh); parent.add(flat);
    return { mesh, flat, parent };
  });
  return () => {
    for (const { mesh, flat, parent } of flats) {
      flat.geometry.dispose();
      // a new build of the chip, or a rebuild without its part, freed the old chip with its plain meshes: this goes too
      if (flat.parent !== parent) { mesh.geometry.dispose(); mesh.dispose(); continue; }
      parent.remove(flat); parent.add(mesh);
    }
    odChipFile = false;
    odChipsRelook();                     // the page's look, with a look or a colour chosen meanwhile
  };
}
// Once every chip is built: #od-chip-info, per chip part in the scene's order, each layer's box in the part's own
// frame (the anchor's, with GDS axes: x and y in the plan, z up), the part's box in the page's world, each layer's
// colour, each mesh's depthWrite, the meshes, the instanced meshes, the look and overBudget. It is the signal a check
// waits for.
function odChipsSettled() {
  if (odChipList.some((c) => !c.done)) return;
  const parts = [];
  for (const anchor of odContent.children) {
    const holder = anchor.children.find((o) => o.userData.odChip);
    if (!holder) continue;
    anchor.updateMatrixWorld(true);
    const inverse = anchor.matrixWorld.clone().invert(), boxes = {}, colors = {}, meshes = [];
    holder.traverse((o) => { if (o.isMesh) meshes.push(o); });
    for (const mesh of meshes) {
      const box = (mesh.isInstancedMesh ? mesh.boundingBox : mesh.geometry.boundingBox).clone()
        .applyMatrix4(inverse.clone().multiply(mesh.matrixWorld));
      boxes[mesh.userData.key] = boxes[mesh.userData.key] ? boxes[mesh.userData.key].union(box) : box;
      colors[mesh.userData.key] = '#' + (odHighlightOriginals.get(mesh) || mesh.material).color.getHexString();
    }
    const layers = {}, world = new THREE.Box3().setFromObject(anchor);
    for (const [key, b] of Object.entries(boxes)) layers[key] = [b.min.x, -b.max.z, b.min.y, b.max.x, -b.min.z, b.max.y];
    const own = holder.userData.odChip;
    parts.push({ part: anchor.userData.odSid, look: own.look, error: own.error, overBudget: own.overBudget, layers,
                 world: [...world.min.toArray(), ...world.max.toArray()], colors,
                 meshes: meshes.length, instanced: meshes.filter((m) => m.isInstancedMesh).length,
                 depthWrite: meshes.map((m) => m.material.depthWrite) });
  }
  document.getElementById('od-chip-info').value = JSON.stringify(parts);
}
