const state = {
  world: null,
  objectNames: {},
  zoneSlots: [],
  zoneId: "EHZ",
  act: 1,
  level: null,
  tileset: null,
  tilesetDirty: false,
  levelDirty: false,
  decodedTiles: [],
  paletteRgb: [],
  chunkCacheFg: new Map(),
  chunkCacheBg: new Map(),
  tool: "paint",
  targetLayer: "fg",
  selectedChunk: 1,
  selectedBlock: 0,
  selectedTile: 0,
  selectedColorIdx: 1,
  selectedPalLine: 2,
  zoom: 1,
  undoStack: [],
  redoStack: [],
  rectStart: null,
  isPainting: false,
  selectedEntity: null, // { type: 'object'|'ring', index }
  draggingEntity: false,
  worldFilter: "all",
  editChunkId: 0,
  editBlockId: 0,
  editTileId: 0,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

function genesisToRgb(w) {
  const r = Math.round(((w >> 1) & 7) * 255 / 7);
  const g = Math.round(((w >> 5) & 7) * 255 / 7);
  const b = Math.round(((w >> 9) & 7) * 255 / 7);
  return [r, g, b];
}

function rgbCss(rgb) {
  return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
}

function setStatus(msg) {
  $("#statusLine").textContent = msg;
}

async function apiGet(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function apiPost(url, data) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const json = await res.json();
  if (!res.ok) throw new Error(json.error || JSON.stringify(json));
  return json;
}

function decodeTilesFromB64(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const count = Math.floor(bytes.length / 32);
  const tiles = new Array(count);
  for (let t = 0; t < count; t++) {
    const px = new Uint8Array(64);
    const base = t * 32;
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 4; x++) {
        const b = bytes[base + y * 4 + x];
        px[y * 8 + x * 2] = (b >> 4) & 0xF;
        px[y * 8 + x * 2 + 1] = b & 0xF;
      }
    }
    tiles[t] = px;
  }
  return tiles;
}

function encodeTilesToB64(tiles) {
  const bytes = new Uint8Array(tiles.length * 32);
  for (let t = 0; t < tiles.length; t++) {
    const px = tiles[t];
    const base = t * 32;
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 4; x++) {
        bytes[base + y * 4 + x] = ((px[y * 8 + x * 2] & 0xF) << 4) | (px[y * 8 + x * 2 + 1] & 0xF);
      }
    }
  }
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

function rebuildPaletteCache() {
  state.paletteRgb = state.tileset.palettes.map((line) => line.map(genesisToRgb));
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
}

function drawBlockIntoImageData(imgData, stride, dx, dy, blockId, xFlip, yFlip, opaqueBg) {
  const blk = state.tileset.blocks[blockId];
  if (!blk) return;
  for (let ty = 0; ty < 2; ty++) {
    for (let tx = 0; tx < 2; tx++) {
      const srcTx = xFlip ? 1 - tx : tx;
      const srcTy = yFlip ? 1 - ty : ty;
      const word = blk[srcTy * 2 + srcTx];
      const palLine = (word >> 13) & 3;
      const tileYFlip = Boolean((word >> 12) & 1) !== yFlip;
      const tileXFlip = Boolean((word >> 11) & 1) !== xFlip;
      const tid = word & 0x7FF;
      const tile = state.decodedTiles[tid];
      if (!tile) continue;
      const pal = state.paletteRgb[palLine] || state.paletteRgb[0];
      for (let py = 0; py < 8; py++) {
        const sy = tileYFlip ? 7 - py : py;
        for (let px = 0; px < 8; px++) {
          const sx = tileXFlip ? 7 - px : px;
          const ci = tile[sy * 8 + sx];
          if (ci === 0 && !opaqueBg) continue;
          const rgb = ci === 0 ? state.paletteRgb[1][0] : pal[ci];
          const outIdx = ((dy + ty * 8 + py) * stride + (dx + tx * 8 + px)) * 4;
          imgData[outIdx] = rgb[0];
          imgData[outIdx + 1] = rgb[1];
          imgData[outIdx + 2] = rgb[2];
          imgData[outIdx + 3] = 255;
        }
      }
    }
  }
}

function getChunkCanvas(chunkId, opaqueBg) {
  const cache = opaqueBg ? state.chunkCacheBg : state.chunkCacheFg;
  if (cache.has(chunkId)) return cache.get(chunkId);
  const c = document.createElement("canvas");
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext("2d");
  const img = ctx.createImageData(128, 128);
  const ch = state.tileset.chunks[chunkId];
  if (ch) {
    for (let by = 0; by < 8; by++) {
      for (let bx = 0; bx < 8; bx++) {
        const w = ch[by * 8 + bx];
        const yFlip = Boolean((w >> 11) & 1);
        const xFlip = Boolean((w >> 10) & 1);
        const bid = w & 0x3FF;
        drawBlockIntoImageData(img.data, 128, bx * 16, by * 16, bid, xFlip, yFlip, opaqueBg);
      }
    }
  }
  ctx.putImageData(img, 0, 0);
  cache.set(chunkId, c);
  return c;
}

