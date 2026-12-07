function makeMaterial(matDef) {
  const preset = (matDef.preset && materialPresets[matDef.preset]) ? materialPresets[matDef.preset] : {};
  const merged = { ...preset, ...matDef };
  const params = {};
  if (merged.color) params.color = new THREE.Color(merged.color);
  // a bare metal reflects with its measured base colour; the 2D fill stays the painted one
  if (merged.physical && (merged.metalness ?? 0) >= 0.9) params.color = new THREE.Color(merged.physical);
  // only mark transparent when actually see-through (opacity 1.0 stays opaque, so it
  // renders in the opaque pass and writes depth — otherwise sorting hides solids)
  if (merged.opacity !== undefined) {
    params.opacity = merged.opacity;
    if (merged.opacity < 1) params.transparent = true;
  }
  if (merged.transparent) params.transparent = true;
  // depthWrite:false lets a translucent enclosure (e.g. SiO2 cladding) show what's inside
  if (merged.depthWrite === false) params.depthWrite = false;
  if (merged.metalness !== undefined) params.metalness = merged.metalness;
  if (merged.roughness !== undefined) params.roughness = merged.roughness;
  if (merged.envMapIntensity !== undefined) params.envMapIntensity = merged.envMapIntensity;
  if (merged.wireframe) params.wireframe = true;
  if (merged.emissive) { params.emissive = new THREE.Color(merged.emissive); params.emissiveIntensity = merged.emissiveIntensity || 1; }
  if (merged.transmission !== undefined) params.transmission = merged.transmission;
  if (merged.ior !== undefined) params.ior = merged.ior;
  if (merged.thickness !== undefined) params.thickness = merged.thickness;
  if (merged.clearcoat !== undefined) params.clearcoat = merged.clearcoat;
  if (merged.clearcoatRoughness !== undefined) params.clearcoatRoughness = merged.clearcoatRoughness;
  // a metal shows the room map, not its base colour: keep the full map on metals (the world dims it for the rest)
  if (!STUDIO_LIGHT && (merged.metalness || 0) >= 0.6 && scene.environment) { params.envMap = scene.environment; params.envMapIntensity = merged.envMapIntensity ?? 1.6; }
  params.side = THREE.DoubleSide;
  const MaterialCtor = (merged.transmission !== undefined || merged.ior !== undefined || merged.clearcoat !== undefined || merged.clearcoatRoughness !== undefined) ? THREE.MeshPhysicalMaterial : THREE.MeshStandardMaterial;
  return odSharedMaterial(merged, () => {
    const material = new MaterialCtor(params);
    material.userData.odPreset = merged.preset || null;   // the light player finds a part's guides by it
    return material;
  });
}