function drawLevelCanvas() {
  if (!state.level || !state.tileset) return;
  const canvas = $("#levelCanvas");
  const z = state.zoom;
  const w = Math.round(128 * 128 * z);
  const h = Math.round(16 * 128 * z);
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;

  const stage = $("#levelStage");
  const vx0 = Math.max(0, Math.floor(stage.scrollLeft / (128 * z)) - 1);
  const vx1 = Math.min(127, Math.ceil((stage.scrollLeft + stage.clientWidth) / (128 * z)) + 1);
  const vy0 = Math.max(0, Math.floor(stage.scrollTop / (128 * z)) - 1);
  const vy1 = Math.min(15, Math.ceil((stage.scrollTop + stage.clientHeight) / (128 * z)) + 1);

  const sky = rgbCss(state.paletteRgb[1]?.[0] || [0, 0, 0]);
  ctx.fillStyle = sky;
  ctx.fillRect(vx0 * 128 * z, vy0 * 128 * z, (vx1 - vx0 + 1) * 128 * z, (vy1 - vy0 + 1) * 128 * z);

  const showBg = $("#visBg").checked;
  const showFg = $("#visFg").checked;
  const showCol = $("#visCol").checked;
  const showGrid = $("#visGrid").checked;
  const showObjs = $("#visObjs").checked;
  const showRings = $("#visRings").checked;
  const showBounds = $("#visBounds").checked;

  const chunkPx = 128 * z;

  for (let row = vy0; row <= vy1; row++) {
    for (let col = vx0; col <= vx1; col++) {
      const dx = col * chunkPx;
      const dy = row * chunkPx;
      if (showBg) {
        const bgId = state.level.bg[row][col];
        if (bgId > 0) ctx.drawImage(getChunkCanvas(bgId, false), dx, dy, chunkPx, chunkPx);
      }
      if (showFg) {
        const fgId = state.level.fg[row][col];
        if (fgId > 0) ctx.drawImage(getChunkCanvas(fgId, false), dx, dy, chunkPx, chunkPx);
      }
      if (showCol) {
        const fgId = state.level.fg[row][col];
        const ch = state.tileset.chunks[fgId];
        if (ch) {
          const blkPx = 16 * z;
          for (let by = 0; by < 8; by++) {
            for (let bx = 0; bx < 8; bx++) {
              const s1 = (ch[by * 8 + bx] >> 14) & 3;
              if (s1 === 0) continue;
              ctx.fillStyle = s1 === 1 ? "rgba(16,185,129,0.38)" : s1 === 2 ? "rgba(59,130,246,0.38)" : "rgba(245,158,11,0.42)";
              ctx.fillRect(dx + bx * blkPx, dy + by * blkPx, blkPx, blkPx);
            }
          }
        }
      }
      if (showGrid) {
        ctx.strokeStyle = "rgba(255,255,255,0.12)";
        ctx.lineWidth = 1;
        ctx.strokeRect(dx + 0.5, dy + 0.5, chunkPx, chunkPx);
      }
    }
  }

  if (showBounds && state.level.bounds) {
    const b = state.level.bounds;
    ctx.strokeStyle = "#f43f5e";
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(b.xstart * z, Math.max(0, b.ystart) * z, (b.xend - b.xstart) * z, (b.yend - Math.max(0, b.ystart)) * z);
    ctx.setLineDash([]);
  }

  if (showRings) {
    state.level.rings.forEach((rg, idx) => {
      const sel = state.selectedEntity?.type === "ring" && state.selectedEntity.index === idx;
      for (let i = 0; i < rg.count; i++) {
        const rx = (rg.x + (rg.vertical ? 0 : i * 24)) * z;
        const ry = (rg.y + (rg.vertical ? i * 24 : 0)) * z;
        ctx.fillStyle = sel ? "#38bdf8" : "#facc15";
        ctx.beginPath();
        ctx.moveTo(rx, ry - 7 * z);
        ctx.lineTo(rx + 6 * z, ry);
        ctx.lineTo(rx, ry + 7 * z);
        ctx.lineTo(rx - 6 * z, ry);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = "#000";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
    });
  }

  if (showObjs) {
    ctx.font = `${Math.max(10, Math.round(10 * z))}px monospace`;
    state.level.objects.forEach((obj, idx) => {
      const sel = state.selectedEntity?.type === "object" && state.selectedEntity.index === idx;
      const ox = obj.x * z;
      const oy = obj.y * z;
      const sz = Math.max(12, 16 * z);
      ctx.fillStyle = sel ? "rgba(59,130,246,0.9)" : "rgba(239,68,68,0.8)";
      ctx.fillRect(ox - sz / 2, oy - sz / 2, sz, sz);
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = sel ? 2 : 1;
      ctx.strokeRect(ox - sz / 2, oy - sz / 2, sz, sz);
      if (z >= 0.75) {
        ctx.fillStyle = "#fff";
        ctx.fillText(`$${obj.id.toString(16).padStart(2, "0").toUpperCase()}`, ox + sz / 2 + 3, oy + 3);
      }
    });
  }

  // Start position
  const st = state.level.start;
  if (st) {
    ctx.fillStyle = "#10b981";
    ctx.beginPath();
    ctx.arc(st.x * z, st.y * z, Math.max(8, 10 * z), 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.stroke();
  }
}

function buildChunkPalette() {
  const container = $("#chunkPalette");
  container.innerHTML = "";
  const count = state.tileset.chunks.length;
  for (let i = 0; i < count; i++) {
    const item = document.createElement("div");
    item.className = "chunk-item" + (i === state.selectedChunk ? " selected" : "");
    item.dataset.id = String(i);
    const preview = document.createElement("canvas");
    preview.width = 64;
    preview.height = 64;
    const ctx = preview.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(getChunkCanvas(i, true), 0, 0, 64, 64);
    const lbl = document.createElement("span");
    lbl.textContent = i.toString(16).padStart(2, "0").toUpperCase();
    item.append(preview, lbl);
    item.addEventListener("click", () => {
      state.selectedChunk = i;
      state.editChunkId = i;
      $("#selectedChunkLabel").textContent = `#${i.toString(16).padStart(2, "0").toUpperCase()}`;
      $$("#chunkPalette .chunk-item").forEach((el) => el.classList.toggle("selected", Number(el.dataset.id) === i));
      renderChunkEditor();
    });
    container.appendChild(item);
  }
}

function populateSelectors() {
  const zSel = $("#zoneSelect");
  zSel.innerHTML = "";
  for (const z of state.world.zones) {
    const opt = document.createElement("option");
    opt.value = z.id;
    opt.textContent = `${z.id} — ${z.title}`;
    zSel.appendChild(opt);
  }
  zSel.value = state.zoneId;
  populateActSelector();
  updateStatusPills();
}

function populateActSelector() {
  const z = state.world.zones.find((item) => item.id === state.zoneId);
  const aSel = $("#actSelect");
  aSel.innerHTML = "";
  if (!z) return;
  for (const a of z.acts) {
    const opt = document.createElement("option");
    opt.value = String(a.act);
    opt.textContent = a.name || `Act ${a.act}`;
    aSel.appendChild(opt);
  }
  if (!z.acts.some((a) => a.act === state.act)) {
    state.act = z.acts[0]?.act || 1;
  }
  aSel.value = String(state.act);
}

function updateStatusPills() {
  const z = state.world.zones.find((item) => item.id === state.zoneId);
  if (!z) return;
  const a = z.acts.find((item) => item.act === state.act);
  const zPill = $("#toggleZoneStatus");
  const aPill = $("#toggleActStatus");
  const gPill = $("#toggleGfxStatus");

  zPill.dataset.status = z.status || "wip";
  zPill.textContent = `Zone: ${(z.status || "wip").toUpperCase()}`;
  const aSt = a?.status || "wip";
  aPill.dataset.status = aSt;
  aPill.textContent = `Level: ${aSt.toUpperCase()}`;
  const gSt = z.graphics_status || "wip";
  gPill.dataset.status = gSt;
  gPill.textContent = `Gfx: ${gSt.toUpperCase()}`;
}

async function loadZoneAndAct(zoneId, act) {
  state.zoneId = zoneId;
  state.act = act;
  state.selectedEntity = null;
  state.undoStack = [];
  state.redoStack = [];
  setStatus(`Loading ${zoneId} Act ${act}…`);

  const z = state.world.zones.find((item) => item.id === zoneId);
  const tsZone = z?.tileset_source || zoneId;

  const [lvl, ts] = await Promise.all([
    apiGet(`/api/level/${zoneId}/${act}`),
    apiGet(`/api/tileset/${tsZone}`),
  ]);
  state.level = lvl;
  state.tileset = ts;
  state.levelDirty = false;
  state.tilesetDirty = false;
  state.decodedTiles = decodeTilesFromB64(ts.tiles_b64);
  rebuildPaletteCache();
  buildChunkPalette();
  drawLevelCanvas();
  renderInspector();
  renderChunkEditor();
  renderBlockLibrary();
  renderBlockEditor();
  renderTileLibrary();
  renderTileEditor();
  renderPaletteEditor();
  updateStatusPills();
  setStatus(`Ready — ${zoneId} Act ${act}`);
}

function pushUndo() {
  state.undoStack.push(JSON.stringify({ fg: state.level.fg, bg: state.level.bg }));
  if (state.undoStack.length > 40) state.undoStack.shift();
  state.redoStack = [];
}

function undo() {
  if (!state.undoStack.length) return;
  state.redoStack.push(JSON.stringify({ fg: state.level.fg, bg: state.level.bg }));
  const prev = JSON.parse(state.undoStack.pop());
  state.level.fg = prev.fg;
  state.level.bg = prev.bg;
  state.levelDirty = true;
  drawLevelCanvas();
}

function redo() {
  if (!state.redoStack.length) return;
  state.undoStack.push(JSON.stringify({ fg: state.level.fg, bg: state.level.bg }));
  const next = JSON.parse(state.redoStack.pop());
  state.level.fg = next.fg;
  state.level.bg = next.bg;
  state.levelDirty = true;
  drawLevelCanvas();
}

function renderInspector() {
  const body = $("#inspectorBody");
  if (!state.level) return;

  if (state.selectedEntity?.type === "object") {
    const obj = state.level.objects[state.selectedEntity.index];
    if (!obj) {
      state.selectedEntity = null;
      return renderInspector();
    }
    const opts = Object.entries(state.objectNames)
      .map(([hex, name]) => `<option value="${parseInt(hex, 16)}" ${parseInt(hex, 16) === obj.id ? "selected" : ""}>$${hex} — ${name}</option>`)
      .join("");
    body.innerHTML = `
      <label class="stack-field"><span>Object Type</span><select id="inspObjId">${opts}</select></label>
      <label class="stack-field"><span>Hex ID</span><input id="inspObjHex" type="text" value="${obj.id.toString(16).padStart(2, "0").toUpperCase()}"></label>
      <label class="stack-field"><span>Subtype (Hex)</span><input id="inspObjSub" type="text" value="${obj.subtype.toString(16).padStart(2, "0").toUpperCase()}"></label>
      <label class="stack-field"><span>X</span><input id="inspObjX" type="number" value="${obj.x}"></label>
      <label class="stack-field"><span>Y</span><input id="inspObjY" type="number" value="${obj.y}"></label>
      <label class="check-row"><input id="inspObjXF" type="checkbox" ${obj.x_flip ? "checked" : ""}> X-Flip</label>
      <label class="check-row"><input id="inspObjYF" type="checkbox" ${obj.y_flip ? "checked" : ""}> Y-Flip</label>
      <button type="button" class="btn small danger" id="inspDelBtn">Delete Object</button>
    `;
    $("#inspObjId").onchange = (e) => { obj.id = Number(e.target.value); state.levelDirty = true; renderInspector(); drawLevelCanvas(); };
    $("#inspObjHex").onchange = (e) => { obj.id = parseInt(e.target.value, 16) & 0xFF; state.levelDirty = true; drawLevelCanvas(); };
    $("#inspObjSub").onchange = (e) => { obj.subtype = parseInt(e.target.value, 16) & 0xFF; state.levelDirty = true; };
    $("#inspObjX").onchange = (e) => { obj.x = Number(e.target.value); state.levelDirty = true; drawLevelCanvas(); };
    $("#inspObjY").onchange = (e) => { obj.y = Number(e.target.value); state.levelDirty = true; drawLevelCanvas(); };
    $("#inspObjXF").onchange = (e) => { obj.x_flip = e.target.checked; state.levelDirty = true; };
    $("#inspObjYF").onchange = (e) => { obj.y_flip = e.target.checked; state.levelDirty = true; };
    $("#inspDelBtn").onclick = () => { state.level.objects.splice(state.selectedEntity.index, 1); state.selectedEntity = null; state.levelDirty = true; renderInspector(); drawLevelCanvas(); };
    return;
  }

  if (state.selectedEntity?.type === "ring") {
    const rg = state.level.rings[state.selectedEntity.index];
    if (!rg) {
      state.selectedEntity = null;
      return renderInspector();
    }
    body.innerHTML = `
      <label class="stack-field"><span>Count (1–8)</span><input id="inspRngCnt" type="number" min="1" max="8" value="${rg.count}"></label>
      <label class="stack-field"><span>X</span><input id="inspRngX" type="number" value="${rg.x}"></label>
      <label class="stack-field"><span>Y</span><input id="inspRngY" type="number" value="${rg.y}"></label>
      <label class="check-row"><input id="inspRngV" type="checkbox" ${rg.vertical ? "checked" : ""}> Vertical Row</label>
      <button type="button" class="btn small danger" id="inspDelBtn">Delete Rupee Group</button>
    `;
    $("#inspRngCnt").onchange = (e) => { rg.count = Math.max(1, Math.min(8, Number(e.target.value))); state.levelDirty = true; drawLevelCanvas(); };
    $("#inspRngX").onchange = (e) => { rg.x = Number(e.target.value); state.levelDirty = true; drawLevelCanvas(); };
    $("#inspRngY").onchange = (e) => { rg.y = Number(e.target.value); state.levelDirty = true; drawLevelCanvas(); };
    $("#inspRngV").onchange = (e) => { rg.vertical = e.target.checked; state.levelDirty = true; drawLevelCanvas(); };
    $("#inspDelBtn").onclick = () => { state.level.rings.splice(state.selectedEntity.index, 1); state.selectedEntity = null; state.levelDirty = true; renderInspector(); drawLevelCanvas(); };
    return;
  }

  const b = state.level.bounds;
  body.innerHTML = `
    <label class="stack-field"><span>X Start</span><input id="bndXs" type="number" value="${b.xstart}"></label>
    <label class="stack-field"><span>X End</span><input id="bndXe" type="number" value="${b.xend}"></label>
    <label class="stack-field"><span>Y Start</span><input id="bndYs" type="number" value="${b.ystart}"></label>
    <label class="stack-field"><span>Y End</span><input id="bndYe" type="number" value="${b.yend}"></label>
  `;
  ["bndXs", "bndXe", "bndYs", "bndYe"].forEach((id, i) => {
    const key = ["xstart", "xend", "ystart", "yend"][i];
    $(`#${id}`).onchange = (e) => {
      b[key] = Number(e.target.value);
      state.levelDirty = true;
      drawLevelCanvas();
    };
  });
}

// --- Chunk & Block Composer ---
function renderChunkEditor() {
  if (!state.tileset) return;
  const cid = state.editChunkId;
  $("#chunkEditId").textContent = `#${cid.toString(16).padStart(2, "0").toUpperCase()}`;
  const canvas = $("#chunkEditCanvas");
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = rgbCss(state.paletteRgb[1][0]);
  ctx.fillRect(0, 0, 384, 384);
  ctx.drawImage(getChunkCanvas(cid, true), 0, 0, 384, 384);
  ctx.strokeStyle = "rgba(255,255,255,0.22)";
  for (let i = 0; i <= 8; i++) {
    ctx.beginPath();
    ctx.moveTo(i * 48, 0);
    ctx.lineTo(i * 48, 384);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, i * 48);
    ctx.lineTo(384, i * 48);
    ctx.stroke();
  }
}

function renderBlockEditor() {
  if (!state.tileset) return;
  const bid = state.editBlockId;
  $("#blockEditId").textContent = `#${bid.toString(16).padStart(3, "0").toUpperCase()}`;
  const canvas = $("#blockEditCanvas");
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(16, 16);
  drawBlockIntoImageData(img.data, 16, 0, 0, bid, false, false, true);
  const tmp = document.createElement("canvas");
  tmp.width = 16;
  tmp.height = 16;
  tmp.getContext("2d").putImageData(img, 0, 0);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(tmp, 0, 0, 128, 128);
  ctx.strokeStyle = "rgba(255,255,255,0.3)";
  ctx.strokeRect(64, 0, 64, 128);
  ctx.strokeRect(0, 64, 128, 64);
}

function renderBlockLibrary() {
  const lib = $("#blockLibrary");
  lib.innerHTML = "";
  const blocks = state.tileset.blocks;
  for (let i = 0; i < blocks.length; i++) {
    const c = document.createElement("canvas");
    c.width = 32;
    c.height = 32;
    c.className = "lib-item" + (i === state.editBlockId ? " selected" : "");
    c.title = `Block $${i.toString(16).padStart(3, "0").toUpperCase()}`;
    const tmp = document.createElement("canvas");
    tmp.width = 16;
    tmp.height = 16;
    const tctx = tmp.getContext("2d");
    const img = tctx.createImageData(16, 16);
    drawBlockIntoImageData(img.data, 16, 0, 0, i, false, false, true);
    tctx.putImageData(img, 0, 0);
    const ctx = c.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(tmp, 0, 0, 32, 32);
    c.onclick = () => {
      state.editBlockId = i;
      renderBlockEditor();
      $$("#blockLibrary .lib-item").forEach((el, idx) => el.classList.toggle("selected", idx === i));
    };
    lib.appendChild(c);
  }
}

// --- 8x8 Tile & Palette Editor ---
function renderTileEditor() {
  if (!state.tileset) return;
  const tid = state.editTileId;
  $("#tileEditId").textContent = `#${tid.toString(16).padStart(3, "0").toUpperCase()}`;
  const line = Number($("#tilePreviewLine").value);
  const pal = state.paletteRgb[line] || state.paletteRgb[0];
  const tile = state.decodedTiles[tid] || new Uint8Array(64);

  const canvas = $("#tileEditCanvas");
  const ctx = canvas.getContext("2d");
  for (let y = 0; y < 8; y++) {
    for (let x = 0; x < 8; x++) {
      const ci = tile[y * 8 + x];
      ctx.fillStyle = ci === 0 ? "#111" : rgbCss(pal[ci]);
      ctx.fillRect(x * 32, y * 32, 32, 32);
      ctx.strokeStyle = "rgba(255,255,255,0.12)";
      ctx.strokeRect(x * 32, y * 32, 32, 32);
    }
  }

  const sw = $("#tileColorSwatches");
  sw.innerHTML = "";
  for (let i = 0; i < 16; i++) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "swatch" + (i === state.selectedColorIdx ? " selected" : "");
    b.style.background = i === 0 ? "repeating-conic-gradient(#333 0% 25%, #111 0% 50%) 50% / 10px 10px" : rgbCss(pal[i]);
    b.title = `Index ${i}`;
    b.onclick = () => {
      state.selectedColorIdx = i;
      renderTileEditor();
    };
    sw.appendChild(b);
  }
}

function renderTileLibrary() {
  const lib = $("#tileLibrary");
  lib.innerHTML = "";
  const line = Number($("#tilePreviewLine").value);
  const pal = state.paletteRgb[line] || state.paletteRgb[0];
  for (let i = 0; i < state.decodedTiles.length; i++) {
    const c = document.createElement("canvas");
    c.width = 24;
    c.height = 24;
    c.className = "lib-item" + (i === state.editTileId ? " selected" : "");
    c.title = `Tile $${i.toString(16).padStart(3, "0").toUpperCase()}`;
    const tmp = document.createElement("canvas");
    tmp.width = 8;
    tmp.height = 8;
    const tctx = tmp.getContext("2d");
    const img = tctx.createImageData(8, 8);
    const tile = state.decodedTiles[i];
    for (let p = 0; p < 64; p++) {
      const ci = tile[p];
      const rgb = ci === 0 ? pal[0] : pal[ci];
      img.data[p * 4] = rgb[0];
      img.data[p * 4 + 1] = rgb[1];
      img.data[p * 4 + 2] = rgb[2];
      img.data[p * 4 + 3] = 255;
    }
    tctx.putImageData(img, 0, 0);
    const ctx = c.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(tmp, 0, 0, 24, 24);
    c.onclick = () => {
      state.editTileId = i;
      renderTileEditor();
      $$("#tileLibrary .lib-item").forEach((el, idx) => el.classList.toggle("selected", idx === i));
    };
    lib.appendChild(c);
  }
}