// Baked tapped-hole-grid top texture for optical tables / breadboards / baseplates:
// counterbored holes over a brushed finish, one canvas per plate (cached), instead of
// thousands of hole meshes. Deterministic (seeded LCG) so exports are repeatable.
const _holePlateTexCache = new Map();
function odHolePlateTexture(t) {
  const key = JSON.stringify(t);
  if (_holePlateTexCache.has(key)) return _holePlateTexCache.get(key);
  const L = Math.max(Number(t.length) || 1, 0.001), W = Math.max(Number(t.width) || 1, 0.001);
  const ppu = Math.max(2, Math.min(2048 / L, 2048 / W, 26)); // px per scene unit
  const cw = Math.max(32, Math.round(L * ppu)), ch = Math.max(32, Math.round(W * ppu));
  const cv = document.createElement('canvas'); cv.width = cw; cv.height = ch;
  const g = cv.getContext('2d');
  g.fillStyle = t.base || '#9aa3ad';
  g.fillRect(0, 0, cw, ch);
  let seed = (cw * 73856093) ^ (ch * 19349663);
  const rand = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  if (t.brushed) {
    // faint lengthwise brushing streaks
    for (let i = 0; i < 160; i++) {
      const y = rand() * ch;
      g.globalAlpha = 0.028 + rand() * 0.03;
      g.fillStyle = rand() > 0.5 ? '#ffffff' : '#000000';
      g.fillRect(0, y, cw, Math.max(1, ppu * 0.045));
    }
    g.globalAlpha = 1;
  }
  const pitch = Number(t.pitch) || 2.54;
  const margin = t.margin != null ? Number(t.margin) : pitch * 0.75;
  const cols = t.columns != null ? t.columns : Math.min(Math.max(Math.floor((L - 2 * margin) / pitch) + 1, 0), 320);
  const rows = t.rows != null ? t.rows : Math.min(Math.max(Math.floor((W - 2 * margin) / pitch) + 1, 0), 320);
  const x0 = (L - (cols - 1) * pitch) / 2, y0 = (W - (rows - 1) * pitch) / 2;
  const r = Math.max((Number(t.hole_r) || pitch * 0.125) * ppu, 1.2);
  for (let c = 0; c < cols; c++) {
    for (let rr = 0; rr < rows; rr++) {
      const x = (x0 + c * pitch) * ppu, y = (y0 + rr * pitch) * ppu;
      // chamfer: bright upper-left rim falling to a soft lower-right shadow
      const ring = g.createRadialGradient(x - r * 0.4, y - r * 0.4, r * 0.15, x, y, r * 1.6);
      ring.addColorStop(0, 'rgba(255,255,255,0.5)');
      ring.addColorStop(0.55, 'rgba(255,255,255,0.12)');
      ring.addColorStop(1, 'rgba(0,0,0,0.22)');
      g.fillStyle = ring;
      g.beginPath(); g.arc(x, y, r * 1.6, 0, Math.PI * 2); g.fill();
      // the bore itself, with an off-center highlight faking depth
      const bore = g.createRadialGradient(x + r * 0.3, y + r * 0.34, r * 0.1, x, y, r);
      bore.addColorStop(0, '#04060a');
      bore.addColorStop(0.72, '#0e1218');
      bore.addColorStop(1, '#232932');
      g.fillStyle = bore;
      g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
    }
  }
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  _holePlateTexCache.set(key, tex);
  return tex;
}

/* __OD_USER_PARTS_JS__ */