function renderPaletteEditor() {
  if (!state.tileset) return;
  const rows = $("#paletteRows");
  rows.innerHTML = "";
  state.tileset.palettes.forEach((line, lIdx) => {
    const row = document.createElement("div");
    row.className = "pal-row";
    const lbl = document.createElement("span");
    lbl.className = "pal-row-label";
    lbl.textContent = `Line ${lIdx}`;
    row.appendChild(lbl);
    line.forEach((w, cIdx) => {
      const sw = document.createElement("button");
      sw.type = "button";
      sw.className = "swatch" + (lIdx === state.selectedPalLine && cIdx === state.selectedColorIdx ? " selected" : "");
      sw.style.background = rgbCss(genesisToRgb(w));
      sw.onclick = () => {
        state.selectedPalLine = lIdx;
        state.selectedColorIdx = cIdx;
        renderPaletteEditor();
      };
      row.appendChild(sw);
    });
    rows.appendChild(row);
  });

  const w = state.tileset.palettes[state.selectedPalLine][state.selectedColorIdx];
  const r = (w >> 1) & 7;
  const g = (w >> 5) & 7;
  const b = (w >> 9) & 7;
  $("#selColorLabel").textContent = `Line ${state.selectedPalLine}, Index ${state.selectedColorIdx}`;
  $("#rgbR").value = r; $("#rgbRVal").textContent = r;
  $("#rgbG").value = g; $("#rgbGVal").textContent = g;
  $("#rgbB").value = b; $("#rgbBVal").textContent = b;
  $("#genesisHex").textContent = `$${w.toString(16).padStart(4, "0").toUpperCase()}`;
}