// CAD models: each GLB loads once from its data URI; every use is a placeholder group, filled when the model
// arrives. A template's placeholder is cloned before then, so the fill finds every clone by its key.
const odModelLoads = new Map();   // key -> Promise<THREE.Object3D>
function odModelLoad(key) {
  if (!odModelLoads.has(key)) odModelLoads.set(key, new Promise((resolve, reject) => {
    const uri = (window.__odModels || {})[key];
    if (!uri) { reject(new Error('the page holds no model ' + key)); return; }
    new GLTFLoader().load(uri, (gltf) => resolve(gltf.scene), undefined, reject);
  }));
  return odModelLoads.get(key);
}
function odFillModel(holder, source) {
  const geo = holder.userData.odModel;
  const perMm = { m: 1000, cm: 10, mm: 1, in: 25.4 }[geo.units] || 1;
  const copy = source.clone(true);
  copy.scale.setScalar(perMm / MM_PER_UNIT);
  if (geo.up === 'z') copy.rotation.x = -Math.PI / 2;          // a z-up file into the view's y up
  copy.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  holder.add(copy);
  holder.userData.odModelFilled = true;
}
// A table top: the CAD hole cell repeated over the grid as one InstancedMesh, in the table's own material. A pitch
// that is not the cell's own stretches the cell in the plane.
function odFillCells(holder, source) {
  const g = holder.userData.odModel;
  const perUnit = ({ m: 1000, cm: 10, mm: 1, in: 25.4 }[g.units] || 1) / MM_PER_UNIT;
  const across = g.pitch / (g.cellMm / MM_PER_UNIT);
  source.updateMatrixWorld(true);
  const parts = [];
  source.traverse((o) => { if (o.isMesh) parts.push(o); });
  const material = makeMaterial(g.material || {});
  const at = new THREE.Matrix4(), base = new THREE.Matrix4();
  for (const part of parts) {
    const cells = new THREE.InstancedMesh(part.geometry, material, g.columns * g.rows);
    base.makeScale(perUnit * across, perUnit, perUnit * across).multiply(part.matrixWorld);
    let k = 0;
    for (let i = 0; i < g.columns; i++) for (let j = 0; j < g.rows; j++) {
      at.makeTranslation(g.x0 + i * g.pitch, g.top, -(g.y0 + j * g.pitch)).multiply(base);
      cells.setMatrixAt(k++, at);
    }
    cells.castShadow = false; cells.receiveShadow = true;     // a cell's rim shades only its own bore
    holder.add(cells);
  }
  holder.userData.odInstances = g.columns * g.rows;
  holder.userData.odModelFilled = true;
}
function odWhenLoaded(holder) {
  const key = holder.userData.odModel.key;
  odModelLoad(key).then((source) => {
    const fill = (root) => root.traverse((o) => {
      const m = o.userData.odModel;
      if (m && m.key === key && !o.userData.odModelFilled) (m.kind === 'cells' ? odFillCells : odFillModel)(o, source);
    });
    fill(holder);
    fill(odContent);
    if (window.__odHighlightAgain) window.__odHighlightAgain();   // the editor's selection takes the new meshes
    if (window.odWake) window.odWake();                           // and the still view draws the models that came in
  }, (error) => console.warn('[optodraw] ' + error.message));
}
function odCellsNode(geo) {
  // the plain skin round the grid of cells, now; the cells when their model loads
  const holder = new THREE.Group();
  const material = makeMaterial(geo.material || {});
  const W = geo.width ?? 1, H = geo.height ?? 1, D = geo.depth ?? 1;
  const gw = geo.columns * geo.pitch, gd = geo.rows * geo.pitch;
  const bx = (W - gw) / 2, bz = (D - gd) / 2;
  const strip = (w, d, x, z) => {
    if (w <= 1e-6 || d <= 1e-6) return;
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, H, d), material);
    m.position.set(x, 0, z); m.castShadow = true; m.receiveShadow = true;
    holder.add(m);
  };
  strip(W, bz, 0, -(gd + bz) / 2); strip(W, bz, 0, (gd + bz) / 2);
  strip(bx, gd, -(gw + bx) / 2, 0); strip(bx, gd, (gw + bx) / 2, 0);
  holder.userData.odModel = { key: geo.key, kind: 'cells', units: geo.units, up: geo.up, cellMm: geo.cell_mm,
    columns: geo.columns, rows: geo.rows, pitch: geo.pitch, x0: geo.x0, y0: geo.y0, top: H / 2,
    material: geo.material };
  odWhenLoaded(holder);
  return holder;
}
function odModelNode(geo) {
  const holder = new THREE.Group();
  holder.userData.odModel = { key: geo.key, kind: 'model', units: geo.units, up: geo.up };
  odWhenLoaded(holder);
  if (geo.position) holder.position.set(...geo.position);
  if (geo.rotation) holder.rotation.set(...geo.rotation);
  if (geo.scale) holder.scale.set(...geo.scale);
  return holder;
}
// settles when every model asked for so far has loaded (or failed) and filled its placeholders
function odModelsReady() {
  return Promise.allSettled([...odModelLoads.values()]).then(() => new Promise((r) => setTimeout(r, 0)));
}
window.__odModelsReady = odModelsReady;                  // for checks that rebuild the page
window.__odFilledKeys = () => {                          // the keys of the models drawn, for checks
  const keys = new Set();
  odContent.traverse((o) => { if (o.userData.odModelFilled) keys.add(o.userData.odModel.key); });
  return [...keys].sort();
};
function odModelCount() {
  const out = { models: 0, instances: 0, cellShadows: 0 };
  odContent.traverse((o) => {
    if (o.isInstancedMesh && o.castShadow) out.cellShadows += 1;
    if (!o.userData.odModelFilled) return;
    if (o.userData.odModel.kind === 'cells') out.instances += o.userData.odInstances;
    else out.models += 1;
  });
  return out;
}
/* __OD_CHIP_JS__ */
function makeGeometry(geo, item) {
  if (geo.shape === 'model') return odModelNode(geo);
/* __OD_CHIP_CASE__ */  return odSharedGeometry(geo, makeGeometryTemplate);
}

function makeGeometryTemplate(geo) {
  let mesh;
  switch (geo.shape) {
    case 'group':
      mesh = new THREE.Group();
      break;
    case 'hole_table':
      mesh = odCellsNode(geo);
      break;
    case 'svg_extrusion':
      mesh = odMakeSvgExtrusion(geo);
      break;
    case 'box':
      // a missing size is 1; a size of 0 is a box of no volume, which draws nothing (the old fallback drew it 1 tall)
      const boxSize = [geo.width ?? 1, geo.height ?? 1, geo.depth ?? 1];
      if (!boxSize.every((size) => size > 0)) {
        mesh = new THREE.Group();
        break;
      }
      if (geo.top_texture && geo.top_texture.kind === 'hole_grid') {
        // per-face materials: textured top, plain metal skirt on the other five faces
        const topMat = makeMaterial(geo.material || {}).clone();
        topMat.map = odHolePlateTexture(geo.top_texture);
        topMat.color = new THREE.Color('#ffffff'); // the texture carries the plate color
        topMat.needsUpdate = true;
        const sideMat = makeMaterial(geo.material || {}).clone();
        if (geo.top_texture.side) sideMat.color = new THREE.Color(geo.top_texture.side);
        mesh = new THREE.Mesh(
          new THREE.BoxGeometry(...boxSize),
          [sideMat, sideMat, topMat, sideMat, sideMat, sideMat]
        );
      } else {
        mesh = new THREE.Mesh(
          new THREE.BoxGeometry(...boxSize),
          makeMaterial(geo.material || {})
        );
      }
      break;
    case 'cylinder':
      mesh = new THREE.Mesh(
        new THREE.CylinderGeometry(geo.radius || 1, geo.radius || 1, geo.height || 1, 32),
        makeMaterial(geo.material || {})
      );
      break;
    case 'sphere':
      mesh = new THREE.Mesh(
        new THREE.SphereGeometry(geo.radius || 1, 32, 32),
        makeMaterial(geo.material || {})
      );
      break;
    case 'torus':
      mesh = new THREE.Mesh(
        new THREE.TorusGeometry(geo.radius || 1, geo.tube || 0.2, 18, 96),
        makeMaterial(geo.material || {})
      );
      break;
    case 'extruded_polygon':
      const polygonPoints = geo.points || [];
      if (polygonPoints.length < 3) {
        mesh = new THREE.Group();
        break;
      }
      const shape = new THREE.Shape();
      shape.moveTo(polygonPoints[0][0], polygonPoints[0][1]);
      for (const point of polygonPoints.slice(1)) {
        shape.lineTo(point[0], point[1]);
      }
      // holes (e.g. OX_OPEN / deep-trench openings carved out of the SiO2 cladding)
      for (const hole of (geo.holes || [])) {
        if (!hole || hole.length < 3) continue;
        const path = new THREE.Path();
        path.moveTo(hole[0][0], hole[0][1]);
        for (const pt of hole.slice(1)) path.lineTo(pt[0], pt[1]);
        shape.holes.push(path);
      }
      let extrudedGeometry = new THREE.ExtrudeGeometry(shape, {
        depth: geo.height || 0.22,
        bevelEnabled: false,
        curveSegments: 24,
        steps: 1,
      });
      extrudedGeometry.rotateX(-Math.PI / 2);
      // Smooth curved walls (rings, bends) while keeping rectilinear corners crisp:
      // creased-normals blends faces meeting below ~50deg and splits sharper edges.
      extrudedGeometry = toCreasedNormals(extrudedGeometry, (50 * Math.PI) / 180);
      mesh = new THREE.Mesh(extrudedGeometry, makeMaterial(geo.material || {}));
      // outline edges (incl. hole walls) — makes etched openings legible in faint glass
      if (geo.edges) {
        const eg = new THREE.EdgesGeometry(extrudedGeometry, 1);
        const eo = geo.edge_opacity !== undefined ? geo.edge_opacity : 1.0;
        const lines = new THREE.LineSegments(eg, new THREE.LineBasicMaterial({ color: new THREE.Color(geo.edges), transparent: eo < 1, opacity: eo }));
        lines.renderOrder = 3;
        mesh.add(lines);
      }
      break;
    case 'lathe_profile': {
      // lathed side-profile (solder bumps): points are [radius, height] pairs
      const lpts = (geo.points || []).map(p => new THREE.Vector2(p[0], p[1]));
      if (lpts.length < 2) { mesh = new THREE.Group(); break; }
      // crease like an extrusion: the round stays smooth, a flat ring keeps its sharp corners (smoothed
      // corners shaded a flat retaining ring like a rounded chrome donut)
      mesh = new THREE.Mesh(
        toCreasedNormals(new THREE.LatheGeometry(lpts, geo.segments || 24), (50 * Math.PI) / 180),
        makeMaterial(geo.material || {})
      );
      break;
    }
    case 'tube_path': {
      // swept tube along a smooth curve (wirebonds, bond wires)
      const tpts = (geo.points || []).map(p => new THREE.Vector3(p[0], p[1], p[2]));
      if (tpts.length < 2) { mesh = new THREE.Group(); break; }
      const tcurve = new THREE.CatmullRomCurve3(tpts);
      mesh = new THREE.Mesh(
        new THREE.TubeGeometry(tcurve, geo.segments || 32, geo.radius || 0.2, geo.radialSegments || 12, false),
        makeMaterial(geo.material || {})
      );
      break;
    }
    case 'text_sprite': {
      // in-scene text decal (chip top markings) drawn to a canvas texture
      const tcanvas = document.createElement('canvas');
      tcanvas.width = 512; tcanvas.height = 256;
      const tctx = tcanvas.getContext('2d');
      tctx.clearRect(0, 0, 512, 256);
      tctx.fillStyle = geo.color || '#ffffff';
      tctx.font = (geo.fontWeight || '700') + ' ' + Math.min(geo.fontSize || 120, 200) + 'px sans-serif';
      tctx.textAlign = 'center'; tctx.textBaseline = 'middle';
      tctx.fillText(geo.text || '', 256, 128);
      const ttex = new THREE.CanvasTexture(tcanvas);
      ttex.anisotropy = 4;
      const smat = new THREE.SpriteMaterial({ map: ttex, transparent: true, depthWrite: false });
      mesh = new THREE.Sprite(smat);
      mesh.scale.set(geo.width || 4, geo.height || 2, 1);
      break;
    }
    case 'text_decal': {
      // flat text label printed onto a surface (rotates WITH the part, not a billboard)
      const dcanvas = document.createElement('canvas');
      dcanvas.width = 512; dcanvas.height = 256;
      const dctx = dcanvas.getContext('2d');
      dctx.clearRect(0, 0, 512, 256);
      dctx.fillStyle = geo.color || '#ffffff';
      dctx.font = (geo.fontWeight || '700') + ' ' + Math.min(geo.fontSize || 140, 230) + 'px sans-serif';
      dctx.textAlign = 'center'; dctx.textBaseline = 'middle';
      dctx.fillText(geo.text || '', 256, 128);
      const dtex = new THREE.CanvasTexture(dcanvas);
      dtex.anisotropy = 4;
      const dmat = new THREE.MeshBasicMaterial({ map: dtex, transparent: true, depthWrite: false, side: THREE.DoubleSide });
      mesh = new THREE.Mesh(new THREE.PlaneGeometry(geo.width || 4, geo.height || 2), dmat);
      break;
    }
    default:
      mesh = new THREE.Mesh(
        new THREE.BoxGeometry(2, 2, 2),
        new THREE.MeshStandardMaterial({ color: 0xff00ff })
      );
  }
  mesh.castShadow = true;
  mesh.receiveShadow = true;

  // Add children (sub-parts)
  if (geo.children) {
    for (const childGeo of geo.children) {
      const childMesh = makeGeometry(childGeo);
      mesh.add(childMesh);
    }
  }
  if (geo.position) mesh.position.set(...geo.position);
  if (geo.rotation) mesh.rotation.set(...geo.rotation);
  if (geo.scale) mesh.scale.set(...geo.scale);
  return mesh;
}