// --- World & Campaign Manager ---
function renderWorldManager() {
  if (!state.world) return;
  const cards = $("#zoneCards");
  cards.innerHTML = "";

  for (const z of state.world.zones) {
    if (state.worldFilter !== "all" && z.status !== state.worldFilter && z.graphics_status !== state.worldFilter) {
      continue;
    }
    const card = document.createElement("div");
    card.className = "zone-card";
    card.innerHTML = `
      <div class="zone-card-top">
        <div>
          <strong>${z.id}</strong> — <span>${z.title}</span>
          ${z.custom ? '<span class="badge">CUSTOM</span>' : ""}
        </div>
        <div class="status-pills">
          <button type="button" class="pill-btn z-st" data-status="${z.status}">Zone: ${z.status.toUpperCase()}</button>
          <button type="button" class="pill-btn g-st" data-status="${z.graphics_status}">Gfx: ${z.graphics_status.toUpperCase()}</button>
          <button type="button" class="btn small add-act-btn">+ Act</button>
        </div>
      </div>
      <div class="zone-acts-row"></div>
    `;

    card.querySelector(".z-st").onclick = async () => {
      z.status = z.status === "wip" ? "settled" : "wip";
      await apiPost("/api/world", state.world);
      renderWorldManager();
      updateStatusPills();
    };
    card.querySelector(".g-st").onclick = async () => {
      z.graphics_status = z.graphics_status === "wip" ? "settled" : "wip";
      await apiPost("/api/world", state.world);
      renderWorldManager();
      updateStatusPills();
    };
    card.querySelector(".add-act-btn").onclick = async () => {
      if (z.acts.length >= 2) {
        alert("Sonic 2 supports up to 2 acts per zone slot (add another custom zone slot for more acts).");
        return;
      }
      const nextAct = z.acts.length + 1;
      const key = `${z.id}_${nextAct}`;
      z.acts.push({ act: nextAct, key, name: `Act ${nextAct}`, status: "wip", modified: false });
      state.world.campaign_order.push(key);
      await apiPost("/api/world", state.world);
      populateSelectors();
      renderWorldManager();
    };

    const actsRow = card.querySelector(".zone-acts-row");
    for (const a of z.acts) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pill-btn";
      btn.dataset.status = a.status;
      btn.textContent = `${a.key}: ${a.status.toUpperCase()}`;
      btn.onclick = async () => {
        a.status = a.status === "wip" ? "settled" : "wip";
        await apiPost("/api/world", state.world);
        renderWorldManager();
        updateStatusPills();
      };
      actsRow.appendChild(btn);
    }
    cards.appendChild(card);
  }

  const camp = $("#campaignList");
  camp.innerHTML = "";
  state.world.campaign_order.forEach((key, idx) => {
    const row = document.createElement("div");
    row.className = "campaign-item";
    row.innerHTML = `
      <span><strong>${idx + 1}.</strong> ${key}</span>
      <div>
        <button type="button" class="btn small up-btn">↑</button>
        <button type="button" class="btn small dn-btn">↓</button>
        <button type="button" class="btn small open-btn">Open</button>
      </div>
    `;
    row.querySelector(".up-btn").onclick = async () => {
      if (idx === 0) return;
      [state.world.campaign_order[idx - 1], state.world.campaign_order[idx]] = [state.world.campaign_order[idx], state.world.campaign_order[idx - 1]];
      await apiPost("/api/world", state.world);
      renderWorldManager();
    };
    row.querySelector(".dn-btn").onclick = async () => {
      if (idx >= state.world.campaign_order.length - 1) return;
      [state.world.campaign_order[idx + 1], state.world.campaign_order[idx]] = [state.world.campaign_order[idx], state.world.campaign_order[idx + 1]];
      await apiPost("/api/world", state.world);
      renderWorldManager();
    };
    row.querySelector(".open-btn").onclick = async () => {
      const [zid, actS] = key.split("_");
      await loadZoneAndAct(zid, Number(actS));
      populateSelectors();
      switchMode("level");
    };
    camp.appendChild(row);
  });
}