function addLabel(parent, text) {
  const div = document.createElement('div');
  div.textContent = text;
  div.style.cssText = 'color: #3a4654; font-size: 10px; font-weight: 600; background: rgba(255,255,255,0.66); padding: 1px 5px; border-radius: 4px; border: 1px solid rgba(24,34,45,0.06); pointer-events: none; white-space: nowrap;';
  const label = new CSS2DObject(div);
  label.position.set(0, 6, 0);
  parent.add(label);
}
// an assembly's one name (item.labelAt): the label that addLabel just gave its first part goes over the assembly's
// place on the beam plane. The part's anchor still holds it, so it moves with the assembly
function odLabelAt(anchor, at) {
  const label = anchor.children[anchor.children.length - 1];
  label.position.copy(anchor.worldToLocal(new THREE.Vector3(at[0], BEAM_PLANE + at[1] + 6, at[2])));
}

function liftToTable(mesh, targetY = 0, baseY = Infinity) {
  if (!liftMeshesToTable) return;
  const bounds = new THREE.Box3().setFromObject(mesh);
  if (!Number.isFinite(bounds.min.y)) return;
  // a part that names its base (a tube that runs at the heights of its path) stands that base on the table top
  const bottom = Math.min(bounds.min.y, baseY);
  if (bottom < targetY) mesh.position.y += targetY - bottom;
}