function switchMode(mode) {
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  $$(".mode-panel").forEach((p) => p.classList.toggle("active", p.id === `mode-${mode}`));
  if (mode === "world") renderWorldManager();
  if (mode === "level") drawLevelCanvas();
}

async function saveAll() {
  setStatus("Saving…");
  if (state.levelDirty && state.level) {
    await apiPost(`/api/level/${state.zoneId}/${state.act}`, state.level);
    state.levelDirty = false;
  }
  if (state.tilesetDirty && state.tileset) {
    const z = state.world.zones.find((item) => item.id === state.zoneId);
    const tsZone = z?.tileset_source || state.zoneId;
    state.tileset.tiles_b64 = encodeTilesToB64(state.decodedTiles);
    await apiPost(`/api/tileset/${tsZone}`, state.tileset);
    state.tilesetDirty = false;
  }
  await apiPost("/api/world", state.world);
  setStatus(`Saved ${state.zoneId} Act ${state.act}`);
}

async function runBuild(launch) {
  await saveAll();
  setStatus(launch ? "Building ROM & launching BlastEm…" : "Building ROM…");
  try {
    const res = await apiPost("/api/build", { launch });
    $("#buildLog").textContent = (res.stdout || "") + (res.stderr || "");
    if (!launch || !res.ok) $("#buildDialog").showModal();
    setStatus(res.ok ? (launch ? "ROM built & BlastEm launched!" : "ROM build succeeded!") : "Build failed");
  } catch (err) {
    $("#buildLog").textContent = String(err);
    $("#buildDialog").showModal();
    setStatus("Build failed");
  }
}

function wireEvents() {
  $$(".tab-btn").forEach((btn) => {
    btn.onclick = () => switchMode(btn.dataset.mode);
  });

  $("#zoneSelect").onchange = async (e) => {
    state.zoneId = e.target.value;
    populateActSelector();
    await loadZoneAndAct(state.zoneId, state.act);
  };
  $("#actSelect").onchange = async (e) => {
    await loadZoneAndAct(state.zoneId, Number(e.target.value));
  };

  $("#toggleZoneStatus").onclick = async () => {
    const z = state.world.zones.find((i) => i.id === state.zoneId);
    z.status = z.status === "wip" ? "settled" : "wip";
    await apiPost("/api/world", state.world);
    updateStatusPills();
  };
  $("#toggleActStatus").onclick = async () => {
    const z = state.world.zones.find((i) => i.id === state.zoneId);
    const a = z.acts.find((i) => i.act === state.act);
    a.status = a.status === "wip" ? "settled" : "wip";
    await apiPost("/api/world", state.world);
    updateStatusPills();
  };
  $("#toggleGfxStatus").onclick = async () => {
    const z = state.world.zones.find((i) => i.id === state.zoneId);
    z.graphics_status = z.graphics_status === "wip" ? "settled" : "wip";
    await apiPost("/api/world", state.world);
    updateStatusPills();
  };

  $$(".tool-btn").forEach((b) => {
    b.onclick = () => {
      state.tool = b.dataset.tool;
      $$(".tool-btn").forEach((el) => el.classList.toggle("active", el === b));
    };
  });
  $$(".seg-btn[data-layer]").forEach((b) => {
    b.onclick = () => {
      state.targetLayer = b.dataset.layer;
      $$(".seg-btn[data-layer]").forEach((el) => el.classList.toggle("active", el === b));
    };
  });

  ["visBg", "visFg", "visCol", "visGrid", "visObjs", "visRings", "visBounds"].forEach((id) => {
    $(`#${id}`).onchange = drawLevelCanvas;
  });

  $("#zoomInBtn").onclick = () => { state.zoom = Math.min(4, state.zoom * 2); $("#zoomLabel").textContent = `${Math.round(state.zoom * 100)}%`; drawLevelCanvas(); };
  $("#zoomOutBtn").onclick = () => { state.zoom = Math.max(0.25, state.zoom / 2); $("#zoomLabel").textContent = `${Math.round(state.zoom * 100)}%`; drawLevelCanvas(); };
  $("#undoBtn").onclick = undo;
  $("#redoBtn").onclick = redo;

  $("#levelStage").addEventListener("scroll", drawLevelCanvas);

  const lc = $("#levelCanvas");
  const getCoords = (e) => {
    const r = lc.getBoundingClientRect();
    const px = Math.floor((e.clientX - r.left) / state.zoom);
    const py = Math.floor((e.clientY - r.top) / state.zoom);
    return { px, py, cx: Math.max(0, Math.min(127, px >> 7)), cy: Math.max(0, Math.min(15, py >> 7)) };
  };

  const paintChunkAt = (cx, cy, val) => {
    const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
    if (grid[cy][cx] !== val) {
      grid[cy][cx] = val;
      state.levelDirty = true;
      drawLevelCanvas();
    }
  };

  lc.addEventListener("mousedown", (e) => {
    const { px, py, cx, cy } = getCoords(e);
    if (state.tool === "paint" || state.tool === "erase") {
      pushUndo();
      state.isPainting = true;
      paintChunkAt(cx, cy, state.tool === "erase" ? 0 : state.selectedChunk);
    } else if (state.tool === "pick") {
      const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
      state.selectedChunk = grid[cy][cx];
      buildChunkPalette();
    } else if (state.tool === "rect") {
      state.rectStart = { cx, cy };
    } else if (state.tool === "start") {
      state.level.start = { x: px, y: py };
      state.levelDirty = true;
      drawLevelCanvas();
    } else if (state.tool === "object") {
      const hit = state.level.objects.findIndex((o) => Math.abs(o.x - px) < 14 && Math.abs(o.y - py) < 14);
      if (hit >= 0) {
        state.selectedEntity = { type: "object", index: hit };
        state.draggingEntity = true;
      } else {
        state.level.objects.push({ x: px, y: py, id: 0x26, subtype: 0, respawn: false, x_flip: false, y_flip: false, remember: false });
        state.selectedEntity = { type: "object", index: state.level.objects.length - 1 };
        state.levelDirty = true;
      }
      renderInspector();
      drawLevelCanvas();
    } else if (state.tool === "ring") {
      const hit = state.level.rings.findIndex((rg) => Math.abs(rg.x - px) < 14 && Math.abs(rg.y - py) < 14);
      if (hit >= 0) {
        state.selectedEntity = { type: "ring", index: hit };
        state.draggingEntity = true;
      } else {
        state.level.rings.push({ x: px, y: py, count: 3, vertical: false });
        state.selectedEntity = { type: "ring", index: state.level.rings.length - 1 };
        state.levelDirty = true;
      }
      renderInspector();
      drawLevelCanvas();
    }
  });

  lc.addEventListener("mousemove", (e) => {
    const { px, py, cx, cy } = getCoords(e);
    $("#levelHud").textContent = `X: ${px}, Y: ${py} | Chunk: ${cx}, ${cy}`;
    if (state.isPainting && (state.tool === "paint" || state.tool === "erase")) {
      paintChunkAt(cx, cy, state.tool === "erase" ? 0 : state.selectedChunk);
    } else if (state.draggingEntity && state.selectedEntity) {
      const list = state.selectedEntity.type === "object" ? state.level.objects : state.level.rings;
      const ent = list[state.selectedEntity.index];
      if (ent) {
        ent.x = px;
        ent.y = py;
        state.levelDirty = true;
        drawLevelCanvas();
      }
    }
  });

  window.addEventListener("mouseup", (e) => {
    if (state.rectStart && state.tool === "rect") {
      const { cx, cy } = getCoords(e);
      pushUndo();
      const x0 = Math.min(state.rectStart.cx, cx);
      const x1 = Math.max(state.rectStart.cx, cx);
      const y0 = Math.min(state.rectStart.cy, cy);
      const y1 = Math.max(state.rectStart.cy, cy);
      const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
      for (let y = y0; y <= y1; y++) {
        for (let x = x0; x <= x1; x++) grid[y][x] = state.selectedChunk;
      }
      state.rectStart = null;
      state.levelDirty = true;
      drawLevelCanvas();
    }
    state.isPainting = false;
    state.draggingEntity = false;
  });

  // Chunk composer click
  $("#chunkEditCanvas").addEventListener("mousedown", (e) => {
    const r = e.target.getBoundingClientRect();
    const bx = Math.floor((e.clientX - r.left) / 48);
    const by = Math.floor((e.clientY - r.top) / 48);
    if (bx < 0 || bx > 7 || by < 0 || by > 7) return;
    const s1 = Number($("#chunkSolid1").value);
    const s2 = Number($("#chunkSolid2").value);
    const hf = $("#chunkBlkHFlip").checked ? 1 : 0;
    const vf = $("#chunkBlkVFlip").checked ? 1 : 0;
    state.tileset.chunks[state.editChunkId][by * 8 + bx] = (s1 << 14) | (s2 << 12) | (vf << 11) | (hf << 10) | (state.editBlockId & 0x3FF);
    state.tilesetDirty = true;
    state.chunkCacheFg.delete(state.editChunkId);
    state.chunkCacheBg.delete(state.editChunkId);
    renderChunkEditor();
    buildChunkPalette();
    drawLevelCanvas();
  });

  // Block composer click
  $("#blockEditCanvas").addEventListener("mousedown", (e) => {
    const r = e.target.getBoundingClientRect();
    const tx = Math.floor((e.clientX - r.left) / 64);
    const ty = Math.floor((e.clientY - r.top) / 64);
    if (tx < 0 || tx > 1 || ty < 0 || ty > 1) return;
    const pal = Number($("#blockPalLine").value);
    const hf = $("#blockTileHFlip").checked ? 1 : 0;
    const vf = $("#blockTileVFlip").checked ? 1 : 0;
    const prio = $("#blockTilePrio").checked ? 1 : 0;
    state.tileset.blocks[state.editBlockId][ty * 2 + tx] = (prio << 15) | (pal << 13) | (vf << 12) | (hf << 11) | (state.editTileId & 0x7FF);
    state.tilesetDirty = true;
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    renderBlockEditor();
    renderBlockLibrary();
    renderChunkEditor();
    buildChunkPalette();
    drawLevelCanvas();
  });

  // 8x8 Tile pixel paint
  $("#tileEditCanvas").addEventListener("mousedown", (e) => {
    const r = e.target.getBoundingClientRect();
    const px = Math.floor((e.clientX - r.left) / 32);
    const py = Math.floor((e.clientY - r.top) / 32);
    if (px < 0 || px > 7 || py < 0 || py > 7) return;
    state.decodedTiles[state.editTileId][py * 8 + px] = state.selectedColorIdx;
    state.tilesetDirty = true;
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    renderTileEditor();
    renderTileLibrary();
    renderBlockLibrary();
    renderChunkEditor();
    buildChunkPalette();
    drawLevelCanvas();
  });

  $("#tilePreviewLine").onchange = () => { renderTileEditor(); renderTileLibrary(); };

  ["rgbR", "rgbG", "rgbB"].forEach((id) => {
    $(`#${id}`).oninput = () => {
      const r = Number($("#rgbR").value);
      const g = Number($("#rgbG").value);
      const b = Number($("#rgbB").value);
      const word = (b << 9) | (g << 5) | (r << 1);
      state.tileset.palettes[state.selectedPalLine][state.selectedColorIdx] = word;
      state.tilesetDirty = true;
      rebuildPaletteCache();
      renderPaletteEditor();
      renderTileEditor();
      renderTileLibrary();
      renderBlockLibrary();
      renderChunkEditor();
      buildChunkPalette();
      drawLevelCanvas();
    };
  });

  $("#newChunkBtn").onclick = () => {
    if (state.tileset.chunks.length >= 256) return alert("Sonic 2 supports max 256 chunks per level.");
    state.tileset.chunks.push(new Array(64).fill(0));
    state.editChunkId = state.tileset.chunks.length - 1;
    state.tilesetDirty = true;
    buildChunkPalette();
    renderChunkEditor();
  };
  $("#newBlockBtn").onclick = () => {
    state.tileset.blocks.push([0, 0, 0, 0]);
    state.editBlockId = state.tileset.blocks.length - 1;
    state.tilesetDirty = true;
    renderBlockLibrary();
    renderBlockEditor();
  };
  $("#newTileBtn").onclick = () => {
    state.decodedTiles.push(new Uint8Array(64));
    state.editTileId = state.decodedTiles.length - 1;
    state.tilesetDirty = true;
    renderTileLibrary();
    renderTileEditor();
  };

  $$(".filter-group .seg-btn").forEach((b) => {
    b.onclick = () => {
      state.worldFilter = b.dataset.filter;
      $$(".filter-group .seg-btn").forEach((el) => el.classList.toggle("active", el === b));
      renderWorldManager();
    };
  });

  $("#openAddZoneBtn").onclick = () => {
    const slotSel = $("#newZoneSlot");
    slotSel.innerHTML = "";
    for (const s of state.world.available_slots || []) {
      const o = document.createElement("option");
      o.value = s;
      o.textContent = s;
      slotSel.appendChild(o);
    }
    const tsSel = $("#newZoneTileset");
    tsSel.innerHTML = "";
    for (const z of state.world.zones) {
      const o = document.createElement("option");
      o.value = z.id;
      o.textContent = `${z.id} (${z.title})`;
      tsSel.appendChild(o);
    }
    $("#addZoneDialog").showModal();
  };
  $("#cancelAddZoneBtn").onclick = () => $("#addZoneDialog").close();
  $("#addZoneForm").onsubmit = async (e) => {
    e.preventDefault();
    const res = await apiPost("/api/zone/add", {
      slot_id: $("#newZoneSlot").value,
      title: $("#newZoneTitle").value,
      levsel: $("#newZoneLevsel").value,
      tileset_source: $("#newZoneTileset").value,
      acts: Number($("#newZoneActs").value),
    });
    state.world = res.config;
    $("#addZoneDialog").close();
    populateSelectors();
    renderWorldManager();
  };

  $("#saveBtn").onclick = saveAll;
  $("#buildBtn").onclick = () => runBuild(false);
  $("#playBtn").onclick = () => runBuild(true);
  $("#closeBuildDialogBtn").onclick = () => $("#buildDialog").close();

  window.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      saveAll();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      undo();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      redo();
    }
  });
}

async function init() {
  wireEvents();
  const data = await apiGet("/api/world");
  state.world = data.config;
  state.objectNames = data.object_names;
  state.zoneSlots = data.zone_slots;
  populateSelectors();
  await loadZoneAndAct(state.zoneId, state.act);
}

init().catch((err) => {
  console.error(err);
  setStatus(`Error: ${err.message}`);
});
