const state = {
  world: null,
  objectNames: {},
  enemyCatalog: [],
  levelLimits: null,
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
  placeObjectId: 0x5C, // Default placement enemy: Blue Bot (Masher)
  zoom: 1,
  activeMode: "level",
  activeRailTab: "chunks",
  studioAction: "select", // "select" | "paint"
  activeTray: "chunks",
  undoStack: [],
  redoStack: [],
  tilesetUndoStack: [],
  tilesetRedoStack: [],
  rectStart: null,
  isPainting: false,
  isTilePainting: false,
  isChunkPainting: false,
  isCmpPainting: false,
  tileStroke: null,
  selectedEntity: null, // { type: 'object'|'ring', index }
  draggingEntity: false,
  worldFilter: "all",
  editChunkId: 0,
  editBlockId: 0,
  editTileId: 0,
  ctxCol: 0,
  ctxRow: 0,
  chunkSelBx: 0,
  chunkSelBy: 0,
  blockSelTx: 0,
  blockSelTy: 0,
  ctxHover: null,
  chunkHover: null,
  blockHover: null,
  tileHover: null,
  ctxFindCursor: -1,
  z2Catalog: null,
  z2BankCache: new Map(),
  z2BankId: 7,
  z2PalLine: 2,
  z2ColorMap: [0, 1, 4, 6],
  z2ActiveShade: 3,
  z2Trans0: false,
  z2Zoom: 3,
  z2ViewMode: "nes", // "nes" | "genesis"
  z2NesPalKey: "grass",
  z2ImportScale: 2,
  z2Selection: null, // { x, y, w, h } in 8x8 tile coords on 16x16 CHR sheet
  z2DragStart: null,
  z2Hover: null,
  z2EncountersData: null,
  z2SubMode: "encounters", // "encounters" | "raw"
  z2EncounterId: "forest",
  z2SelectedMtIndex: 0,
  z2MtPalLineMode: "auto", // "auto" | "1" | "2" | "3"
  z2MtExactColors: true,
  z2MtTrans0: false,
  z2MtManualMap: null,
  z2MtActiveShade: 1,
  isZ2ChunkPainting: false,
  z2DragEntry: null,
  z2DragLastCell: null,
  cmpModTileId: 0,
  cmpModPal: 2,
  cmpRefSource: "tileset",
  cmpRefBankId: 9,
  cmpRefTileId: 0xA0,
  cmpRefPal: 2,
  cmpShowDiff: false,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

const CHUNK_CANVAS_SIZE = 320;
const CHUNK_CELL = CHUNK_CANVAS_SIZE / 8; // 40
const BLOCK_CANVAS_SIZE = 224;
const BLOCK_CELL = BLOCK_CANVAS_SIZE / 2; // 112
const TILE_CANVAS_SIZE = 256;
const TILE_CELL = TILE_CANVAS_SIZE / 8; // 32

function hex2(n) {
  return n.toString(16).padStart(2, "0").toUpperCase();
}

function hex3(n) {
  return n.toString(16).padStart(3, "0").toUpperCase();
}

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

// --- Drill-down coordinate resolvers ---
function getChunkEntry(chunkId, bx, by) {
  const ch = state.tileset?.chunks[chunkId];
  const word = ch ? (ch[by * 8 + bx] ?? 0) : 0;
  return {
    word,
    blockId: word & 0x3FF,
    xFlip: Boolean((word >> 10) & 1),
    yFlip: Boolean((word >> 11) & 1),
    solid2: (word >> 12) & 3,
    solid1: (word >> 14) & 3,
  };
}

function getBlockEntry(blockId, tx, ty) {
  const blk = state.tileset?.blocks[blockId];
  const word = blk ? (blk[ty * 2 + tx] ?? 0) : 0;
  return {
    word,
    tileId: word & 0x7FF,
    xFlip: Boolean((word >> 11) & 1),
    yFlip: Boolean((word >> 12) & 1),
    palLine: (word >> 13) & 3,
    prio: Boolean((word >> 15) & 1),
  };
}

function drillInfoAtChunkLocal(chunkId, localX, localY) {
  const lx = Math.max(0, Math.min(127, Math.floor(localX)));
  const ly = Math.max(0, Math.min(127, Math.floor(localY)));
  const bx = lx >> 4;
  const by = ly >> 4;
  const ce = getChunkEntry(chunkId, bx, by);
  const rawTx = (lx >> 3) & 1;
  const rawTy = (ly >> 3) & 1;
  const tx = ce.xFlip ? 1 - rawTx : rawTx;
  const ty = ce.yFlip ? 1 - rawTy : rawTy;
  const be = getBlockEntry(ce.blockId, tx, ty);
  return { chunkId, bx, by, ce, tx, ty, rawTx, rawTy, be };
}

function drillInfoAtWorldPixel(px, py) {
  if (!state.level || !state.tileset) return null;
  const cx = Math.max(0, Math.min(127, Math.floor(px) >> 7));
  const cy = Math.max(0, Math.min(15, Math.floor(py) >> 7));
  const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
  const chunkId = grid[cy][cx];
  const localX = Math.max(0, Math.min(127, Math.floor(px) & 127));
  const localY = Math.max(0, Math.min(127, Math.floor(py) & 127));
  return { cx, cy, ...drillInfoAtChunkLocal(chunkId, localX, localY) };
}

function findFirstPlacementOfChunk(chunkId, layer = state.targetLayer) {
  if (!state.level) return null;
  const grid = layer === "fg" ? state.level.fg : state.level.bg;
  for (let row = 0; row < grid.length; row++) {
    for (let col = 0; col < grid[row].length; col++) {
      if (grid[row][col] === chunkId) return { col, row };
    }
  }
  return null;
}

function getAllPlacementsOfChunk(chunkId, layer = state.targetLayer) {
  const hits = [];
  if (!state.level) return hits;
  const grid = layer === "fg" ? state.level.fg : state.level.bg;
  for (let row = 0; row < grid.length; row++) {
    for (let col = 0; col < grid[row].length; col++) {
      if (grid[row][col] === chunkId) hits.push({ col, row });
    }
  }
  return hits;
}

function syncChunkControlsFromEntry(ce) {
  $("#chunkBlkHFlip").checked = ce.xFlip;
  $("#chunkBlkVFlip").checked = ce.yFlip;
  $("#chunkSolid1").value = String(ce.solid1);
  $("#chunkSolid2").value = String(ce.solid2);
}

function syncBlockControlsFromEntry(be) {
  $("#blockPalLine").value = String(be.palLine);
  $("#blockTileHFlip").checked = be.xFlip;
  $("#blockTileVFlip").checked = be.yFlip;
  $("#blockTilePrio").checked = be.prio;
  $("#tilePreviewLine").value = String(be.palLine);
  state.selectedPalLine = be.palLine;
}

function selectChunkCell(bx, by, txOverride = null, tyOverride = null) {
  state.chunkSelBx = Math.max(0, Math.min(7, bx));
  state.chunkSelBy = Math.max(0, Math.min(7, by));
  const ce = getChunkEntry(state.editChunkId, state.chunkSelBx, state.chunkSelBy);
  state.editBlockId = ce.blockId;
  syncChunkControlsFromEntry(ce);

  const tx = txOverride !== null ? txOverride : state.blockSelTx;
  const ty = tyOverride !== null ? tyOverride : state.blockSelTy;
  selectBlockCell(tx, ty);
}

function getStudioContextMatch() {
  if (!state.level) return { matches: false, otherLayerPos: null, otherLayer: "bg" };
  const activeGrid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
  const matches = activeGrid[state.ctxRow]?.[state.ctxCol] === state.editChunkId;
  if (matches) return { matches: true, otherLayerPos: null, otherLayer: null };
  const otherLayer = state.targetLayer === "fg" ? "bg" : "fg";
  return { matches: false, otherLayerPos: findFirstPlacementOfChunk(state.editChunkId, otherLayer), otherLayer };
}

function findDefaultCellInChunk(chunkId) {
  const ch = state.tileset?.chunks[chunkId];
  if (!ch) return { bx: 0, by: 0, tx: 0, ty: 0 };
  for (let by = 0; by < 8; by++) {
    for (let bx = 0; bx < 8; bx++) {
      const bid = ch[by * 8 + bx] & 0x3FF;
      if (bid !== 0) {
        const blk = state.tileset?.blocks[bid];
        if (blk) {
          for (let ty = 0; ty < 2; ty++) {
            for (let tx = 0; tx < 2; tx++) {
              if ((blk[ty * 2 + tx] & 0x7FF) !== 0) return { bx, by, tx, ty };
            }
          }
        }
        return { bx, by, tx: 0, ty: 0 };
      }
    }
  }
  return { bx: 0, by: 0, tx: 0, ty: 0 };
}

function selectBlockCell(tx, ty) {
  state.blockSelTx = Math.max(0, Math.min(1, tx));
  state.blockSelTy = Math.max(0, Math.min(1, ty));
  const be = getBlockEntry(state.editBlockId, state.blockSelTx, state.blockSelTy);
  state.editTileId = be.tileId;
  syncBlockControlsFromEntry(be);
  refreshStudioViews();
  if (state.activeTray === "palette") renderPaletteEditor();
}

function drillToWorld(px, py, switchToStudio = false) {
  const info = drillInfoAtWorldPixel(px, py);
  if (!info) return;
  state.ctxCol = info.cx;
  state.ctxRow = info.cy;
  state.selectedChunk = info.chunkId;
  state.editChunkId = info.chunkId;
  state.chunkSelBx = info.bx;
  state.chunkSelBy = info.by;
  state.editBlockId = info.ce.blockId;
  state.blockSelTx = info.tx;
  state.blockSelTy = info.ty;
  state.editTileId = info.be.tileId;
  syncChunkControlsFromEntry(info.ce);
  syncBlockControlsFromEntry(info.be);
  $("#selectedChunkLabel").textContent = `#${hex2(info.chunkId)}`;
  $$("#chunkPalette .chunk-item").forEach((el) => el.classList.toggle("selected", Number(el.dataset.id) === info.chunkId));
  if (switchToStudio) {
    switchMode("studio");
  } else {
    refreshStudioViews();
  }
}

function selectChunkInStudio(chunkId, locateInWorld = true) {
  const prevChunkId = state.editChunkId;
  state.editChunkId = chunkId;
  state.selectedChunk = chunkId;
  $("#selectedChunkLabel").textContent = `#${hex2(chunkId)}`;
  $$("#chunkPalette .chunk-item").forEach((el) => el.classList.toggle("selected", Number(el.dataset.id) === chunkId));
  if (locateInWorld) {
    state.ctxFindCursor = -1;
    const pos = findFirstPlacementOfChunk(chunkId);
    if (pos) {
      state.ctxCol = pos.col;
      state.ctxRow = pos.row;
      state.ctxFindCursor = 0;
    }
  }
  if (chunkId !== prevChunkId) {
    const def = findDefaultCellInChunk(chunkId);
    selectChunkCell(def.bx, def.by, def.tx, def.ty);
  } else {
    selectChunkCell(state.chunkSelBx, state.chunkSelBy, state.blockSelTx, state.blockSelTy);
  }
}

function computeUsageStats() {
  const tileBlocks = new Set();
  const blockChunks = new Set();
  const chunkBlockIds = new Set();
  const chunkTileIds = new Set();

  if (state.tileset) {
    const blocks = state.tileset.blocks;
    for (let bi = 0; bi < blocks.length; bi++) {
      const blk = blocks[bi];
      for (let t = 0; t < 4; t++) {
        if ((blk[t] & 0x7FF) === state.editTileId) tileBlocks.add(bi);
      }
    }
    const chunks = state.tileset.chunks;
    for (let ci = 0; ci < chunks.length; ci++) {
      const ch = chunks[ci];
      for (let b = 0; b < 64; b++) {
        if ((ch[b] & 0x3FF) === state.editBlockId) blockChunks.add(ci);
      }
    }
    const curChunk = chunks[state.editChunkId];
    if (curChunk) {
      for (let b = 0; b < 64; b++) {
        const bid = curChunk[b] & 0x3FF;
        chunkBlockIds.add(bid);
        const blk = blocks[bid];
        if (blk) {
          for (let t = 0; t < 4; t++) chunkTileIds.add(blk[t] & 0x7FF);
        }
      }
    }
  }
  return { tileBlocks, blockChunks, chunkBlockIds, chunkTileIds };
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
    const topY = Math.max(0, b.ystart) * z;
    const botY = b.yend * z;
    ctx.strokeStyle = "#f43f5e";
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(b.xstart * z, topY, (b.xend - b.xstart) * z, botY - topY);
    ctx.setLineDash([]);

    // Prominent LEVEL END wall at xend
    const endX = b.xend * z;
    ctx.strokeStyle = "#ef4444";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(endX, 0);
    ctx.lineTo(endX, h);
    ctx.stroke();
    ctx.font = "bold 11px monospace";
    const endLabel = `END x=${b.xend} ($${b.xend.toString(16).toUpperCase()})`;
    ctx.fillStyle = "rgba(239,68,68,0.92)";
    ctx.fillRect(endX + 4, Math.max(8, topY + 8), ctx.measureText(endLabel).width + 10, 18);
    ctx.fillStyle = "#fff";
    ctx.fillText(endLabel, endX + 9, Math.max(21, topY + 21));
  }

  // Highlight Signpost ($0D) and Palace Vault ($3E) goal markers
  state.level.objects.forEach((obj) => {
    if (obj.id !== 0x0D && obj.id !== 0x3E) return;
    const gx = obj.x * z;
    const gy = obj.y * z;
    ctx.strokeStyle = "#facc15";
    ctx.lineWidth = 2;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(gx, 0);
    ctx.lineTo(gx, h);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#facc15";
    ctx.beginPath();
    ctx.moveTo(gx, gy - 12);
    ctx.lineTo(gx + 10, gy);
    ctx.lineTo(gx, gy + 12);
    ctx.lineTo(gx - 10, gy);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = "#000";
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.font = "bold 11px monospace";
    const lbl = obj.id === 0x0D ? `SIGNPOST ($0D) x=${obj.x}` : `VAULT ($3E) x=${obj.x}`;
    const lw = ctx.measureText(lbl).width + 10;
    ctx.fillStyle = "rgba(202,138,4,0.92)";
    ctx.fillRect(gx - lw / 2, Math.max(28, gy - 34), lw, 18);
    ctx.fillStyle = "#000";
    ctx.fillText(lbl, gx - lw / 2 + 5, Math.max(41, gy - 21));
  });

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
        ctx.fillText(`$${hex2(obj.id)}`, ox + sz / 2 + 3, oy + 3);
      }
    });
  }

  const st = state.level.start;
  if (st) {
    ctx.fillStyle = "#10b981";
    ctx.beginPath();
    ctx.arc(st.x * z, st.y * z, Math.max(8, 10 * z), 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.font = "bold 10px monospace";
    const slbl = `START (${st.x},${st.y})`;
    ctx.fillStyle = "rgba(5,150,105,0.92)";
    ctx.fillRect(st.x * z + 12, st.y * z - 9, ctx.measureText(slbl).width + 8, 16);
    ctx.fillStyle = "#fff";
    ctx.fillText(slbl, st.x * z + 16, st.y * z + 3);
  }
}

function buildChunkPalette() {
  const container = $("#chunkPalette");
  container.innerHTML = "";
  const studioLib = $("#studioChunkLibrary");
  if (studioLib) studioLib.innerHTML = "";
  const count = state.tileset.chunks.length;
  for (let i = 0; i < count; i++) {
    const src = getChunkCanvas(i, true);

    const makeItem = (selected, onClick, onDblClick) => {
      const item = document.createElement("div");
      item.className = "chunk-item" + (selected ? " selected" : "");
      item.dataset.id = String(i);
      const preview = document.createElement("canvas");
      preview.width = 64;
      preview.height = 64;
      const ctx = preview.getContext("2d");
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(src, 0, 0, 64, 64);
      const lbl = document.createElement("span");
      lbl.textContent = hex2(i);
      item.append(preview, lbl);
      item.addEventListener("click", onClick);
      if (onDblClick) item.addEventListener("dblclick", onDblClick);
      return item;
    };

    container.appendChild(makeItem(
      i === state.selectedChunk,
      () => selectChunkInStudio(i, true),
      () => { selectChunkInStudio(i, true); switchMode("studio"); },
    ));

    if (studioLib) {
      studioLib.appendChild(makeItem(
        i === state.editChunkId,
        () => selectChunkInStudio(i, true),
        null,
      ));
    }
  }
}

function updateSingleChunkInPalettes(chunkId) {
  const src = getChunkCanvas(chunkId, true);
  $$(`#chunkPalette .chunk-item[data-id="${chunkId}"] canvas, #studioChunkLibrary .chunk-item[data-id="${chunkId}"] canvas`).forEach((c) => {
    const ctx = c.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, 64, 64);
    ctx.drawImage(src, 0, 0, 64, 64);
  });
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
  state.tilesetUndoStack = [];
  state.tilesetRedoStack = [];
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
  await syncZ2ForZone(zoneId);

  // Focus Tile Studio at the player's starting chunk so it's immediately relevant
  const sx = lvl.start?.x ?? 128;
  const sy = lvl.start?.y ?? 256;
  const startInfo = drillInfoAtWorldPixel(sx, sy);
  if (startInfo) {
    state.ctxCol = startInfo.cx;
    state.ctxRow = startInfo.cy;
    state.selectedChunk = startInfo.chunkId;
    state.editChunkId = startInfo.chunkId;
    state.chunkSelBx = startInfo.bx;
    state.chunkSelBy = startInfo.by;
    state.editBlockId = startInfo.ce.blockId;
    state.blockSelTx = startInfo.tx;
    state.blockSelTy = startInfo.ty;
    state.editTileId = startInfo.be.tileId;
    syncChunkControlsFromEntry(startInfo.ce);
    syncBlockControlsFromEntry(startInfo.be);
  }

  buildChunkPalette();
  drawLevelCanvas();
  renderInspector();
  refreshStudioViews();
  renderEnemyPanel();
  renderBlockLibrary();
  renderTileLibrary();
  renderPaletteEditor();
  updateStatusPills();
  updateDirtyUI();
  setStatus(`Ready — ${zoneId} Act ${act}`);
}

function isDirty() {
  return Boolean(state.levelDirty || state.tilesetDirty);
}

function updateDirtyUI() {
  const dirty = isDirty();
  const saveBtn = $("#saveBtn");
  if (saveBtn) {
    saveBtn.classList.toggle("dirty", dirty);
    saveBtn.textContent = dirty ? "Save *" : "Save";
  }
  const revertBtn = $("#revertBtn");
  if (revertBtn) revertBtn.disabled = !dirty;

  const isTilesetMode = state.activeMode === "studio";
  const canUndo = isTilesetMode ? state.tilesetUndoStack.length > 0 : state.undoStack.length > 0;
  const canRedo = isTilesetMode ? state.tilesetRedoStack.length > 0 : state.redoStack.length > 0;
  const gUndo = $("#globalUndoBtn");
  const gRedo = $("#globalRedoBtn");
  if (gUndo) gUndo.disabled = !canUndo;
  if (gRedo) gRedo.disabled = !canRedo;
  const lUndo = $("#undoBtn");
  const lRedo = $("#redoBtn");
  if (lUndo) lUndo.disabled = state.undoStack.length === 0;
  if (lRedo) lRedo.disabled = state.redoStack.length === 0;

  if (dirty) {
    const parts = [];
    if (state.levelDirty) parts.push("level");
    if (state.tilesetDirty) parts.push("tileset");
    setStatus(`Unsaved changes (${parts.join(", ")}) — ${state.zoneId} Act ${state.act}`);
  }
}

function markLevelDirty() {
  state.levelDirty = true;
  updateDirtyUI();
}

function markTilesetDirty() {
  state.tilesetDirty = true;
  updateDirtyUI();
}

function confirmDiscardIfDirty(actionLabel) {
  if (!isDirty()) return true;
  return window.confirm(`You have unsaved changes. Discard them and ${actionLabel}?`);
}

function pushUndo() {
  state.undoStack.push(JSON.stringify({ fg: state.level.fg, bg: state.level.bg }));
  if (state.undoStack.length > 40) state.undoStack.shift();
  state.redoStack = [];
  updateDirtyUI();
}

function undo() {
  if (!state.undoStack.length) return;
  state.redoStack.push(JSON.stringify({ fg: state.level.fg, bg: state.level.bg }));
  const prev = JSON.parse(state.undoStack.pop());
  state.level.fg = prev.fg;
  state.level.bg = prev.bg;
  markLevelDirty();
  drawLevelCanvas();
  renderStudioContext();
}

function redo() {
  if (!state.redoStack.length) return;
  state.undoStack.push(JSON.stringify({ fg: state.level.fg, bg: state.level.bg }));
  const next = JSON.parse(state.redoStack.pop());
  state.level.fg = next.fg;
  state.level.bg = next.bg;
  markLevelDirty();
  drawLevelCanvas();
  renderStudioContext();
}

function pushTilesetUndo(entry) {
  state.tilesetUndoStack.push(entry);
  if (state.tilesetUndoStack.length > 100) state.tilesetUndoStack.shift();
  state.tilesetRedoStack = [];
  updateDirtyUI();
}

function applyTilesetEntry(entry, isUndo) {
  const val = isUndo ? entry.before : entry.after;
  if (entry.kind === "chunk") {
    state.tileset.chunks[entry.chunkId][entry.index] = val;
    state.editChunkId = entry.chunkId;
    state.chunkCacheFg.delete(entry.chunkId);
    state.chunkCacheBg.delete(entry.chunkId);
    updateSingleChunkInPalettes(entry.chunkId);
    refreshStudioViews();
    renderBlockLibrary();
    renderTileLibrary();
    drawLevelCanvas();
  } else if (entry.kind === "block") {
    state.tileset.blocks[entry.blockId][entry.index] = val;
    state.editBlockId = entry.blockId;
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    refreshStudioViews();
    renderBlockLibrary();
    renderTileLibrary();
    buildChunkPalette();
    drawLevelCanvas();
  } else if (entry.kind === "tile") {
    state.decodedTiles[entry.tileId][entry.index] = val;
    state.editTileId = entry.tileId;
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    refreshStudioViews();
    renderTileLibrary();
    renderBlockLibrary();
    buildChunkPalette();
    drawLevelCanvas();
  } else if (entry.kind === "tileStroke") {
    const px = state.decodedTiles[entry.tileId];
    for (const [idx, before, after] of entry.changes) {
      px[idx] = isUndo ? before : after;
    }
    state.editTileId = entry.tileId;
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    refreshStudioViews();
    renderTileLibrary();
    renderBlockLibrary();
    buildChunkPalette();
    drawLevelCanvas();
  } else if (entry.kind === "palette") {
    state.tileset.palettes[entry.line][entry.index] = val;
    state.selectedPalLine = entry.line;
    state.selectedColorIdx = entry.index;
    rebuildPaletteCache();
    renderPaletteEditor();
    refreshStudioViews();
    renderTileLibrary();
    renderBlockLibrary();
    buildChunkPalette();
    drawLevelCanvas();
  } else if (entry.kind === "newChunk") {
    if (isUndo) {
      state.tileset.chunks.pop();
      state.editChunkId = Math.max(0, state.tileset.chunks.length - 1);
    } else {
      state.tileset.chunks.push(entry.data.slice());
      state.editChunkId = state.tileset.chunks.length - 1;
    }
    buildChunkPalette();
    refreshStudioViews();
  } else if (entry.kind === "newBlock") {
    if (isUndo) {
      state.tileset.blocks.pop();
      state.editBlockId = Math.max(0, state.tileset.blocks.length - 1);
    } else {
      state.tileset.blocks.push(entry.data.slice());
      state.editBlockId = state.tileset.blocks.length - 1;
    }
    renderBlockLibrary();
    refreshStudioViews();
  } else if (entry.kind === "newTile") {
    if (isUndo) {
      state.decodedTiles.pop();
      state.editTileId = Math.max(0, state.decodedTiles.length - 1);
    } else {
      state.decodedTiles.push(new Uint8Array(entry.data));
      state.editTileId = state.decodedTiles.length - 1;
    }
    renderTileLibrary();
    refreshStudioViews();
  } else if (entry.kind === "z2Stamp") {
    if (isUndo) {
      for (let i = entry.chunkChanges.length - 1; i >= 0; i--) {
        const ch = entry.chunkChanges[i];
        state.tileset.chunks[ch.chunkId][ch.index] = ch.before;
      }
      for (let i = entry.blockChanges.length - 1; i >= 0; i--) {
        const bc = entry.blockChanges[i];
        state.tileset.blocks[bc.blockId][bc.index] = bc.before;
      }
      for (let i = entry.tileChanges.length - 1; i >= 0; i--) {
        const tc = entry.tileChanges[i];
        state.decodedTiles[tc.tileId] = new Uint8Array(tc.before);
      }
      if (entry.paletteChanges) {
        for (let i = entry.paletteChanges.length - 1; i >= 0; i--) {
          const pc = entry.paletteChanges[i];
          state.tileset.palettes[pc.line][pc.index] = pc.before;
        }
        rebuildPaletteCache();
      }
      state.tileset.blocks.length = entry.baseBlockCount;
      state.decodedTiles.length = entry.baseTileCount;
    } else {
      if (entry.paletteChanges) {
        for (const pc of entry.paletteChanges) {
          state.tileset.palettes[pc.line][pc.index] = pc.after;
        }
        rebuildPaletteCache();
      }
      for (const td of entry.addedTiles) {
        state.decodedTiles.push(new Uint8Array(td));
      }
      for (const bd of entry.addedBlocks) {
        state.tileset.blocks.push(bd.slice());
      }
      for (const tc of entry.tileChanges) {
        state.decodedTiles[tc.tileId] = new Uint8Array(tc.after);
      }
      for (const bc of entry.blockChanges) {
        state.tileset.blocks[bc.blockId][bc.index] = bc.after;
      }
      for (const ch of entry.chunkChanges) {
        state.tileset.chunks[ch.chunkId][ch.index] = ch.after;
      }
    }
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    refreshStudioViews();
    renderBlockLibrary();
    renderTileLibrary();
    renderPaletteEditor();
    buildChunkPalette();
    drawLevelCanvas();
    updateZ2BudgetUI();
    if (state.activeTray === "z2") renderZ2MetatileInspector();
  }
  markTilesetDirty();
}

function tilesetUndo() {
  if (!state.tilesetUndoStack.length) return;
  const entry = state.tilesetUndoStack.pop();
  state.tilesetRedoStack.push(entry);
  applyTilesetEntry(entry, true);
}

function tilesetRedo() {
  if (!state.tilesetRedoStack.length) return;
  const entry = state.tilesetRedoStack.pop();
  state.tilesetUndoStack.push(entry);
  applyTilesetEntry(entry, false);
}

function undoActive() {
  if (state.activeMode === "studio") {
    tilesetUndo();
  } else {
    undo();
  }
}

function redoActive() {
  if (state.activeMode === "studio") {
    tilesetRedo();
  } else {
    redo();
  }
}

async function revertUnsaved() {
  if (!confirmDiscardIfDirty("reload from disk")) return;
  await loadZoneAndAct(state.zoneId, state.act);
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
      <label class="stack-field"><span>Hex ID</span><input id="inspObjHex" type="text" value="${hex2(obj.id)}"></label>
      <label class="stack-field"><span>Subtype (Hex)</span><input id="inspObjSub" type="text" value="${hex2(obj.subtype)}"></label>
      <label class="stack-field"><span>X</span><input id="inspObjX" type="number" value="${obj.x}"></label>
      <label class="stack-field"><span>Y</span><input id="inspObjY" type="number" value="${obj.y}"></label>
      <label class="check-row"><input id="inspObjXF" type="checkbox" ${obj.x_flip ? "checked" : ""}> X-Flip</label>
      <label class="check-row"><input id="inspObjYF" type="checkbox" ${obj.y_flip ? "checked" : ""}> Y-Flip</label>
      <button type="button" class="btn small danger" id="inspDelBtn">Delete Object</button>
    `;
    $("#inspObjId").onchange = (e) => { obj.id = Number(e.target.value); markLevelDirty(); renderInspector(); drawLevelCanvas(); };
    $("#inspObjHex").onchange = (e) => { obj.id = parseInt(e.target.value, 16) & 0xFF; markLevelDirty(); drawLevelCanvas(); };
    $("#inspObjSub").onchange = (e) => { obj.subtype = parseInt(e.target.value, 16) & 0xFF; markLevelDirty(); };
    $("#inspObjX").onchange = (e) => { obj.x = Number(e.target.value); markLevelDirty(); drawLevelCanvas(); };
    $("#inspObjY").onchange = (e) => { obj.y = Number(e.target.value); markLevelDirty(); drawLevelCanvas(); };
    $("#inspObjXF").onchange = (e) => { obj.x_flip = e.target.checked; markLevelDirty(); };
    $("#inspObjYF").onchange = (e) => { obj.y_flip = e.target.checked; markLevelDirty(); };
    $("#inspDelBtn").onclick = () => { state.level.objects.splice(state.selectedEntity.index, 1); state.selectedEntity = null; markLevelDirty(); renderInspector(); drawLevelCanvas(); };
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
    $("#inspRngCnt").onchange = (e) => { rg.count = Math.max(1, Math.min(8, Number(e.target.value))); markLevelDirty(); drawLevelCanvas(); };
    $("#inspRngX").onchange = (e) => { rg.x = Number(e.target.value); markLevelDirty(); drawLevelCanvas(); };
    $("#inspRngY").onchange = (e) => { rg.y = Number(e.target.value); markLevelDirty(); drawLevelCanvas(); };
    $("#inspRngV").onchange = (e) => { rg.vertical = e.target.checked; markLevelDirty(); drawLevelCanvas(); };
    $("#inspDelBtn").onclick = () => { state.level.rings.splice(state.selectedEntity.index, 1); state.selectedEntity = null; markLevelDirty(); renderInspector(); drawLevelCanvas(); };
    return;
  }

  const b = state.level.bounds;
  const signObj = state.level.objects.find((o) => o.id === 0x0D || o.id === 0x3E);
  const signLabel = signObj ? `${signObj.id === 0x0D ? "Signpost" : "Vault"} @ x=${signObj.x}, y=${signObj.y}` : "None placed";
  body.innerHTML = `
    <label class="stack-field"><span>X Start</span><input id="bndXs" type="number" value="${b.xstart}"></label>
    <label class="stack-field"><span>Level End (X End)</span><input id="bndXe" type="number" value="${b.xend}"></label>
    <label class="stack-field"><span>Y Start</span><input id="bndYs" type="number" value="${b.ystart}"></label>
    <label class="stack-field"><span>Y End</span><input id="bndYe" type="number" value="${b.yend}"></label>
    <div class="muted" style="font-size:11px">Goal: <strong>${signLabel}</strong></div>
    <div class="insp-btn-row">
      <button type="button" class="btn small" id="inspJumpStartBtn">Go Start</button>
      <button type="button" class="btn small" id="inspJumpEndBtn">Go End</button>
      <button type="button" class="btn small primary" id="inspSnapSignBtn" title="Move signpost to X End + 160px (center of 320px screen)">Snap Sign</button>
    </div>
  `;
  ["bndXs", "bndXe", "bndYs", "bndYe"].forEach((id, i) => {
    const key = ["xstart", "xend", "ystart", "yend"][i];
    $(`#${id}`).onchange = (e) => {
      b[key] = Number(e.target.value);
      markLevelDirty();
      renderLimitsPanel();
      drawLevelCanvas();
    };
  });
  $("#inspJumpStartBtn").onclick = () => {
    const st = state.level.start;
    if (!st) return;
    const stage = $("#levelStage");
    stage.scrollLeft = Math.max(0, st.x * state.zoom - stage.clientWidth / 3);
    stage.scrollTop = Math.max(0, st.y * state.zoom - stage.clientHeight / 2);
    drawLevelCanvas();
  };
  $("#inspJumpEndBtn").onclick = () => {
    const stage = $("#levelStage");
    const tx = signObj ? signObj.x : b.xend;
    const ty = signObj ? signObj.y : (b.yend - 160);
    stage.scrollLeft = Math.max(0, tx * state.zoom - stage.clientWidth / 2);
    stage.scrollTop = Math.max(0, ty * state.zoom - stage.clientHeight / 2);
    drawLevelCanvas();
  };
  $("#inspSnapSignBtn").onclick = () => {
    const targetX = Math.max(0, b.xend + 160);
    const targetY = signObj ? signObj.y : Math.max(128, b.yend - 64);
    if (signObj) {
      signObj.x = targetX;
      signObj.y = targetY;
    } else {
      state.level.objects.push({
        x: targetX,
        y: targetY,
        id: 0x0D,
        subtype: 0,
        respawn: false,
        x_flip: false,
        y_flip: false,
        remember: false,
      });
    }
    markLevelDirty();
    renderInspector();
    renderLimitsPanel();
    drawLevelCanvas();
    setStatus(`Moved Signpost to x=${targetX} (xend + 160px screen center).`);
  };
}

function renderLimitsPanel() {
  const el = $("#limitsBody");
  if (!el || !state.level || !state.tileset) return;
  const lim = state.levelLimits || {
    max_width_px: 16384,
    max_height_px: 2048,
    max_chunks: 256,
    max_blocks: 768,
    recommended_max_tiles: 960,
  };
  const chunks = state.tileset.chunks.length;
  const blocks = state.tileset.blocks.length;
  const tiles = state.decodedTiles.length;
  const widthUsed = state.level.bounds?.xend || 0;
  const objs = state.level.objects.length;
  const rings = state.level.rings.length;

  const bar = (label, cur, max, unit = "") => {
    const pct = max > 0 ? Math.min(100, Math.round((cur / max) * 100)) : 0;
    const cls = pct >= 95 ? "danger" : pct >= 80 ? "warn" : "";
    return `
      <div class="limit-row">
        <div class="limit-head"><span>${label}</span><strong>${cur}${unit} / ${max}${unit}</strong></div>
        <div class="limit-bar"><div class="limit-fill ${cls}" style="width:${pct}%"></div></div>
      </div>
    `;
  };

  el.innerHTML = `
    ${bar("Width (xend)", widthUsed, lim.max_width_px, "px")}
    ${bar("128×128 Chunks", chunks, lim.max_chunks)}
    ${bar("16×16 Blocks", blocks, lim.max_blocks)}
    ${bar("8×8 VRAM Tiles", tiles, lim.recommended_max_tiles)}
    <div class="limit-head"><span>Objects / Entities</span><strong>${objs}</strong></div>
    <div class="limit-head"><span>Rupee Groups</span><strong>${rings}</strong></div>
    <div class="limit-note">Grid: 128×16 chunks (16,384×2,048 px max). Block_Table RAM holds 768 blocks max. Keep 8×8 tiles below ~960 so object/signpost art fits in VRAM.</div>
  `;
}

function switchRailTab(tab) {
  state.activeRailTab = tab;
  $$("[data-rail-tab]").forEach((b) => b.classList.toggle("active", b.dataset.railTab === tab));
  $("#rail-chunks")?.classList.toggle("active", tab === "chunks");
  $("#rail-enemies")?.classList.toggle("active", tab === "enemies");
  const ca = $("#chunkRailActions");
  if (ca) ca.style.display = tab === "chunks" ? "" : "none";
  if (tab === "enemies") renderEnemyPanel();
}

// Exact 64-color Mesen 2C02G NTSC RGB palette (matching MesenCE screenshots 100%)
const NES_2C02_PAL = [
  [102,102,102],[0,42,136],[20,18,167],[59,0,164],[92,0,126],[110,0,64],[108,6,0],[86,29,0],
  [51,53,0],[11,72,0],[0,82,0],[0,79,8],[0,64,77],[0,0,0],[0,0,0],[0,0,0],
  [173,173,173],[21,95,217],[66,64,255],[117,39,254],[160,26,204],[183,30,123],[181,49,32],[153,78,0],
  [107,109,0],[56,135,0],[12,147,0],[0,143,50],[0,124,141],[0,0,0],[0,0,0],[0,0,0],
  [255,254,255],[100,176,255],[146,144,255],[198,118,255],[243,106,255],[254,110,204],[254,129,112],[234,158,34],
  [188,190,0],[136,216,0],[92,228,48],[69,224,130],[72,205,222],[79,79,79],[0,0,0],[0,0,0],
  [255,254,255],[192,223,255],[211,210,255],[232,200,255],[251,194,255],[254,196,234],[254,204,197],[247,216,165],
  [228,229,148],[207,239,150],[189,244,171],[179,243,204],[181,235,242],[184,184,184],[0,0,0],[0,0,0],
];

// Authentic vanilla Zelda II NES sub-palettes: [0=bg, 1=highlight, 2=mid, 3=shadow]
const Z2_NES_PALETTES = {
  grass:       { label: "Grass Encounter (Ground)",  idx: [0x21, 0x29, 0x19, 0x09] },
  forest_leaf: { label: "Forest Encounter (Foliage)", idx: [0x0F, 0x29, 0x19, 0x09] },
  forest_bark: { label: "Forest Encounter (Trunks)",  idx: [0x0F, 0x17, 0x07, 0x08] },
  sky_clouds:  { label: "Encounter Sky & Clouds",     idx: [0x21, 0x30, 0x10, 0x00] },
  palace:      { label: "Parapa / Palace Stone",      idx: [0x0F, 0x30, 0x10, 0x00] },
  mountain:    { label: "Death Mtn / Cave Rock",      idx: [0x0F, 0x37, 0x27, 0x06] },
  desert:      { label: "Parapa Desert / Sand",       idx: [0x21, 0x37, 0x18, 0x0F] },
  enemies_red: { label: "Link & Enemies (Red/Tan)",   idx: [0x21, 0x36, 0x27, 0x0F] },
  water_blue:  { label: "Water / Blue Bot",           idx: [0x21, 0x30, 0x11, 0x01] },
  town:        { label: "Nabooru Town (Roofs/Brick)", idx: [0x22, 0x27, 0x17, 0x0F] },
  great_pal:   { label: "Great Palace (Blue/Gold)",   idx: [0x0F, 0x3C, 0x1C, 0x0C] },
  gray:        { label: "Grayscale (Neutral)",        idx: [0x0F, 0x30, 0x10, 0x00] },
};

function getZ2NesRgbPalette() {
  const entry = Z2_NES_PALETTES[state.z2NesPalKey] || Z2_NES_PALETTES.grass;
  return entry.idx.map((i) => NES_2C02_PAL[i] || [0, 0, 0]);
}

function getZ2PreviewColor(shadeVal) {
  if (state.z2ViewMode === "nes") {
    const nesPal = getZ2NesRgbPalette();
    return nesPal[shadeVal] || [0, 0, 0];
  }
  const pal = state.paletteRgb?.[state.z2PalLine] || [];
  const cmap = getEffectiveZ2ColorMap();
  const ci = cmap[shadeVal];
  return ci === 0 ? (pal[0] || [20, 24, 34]) : (pal[ci] || [0, 0, 0]);
}

function populateZ2NesPalSelect() {
  const sel = $("#z2NesPalSelect");
  if (!sel) return;
  sel.innerHTML = "";
  for (const [key, info] of Object.entries(Z2_NES_PALETTES)) {
    const opt = document.createElement("option");
    opt.value = key;
    opt.textContent = info.label;
    if (key === state.z2NesPalKey) opt.selected = true;
    sel.appendChild(opt);
  }
}

function renderEnemyPanel() {
  const rosterEl = $("#levelEnemyRoster");
  const catalogEl = $("#enemyCatalogList");
  const countEl = $("#levelEnemyCount");
  if (!rosterEl || !catalogEl || !state.level) return;

  const byId = new Map(state.enemyCatalog.map((e) => [e.id, e]));
  const counts = new Map();
  let total = 0;
  for (const obj of state.level.objects) {
    if (byId.has(obj.id)) {
      counts.set(obj.id, (counts.get(obj.id) || 0) + 1);
      total++;
    }
  }
  if (countEl) countEl.textContent = `${total} placed`;

  rosterEl.innerHTML = "";
  if (counts.size === 0) {
    rosterEl.innerHTML = `<p class="muted" style="font-size:11px">No enemies placed yet. Pick one below and click on the level with the Objects tool.</p>`;
  } else {
    for (const [id, cnt] of [...counts.entries()].sort((a, b) => b[1] - a[1])) {
      const info = byId.get(id);
      const isNative = info.home_zone === state.zoneId;
      const row = document.createElement("button");
      row.type = "button";
      row.className = "enemy-item";
      row.innerHTML = `
        <img class="enemy-sprite-thumb" src="/api/enemy-sprite/${encodeURIComponent(info.art)}" alt="${info.name}" loading="lazy">
        <div class="enemy-item-main">
          <div class="enemy-item-title">
            <span>${info.name}</span>
            ${isNative ? `<span class="enemy-native-tag">Zone</span>` : ""}
          </div>
          <div class="enemy-item-sub">Click to jump to placement</div>
        </div>
        <span class="enemy-count-badge">×${cnt}</span>
      `;
      row.onclick = () => {
        const hit = state.level.objects.find((o) => o.id === id);
        if (!hit) return;
        const idx = state.level.objects.indexOf(hit);
        state.selectedEntity = { type: "object", index: idx };
        const stage = $("#levelStage");
        stage.scrollLeft = Math.max(0, hit.x * state.zoom - stage.clientWidth / 2);
        stage.scrollTop = Math.max(0, hit.y * state.zoom - stage.clientHeight / 2);
        renderInspector();
        drawLevelCanvas();
      };
      rosterEl.appendChild(row);
    }
  }

  catalogEl.innerHTML = "";
  const sorted = [...state.enemyCatalog].sort((a, b) => {
    const an = a.home_zone === state.zoneId ? 0 : 1;
    const bn = b.home_zone === state.zoneId ? 0 : 1;
    if (an !== bn) return an - bn;
    return a.category.localeCompare(b.category) || a.name.localeCompare(b.name);
  });

  for (const e of sorted) {
    const isNative = e.home_zone === state.zoneId;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "enemy-item" + (state.placeObjectId === e.id ? " selected" : "");
    btn.innerHTML = `
      <img class="enemy-sprite-thumb" src="/api/enemy-sprite/${encodeURIComponent(e.art)}" alt="${e.name}" loading="lazy">
      <div class="enemy-item-main">
        <div class="enemy-item-title">
          <span>${e.name}</span>
          ${isNative ? `<span class="enemy-native-tag">Zone</span>` : ""}
        </div>
        <div class="enemy-item-sub">${e.behavior}</div>
      </div>
    `;
    btn.title = `${e.name} (${e.category}) — Click to select for placement with Objects tool`;
    btn.onclick = () => {
      state.placeObjectId = e.id;
      setTool("object");
      renderEnemyPanel();
      setStatus(`Selected ${e.name} — click the level to place it.`);
    };
    catalogEl.appendChild(btn);
  }
}

// --- Side-by-Side Tile Comparison ---
function getRefTilePixels() {
  if (state.cmpRefSource === "z2") {
    const bank = state.z2BankCache.get(state.cmpRefBankId);
    if (!bank) return null;
    const tid = Math.max(0, Math.min(255, state.cmpRefTileId));
    const nes = bank[tid];
    if (!nes) return null;
    return mapNesTileToGenesisPx(nes);
  }
  return state.decodedTiles?.[state.cmpRefTileId] || null;
}

function renderComparePanel() {
  const modCanvas = $("#cmpModCanvas");
  const refCanvas = $("#cmpRefCanvas");
  if (!modCanvas || !refCanvas || !state.decodedTiles.length) return;

  const maxTid = Math.max(0, state.decodedTiles.length - 1);
  state.cmpModTileId = Math.max(0, Math.min(maxTid, state.cmpModTileId));
  const modInput = $("#cmpModTileInput");
  if (modInput) modInput.value = String(state.cmpModTileId);
  const modPalSel = $("#cmpModPalSelect");
  if (modPalSel) modPalSel.value = String(state.cmpModPal);
  const refPalSel = $("#cmpRefPalSelect");
  if (refPalSel) refPalSel.value = String(state.cmpRefPal);
  const bankWrap = $("#cmpRefBankWrap");
  if (bankWrap) bankWrap.hidden = state.cmpRefSource !== "z2";
  const refInput = $("#cmpRefTileInput");
  if (refInput) refInput.value = String(state.cmpRefTileId);

  const modTile = state.decodedTiles[state.cmpModTileId];
  const refTile = getRefTilePixels();
  const modPal = state.paletteRgb[state.cmpModPal] || [];
  const refPal = state.paletteRgb[state.cmpRefSource === "z2" ? state.z2PalLine : state.cmpRefPal] || [];

  const draw8 = (canvas, px, pal, comparePx, nesRaw = null) => {
    const ctx = canvas.getContext("2d");
    const cell = canvas.width / 8;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let diffs = 0;
    const nesRgb = getZ2NesRgbPalette();
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 8; x++) {
        const idx = px ? px[y * 8 + x] : 0;
        if (nesRaw) {
          const sv = nesRaw[y * 8 + x];
          ctx.fillStyle = rgbCss(nesRgb[sv] || [0, 0, 0]);
        } else if (idx === 0) {
          ctx.fillStyle = (x + y) % 2 === 0 ? "#1f2430" : "#12151d";
        } else {
          ctx.fillStyle = rgbCss(pal[idx] || [255, 0, 255]);
        }
        ctx.fillRect(x * cell, y * cell, cell, cell);
        if (comparePx && px && comparePx[y * 8 + x] !== idx) {
          diffs++;
          if (state.cmpShowDiff) {
            ctx.strokeStyle = "rgba(244,63,94,0.95)";
            ctx.lineWidth = 2;
            ctx.strokeRect(x * cell + 2, y * cell + 2, cell - 4, cell - 4);
          }
        }
      }
    }
    ctx.strokeStyle = "rgba(255,255,255,0.12)";
    ctx.lineWidth = 1;
    for (let i = 1; i < 8; i++) {
      ctx.beginPath(); ctx.moveTo(i * cell + 0.5, 0); ctx.lineTo(i * cell + 0.5, canvas.height); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, i * cell + 0.5); ctx.lineTo(canvas.width, i * cell + 0.5); ctx.stroke();
    }
    return diffs;
  };

  const z2RefRaw = state.cmpRefSource === "z2"
    ? (state.z2BankCache.get(state.cmpRefBankId)?.[Math.max(0, Math.min(255, state.cmpRefTileId))] || null)
    : null;
  const diffCount = draw8(modCanvas, modTile, modPal, refTile, null);
  draw8(refCanvas, refTile, refPal, null, z2RefRaw);
  const diffEl = $("#cmpDiffStat");
  if (diffEl) diffEl.textContent = refTile ? `${diffCount} px differ` : "Loading ref…";
  const capEl = $("#cmpRefCaption");
  if (capEl) {
    capEl.textContent = state.cmpRefSource === "z2"
      ? `Zelda II Bank ${state.cmpRefBankId} • Tile $${hex2(state.cmpRefTileId)} (mapped to Line ${state.z2PalLine})`
      : `Tileset Tile #${hex3(state.cmpRefTileId)} (Line ${state.cmpRefPal})`;
  }
}

async function populateCompareBankSelect() {
  const sel = $("#cmpRefBankSelect");
  if (!sel) return;
  try {
    const cat = await ensureZ2Catalog();
    sel.innerHTML = "";
    for (const b of cat.banks || []) {
      const opt = document.createElement("option");
      opt.value = String(b.id);
      opt.textContent = `B${b.id}: ${b.label}`;
      if (b.id === state.cmpRefBankId) opt.selected = true;
      sel.appendChild(opt);
    }
  } catch (err) {
    console.warn("Compare bank select load skipped:", err);
  }
}

// --- Unified Connected Tile Studio ---
function updateBreadcrumbsAndStats() {
  if (!state.tileset) return;
  const stats = computeUsageStats();
  const ctxMatch = getStudioContextMatch();
  const layerLbl = state.targetLayer.toUpperCase();
  if (ctxMatch.matches) {
    $("#crumbWorldText").textContent = `${state.zoneId}-${state.act} (${state.ctxCol},${state.ctxRow})`;
    $("#ctxPosBadge").textContent = `${state.ctxCol}, ${state.ctxRow}`;
  } else if (ctxMatch.otherLayerPos) {
    const oLbl = ctxMatch.otherLayer.toUpperCase();
    $("#crumbWorldText").textContent = `${state.zoneId}-${state.act} (${oLbl} only)`;
    $("#ctxPosBadge").textContent = `${oLbl} only`;
  } else {
    $("#crumbWorldText").textContent = `${state.zoneId}-${state.act} (not in ${layerLbl})`;
    $("#ctxPosBadge").textContent = "Unplaced";
  }
  $("#crumbChunkText").textContent = `#${hex2(state.editChunkId)}`;
  $("#crumbBlockText").textContent = `#${hex3(state.editBlockId)} (${state.chunkSelBx},${state.chunkSelBy})`;
  $("#crumbTileText").textContent = `#${hex3(state.editTileId)} (${state.blockSelTx},${state.blockSelTy})`;
  $("#crumbMetaText").textContent = `Line ${state.selectedPalLine} • Tile in ${stats.tileBlocks.size} blk • Blk in ${stats.blockChunks.size} chk`;
  $("#blockUsageHint").textContent = `Block #${hex3(state.editBlockId)} used in ${stats.blockChunks.size} chunk${stats.blockChunks.size === 1 ? "" : "s"}`;
  $("#chunkEditId").textContent = `#${hex2(state.editChunkId)}`;
  $("#blockEditId").textContent = `#${hex3(state.editBlockId)}`;
  $("#tileEditId").textContent = `#${hex3(state.editTileId)}`;
  $("#selectedChunkLabel").textContent = `#${hex2(state.selectedChunk)}`;

  // Highlight active/in-chunk items in tray
  $$("#studioChunkLibrary .chunk-item").forEach((el) => el.classList.toggle("selected", Number(el.dataset.id) === state.editChunkId));
  $$("#blockLibrary .lib-item").forEach((el, idx) => {
    el.classList.toggle("selected", idx === state.editBlockId);
    el.classList.toggle("in-chunk", stats.chunkBlockIds.has(idx));
  });
  $$("#tileLibrary .lib-item").forEach((el, idx) => {
    el.classList.toggle("selected", idx === state.editTileId);
    el.classList.toggle("in-chunk", stats.chunkTileIds.has(idx));
  });
}

function getContextWindow() {
  const span = Number($("#ctxSpanSelect")?.value || 3);
  const cols = span === 5 ? 5 : span;
  const rows = span === 5 ? 3 : span;
  const halfC = Math.floor(cols / 2);
  const halfR = Math.floor(rows / 2);
  const c0 = Math.max(0, Math.min(128 - cols, state.ctxCol - halfC));
  const r0 = Math.max(0, Math.min(16 - rows, state.ctxRow - halfR));
  return { cols, rows, c0, r0 };
}

function renderStudioContext() {
  if (!state.level || !state.tileset) return;
  const canvas = $("#studioContextCanvas");
  if (!canvas) return;
  const { cols, rows, c0, r0 } = getContextWindow();
  const cellPx = Math.floor(384 / Math.max(cols, rows));
  const w = cols * cellPx;
  const h = rows * cellPx;
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = rgbCss(state.paletteRgb[1]?.[0] || [0, 0, 0]);
  ctx.fillRect(0, 0, w, h);

  const showBg = $("#ctxShowBg").checked;
  const showFg = $("#ctxShowFg").checked;
  const showGrid = $("#ctxShowGrid").checked;
  const showCol = $("#ctxShowCol").checked;
  const showCopies = $("#showSharedHighlights").checked;

  for (let rr = 0; rr < rows; rr++) {
    for (let cc = 0; cc < cols; cc++) {
      const col = c0 + cc;
      const row = r0 + rr;
      const dx = cc * cellPx;
      const dy = rr * cellPx;
      if (showBg) {
        const bgId = state.level.bg[row][col];
        if (bgId > 0) ctx.drawImage(getChunkCanvas(bgId, false), dx, dy, cellPx, cellPx);
      }
      if (showFg) {
        const fgId = state.level.fg[row][col];
        if (fgId > 0) ctx.drawImage(getChunkCanvas(fgId, false), dx, dy, cellPx, cellPx);
      }
      if (showCol) {
        const fgId = state.level.fg[row][col];
        const ch = state.tileset.chunks[fgId];
        if (ch) {
          const blkPx = cellPx / 8;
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
        ctx.strokeStyle = "rgba(255,255,255,0.16)";
        ctx.lineWidth = 1;
        ctx.strokeRect(dx + 0.5, dy + 0.5, cellPx, cellPx);
      }
      const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
      if (showCopies && grid[row][col] === state.editChunkId && !(col === state.ctxCol && row === state.ctxRow)) {
        ctx.strokeStyle = "rgba(245,158,11,0.6)";
        ctx.lineWidth = 2;
        ctx.setLineDash([4, 3]);
        ctx.strokeRect(dx + 2, dy + 2, cellPx - 4, cellPx - 4);
        ctx.setLineDash([]);
      }
    }
  }

  // Highlight active chunk, block, and tile in World Context (only when this cell actually holds editChunkId)
  const ctxMatch = getStudioContextMatch();
  const actC = state.ctxCol - c0;
  const actR = state.ctxRow - r0;
  if (ctxMatch.matches && actC >= 0 && actC < cols && actR >= 0 && actR < rows) {
    const dx = actC * cellPx;
    const dy = actR * cellPx;
    ctx.strokeStyle = "#3b82f6";
    ctx.lineWidth = 2.5;
    ctx.strokeRect(dx + 1.25, dy + 1.25, cellPx - 2.5, cellPx - 2.5);

    const blkPx = cellPx / 8;
    const bx = dx + state.chunkSelBx * blkPx;
    const by = dy + state.chunkSelBy * blkPx;
    ctx.strokeStyle = "#f59e0b";
    ctx.lineWidth = 2;
    ctx.strokeRect(bx + 1, by + 1, blkPx - 2, blkPx - 2);
  }

  if (state.ctxHover) {
    const hc = state.ctxHover.col - c0;
    const hr = state.ctxHover.row - r0;
    if (hc >= 0 && hc < cols && hr >= 0 && hr < rows) {
      ctx.strokeStyle = "rgba(255,255,255,0.75)";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(hc * cellPx + 0.75, hr * cellPx + 0.75, cellPx - 1.5, cellPx - 1.5);
    }
  }
}

function renderChunkEditor() {
  if (!state.tileset) return;
  const cid = state.editChunkId;
  const canvas = $("#chunkEditCanvas");
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = rgbCss(state.paletteRgb[1][0]);
  ctx.fillRect(0, 0, CHUNK_CANVAS_SIZE, CHUNK_CANVAS_SIZE);
  ctx.drawImage(getChunkCanvas(cid, true), 0, 0, CHUNK_CANVAS_SIZE, CHUNK_CANVAS_SIZE);

  ctx.strokeStyle = "rgba(255,255,255,0.2)";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 8; i++) {
    ctx.beginPath();
    ctx.moveTo(i * CHUNK_CELL, 0);
    ctx.lineTo(i * CHUNK_CELL, CHUNK_CANVAS_SIZE);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, i * CHUNK_CELL);
    ctx.lineTo(CHUNK_CANVAS_SIZE, i * CHUNK_CELL);
    ctx.stroke();
  }

  // Shared block highlights inside this chunk
  const ch = state.tileset.chunks[cid];
  const showCopies = $("#showSharedHighlights").checked;
  if (ch && showCopies) {
    ctx.strokeStyle = "rgba(245,158,11,0.8)";
    ctx.lineWidth = 1.5;
    ctx.setLineDash([4, 3]);
    for (let by = 0; by < 8; by++) {
      for (let bx = 0; bx < 8; bx++) {
        if (bx === state.chunkSelBx && by === state.chunkSelBy) continue;
        if ((ch[by * 8 + bx] & 0x3FF) === state.editBlockId) {
          ctx.strokeRect(bx * CHUNK_CELL + 2, by * CHUNK_CELL + 2, CHUNK_CELL - 4, CHUNK_CELL - 4);
        }
      }
    }
    ctx.setLineDash([]);
  }

  // Selected 16×16 cell + inner 8×8 indicator
  const sx = state.chunkSelBx * CHUNK_CELL;
  const sy = state.chunkSelBy * CHUNK_CELL;
  ctx.strokeStyle = "#3b82f6";
  ctx.lineWidth = 3;
  ctx.strokeRect(sx + 1.5, sy + 1.5, CHUNK_CELL - 3, CHUNK_CELL - 3);

  const ce = getChunkEntry(cid, state.chunkSelBx, state.chunkSelBy);
  const visTx = ce.xFlip ? 1 - state.blockSelTx : state.blockSelTx;
  const visTy = ce.yFlip ? 1 - state.blockSelTy : state.blockSelTy;
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 1.5;
  ctx.strokeRect(sx + visTx * (CHUNK_CELL / 2) + 2, sy + visTy * (CHUNK_CELL / 2) + 2, CHUNK_CELL / 2 - 4, CHUNK_CELL / 2 - 4);

  if (state.chunkHover) {
    if (state.studioAction === "z2" && (
      (state.z2SubMode === "encounters" && getActiveMetatile()) ||
      (state.z2Selection && state.z2BankCache.has(state.z2BankId))
    )) {
      drawZ2ChunkGhost(ctx, state.chunkHover.bx, state.chunkHover.by);
    } else {
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(state.chunkHover.bx * CHUNK_CELL + 0.75, state.chunkHover.by * CHUNK_CELL + 0.75, CHUNK_CELL - 1.5, CHUNK_CELL - 1.5);
    }
  }
}

function renderBlockEditor() {
  if (!state.tileset) return;
  const bid = state.editBlockId;
  const canvas = $("#blockEditCanvas");
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(16, 16);
  drawBlockIntoImageData(img.data, 16, 0, 0, bid, false, false, true);
  const tmp = document.createElement("canvas");
  tmp.width = 16;
  tmp.height = 16;
  tmp.getContext("2d").putImageData(img, 0, 0);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(tmp, 0, 0, BLOCK_CANVAS_SIZE, BLOCK_CANVAS_SIZE);

  ctx.strokeStyle = "rgba(255,255,255,0.28)";
  ctx.lineWidth = 1;
  ctx.strokeRect(BLOCK_CELL, 0, BLOCK_CELL, BLOCK_CANVAS_SIZE);
  ctx.strokeRect(0, BLOCK_CELL, BLOCK_CANVAS_SIZE, BLOCK_CELL);

  // Highlight other quadrants sharing the same 8×8 tile
  const blk = state.tileset.blocks[bid];
  const showCopies = $("#showSharedHighlights").checked;
  if (blk && showCopies) {
    ctx.strokeStyle = "rgba(245,158,11,0.85)";
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 3]);
    for (let ty = 0; ty < 2; ty++) {
      for (let tx = 0; tx < 2; tx++) {
        if (tx === state.blockSelTx && ty === state.blockSelTy) continue;
        if ((blk[ty * 2 + tx] & 0x7FF) === state.editTileId) {
          ctx.strokeRect(tx * BLOCK_CELL + 4, ty * BLOCK_CELL + 4, BLOCK_CELL - 8, BLOCK_CELL - 8);
        }
      }
    }
    ctx.setLineDash([]);
  }

  // Highlight selected 8×8 quadrant
  ctx.strokeStyle = "#3b82f6";
  ctx.lineWidth = 3;
  ctx.strokeRect(state.blockSelTx * BLOCK_CELL + 1.5, state.blockSelTy * BLOCK_CELL + 1.5, BLOCK_CELL - 3, BLOCK_CELL - 3);

  if (state.blockHover) {
    if (state.studioAction === "z2" && (
      (state.z2SubMode === "encounters" && getActiveMetatile()) ||
      (state.z2Selection && state.z2BankCache.has(state.z2BankId))
    )) {
      drawZ2BlockGhost(ctx, state.blockHover.tx, state.blockHover.ty);
    } else {
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(state.blockHover.tx * BLOCK_CELL + 2, state.blockHover.ty * BLOCK_CELL + 2, BLOCK_CELL - 4, BLOCK_CELL - 4);
    }
  }
}

function renderTileEditor() {
  if (!state.tileset) return;
  const tid = state.editTileId;
  const line = Number($("#tilePreviewLine").value);
  const pal = state.paletteRgb[line] || state.paletteRgb[0];
  const tile = state.decodedTiles[tid] || new Uint8Array(64);

  const canvas = $("#tileEditCanvas");
  const ctx = canvas.getContext("2d");
  for (let y = 0; y < 8; y++) {
    for (let x = 0; x < 8; x++) {
      const ci = tile[y * 8 + x];
      if (ci === 0) {
        ctx.fillStyle = (x + y) % 2 === 0 ? "#1b1f29" : "#11141c";
      } else {
        ctx.fillStyle = rgbCss(pal[ci]);
      }
      ctx.fillRect(x * TILE_CELL, y * TILE_CELL, TILE_CELL, TILE_CELL);
      ctx.strokeStyle = "rgba(255,255,255,0.1)";
      ctx.lineWidth = 1;
      ctx.strokeRect(x * TILE_CELL + 0.5, y * TILE_CELL + 0.5, TILE_CELL - 1, TILE_CELL - 1);
    }
  }

  if (state.tileHover) {
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.strokeRect(state.tileHover.px * TILE_CELL + 1, state.tileHover.py * TILE_CELL + 1, TILE_CELL - 2, TILE_CELL - 2);
  }

  // Flip badge indicator for selected block quadrant
  const be = getBlockEntry(state.editBlockId, state.blockSelTx, state.blockSelTy);
  const flipBadge = $("#tileFlipBadge");
  if (be.tileId === tid && (be.xFlip || be.yFlip)) {
    flipBadge.hidden = false;
    flipBadge.textContent = `FLIP ${be.xFlip ? "H" : ""}${be.yFlip ? "V" : ""}`;
  } else {
    flipBadge.hidden = true;
  }

  // Mini actual-size previews
  const tmp = document.createElement("canvas");
  tmp.width = 8;
  tmp.height = 8;
  const tctx = tmp.getContext("2d");
  const img = tctx.createImageData(8, 8);
  for (let p = 0; p < 64; p++) {
    const ci = tile[p];
    const rgb = ci === 0 ? (state.paletteRgb[1]?.[0] || pal[0]) : pal[ci];
    img.data[p * 4] = rgb[0];
    img.data[p * 4 + 1] = rgb[1];
    img.data[p * 4 + 2] = rgb[2];
    img.data[p * 4 + 3] = 255;
  }
  tctx.putImageData(img, 0, 0);
  [["tileMini1x", 16], ["tileMini2x", 24], ["tileMini4x", 32]].forEach(([id, sz]) => {
    const mc = $(`#${id}`);
    if (!mc) return;
    const mctx = mc.getContext("2d");
    mctx.imageSmoothingEnabled = false;
    mctx.drawImage(tmp, 0, 0, sz, sz);
  });

  // Color swatches for the active palette line
  const sw = $("#tileColorSwatches");
  sw.innerHTML = "";
  for (let i = 0; i < 16; i++) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "swatch" + (i === state.selectedColorIdx ? " selected" : "");
    b.style.background = i === 0 ? "repeating-conic-gradient(#333 0% 25%, #111 0% 50%) 50% / 10px 10px" : rgbCss(pal[i]);
    b.title = `Index ${i}${i === 0 ? " (Transparent)" : ""}`;
    b.onclick = () => {
      state.selectedColorIdx = i;
      state.selectedPalLine = line;
      renderTileEditor();
      renderPaletteEditor();
    };
    sw.appendChild(b);
  }

  updateColorSlidersUI();
}

function updateColorSlidersUI() {
  if (!state.tileset) return;
  const w = state.tileset.palettes[state.selectedPalLine]?.[state.selectedColorIdx] ?? 0;
  const r = (w >> 1) & 7;
  const g = (w >> 5) & 7;
  const b = (w >> 9) & 7;
  $("#selColorLabel").textContent = `Line ${state.selectedPalLine}, Index ${state.selectedColorIdx}`;
  $("#rgbR").value = r; $("#rgbRVal").textContent = r;
  $("#rgbG").value = g; $("#rgbGVal").textContent = g;
  $("#rgbB").value = b; $("#rgbBVal").textContent = b;
  $("#genesisHex").textContent = `$${w.toString(16).padStart(4, "0").toUpperCase()}`;
}

function refreshStudioViews() {
  renderStudioContext();
  renderChunkEditor();
  renderBlockEditor();
  renderTileEditor();
  updateBreadcrumbsAndStats();
  updateZ2BudgetUI();
  renderLimitsPanel();
  if (state.activeTray === "compare") renderComparePanel();
}

function renderBlockLibrary() {
  const lib = $("#blockLibrary");
  lib.innerHTML = "";
  const blocks = state.tileset.blocks;
  const stats = computeUsageStats();
  for (let i = 0; i < blocks.length; i++) {
    const c = document.createElement("canvas");
    c.width = 32;
    c.height = 32;
    c.className = "lib-item" + (i === state.editBlockId ? " selected" : "") + (stats.chunkBlockIds.has(i) ? " in-chunk" : "");
    c.title = `Block $${hex3(i)}${stats.chunkBlockIds.has(i) ? " (used in current chunk)" : ""}`;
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
      selectBlockCell(state.blockSelTx, state.blockSelTy);
    };
    lib.appendChild(c);
  }
}

function renderTileLibrary() {
  const lib = $("#tileLibrary");
  lib.innerHTML = "";
  const line = Number($("#tilePreviewLine").value);
  const pal = state.paletteRgb[line] || state.paletteRgb[0];
  const stats = computeUsageStats();
  for (let i = 0; i < state.decodedTiles.length; i++) {
    const c = document.createElement("canvas");
    c.width = 24;
    c.height = 24;
    c.className = "lib-item" + (i === state.editTileId ? " selected" : "") + (stats.chunkTileIds.has(i) ? " in-chunk" : "");
    c.title = `Tile $${hex3(i)}${stats.chunkTileIds.has(i) ? " (used in current chunk)" : ""}`;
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
      refreshStudioViews();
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
        $("#tilePreviewLine").value = String(lIdx);
        renderPaletteEditor();
        renderTileEditor();
        renderTileLibrary();
      };
      row.appendChild(sw);
    });
    rows.appendChild(row);
  });
  updateColorSlidersUI();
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
      if (!confirmDiscardIfDirty("open another level")) return;
      const [zid, actS] = key.split("_");
      await loadZoneAndAct(zid, Number(actS));
      populateSelectors();
      switchMode("level");
    };
    camp.appendChild(row);
  });
}

function switchMode(mode) {
  state.activeMode = mode;
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  $$(".mode-panel").forEach((p) => p.classList.toggle("active", p.id === `mode-${mode}`));
  if (mode === "world") renderWorldManager();
  if (mode === "level") drawLevelCanvas();
  if (mode === "studio") {
    refreshStudioViews();
    renderBlockLibrary();
    renderTileLibrary();
    renderPaletteEditor();
  }
  updateDirtyUI();
}

function switchTray(tray) {
  state.activeTray = tray;
  $$(".tray-tab").forEach((b) => b.classList.toggle("active", b.dataset.tray === tray));
  $$(".tray-panel").forEach((p) => p.classList.toggle("active", p.id === `tray-${tray}`));
  const trayEl = $("#studioTray");
  if (trayEl) trayEl.classList.toggle("z2-open", tray === "z2");
  if (tray === "palette") {
    renderPaletteEditor();
  }
  if (tray === "compare") {
    state.cmpModTileId = state.editTileId;
    state.cmpModPal = state.selectedPalLine;
    populateCompareBankSelect();
    renderComparePanel();
  }
  if (tray === "z2") {
    ensureZ2Encounters().then(() => {
      setZ2SubMode(state.z2SubMode);
      renderZ2Controls();
      renderZ2BankCanvas();
      renderZ2StampPreview();
    });
  }
}

function setTool(tool) {
  state.tool = tool;
  $$(".tool-btn").forEach((el) => el.classList.toggle("active", el.dataset.tool === tool));
}

function setStudioAction(action) {
  state.studioAction = action;
  $$(".seg-btn[data-studio-action]").forEach((el) => el.classList.toggle("active", el.dataset.studioAction === action));
  renderChunkEditor();
  renderBlockEditor();
  updateZ2StampBadge();
}

// --- Literal Zelda II CHR Bank Browser & Stamping ---
function decodeNesBankFromB64(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const tiles = new Array(256);
  for (let t = 0; t < 256; t++) {
    const px = new Uint8Array(64);
    const base = t * 16;
    for (let y = 0; y < 8; y++) {
      const p0 = bytes[base + y];
      const p1 = bytes[base + y + 8];
      for (let x = 0; x < 8; x++) {
        const bit = 7 - x;
        px[y * 8 + x] = ((p0 >> bit) & 1) | (((p1 >> bit) & 1) << 1);
      }
    }
    tiles[t] = px;
  }
  return tiles;
}

function getEffectiveZ2ColorMap() {
  return state.z2Trans0 ? [0, state.z2ColorMap[1], state.z2ColorMap[2], state.z2ColorMap[3]] : state.z2ColorMap.slice();
}

function mapNesTileToGenesisPx(nesTile) {
  const cmap = getEffectiveZ2ColorMap();
  const out = new Uint8Array(64);
  for (let i = 0; i < 64; i++) {
    out[i] = cmap[nesTile[i]] & 0xF;
  }
  return out;
}

function tileHexKey(px) {
  let s = "";
  for (let i = 0; i < 64; i++) s += (px[i] & 0xF).toString(16);
  return s;
}

function autoRampZ2Colors(palLine) {
  const pal = state.paletteRgb?.[palLine];
  if (!pal) return;
  const entries = [];
  const seen = new Set();
  for (let i = 1; i < 16; i++) {
    const [r, g, b] = pal[i];
    const key = `${r},${g},${b}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const lum = 0.299 * r + 0.587 * g + 0.114 * b;
    entries.push({ idx: i, lum });
  }
  entries.sort((a, b) => a.lum - b.lum);
  if (entries.length >= 4) {
    const last = entries.length - 1;
    state.z2ColorMap = [
      state.z2Trans0 ? 0 : entries[0].idx,
      entries[Math.round(last * 0.33)].idx,
      entries[Math.round(last * 0.66)].idx,
      entries[last].idx,
    ];
  } else if (entries.length > 0) {
    state.z2ColorMap = [
      state.z2Trans0 ? 0 : entries[0].idx,
      entries[Math.min(entries.length - 1, 1)].idx,
      entries[Math.min(entries.length - 1, 2)].idx,
      entries[entries.length - 1].idx,
    ];
  }
}

async function ensureZ2Catalog() {
  if (state.z2Catalog) return state.z2Catalog;
  state.z2Catalog = await apiGet("/api/z2/banks");
  populateZ2BankSelect();
  return state.z2Catalog;
}

function populateZ2BankSelect() {
  const sel = $("#z2BankSelect");
  if (!sel || !state.z2Catalog) return;
  sel.innerHTML = "";
  if (!state.z2Catalog.available) {
    const o = document.createElement("option");
    o.value = "";
    o.textContent = "roms/z2.nes not found";
    sel.appendChild(o);
    return;
  }
  const curated = document.createElement("optgroup");
  curated.label = "Curated Zelda II Maps & Sprites";
  const other = document.createElement("optgroup");
  other.label = "All Other CHR Banks";
  for (const b of state.z2Catalog.banks) {
    const o = document.createElement("option");
    o.value = String(b.id);
    o.textContent = `Bank ${b.id} — ${b.label} (${b.non_empty})`;
    if (b.curated) curated.appendChild(o);
    else other.appendChild(o);
  }
  sel.append(curated, other);
  sel.value = String(state.z2BankId);
}

async function loadZ2Bank(bankId) {
  if (!state.z2Catalog?.available) return null;
  state.z2BankId = bankId;
  const sel = $("#z2BankSelect");
  if (sel) sel.value = String(bankId);
  if (!state.z2BankCache.has(bankId)) {
    const res = await apiGet(`/api/z2/bank/${bankId}`);
    state.z2BankCache.set(bankId, decodeNesBankFromB64(res.chr_b64));
  }
  renderZ2PresetChips();
  renderZ2BankCanvas();
  renderZ2StampPreview();
  updateZ2StampBadge();
  return state.z2BankCache.get(bankId);
}

async function syncZ2ForZone(zoneId) {
  try {
    const [cat, encData] = await Promise.all([ensureZ2Catalog(), ensureZ2Encounters()]);
    if (encData?.available) {
      state.z2EncounterId = encData.default_encounter_by_zone?.[zoneId] || "forest";
      state.z2SelectedMtIndex = 0;
      state.z2MtManualMap = null;
      const mt = getActiveMetatile();
      if (mt) state.z2MtTrans0 = Boolean(mt.bg_transparent);
      renderZ2EncounterChips();
      renderZ2MetatileGrid();
      renderZ2MetatileInspector();
    }
    if (!cat.available) {
      renderZ2Controls();
      return;
    }
    const defaultPal = cat.zone_default_pal_line?.[zoneId] ?? 2;
    state.z2PalLine = defaultPal;
    const pSel = $("#z2PalLineSelect");
    if (pSel) pSel.value = String(defaultPal);
    autoRampZ2Colors(defaultPal);

    const presets = cat.zone_presets?.[zoneId] || [3, 9];
    state.z2Selection = null;
    await loadZ2Bank(presets[0]);
    renderZ2Controls();
    updateZ2BudgetUI();
    if (state.studioAction === "z2") setStudioAction("select");
  } catch (err) {
    console.warn("Zelda II bank load skipped:", err);
  }
}

// --- Authentic 16x16 Zelda II Encounter Metatiles & Exact NES->Genesis Color Resolver ---
function rgbToGenesisWord(r, g, b) {
  const rr = Math.round((r * 7) / 255) & 7;
  const gg = Math.round((g * 7) / 255) & 7;
  const bb = Math.round((b * 7) / 255) & 7;
  return (bb << 9) | (gg << 5) | (rr << 1);
}

function getUnusedPaletteSlots(line) {
  if (!state.tileset) return [];
  const used = new Set([0]);
  for (const blk of state.tileset.blocks) {
    for (const w of blk) {
      if (((w >> 13) & 3) !== line) continue;
      const tid = w & 0x7FF;
      const tile = state.decodedTiles[tid];
      if (!tile) continue;
      for (let i = 0; i < 64; i++) {
        if (tile[i] !== 0) used.add(tile[i]);
      }
    }
  }
  const unused = [];
  for (let i = 1; i < 16; i++) {
    if (!used.has(i)) unused.push(i);
  }
  return unused;
}

function getActiveEncounter() {
  return state.z2EncountersData?.encounters?.find((e) => e.id === state.z2EncounterId)
    || state.z2EncountersData?.encounters?.[0]
    || null;
}

function getActiveMetatile() {
  const enc = getActiveEncounter();
  if (!enc || !enc.metatiles.length) return null;
  const idx = Math.max(0, Math.min(enc.metatiles.length - 1, state.z2SelectedMtIndex));
  return enc.metatiles[idx] || null;
}

function getMetatileUsedShades(mt, bank3Tiles) {
  const used = new Set();
  if (!mt || !bank3Tiles) return used;
  for (const tid of mt.tiles) {
    const t = bank3Tiles[tid];
    if (!t) continue;
    for (let i = 0; i < 64; i++) used.add(t[i]);
  }
  return used;
}

function resolveMetatileGenesisMapping(mt, enc) {
  if (!mt || !enc || !state.tileset) {
    return { palLine: 2, colorMap: [0, 1, 2, 3], plannedAdditions: [], exact: false, maxDist: 999 };
  }
  const bank3Tiles = state.z2BankCache.get(enc.bank);
  const usedShades = getMetatileUsedShades(mt, bank3Tiles);
  const nesSubPal = enc.palettes[mt.pal] || enc.palettes[0];
  const nesRgbTable = state.z2EncountersData?.nes_palette_rgb || NES_2C02_PAL;

  if (state.z2MtManualMap) {
    const line = state.z2MtPalLineMode === "auto" ? 3 : Number(state.z2MtPalLineMode);
    return {
      palLine: line,
      colorMap: state.z2MtManualMap.slice(),
      plannedAdditions: [],
      exact: false,
      maxDist: 0,
    };
  }

  const neededShades = [0, 1, 2, 3].filter((s) => {
    if (s === 0 && state.z2MtTrans0) return false;
    return usedShades.has(s);
  });

  const targetByShade = new Map();
  for (const s of neededShades) {
    const nesIdx = nesSubPal[s];
    const [r, g, b] = nesRgbTable[nesIdx] || [0, 0, 0];
    targetByShade.set(s, { rgb: [r, g, b], word: rgbToGenesisWord(r, g, b) });
  }

  const candidates = state.z2MtPalLineMode === "auto" ? [3, 2, 1] : [Number(state.z2MtPalLineMode)];

  let bestPlan = null;
  for (const line of candidates) {
    const palWords = state.tileset.palettes[line] || [];
    const unused = getUnusedPaletteSlots(line);
    const map = [0, 0, 0, 0];
    const missingWords = [];
    const wordToSlot = new Map();

    for (let i = 1; i < 16; i++) {
      if (!wordToSlot.has(palWords[i])) wordToSlot.set(palWords[i], i);
    }

    for (const s of neededShades) {
      const { word } = targetByShade.get(s);
      if (wordToSlot.has(word)) {
        map[s] = wordToSlot.get(word);
      } else {
        missingWords.push({ shade: s, word });
      }
    }

    // Group identical missing words so we only allocate 1 slot per unique color
    const uniqueMissing = [];
    for (const m of missingWords) {
      if (!uniqueMissing.some((u) => u.word === m.word)) uniqueMissing.push(m.word);
    }

    if (missingWords.length === 0) {
      return { palLine: line, colorMap: map, plannedAdditions: [], exact: true, maxDist: 0 };
    }

    if (state.z2MtExactColors && unused.length >= uniqueMissing.length) {
      const plannedAdditions = [];
      const newWordSlot = new Map();
      for (let i = 0; i < uniqueMissing.length; i++) {
        const slot = unused[i];
        const w = uniqueMissing[i];
        newWordSlot.set(w, slot);
        plannedAdditions.push({ line, index: slot, word: w });
      }
      for (const m of missingWords) {
        map[m.shade] = newWordSlot.get(m.word);
      }
      return { palLine: line, colorMap: map, plannedAdditions, exact: true, maxDist: 0 };
    }

    // Fallback: closest existing colors in this palette line
    const fallbackMap = [0, 0, 0, 0];
    let totalDist = 0;
    let maxDist = 0;
    for (const s of neededShades) {
      const [tr, tg, tb] = targetByShade.get(s).rgb;
      let bestIdx = 1;
      let bestD = Infinity;
      for (let i = 1; i < 16; i++) {
        const [pr, pg, pb] = genesisToRgb(palWords[i]);
        const d = (tr - pr) ** 2 + (tg - pg) ** 2 + (tb - pb) ** 2;
        if (d < bestD) {
          bestD = d;
          bestIdx = i;
        }
      }
      fallbackMap[s] = bestIdx;
      totalDist += bestD;
      if (bestD > maxDist) maxDist = bestD;
    }
    if (!bestPlan || totalDist < bestPlan.totalDist) {
      bestPlan = { palLine: line, colorMap: fallbackMap, plannedAdditions: [], exact: false, maxDist, totalDist };
    }
  }

  return bestPlan || { palLine: 2, colorMap: [0, 1, 2, 3], plannedAdditions: [], exact: false, maxDist: 999 };
}

function applyPlannedPaletteAdditions(entry, plannedAdditions) {
  if (!plannedAdditions || !plannedAdditions.length) return false;
  if (!entry.paletteChanges) entry.paletteChanges = [];
  let changed = false;
  for (const add of plannedAdditions) {
    const before = state.tileset.palettes[add.line][add.index];
    if (before !== add.word) {
      entry.paletteChanges.push({ line: add.line, index: add.index, before, after: add.word });
      state.tileset.palettes[add.line][add.index] = add.word;
      changed = true;
    }
  }
  if (changed) rebuildPaletteCache();
  return changed;
}

async function ensureZ2Encounters() {
  if (state.z2EncountersData) return state.z2EncountersData;
  const data = await apiGet("/api/z2/encounters");
  state.z2EncountersData = data;
  if (data?.available && data.chr_bank3_b64) {
    state.z2BankCache.set(3, decodeNesBankFromB64(data.chr_bank3_b64));
  }
  return data;
}

function setZ2SubMode(mode) {
  state.z2SubMode = mode;
  $$("[data-z2-mode]").forEach((b) => b.classList.toggle("active", b.dataset.z2Mode === mode));
  const encPane = $("#z2EncountersPane");
  const rawPane = $("#z2RawPane");
  const chips = $("#z2EncounterChips");
  const hint = $("#z2ModeHint");
  if (encPane) encPane.hidden = mode !== "encounters";
  if (rawPane) rawPane.hidden = mode !== "raw";
  if (chips) chips.hidden = mode !== "encounters";
  if (hint) {
    hint.textContent = mode === "encounters"
      ? "Click any 16×16 tile, then click or drag on the 128×128 Chunk above to paint."
      : "Click or drag a rectangle on the raw CHR sheet to stamp.";
  }
  if (mode === "encounters") {
    renderZ2EncounterChips();
    renderZ2MetatileGrid();
    renderZ2MetatileInspector();
  }
  updateZ2StampBadge();
  renderChunkEditor();
  renderBlockEditor();
}

function drawZ2MetatileIntoCanvas(canvas, mt, enc, useGenesis, mapping = null) {
  if (!canvas || !mt || !enc) return;
  const bank3 = state.z2BankCache.get(enc.bank);
  if (!bank3) return;
  const ctx = canvas.getContext("2d");
  const off = document.createElement("canvas");
  off.width = 16;
  off.height = 16;
  const octx = off.getContext("2d");
  const img = octx.createImageData(16, 16);
  const nesSubPal = enc.palettes[mt.pal] || enc.palettes[0];
  const nesRgbTable = state.z2EncountersData?.nes_palette_rgb || NES_2C02_PAL;
  const genPal = useGenesis && mapping ? (state.paletteRgb[mapping.palLine] || []) : null;

  for (let ty = 0; ty < 2; ty++) {
    for (let tx = 0; tx < 2; tx++) {
      const tid = mt.tiles[ty * 2 + tx];
      const nesTile = bank3[tid];
      if (!nesTile) continue;
      for (let py = 0; py < 8; py++) {
        for (let px = 0; px < 8; px++) {
          const sv = nesTile[py * 8 + px];
          let rgb = null;
          if (useGenesis && mapping) {
            const ci = mapping.colorMap[sv];
            if (ci === 0) continue;
            rgb = genPal[ci] || [0, 0, 0];
          } else {
            if (sv === 0 && mt.bg_transparent) continue;
            rgb = nesRgbTable[nesSubPal[sv]] || [0, 0, 0];
          }
          const outIdx = ((ty * 8 + py) * 16 + (tx * 8 + px)) * 4;
          img.data[outIdx] = rgb[0];
          img.data[outIdx + 1] = rgb[1];
          img.data[outIdx + 2] = rgb[2];
          img.data[outIdx + 3] = 255;
        }
      }
    }
  }
  octx.putImageData(img, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(off, 0, 0, canvas.width, canvas.height);
}

function renderZ2EncounterChips() {
  const wrap = $("#z2EncounterChips");
  if (!wrap || !state.z2EncountersData?.available) return;
  wrap.innerHTML = "";
  for (const enc of state.z2EncountersData.encounters) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "z2-chip" + (enc.id === state.z2EncounterId ? " active" : "");
    btn.textContent = enc.label;
    btn.onclick = () => {
      state.z2EncounterId = enc.id;
      state.z2SelectedMtIndex = 0;
      state.z2MtManualMap = null;
      const mt = getActiveMetatile();
      if (mt) state.z2MtTrans0 = Boolean(mt.bg_transparent);
      renderZ2EncounterChips();
      renderZ2MetatileGrid();
      renderZ2MetatileInspector();
      setStudioAction("z2");
    };
    wrap.appendChild(btn);
  }
}

function renderZ2MetatileGrid() {
  const grid = $("#z2MetatileGrid");
  if (!grid) return;
  grid.innerHTML = "";
  const enc = getActiveEncounter();
  if (!enc) {
    grid.innerHTML = `<p class="muted">roms/z2.nes not found.</p>`;
    return;
  }
  enc.metatiles.forEach((mt, idx) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "z2-mt-card" + (idx === state.z2SelectedMtIndex ? " selected" : "");
    const c = document.createElement("canvas");
    c.width = 48;
    c.height = 48;
    drawZ2MetatileIntoCanvas(c, mt, enc, false);
    const lbl = document.createElement("span");
    lbl.textContent = mt.name;
    card.append(c, lbl);
    card.onclick = () => {
      state.z2SelectedMtIndex = idx;
      state.z2MtManualMap = null;
      state.z2MtTrans0 = Boolean(mt.bg_transparent);
      renderZ2MetatileGrid();
      renderZ2MetatileInspector();
      setStudioAction("z2");
    };
    grid.appendChild(card);
  });
}

function renderZ2MetatileInspector() {
  const enc = getActiveEncounter();
  const mt = getActiveMetatile();
  if (!enc || !mt) return;

  const lineSel = $("#z2MtPalLineSelect");
  if (lineSel) lineSel.value = state.z2MtPalLineMode;
  const exactChk = $("#z2MtExactColors");
  if (exactChk) exactChk.checked = state.z2MtExactColors;
  const transChk = $("#z2MtTrans0");
  if (transChk) transChk.checked = state.z2MtTrans0;

  const mapping = resolveMetatileGenesisMapping(mt, enc);
  drawZ2MetatileIntoCanvas($("#z2MtPreviewNes"), mt, enc, false);
  drawZ2MetatileIntoCanvas($("#z2MtPreviewGen"), mt, enc, true, mapping);

  const subPalHex = (enc.palettes[mt.pal] || []).map((v) => `$${hex2(v)}`).join(" ");
  const tileHex = mt.tiles.map((t) => `$${hex2(t)}`).join(",");
  const titleEl = $("#z2MtTitle");
  if (titleEl) titleEl.textContent = mt.name;
  const subEl = $("#z2MtSub");
  if (subEl) subEl.textContent = `Tiles [${tileHex}] • NES Pal ${mt.pal}: ${subPalHex}`;
  const budgetEl = $("#z2MtBudget");
  if (budgetEl && state.tileset) {
    budgetEl.textContent = `Tiles: ${state.decodedTiles.length}/1024 • Blocks: ${state.tileset.blocks.length}/1024`;
  }

  const statusEl = $("#z2MtColorStatus");
  const snapBtn = $("#z2MtSnapPalBtn");
  if (statusEl) {
    if (mapping.exact && mapping.plannedAdditions.length === 0) {
      statusEl.textContent = `Line ${mapping.palLine}: 100% exact NES match`;
      statusEl.classList.remove("warn");
      if (snapBtn) snapBtn.hidden = true;
    } else if (mapping.exact && mapping.plannedAdditions.length > 0) {
      statusEl.textContent = `Line ${mapping.palLine}: will add ${mapping.plannedAdditions.length} exact NES color${mapping.plannedAdditions.length === 1 ? "" : "s"}`;
      statusEl.classList.remove("warn");
      if (snapBtn) snapBtn.hidden = true;
    } else {
      statusEl.textContent = `Line ${mapping.palLine}: approximate (no free slots)`;
      statusEl.classList.add("warn");
      if (snapBtn) snapBtn.hidden = false;
    }
  }

  // Render 4 shade slots + 16 target swatches for optional manual override
  const slots = $("#z2MtShadeSlots");
  const genPal = state.paletteRgb?.[mapping.palLine] || [];
  if (slots) {
    slots.innerHTML = "";
    for (let s = 0; s < 4; s++) {
      const ci = mapping.colorMap[s];
      const planned = mapping.plannedAdditions.find((a) => a.index === ci);
      const rgb = ci === 0
        ? null
        : (planned ? genesisToRgb(planned.word) : (genPal[ci] || [0, 0, 0]));
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "z2-shade-btn" + (s === state.z2MtActiveShade ? " active" : "");
      const chip = document.createElement("span");
      chip.className = "z2-shade-chip";
      chip.style.background = rgb
        ? rgbCss(rgb)
        : "repeating-conic-gradient(#333 0% 25%, #111 0% 50%) 50% / 8px 8px";
      const lbl = document.createElement("span");
      lbl.textContent = `${s}→${ci}`;
      btn.append(chip, lbl);
      btn.onclick = () => {
        state.z2MtActiveShade = s;
        renderZ2MetatileInspector();
      };
      slots.appendChild(btn);
    }
  }

  const swatches = $("#z2MtTargetSwatches");
  if (swatches) {
    swatches.innerHTML = "";
    const activeTargetIdx = mapping.colorMap[state.z2MtActiveShade];
    for (let i = 0; i < 16; i++) {
      const sw = document.createElement("button");
      sw.type = "button";
      sw.className = "swatch" + (i === activeTargetIdx ? " selected" : "");
      sw.style.background = i === 0
        ? "repeating-conic-gradient(#333 0% 25%, #111 0% 50%) 50% / 8px 8px"
        : rgbCss(genPal[i] || [0, 0, 0]);
      sw.title = `Assign Line ${mapping.palLine} index ${i} to NES shade ${state.z2MtActiveShade}`;
      sw.onclick = () => {
        const nextMap = mapping.colorMap.slice();
        nextMap[state.z2MtActiveShade] = i;
        state.z2MtManualMap = nextMap;
        if (state.z2MtActiveShade === 0 && i !== 0) {
          state.z2MtTrans0 = false;
        }
        renderZ2MetatileInspector();
        renderChunkEditor();
        renderBlockEditor();
      };
      swatches.appendChild(sw);
    }
  }

  updateZ2StampBadge();
}

function renderZ2PresetChips() {
  const wrap = $("#z2PresetChips");
  if (!wrap || !state.z2Catalog) return;
  wrap.innerHTML = "";
  const presets = state.z2Catalog.zone_presets?.[state.zoneId] || [];
  for (const bid of presets) {
    const info = state.z2Catalog.banks.find((b) => b.id === bid);
    const shortLbl = info ? info.label.split("(")[0].split(",")[0].trim().slice(0, 18) : `Bank ${bid}`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "z2-chip" + (bid === state.z2BankId ? " active" : "");
    btn.textContent = `B${bid}: ${shortLbl}`;
    btn.title = info ? `Bank ${bid} — ${info.label}` : `Bank ${bid}`;
    btn.onclick = () => {
      state.z2Selection = null;
      loadZ2Bank(bid);
    };
    wrap.appendChild(btn);
  }
}

function renderZ2Controls() {
  renderZ2PresetChips();
  const pal = state.paletteRgb?.[state.z2PalLine] || [];
  const cmap = getEffectiveZ2ColorMap();

  const slots = $("#z2ShadeSlots");
  if (slots) {
    slots.innerHTML = "";
    for (let s = 0; s < 4; s++) {
      const idx = cmap[s];
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "z2-shade-btn" + (s === state.z2ActiveShade ? " active" : "");
      const chip = document.createElement("span");
      chip.className = "z2-shade-chip";
      chip.style.background = idx === 0
        ? "repeating-conic-gradient(#333 0% 25%, #111 0% 50%) 50% / 8px 8px"
        : rgbCss(pal[idx] || [0, 0, 0]);
      const lbl = document.createElement("span");
      lbl.textContent = `${s}→${idx}`;
      btn.append(chip, lbl);
      btn.title = `NES shade ${s} maps to Genesis Line ${state.z2PalLine} index ${idx}`;
      btn.onclick = () => {
        state.z2ActiveShade = s;
        renderZ2Controls();
      };
      slots.appendChild(btn);
    }
  }

  const swatches = $("#z2TargetSwatches");
  if (swatches) {
    swatches.innerHTML = "";
    const activeTargetIdx = cmap[state.z2ActiveShade];
    for (let i = 0; i < 16; i++) {
      const sw = document.createElement("button");
      sw.type = "button";
      sw.className = "swatch" + (i === activeTargetIdx ? " selected" : "");
      sw.style.background = i === 0
        ? "repeating-conic-gradient(#333 0% 25%, #111 0% 50%) 50% / 8px 8px"
        : rgbCss(pal[i] || [0, 0, 0]);
      sw.title = `Assign index ${i} to NES shade ${state.z2ActiveShade}`;
      sw.onclick = () => {
        if (state.z2ActiveShade === 0 && i !== 0) {
          state.z2Trans0 = false;
          const t0 = $("#z2Trans0");
          if (t0) t0.checked = false;
        }
        state.z2ColorMap[state.z2ActiveShade] = i;
        renderZ2Controls();
        renderZ2BankCanvas();
        renderZ2StampPreview();
        renderChunkEditor();
        renderBlockEditor();
      };
      swatches.appendChild(sw);
    }
  }

  updateZ2BudgetUI();
  updateZ2StampBadge();
}

function updateZ2BudgetUI() {
  const el = $("#z2BudgetLine");
  if (!el || !state.tileset) return;
  const tCount = state.decodedTiles.length;
  const bCount = state.tileset.blocks.length;
  el.textContent = `Tiles: ${tCount}/1024 • Blocks: ${bCount}/1024`;
  el.classList.toggle("z2-budget-warn", tCount >= 992 || bCount >= 1000);
}

function updateZ2StampBadge() {
  const badge = $("#z2StampBadge");
  const title = $("#z2SelTitle");
  if (state.z2SubMode === "encounters") {
    const mt = getActiveMetatile();
    if (badge) {
      if (mt) {
        badge.hidden = false;
        badge.textContent = `Z2: ${mt.name}`;
      } else {
        badge.hidden = true;
      }
    }
    return;
  }
  const hasSel = Boolean(state.z2Selection && state.z2BankCache.has(state.z2BankId));
  ["z2EnableStampBtn", "z2ReplaceTileBtn", "z2NewTileBtn", "z2NewBlockBtn", "z2ClearStampBtn"].forEach((id) => {
    const b = $(`#${id}`);
    if (b) b.disabled = !hasSel;
  });
  if (!hasSel) {
    if (badge) badge.hidden = true;
    if (title) title.textContent = "No tile selected";
    return;
  }
  const s = state.z2Selection;
  const tid = s.y * 16 + s.x;
  const text = `B${state.z2BankId} $${hex2(tid)} (${s.w}×${s.h})`;
  if (badge) {
    badge.hidden = false;
    badge.textContent = `Z2: ${text}`;
  }
  if (title) title.textContent = `${text} • ${s.w * 8}×${s.h * 8}px`;
}

function renderZ2BankCanvas() {
  const canvas = $("#z2BankCanvas");
  if (!canvas) return;
  const tiles = state.z2BankCache.get(state.z2BankId);
  const scale = state.z2Zoom || 2;
  const sz = 128 * scale;
  if (canvas.width !== sz || canvas.height !== sz) {
    canvas.width = sz;
    canvas.height = sz;
  }
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = "#08090d";
  ctx.fillRect(0, 0, sz, sz);
  if (!tiles) return;

  const off = document.createElement("canvas");
  off.width = 128;
  off.height = 128;
  const octx = off.getContext("2d");
  const img = octx.createImageData(128, 128);

  for (let ty = 0; ty < 16; ty++) {
    for (let tx = 0; tx < 16; tx++) {
      const nes = tiles[ty * 16 + tx];
      for (let py = 0; py < 8; py++) {
        for (let px = 0; px < 8; px++) {
          const rgb = getZ2PreviewColor(nes[py * 8 + px]);
          const outIdx = ((ty * 8 + py) * 128 + (tx * 8 + px)) * 4;
          img.data[outIdx] = rgb[0];
          img.data[outIdx + 1] = rgb[1];
          img.data[outIdx + 2] = rgb[2];
          img.data[outIdx + 3] = 255;
        }
      }
    }
  }
  octx.putImageData(img, 0, 0);
  ctx.drawImage(off, 0, 0, sz, sz);

  const cell = 8 * scale;
  ctx.strokeStyle = "rgba(255,255,255,0.08)";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 16; i++) {
    ctx.beginPath();
    ctx.moveTo(i * cell + 0.5, 0);
    ctx.lineTo(i * cell + 0.5, sz);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, i * cell + 0.5);
    ctx.lineTo(sz, i * cell + 0.5);
    ctx.stroke();
  }

  if (state.z2Selection) {
    const s = state.z2Selection;
    ctx.strokeStyle = "#14b8a6";
    ctx.lineWidth = 2;
    ctx.strokeRect(s.x * cell + 1, s.y * cell + 1, s.w * cell - 2, s.h * cell - 2);
    ctx.fillStyle = "rgba(20, 184, 166, 0.16)";
    ctx.fillRect(s.x * cell, s.y * cell, s.w * cell, s.h * cell);
  }
  if (state.z2Hover) {
    ctx.strokeStyle = "rgba(255,255,255,0.75)";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(state.z2Hover.tx * cell + 0.75, state.z2Hover.ty * cell + 0.75, cell - 1.5, cell - 1.5);
  }
}

function renderZ2StampPreview() {
  const canvas = $("#z2StampPreview");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const tiles = state.z2BankCache.get(state.z2BankId);
  if (!tiles || !state.z2Selection) return;

  const s = state.z2Selection;
  const pw = s.w * 8;
  const ph = s.h * 8;
  const off = document.createElement("canvas");
  off.width = pw;
  off.height = ph;
  const octx = off.getContext("2d");
  const img = octx.createImageData(pw, ph);

  for (let dy = 0; dy < s.h; dy++) {
    for (let dx = 0; dx < s.w; dx++) {
      const nes = tiles[(s.y + dy) * 16 + (s.x + dx)];
      for (let py = 0; py < 8; py++) {
        for (let px = 0; px < 8; px++) {
          const sv = nes[py * 8 + px];
          if (state.z2ViewMode === "genesis") {
            const cmap = getEffectiveZ2ColorMap();
            if (cmap[sv] === 0) continue;
          } else if (state.z2Trans0 && sv === 0) {
            continue;
          }
          const rgb = getZ2PreviewColor(sv);
          const outIdx = ((dy * 8 + py) * pw + (dx * 8 + px)) * 4;
          img.data[outIdx] = rgb[0];
          img.data[outIdx + 1] = rgb[1];
          img.data[outIdx + 2] = rgb[2];
          img.data[outIdx + 3] = 255;
        }
      }
    }
  }
  octx.putImageData(img, 0, 0);
  const fit = Math.min(canvas.width / pw, canvas.height / ph);
  const dw = Math.floor(pw * fit);
  const dh = Math.floor(ph * fit);
  const ox = Math.floor((canvas.width - dw) / 2);
  const oy = Math.floor((canvas.height - dh) / 2);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(off, ox, oy, dw, dh);
}

function drawZ2TilePreview(ctx, dx, dy, size, nesTile) {
  const pxSz = size / 8;
  for (let py = 0; py < 8; py++) {
    for (let px = 0; px < 8; px++) {
      const sv = nesTile[py * 8 + px];
      if (state.z2ViewMode === "genesis") {
        const cmap = getEffectiveZ2ColorMap();
        if (cmap[sv] === 0) continue;
      } else if (state.z2Trans0 && sv === 0) {
        continue;
      }
      ctx.fillStyle = rgbCss(getZ2PreviewColor(sv));
      ctx.fillRect(dx + px * pxSz, dy + py * pxSz, pxSz, pxSz);
    }
  }
}

function drawZ2ChunkGhost(ctx, bx, by) {
  if (state.z2SubMode === "encounters") {
    const enc = getActiveEncounter();
    const mt = getActiveMetatile();
    if (!enc || !mt) return;
    const mapping = resolveMetatileGenesisMapping(mt, enc);
    const off = document.createElement("canvas");
    off.width = 16;
    off.height = 16;
    drawZ2MetatileIntoCanvas(off, mt, enc, true, mapping);
    const hf = $("#chunkBlkHFlip")?.checked;
    const vf = $("#chunkBlkVFlip")?.checked;
    ctx.save();
    ctx.globalAlpha = 0.78;
    ctx.translate(bx * CHUNK_CELL + (hf ? CHUNK_CELL : 0), by * CHUNK_CELL + (vf ? CHUNK_CELL : 0));
    ctx.scale(hf ? -1 : 1, vf ? -1 : 1);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(off, 0, 0, CHUNK_CELL, CHUNK_CELL);
    ctx.restore();
    ctx.save();
    ctx.strokeStyle = "#14b8a6";
    ctx.lineWidth = 2.5;
    ctx.strokeRect(bx * CHUNK_CELL + 1, by * CHUNK_CELL + 1, CHUNK_CELL - 2, CHUNK_CELL - 2);
    ctx.restore();
    return;
  }
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  const bw = s.w === 1 && s.h === 1 ? 1 : Math.ceil(s.w / 2);
  const bh = s.w === 1 && s.h === 1 ? 1 : Math.ceil(s.h / 2);
  ctx.save();
  ctx.globalAlpha = 0.72;
  for (let bdy = 0; bdy < bh; bdy++) {
    for (let bdx = 0; bdx < bw; bdx++) {
      const cx = bx + bdx;
      const cy = by + bdy;
      if (cx >= 8 || cy >= 8) continue;
      for (let ty = 0; ty < 2; ty++) {
        for (let tx = 0; tx < 2; tx++) {
          const sx = s.w === 1 && s.h === 1 ? s.x : s.x + bdx * 2 + tx;
          const sy = s.w === 1 && s.h === 1 ? s.y : s.y + bdy * 2 + ty;
          if (sx >= s.x + s.w || sy >= s.y + s.h) continue;
          drawZ2TilePreview(ctx, cx * CHUNK_CELL + tx * (CHUNK_CELL / 2), cy * CHUNK_CELL + ty * (CHUNK_CELL / 2), CHUNK_CELL / 2, tiles[sy * 16 + sx]);
        }
      }
    }
  }
  ctx.globalAlpha = 1;
  ctx.strokeStyle = "#14b8a6";
  ctx.lineWidth = 2.5;
  const drawW = Math.min(8 - bx, bw);
  const drawH = Math.min(8 - by, bh);
  ctx.strokeRect(bx * CHUNK_CELL + 1, by * CHUNK_CELL + 1, drawW * CHUNK_CELL - 2, drawH * CHUNK_CELL - 2);
  ctx.restore();
}

function drawZ2BlockGhost(ctx, tx, ty) {
  if (state.z2SubMode === "encounters") {
    const enc = getActiveEncounter();
    const mt = getActiveMetatile();
    if (!enc || !mt) return;
    const mapping = resolveMetatileGenesisMapping(mt, enc);
    const off = document.createElement("canvas");
    off.width = 16;
    off.height = 16;
    drawZ2MetatileIntoCanvas(off, mt, enc, true, mapping);
    ctx.save();
    ctx.globalAlpha = 0.78;
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(off, 0, 0, BLOCK_CANVAS_SIZE, BLOCK_CANVAS_SIZE);
    ctx.globalAlpha = 1;
    ctx.strokeStyle = "#14b8a6";
    ctx.lineWidth = 3;
    ctx.strokeRect(1.5, 1.5, BLOCK_CANVAS_SIZE - 3, BLOCK_CANVAS_SIZE - 3);
    ctx.restore();
    return;
  }
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  ctx.save();
  ctx.globalAlpha = 0.75;
  for (let dy = 0; dy < Math.min(2 - ty, s.h); dy++) {
    for (let dx = 0; dx < Math.min(2 - tx, s.w); dx++) {
      const nes = tiles[(s.y + dy) * 16 + (s.x + dx)];
      drawZ2TilePreview(ctx, (tx + dx) * BLOCK_CELL, (ty + dy) * BLOCK_CELL, BLOCK_CELL, nes);
    }
  }
  ctx.globalAlpha = 1;
  ctx.strokeStyle = "#14b8a6";
  ctx.lineWidth = 3;
  ctx.strokeRect(tx * BLOCK_CELL + 1.5, ty * BLOCK_CELL + 1.5, Math.min(2 - tx, s.w) * BLOCK_CELL - 3, Math.min(2 - ty, s.h) * BLOCK_CELL - 3);
  ctx.restore();
}

function makeZ2StampHelpers() {
  const tileLookup = new Map();
  for (let i = 0; i < state.decodedTiles.length; i++) {
    const k = tileHexKey(state.decodedTiles[i]);
    if (!tileLookup.has(k)) tileLookup.set(k, i);
  }
  const blockLookup = new Map();
  for (let i = 0; i < state.tileset.blocks.length; i++) {
    const k = state.tileset.blocks[i].join(",");
    if (!blockLookup.has(k)) blockLookup.set(k, i);
  }
  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  const getOrAddTile = (nesTile) => {
    const mapped = mapNesTileToGenesisPx(nesTile);
    const k = tileHexKey(mapped);
    if (tileLookup.has(k)) return { id: tileLookup.get(k), reused: true };
    const id = state.decodedTiles.length;
    state.decodedTiles.push(mapped);
    tileLookup.set(k, id);
    entry.addedTiles.push(new Uint8Array(mapped));
    return { id, reused: false };
  };

  const getOrAddBlock = (words4) => {
    const k = words4.join(",");
    if (blockLookup.has(k)) return { id: blockLookup.get(k), reused: true };
    const id = state.tileset.blocks.length;
    state.tileset.blocks.push(words4.slice());
    blockLookup.set(k, id);
    entry.addedBlocks.push(words4.slice());
    return { id, reused: false };
  };

  return { entry, getOrAddTile, getOrAddBlock };
}

function mapNesTileWithColorMap(nesTile, colorMap) {
  const out = new Uint8Array(64);
  for (let i = 0; i < 64; i++) {
    out[i] = colorMap[nesTile[i]] & 0xF;
  }
  return out;
}

function buildMetatileBlockWords(mt, enc, mapping, entry, forceFreshTiles = false) {
  const bank3 = state.z2BankCache.get(enc.bank);
  const prio = $("#blockTilePrio")?.checked ? 1 : 0;
  const pal = mapping.palLine;
  const words = [0, 0, 0, 0];

  const tileLookup = new Map();
  if (!forceFreshTiles) {
    for (let i = 0; i < state.decodedTiles.length; i++) {
      const k = tileHexKey(state.decodedTiles[i]);
      if (!tileLookup.has(k)) tileLookup.set(k, i);
    }
  }

  for (let q = 0; q < 4; q++) {
    const nesTile = bank3[mt.tiles[q]];
    const mapped = mapNesTileWithColorMap(nesTile, mapping.colorMap);
    let tid;
    if (!forceFreshTiles) {
      const k = tileHexKey(mapped);
      if (tileLookup.has(k)) {
        tid = tileLookup.get(k);
      } else {
        tid = state.decodedTiles.length;
        state.decodedTiles.push(mapped);
        tileLookup.set(k, tid);
        entry.addedTiles.push(new Uint8Array(mapped));
      }
    } else {
      tid = state.decodedTiles.length;
      state.decodedTiles.push(mapped);
      entry.addedTiles.push(new Uint8Array(mapped));
    }
    words[q] = (prio << 15) | (pal << 13) | (tid & 0x7FF);
  }
  return words;
}

function stampZ2MetatileIntoChunk(bx, by, existingEntry = null) {
  const enc = getActiveEncounter();
  const mt = getActiveMetatile();
  if (!enc || !mt || !state.tileset) return;
  if (bx < 0 || bx > 7 || by < 0 || by > 7) return;

  const isBatch = Boolean(existingEntry);
  const entry = existingEntry || {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  const mapping = resolveMetatileGenesisMapping(mt, enc);
  const palChanged = applyPlannedPaletteAdditions(entry, mapping.plannedAdditions);
  const words = buildMetatileBlockWords(mt, enc, mapping, entry, false);

  let bid = state.tileset.blocks.findIndex(
    (b) => b[0] === words[0] && b[1] === words[1] && b[2] === words[2] && b[3] === words[3],
  );
  if (bid < 0) {
    bid = state.tileset.blocks.length;
    state.tileset.blocks.push(words.slice());
    entry.addedBlocks.push(words.slice());
  }

  const s1 = Number($("#chunkSolid1")?.value ?? mt.solid ?? 0);
  const s2 = Number($("#chunkSolid2")?.value ?? mt.solid ?? 0);
  const hf = $("#chunkBlkHFlip")?.checked ? 1 : 0;
  const vf = $("#chunkBlkVFlip")?.checked ? 1 : 0;
  const idx = by * 8 + bx;
  const before = state.tileset.chunks[state.editChunkId][idx];
  const after = (s1 << 14) | (s2 << 12) | (vf << 11) | (hf << 10) | (bid & 0x3FF);
  if (before !== after) {
    state.tileset.chunks[state.editChunkId][idx] = after;
    entry.chunkChanges.push({ chunkId: state.editChunkId, index: idx, before, after });
  }

  if (!isBatch && !entry.chunkChanges.length && !entry.addedBlocks.length && !entry.addedTiles.length && !palChanged) return;
  if (!isBatch) pushTilesetUndo(entry);

  state.chunkSelBx = bx;
  state.chunkSelBy = by;
  state.editBlockId = bid;
  state.editTileId = words[0] & 0x7FF;
  markTilesetDirty();
  if (palChanged) {
    state.chunkCacheFg.clear();
    state.chunkCacheBg.clear();
    buildChunkPalette();
    renderPaletteEditor();
  } else {
    state.chunkCacheFg.delete(state.editChunkId);
    state.chunkCacheBg.delete(state.editChunkId);
    updateSingleChunkInPalettes(state.editChunkId);
  }
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  drawLevelCanvas();
  setStatus(`Painted "${mt.name}" into Chunk #${hex2(state.editChunkId)} (${bx},${by})`);
}

function stampZ2MetatileIntoBlock() {
  const enc = getActiveEncounter();
  const mt = getActiveMetatile();
  if (!enc || !mt || !state.tileset) return;

  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  const mapping = resolveMetatileGenesisMapping(mt, enc);
  const palChanged = applyPlannedPaletteAdditions(entry, mapping.plannedAdditions);
  const words = buildMetatileBlockWords(mt, enc, mapping, entry, false);

  for (let q = 0; q < 4; q++) {
    const before = state.tileset.blocks[state.editBlockId][q];
    const after = words[q];
    if (before !== after) {
      state.tileset.blocks[state.editBlockId][q] = after;
      entry.blockChanges.push({ blockId: state.editBlockId, index: q, before, after });
    }
  }

  if (!entry.blockChanges.length && !entry.addedTiles.length && !palChanged) return;
  pushTilesetUndo(entry);
  state.editTileId = words[state.blockSelTy * 2 + state.blockSelTx] & 0x7FF;
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  buildChunkPalette();
  renderBlockLibrary();
  renderTileLibrary();
  renderPaletteEditor();
  refreshStudioViews();
  drawLevelCanvas();
  setStatus(`Replaced Block #${hex3(state.editBlockId)} with "${mt.name}"`);
}

function cloneAndEditZ2Metatile() {
  const enc = getActiveEncounter();
  const mt = getActiveMetatile();
  if (!enc || !mt || !state.tileset) return;

  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  const mapping = resolveMetatileGenesisMapping(mt, enc);
  applyPlannedPaletteAdditions(entry, mapping.plannedAdditions);
  const words = buildMetatileBlockWords(mt, enc, mapping, entry, true);

  const newBid = state.tileset.blocks.length;
  state.tileset.blocks.push(words.slice());
  entry.addedBlocks.push(words.slice());
  pushTilesetUndo(entry);

  state.editBlockId = newBid;
  state.blockSelTx = 0;
  state.blockSelTy = 0;
  state.editTileId = words[0] & 0x7FF;
  state.selectedPalLine = mapping.palLine;
  syncBlockControlsFromEntry(getBlockEntry(newBid, 0, 0));
  setStudioAction("select");
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  renderBlockLibrary();
  renderTileLibrary();
  renderPaletteEditor();
  refreshStudioViews();
  setStatus(`Cloned "${mt.name}" as independent Block #${hex3(newBid)} — edit its 8×8 pixels in Stage 4 or stamp onto a chunk!`);
}

function addZ2MetatileToBlocks() {
  const enc = getActiveEncounter();
  const mt = getActiveMetatile();
  if (!enc || !mt || !state.tileset) return;

  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  const mapping = resolveMetatileGenesisMapping(mt, enc);
  const palChanged = applyPlannedPaletteAdditions(entry, mapping.plannedAdditions);
  const words = buildMetatileBlockWords(mt, enc, mapping, entry, false);

  let bid = state.tileset.blocks.findIndex(
    (b) => b[0] === words[0] && b[1] === words[1] && b[2] === words[2] && b[3] === words[3],
  );
  if (bid < 0) {
    bid = state.tileset.blocks.length;
    state.tileset.blocks.push(words.slice());
    entry.addedBlocks.push(words.slice());
  }

  if (entry.addedBlocks.length || entry.addedTiles.length || palChanged) {
    pushTilesetUndo(entry);
    markTilesetDirty();
  }
  state.editBlockId = bid;
  state.blockSelTx = 0;
  state.blockSelTy = 0;
  state.editTileId = words[0] & 0x7FF;
  state.selectedPalLine = mapping.palLine;
  syncBlockControlsFromEntry(getBlockEntry(bid, 0, 0));
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  renderBlockLibrary();
  renderTileLibrary();
  renderPaletteEditor();
  refreshStudioViews();
  setStatus(`Added "${mt.name}" as Block #${hex3(bid)}`);
}

function snapPaletteLineToExactNes() {
  const enc = getActiveEncounter();
  const mt = getActiveMetatile();
  if (!enc || !mt || !state.tileset) return;

  const bank3 = state.z2BankCache.get(enc.bank);
  const usedShades = getMetatileUsedShades(mt, bank3);
  const nesSubPal = enc.palettes[mt.pal] || enc.palettes[0];
  const nesRgbTable = state.z2EncountersData?.nes_palette_rgb || NES_2C02_PAL;
  const line = state.z2MtPalLineMode === "auto" ? 3 : Number(state.z2MtPalLineMode);

  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  let slot = 15;
  for (const s of [3, 2, 1, 0]) {
    if (s === 0 && state.z2MtTrans0) continue;
    if (!usedShades.has(s)) continue;
    const [r, g, b] = nesRgbTable[nesSubPal[s]] || [0, 0, 0];
    const word = rgbToGenesisWord(r, g, b);
    const existing = state.tileset.palettes[line].findIndex((w, i) => i > 0 && w === word);
    if (existing > 0) continue;
    while (slot > 1 && entry.paletteChanges.some((pc) => pc.index === slot)) slot--;
    const before = state.tileset.palettes[line][slot];
    if (before !== word) {
      entry.paletteChanges.push({ line, index: slot, before, after: word });
      state.tileset.palettes[line][slot] = word;
    }
    slot = Math.max(1, slot - 1);
  }
  if (!entry.paletteChanges.length) return;
  pushTilesetUndo(entry);
  markTilesetDirty();
  rebuildPaletteCache();
  renderPaletteEditor();
  renderZ2MetatileInspector();
  refreshStudioViews();
  buildChunkPalette();
  drawLevelCanvas();
  setStatus(`Snapped Line ${line} to exact NES colors for "${mt.name}"`);
}

function cloneActiveBlock() {
  if (!state.tileset) return;
  const srcBlk = state.tileset.blocks[state.editBlockId];
  if (!srcBlk) return;

  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [],
  };

  const newWords = srcBlk.slice();
  const clonedTileMap = new Map();
  for (let q = 0; q < 4; q++) {
    const w = srcBlk[q];
    const tid = w & 0x7FF;
    if (tid === 0) continue;
    let newTid = clonedTileMap.get(tid);
    if (newTid === undefined) {
      const srcPx = state.decodedTiles[tid] || new Uint8Array(64);
      const copy = new Uint8Array(srcPx);
      newTid = state.decodedTiles.length;
      state.decodedTiles.push(copy);
      entry.addedTiles.push(new Uint8Array(copy));
      clonedTileMap.set(tid, newTid);
    }
    newWords[q] = (w & ~0x7FF) | (newTid & 0x7FF);
  }

  const newBid = state.tileset.blocks.length;
  state.tileset.blocks.push(newWords);
  entry.addedBlocks.push(newWords.slice());
  pushTilesetUndo(entry);

  state.editBlockId = newBid;
  selectBlockCell(state.blockSelTx, state.blockSelTy);
  markTilesetDirty();
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  setStatus(`Cloned Block #${hex3(newBid)} with independent 8×8 tiles`);
}

function cloneActiveTile() {
  if (!state.tileset) return;
  const srcPx = state.decodedTiles[state.editTileId];
  if (!srcPx) return;
  const copy = new Uint8Array(srcPx);
  const newTid = state.decodedTiles.length;

  const entry = {
    kind: "z2Stamp",
    chunkChanges: [],
    blockChanges: [],
    tileChanges: [],
    paletteChanges: [],
    baseBlockCount: state.tileset.blocks.length,
    addedBlocks: [],
    baseTileCount: state.decodedTiles.length,
    addedTiles: [new Uint8Array(copy)],
  };

  state.decodedTiles.push(copy);
  const q = state.blockSelTy * 2 + state.blockSelTx;
  const before = state.tileset.blocks[state.editBlockId][q];
  const after = (before & ~0x7FF) | (newTid & 0x7FF);
  if (before !== after) {
    state.tileset.blocks[state.editBlockId][q] = after;
    entry.blockChanges.push({ blockId: state.editBlockId, index: q, before, after });
  }
  pushTilesetUndo(entry);

  state.editTileId = newTid;
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  setStatus(`Cloned Tile #${hex3(newTid)} into Block #${hex3(state.editBlockId)} (${state.blockSelTx},${state.blockSelTy})`);
}

function stampZ2IntoChunk(bx, by) {
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  const pal = state.z2PalLine;
  const prio = $("#blockTilePrio").checked ? 1 : 0;
  const s1 = Number($("#chunkSolid1").value);
  const s2 = Number($("#chunkSolid2").value);
  const hf = $("#chunkBlkHFlip").checked ? 1 : 0;
  const vf = $("#chunkBlkVFlip").checked ? 1 : 0;
  const bw = s.w === 1 && s.h === 1 ? 1 : Math.ceil(s.w / 2);
  const bh = s.w === 1 && s.h === 1 ? 1 : Math.ceil(s.h / 2);

  const { entry, getOrAddTile, getOrAddBlock } = makeZ2StampHelpers();
  let lastBlockId = state.editBlockId;
  let lastTileId = state.editTileId;

  for (let bdy = 0; bdy < bh; bdy++) {
    for (let bdx = 0; bdx < bw; bdx++) {
      const cx = bx + bdx;
      const cy = by + bdy;
      if (cx >= 8 || cy >= 8) continue;
      const words = [0, 0, 0, 0];
      for (let ty = 0; ty < 2; ty++) {
        for (let tx = 0; tx < 2; tx++) {
          const sx = s.w === 1 && s.h === 1 ? s.x : s.x + bdx * 2 + tx;
          const sy = s.w === 1 && s.h === 1 ? s.y : s.y + bdy * 2 + ty;
          if (sx >= s.x + s.w || sy >= s.y + s.h) {
            words[ty * 2 + tx] = 0;
            continue;
          }
          const { id: tid } = getOrAddTile(tiles[sy * 16 + sx]);
          words[ty * 2 + tx] = (prio << 15) | (pal << 13) | (tid & 0x7FF);
          lastTileId = tid;
        }
      }
      const { id: bid } = getOrAddBlock(words);
      lastBlockId = bid;
      const idx = cy * 8 + cx;
      const before = state.tileset.chunks[state.editChunkId][idx];
      const after = (s1 << 14) | (s2 << 12) | (vf << 11) | (hf << 10) | (bid & 0x3FF);
      if (before !== after) {
        state.tileset.chunks[state.editChunkId][idx] = after;
        entry.chunkChanges.push({ chunkId: state.editChunkId, index: idx, before, after });
      }
    }
  }

  if (!entry.chunkChanges.length && !entry.addedBlocks.length && !entry.addedTiles.length) return;
  pushTilesetUndo(entry);
  state.chunkSelBx = bx;
  state.chunkSelBy = by;
  state.editBlockId = lastBlockId;
  state.editTileId = lastTileId;
  markTilesetDirty();
  state.chunkCacheFg.delete(state.editChunkId);
  state.chunkCacheBg.delete(state.editChunkId);
  updateSingleChunkInPalettes(state.editChunkId);
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  drawLevelCanvas();
  setStatus(`Stamped Z2 B${state.z2BankId} (${s.w}×${s.h}) into Chunk #${hex2(state.editChunkId)} (+${entry.addedTiles.length} tile, +${entry.addedBlocks.length} blk)`);
}

function stampZ2IntoBlock(tx, ty) {
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  const pal = state.z2PalLine;
  const prio = $("#blockTilePrio").checked ? 1 : 0;
  const hf = $("#blockTileHFlip").checked ? 1 : 0;
  const vf = $("#blockTileVFlip").checked ? 1 : 0;
  const { entry, getOrAddTile } = makeZ2StampHelpers();
  let lastTileId = state.editTileId;

  for (let dy = 0; dy < Math.min(2 - ty, s.h); dy++) {
    for (let dx = 0; dx < Math.min(2 - tx, s.w); dx++) {
      const { id: tid } = getOrAddTile(tiles[(s.y + dy) * 16 + (s.x + dx)]);
      lastTileId = tid;
      const idx = (ty + dy) * 2 + (tx + dx);
      const before = state.tileset.blocks[state.editBlockId][idx];
      const after = (prio << 15) | (pal << 13) | (vf << 12) | (hf << 11) | (tid & 0x7FF);
      if (before !== after) {
        state.tileset.blocks[state.editBlockId][idx] = after;
        entry.blockChanges.push({ blockId: state.editBlockId, index: idx, before, after });
      }
    }
  }

  if (!entry.blockChanges.length && !entry.addedTiles.length) return;
  pushTilesetUndo(entry);
  state.blockSelTx = tx;
  state.blockSelTy = ty;
  state.editTileId = lastTileId;
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  buildChunkPalette();
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  drawLevelCanvas();
  setStatus(`Stamped Z2 tile into Block #${hex3(state.editBlockId)} (+${entry.addedTiles.length} new tile)`);
}

function stampZ2ReplaceActiveTile() {
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  const dest = state.decodedTiles[state.editTileId];
  if (!dest) return;
  const mapped = mapNesTileToGenesisPx(tiles[s.y * 16 + s.x]);
  const changes = [];
  for (let i = 0; i < 64; i++) {
    if (dest[i] !== mapped[i]) {
      changes.push([i, dest[i], mapped[i]]);
      dest[i] = mapped[i];
    }
  }
  if (!changes.length) return;
  pushTilesetUndo({ kind: "tileStroke", tileId: state.editTileId, changes });
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  buildChunkPalette();
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  drawLevelCanvas();
  setStatus(`Replaced Tile #${hex3(state.editTileId)} with Z2 Bank ${state.z2BankId} $${hex2(s.y * 16 + s.x)}`);
}

function importZ2AsNewTile() {
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  const mapped = mapNesTileToGenesisPx(tiles[s.y * 16 + s.x]);
  state.decodedTiles.push(mapped);
  state.editTileId = state.decodedTiles.length - 1;
  pushTilesetUndo({ kind: "newTile", data: Array.from(mapped) });
  markTilesetDirty();
  renderTileLibrary();
  refreshStudioViews();
  setStatus(`Imported Z2 Bank ${state.z2BankId} $${hex2(s.y * 16 + s.x)} as Tile #${hex3(state.editTileId)}`);
}

function scaleNesGrid(src, srcW, srcH, dstW, dstH) {
  const out = new Array(dstW * dstH);
  for (let y = 0; y < dstH; y++) {
    const sy = Math.min(srcH - 1, Math.floor((y * srcH) / dstH));
    for (let x = 0; x < dstW; x++) {
      const sx = Math.min(srcW - 1, Math.floor((x * srcW) / dstW));
      out[y * dstW + x] = src[sy * srcW + sx];
    }
  }
  return out;
}

function importZ2AsNewBlock() {
  const tiles = state.z2BankCache.get(state.z2BankId);
  const s = state.z2Selection;
  if (!tiles || !s) return;
  const pal = state.z2PalLine;
  const prio = $("#blockTilePrio").checked ? 1 : 0;
  const { entry, getOrAddTile } = makeZ2StampHelpers();
  const words = [0, 0, 0, 0];

  // If a single 8x8 tile is selected and Import Scale > 1, nearest-neighbor upscale to 16x16
  if (s.w === 1 && s.h === 1 && (state.z2ImportScale || 1) > 1) {
    const src8 = tiles[s.y * 16 + s.x];
    const scaled16 = state.z2ImportScale >= 2
      ? scaleNesGrid(src8, 8, 8, 16, 16)
      : (() => {
          const mid = scaleNesGrid(src8, 8, 8, 12, 12);
          const out = new Array(256).fill(0);
          for (let y = 0; y < 12; y++) {
            for (let x = 0; x < 12; x++) out[(y + 4) * 16 + (x + 2)] = mid[y * 12 + x];
          }
          return out;
        })();
    for (let ty = 0; ty < 2; ty++) {
      for (let tx = 0; tx < 2; tx++) {
        const sub = new Array(64);
        for (let py = 0; py < 8; py++) {
          for (let px = 0; px < 8; px++) {
            sub[py * 8 + px] = scaled16[(ty * 8 + py) * 16 + (tx * 8 + px)];
          }
        }
        const { id: tid } = getOrAddTile(sub);
        words[ty * 2 + tx] = (prio << 15) | (pal << 13) | (tid & 0x7FF);
      }
    }
  } else {
    for (let ty = 0; ty < 2; ty++) {
      for (let tx = 0; tx < 2; tx++) {
        const sx = s.w === 1 && s.h === 1 ? s.x : s.x + tx;
        const sy = s.w === 1 && s.h === 1 ? s.y : s.y + ty;
        if (sx >= s.x + s.w || sy >= s.y + s.h) continue;
        const { id: tid } = getOrAddTile(tiles[sy * 16 + sx]);
        words[ty * 2 + tx] = (prio << 15) | (pal << 13) | (tid & 0x7FF);
      }
    }
  }
  const newBid = state.tileset.blocks.length;
  state.tileset.blocks.push(words);
  entry.addedBlocks.push(words.slice());
  state.editBlockId = newBid;
  pushTilesetUndo(entry);
  markTilesetDirty();
  renderBlockLibrary();
  renderTileLibrary();
  refreshStudioViews();
  const scaleTag = (s.w === 1 && s.h === 1 && state.z2ImportScale > 1) ? ` @ ${state.z2ImportScale}×` : "";
  setStatus(`Created Block #${hex3(newBid)} from Z2 Bank ${state.z2BankId}${scaleTag} (+${entry.addedTiles.length} new tile)`);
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
  updateDirtyUI();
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

function paintTilePixel(px, py) {
  if (px < 0 || px > 7 || py < 0 || py > 7) return;
  const idx = py * 8 + px;
  const tile = state.decodedTiles[state.editTileId];
  if (!tile) return;
  const before = tile[idx];
  const after = state.selectedColorIdx;
  if (before === after) return;
  if (state.tileStroke) {
    state.tileStroke.changes.push([idx, before, after]);
  }
  tile[idx] = after;
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  refreshStudioViews();
  updateSingleChunkInPalettes(state.editChunkId);
}

function stampChunkCell(bx, by) {
  if (bx < 0 || bx > 7 || by < 0 || by > 7) return;
  const s1 = Number($("#chunkSolid1").value);
  const s2 = Number($("#chunkSolid2").value);
  const hf = $("#chunkBlkHFlip").checked ? 1 : 0;
  const vf = $("#chunkBlkVFlip").checked ? 1 : 0;
  const idx = by * 8 + bx;
  const before = state.tileset.chunks[state.editChunkId][idx];
  const after = (s1 << 14) | (s2 << 12) | (vf << 11) | (hf << 10) | (state.editBlockId & 0x3FF);
  if (before === after) return;
  pushTilesetUndo({ kind: "chunk", chunkId: state.editChunkId, index: idx, before, after });
  state.tileset.chunks[state.editChunkId][idx] = after;
  state.chunkSelBx = bx;
  state.chunkSelBy = by;
  markTilesetDirty();
  state.chunkCacheFg.delete(state.editChunkId);
  state.chunkCacheBg.delete(state.editChunkId);
  updateSingleChunkInPalettes(state.editChunkId);
  refreshStudioViews();
  drawLevelCanvas();
}

function stampBlockCell(tx, ty) {
  if (tx < 0 || tx > 1 || ty < 0 || ty > 1) return;
  const pal = Number($("#blockPalLine").value);
  const hf = $("#blockTileHFlip").checked ? 1 : 0;
  const vf = $("#blockTileVFlip").checked ? 1 : 0;
  const prio = $("#blockTilePrio").checked ? 1 : 0;
  const idx = ty * 2 + tx;
  const before = state.tileset.blocks[state.editBlockId][idx];
  const after = (prio << 15) | (pal << 13) | (vf << 12) | (hf << 11) | (state.editTileId & 0x7FF);
  if (before === after) return;
  pushTilesetUndo({ kind: "block", blockId: state.editBlockId, index: idx, before, after });
  state.tileset.blocks[state.editBlockId][idx] = after;
  state.blockSelTx = tx;
  state.blockSelTy = ty;
  markTilesetDirty();
  state.chunkCacheFg.clear();
  state.chunkCacheBg.clear();
  refreshStudioViews();
  renderBlockLibrary();
  drawLevelCanvas();
}

function getScaledCanvasPos(canvas, e) {
  const r = canvas.getBoundingClientRect();
  return {
    x: (e.clientX - r.left) * (canvas.width / r.width),
    y: (e.clientY - r.top) * (canvas.height / r.height),
  };
}

function wireEvents() {
  $$(".tab-btn").forEach((btn) => {
    btn.onclick = () => switchMode(btn.dataset.mode);
  });

  $$(".tray-tab").forEach((btn) => {
    btn.onclick = () => switchTray(btn.dataset.tray);
  });

  $$(".seg-btn[data-studio-action]").forEach((btn) => {
    btn.onclick = () => {
      if (btn.dataset.studioAction === "z2") {
        const hasEncounterMt = state.z2SubMode === "encounters" && Boolean(getActiveMetatile());
        const hasRawSel = state.z2SubMode === "raw" && Boolean(state.z2Selection);
        if (!hasEncounterMt && !hasRawSel) {
          switchTray("z2");
          setStatus("Pick a Zelda II tile in the Zelda II Tiles tray first.");
          return;
        }
      }
      setStudioAction(btn.dataset.studioAction);
    };
  });

  // --- Zelda II Encounter 16x16 Mode Events ---
  $$("[data-z2-mode]").forEach((btn) => {
    btn.onclick = () => setZ2SubMode(btn.dataset.z2Mode);
  });
  $("#z2MtPalLineSelect").onchange = (e) => {
    state.z2MtPalLineMode = e.target.value;
    state.z2MtManualMap = null;
    renderZ2MetatileInspector();
    renderChunkEditor();
    renderBlockEditor();
  };
  $("#z2MtExactColors").onchange = (e) => {
    state.z2MtExactColors = e.target.checked;
    state.z2MtManualMap = null;
    renderZ2MetatileInspector();
    renderChunkEditor();
    renderBlockEditor();
  };
  $("#z2MtTrans0").onchange = (e) => {
    state.z2MtTrans0 = e.target.checked;
    state.z2MtManualMap = null;
    renderZ2MetatileInspector();
    renderChunkEditor();
    renderBlockEditor();
  };
  $("#z2MtSnapPalBtn").onclick = snapPaletteLineToExactNes;
  $("#z2MtStampBtn").onclick = () => {
    setStudioAction("z2");
    const mt = getActiveMetatile();
    if (mt) setStatus(`Stamp Z2 active: click or drag on the 128×128 Chunk to paint "${mt.name}".`);
  };
  $("#z2MtCloneEditBtn").onclick = cloneAndEditZ2Metatile;
  $("#z2MtReplaceBlockBtn").onclick = stampZ2MetatileIntoBlock;
  $("#z2MtAddBlockBtn").onclick = addZ2MetatileToBlocks;
  $("#cloneBlockBtn").onclick = cloneActiveBlock;
  $("#cloneTileBtn").onclick = cloneActiveTile;

  // --- Zelda II Tiles Tray Events ---
  $("#z2BankSelect").onchange = (e) => {
    const val = Number(e.target.value);
    if (!Number.isNaN(val)) {
      state.z2Selection = null;
      loadZ2Bank(val);
    }
  };
  $("#z2PalLineSelect").onchange = (e) => {
    state.z2PalLine = Number(e.target.value);
    autoRampZ2Colors(state.z2PalLine);
    renderZ2Controls();
    renderZ2BankCanvas();
    renderZ2StampPreview();
    renderChunkEditor();
    renderBlockEditor();
  };
  $("#z2ZoomSelect").onchange = (e) => {
    state.z2Zoom = Number(e.target.value) || 2;
    renderZ2BankCanvas();
  };
  $("#z2Trans0").onchange = (e) => {
    state.z2Trans0 = e.target.checked;
    renderZ2Controls();
    renderZ2BankCanvas();
    renderZ2StampPreview();
    renderChunkEditor();
    renderBlockEditor();
  };
  $("#z2AutoRampBtn").onclick = () => {
    autoRampZ2Colors(state.z2PalLine);
    renderZ2Controls();
    renderZ2BankCanvas();
    renderZ2StampPreview();
    renderChunkEditor();
    renderBlockEditor();
  };
  $("#z2EnableStampBtn").onclick = () => setStudioAction("z2");
  $("#z2ReplaceTileBtn").onclick = stampZ2ReplaceActiveTile;
  $("#z2NewTileBtn").onclick = importZ2AsNewTile;
  $("#z2NewBlockBtn").onclick = importZ2AsNewBlock;
  $("#z2ClearStampBtn").onclick = () => {
    state.z2Selection = null;
    if (state.studioAction === "z2") setStudioAction("select");
    renderZ2BankCanvas();
    renderZ2StampPreview();
    updateZ2StampBadge();
    renderChunkEditor();
    renderBlockEditor();
  };

  const z2Canvas = $("#z2BankCanvas");
  const getZ2Cell = (e) => {
    const pos = getScaledCanvasPos(z2Canvas, e);
    const cell = 8 * (state.z2Zoom || 2);
    return {
      tx: Math.max(0, Math.min(15, Math.floor(pos.x / cell))),
      ty: Math.max(0, Math.min(15, Math.floor(pos.y / cell))),
    };
  };
  z2Canvas.addEventListener("mousedown", (e) => {
    if (!state.z2BankCache.has(state.z2BankId)) return;
    const { tx, ty } = getZ2Cell(e);
    state.z2DragStart = { tx, ty };
    state.z2Selection = { x: tx, y: ty, w: 1, h: 1 };
    renderZ2BankCanvas();
    renderZ2StampPreview();
    updateZ2StampBadge();
  });
  z2Canvas.addEventListener("mousemove", (e) => {
    if (!state.z2BankCache.has(state.z2BankId)) return;
    const { tx, ty } = getZ2Cell(e);
    state.z2Hover = { tx, ty };
    if (state.z2DragStart) {
      const x0 = Math.min(state.z2DragStart.tx, tx);
      const x1 = Math.max(state.z2DragStart.tx, tx);
      const y0 = Math.min(state.z2DragStart.ty, ty);
      const y1 = Math.max(state.z2DragStart.ty, ty);
      state.z2Selection = { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 };
      renderZ2StampPreview();
      updateZ2StampBadge();
    }
    const tid = ty * 16 + tx;
    const selTxt = state.z2Selection ? ` • Selected ${state.z2Selection.w}×${state.z2Selection.h}` : "";
    $("#z2HoverCaption").textContent = `Bank ${state.z2BankId} $${hex2(tid)} (${tx},${ty})${selTxt}`;
    renderZ2BankCanvas();
  });
  z2Canvas.addEventListener("mouseleave", () => {
    state.z2Hover = null;
    $("#z2HoverCaption").textContent = "Click a tile or drag a rectangle (e.g. 2×2) to stamp";
    renderZ2BankCanvas();
  });

  $("#crumbWorldBtn").onclick = () => switchMode("level");
  $("#editSelectedChunkBtn").onclick = () => {
    selectChunkInStudio(state.selectedChunk, true);
    switchMode("studio");
  };

  $("#showSharedHighlights").onchange = refreshStudioViews;
  $("#ctxSpanSelect").onchange = renderStudioContext;
  ["ctxShowBg", "ctxShowFg", "ctxShowGrid", "ctxShowCol"].forEach((id) => {
    $(`#${id}`).onchange = renderStudioContext;
  });

  $("#ctxLocateBtn").onclick = () => {
    const hits = getAllPlacementsOfChunk(state.editChunkId);
    if (!hits.length) {
      setStatus(`Chunk #${hex2(state.editChunkId)} is not placed in ${state.targetLayer.toUpperCase()} layer`);
      return;
    }
    state.ctxFindCursor = (state.ctxFindCursor + 1) % hits.length;
    const h = hits[state.ctxFindCursor];
    state.ctxCol = h.col;
    state.ctxRow = h.row;
    renderStudioContext();
    updateBreadcrumbsAndStats();
    setStatus(`Showing placement ${state.ctxFindCursor + 1}/${hits.length} of chunk #${hex2(state.editChunkId)}`);
  };

  $("#zoneSelect").onchange = async (e) => {
    const nextZone = e.target.value;
    if (!confirmDiscardIfDirty("switch zones")) {
      e.target.value = state.zoneId;
      return;
    }
    state.zoneId = nextZone;
    populateActSelector();
    await loadZoneAndAct(state.zoneId, state.act);
  };
  $("#actSelect").onchange = async (e) => {
    const nextAct = Number(e.target.value);
    if (!confirmDiscardIfDirty("switch acts")) {
      e.target.value = String(state.act);
      return;
    }
    await loadZoneAndAct(state.zoneId, nextAct);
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
    b.onclick = () => setTool(b.dataset.tool);
  });
  $$(".seg-btn[data-layer]").forEach((b) => {
    b.onclick = () => {
      state.targetLayer = b.dataset.layer;
      $$(".seg-btn[data-layer]").forEach((el) => el.classList.toggle("active", el === b));
      renderStudioContext();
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
      markLevelDirty();
      drawLevelCanvas();
    }
  };

  lc.addEventListener("mousedown", (e) => {
    const { px, py, cx, cy } = getCoords(e);
    if (state.tool === "inspect" || e.altKey) {
      drillToWorld(px, py, true);
      return;
    }
    if (state.tool === "paint" || state.tool === "erase") {
      pushUndo();
      state.isPainting = true;
      paintChunkAt(cx, cy, state.tool === "erase" ? 0 : state.selectedChunk);
    } else if (state.tool === "pick") {
      const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
      state.selectedChunk = grid[cy][cx];
      state.editChunkId = state.selectedChunk;
      $("#selectedChunkLabel").textContent = `#${hex2(state.selectedChunk)}`;
      $$("#chunkPalette .chunk-item").forEach((el) => el.classList.toggle("selected", Number(el.dataset.id) === state.selectedChunk));
    } else if (state.tool === "rect") {
      state.rectStart = { cx, cy };
    } else if (state.tool === "start") {
      state.level.start = { x: px, y: py };
      markLevelDirty();
      renderInspector();
      drawLevelCanvas();
    } else if (state.tool === "end") {
      const clampedEnd = Math.max(320, Math.min(state.levelLimits?.max_xend || 0x3FFF, px));
      state.level.bounds.xend = clampedEnd;
      const signObj = state.level.objects.find((o) => o.id === 0x0D || o.id === 0x3E);
      if (signObj) {
        signObj.x = clampedEnd + 160;
        signObj.y = py;
      } else {
        state.level.objects.push({
          x: clampedEnd + 160,
          y: py,
          id: 0x0D,
          subtype: 0,
          respawn: false,
          x_flip: false,
          y_flip: false,
          remember: false,
        });
      }
      markLevelDirty();
      renderInspector();
      renderLimitsPanel();
      drawLevelCanvas();
      setStatus(`Repositioned Level End to x=${clampedEnd} and Signpost to x=${clampedEnd + 160}.`);
    } else if (state.tool === "object") {
      const hit = state.level.objects.findIndex((o) => Math.abs(o.x - px) < 14 && Math.abs(o.y - py) < 14);
      if (hit >= 0) {
        state.selectedEntity = { type: "object", index: hit };
        state.draggingEntity = true;
      } else {
        state.level.objects.push({ x: px, y: py, id: state.placeObjectId || 0x5C, subtype: 0, respawn: false, x_flip: false, y_flip: false, remember: false });
        state.selectedEntity = { type: "object", index: state.level.objects.length - 1 };
        markLevelDirty();
      }
      renderInspector();
      renderLimitsPanel();
      if (state.activeRailTab === "enemies") renderEnemyPanel();
      drawLevelCanvas();
    } else if (state.tool === "ring") {
      const hit = state.level.rings.findIndex((rg) => Math.abs(rg.x - px) < 14 && Math.abs(rg.y - py) < 14);
      if (hit >= 0) {
        state.selectedEntity = { type: "ring", index: hit };
        state.draggingEntity = true;
      } else {
        state.level.rings.push({ x: px, y: py, count: 3, vertical: false });
        state.selectedEntity = { type: "ring", index: state.level.rings.length - 1 };
        markLevelDirty();
      }
      renderInspector();
      drawLevelCanvas();
    }
  });

  lc.addEventListener("dblclick", (e) => {
    const { px, py } = getCoords(e);
    if (state.tool === "paint" || state.tool === "pick" || state.tool === "inspect") {
      drillToWorld(px, py, true);
    }
  });

  lc.addEventListener("mousemove", (e) => {
    const { px, py, cx, cy } = getCoords(e);
    const info = drillInfoAtWorldPixel(px, py);
    if (info) {
      $("#levelHud").textContent = `X:${px} Y:${py} | Chk $${hex2(info.chunkId)} (${cx},${cy}) → Blk $${hex3(info.ce.blockId)} (${info.bx},${info.by}) → Tile $${hex3(info.be.tileId)} (${info.tx},${info.ty})`;
    } else {
      $("#levelHud").textContent = `X: ${px}, Y: ${py} | Chunk: ${cx}, ${cy}`;
    }
    if (state.isPainting && (state.tool === "paint" || state.tool === "erase")) {
      paintChunkAt(cx, cy, state.tool === "erase" ? 0 : state.selectedChunk);
    } else if (state.draggingEntity && state.selectedEntity) {
      const list = state.selectedEntity.type === "object" ? state.level.objects : state.level.rings;
      const ent = list[state.selectedEntity.index];
      if (ent) {
        ent.x = px;
        ent.y = py;
        markLevelDirty();
        drawLevelCanvas();
      }
    }
  });

  // --- Stage 1: Studio World Context click & hover ---
  const ctxCanvas = $("#studioContextCanvas");
  ctxCanvas.addEventListener("mousemove", (e) => {
    if (!state.level || !state.tileset) return;
    const { cols, rows, c0, r0 } = getContextWindow();
    const pos = getScaledCanvasPos(ctxCanvas, e);
    const cellPx = ctxCanvas.width / cols;
    const cc = Math.floor(pos.x / cellPx);
    const rr = Math.floor(pos.y / cellPx);
    if (cc < 0 || cc >= cols || rr < 0 || rr >= rows) return;
    const col = c0 + cc;
    const row = r0 + rr;
    const lx = Math.floor(((pos.x % cellPx) / cellPx) * 128);
    const ly = Math.floor(((pos.y % cellPx) / cellPx) * 128);
    const grid = state.targetLayer === "fg" ? state.level.fg : state.level.bg;
    const info = drillInfoAtChunkLocal(grid[row][col], lx, ly);
    state.ctxHover = { col, row };
    $("#ctxHoverCaption").textContent = `Chk $${hex2(info.chunkId)} → Blk $${hex3(info.ce.blockId)} → Tile $${hex3(info.be.tileId)}`;
    renderStudioContext();
  });
  ctxCanvas.addEventListener("mouseleave", () => {
    state.ctxHover = null;
    $("#ctxHoverCaption").textContent = "Click any spot to drill 128 → 16 → 8";
    renderStudioContext();
  });
  ctxCanvas.addEventListener("mousedown", (e) => {
    if (!state.level || !state.tileset) return;
    const { cols, rows, c0, r0 } = getContextWindow();
    const pos = getScaledCanvasPos(ctxCanvas, e);
    const cellPx = ctxCanvas.width / cols;
    const cc = Math.floor(pos.x / cellPx);
    const rr = Math.floor(pos.y / cellPx);
    if (cc < 0 || cc >= cols || rr < 0 || rr >= rows) return;
    const px = (c0 + cc) * 128 + ((pos.x % cellPx) / cellPx) * 128;
    const py = (r0 + rr) * 128 + ((pos.y % cellPx) / cellPx) * 128;
    drillToWorld(px, py, false);
  });

  // --- Stage 2: 128×128 Chunk Composer (Select/Drill OR Stamp/Paint) ---
  const chCanvas = $("#chunkEditCanvas");
  chCanvas.addEventListener("mousemove", (e) => {
    if (!state.tileset) return;
    const pos = getScaledCanvasPos(chCanvas, e);
    const bx = Math.floor(pos.x / CHUNK_CELL);
    const by = Math.floor(pos.y / CHUNK_CELL);
    if (bx < 0 || bx > 7 || by < 0 || by > 7) return;
    const ce = getChunkEntry(state.editChunkId, bx, by);
    state.chunkHover = { bx, by };
    $("#chunkHoverCaption").textContent = `Cell (${bx},${by}) • Block $${hex3(ce.blockId)}${ce.xFlip ? " H" : ""}${ce.yFlip ? " V" : ""}`;
    renderChunkEditor();
    if (state.isZ2ChunkPainting) {
      if (!state.z2DragLastCell || state.z2DragLastCell.bx !== bx || state.z2DragLastCell.by !== by) {
        state.z2DragLastCell = { bx, by };
        stampZ2MetatileIntoChunk(bx, by, state.z2DragEntry);
      }
    } else if (state.isChunkPainting) {
      stampChunkCell(bx, by);
    }
  });
  chCanvas.addEventListener("mouseleave", () => {
    state.chunkHover = null;
    $("#chunkHoverCaption").textContent = "Point at a 16×16 block";
    renderChunkEditor();
  });
  chCanvas.addEventListener("mousedown", (e) => {
    if (!state.tileset) return;
    const pos = getScaledCanvasPos(chCanvas, e);
    const bx = Math.floor(pos.x / CHUNK_CELL);
    const by = Math.floor(pos.y / CHUNK_CELL);
    if (bx < 0 || bx > 7 || by < 0 || by > 7) return;
    if (state.studioAction === "z2" && !e.altKey) {
      if (state.z2SubMode === "encounters" && getActiveMetatile()) {
        state.isZ2ChunkPainting = true;
        state.z2DragLastCell = { bx, by };
        state.z2DragEntry = {
          kind: "z2Stamp",
          chunkChanges: [],
          blockChanges: [],
          tileChanges: [],
          paletteChanges: [],
          baseBlockCount: state.tileset.blocks.length,
          addedBlocks: [],
          baseTileCount: state.decodedTiles.length,
          addedTiles: [],
        };
        stampZ2MetatileIntoChunk(bx, by, state.z2DragEntry);
        return;
      }
      if (state.z2Selection) {
        stampZ2IntoChunk(bx, by);
        return;
      }
    }
    const doPaint = (state.studioAction === "paint" && !e.altKey) || e.shiftKey;
    if (doPaint) {
      state.isChunkPainting = true;
      stampChunkCell(bx, by);
    } else {
      const lx = Math.floor((pos.x / CHUNK_CANVAS_SIZE) * 128);
      const ly = Math.floor((pos.y / CHUNK_CANVAS_SIZE) * 128);
      const info = drillInfoAtChunkLocal(state.editChunkId, lx, ly);
      selectChunkCell(bx, by, info.tx, info.ty);
    }
  });

  // --- Stage 3: 16×16 Block Composer (Select/Drill OR Stamp/Paint) ---
  const blkCanvas = $("#blockEditCanvas");
  blkCanvas.addEventListener("mousemove", (e) => {
    if (!state.tileset) return;
    const pos = getScaledCanvasPos(blkCanvas, e);
    const tx = Math.floor(pos.x / BLOCK_CELL);
    const ty = Math.floor(pos.y / BLOCK_CELL);
    if (tx < 0 || tx > 1 || ty < 0 || ty > 1) return;
    const be = getBlockEntry(state.editBlockId, tx, ty);
    state.blockHover = { tx, ty };
    $("#blockHoverCaption").textContent = `(${tx},${ty}) • Tile $${hex3(be.tileId)} • L${be.palLine}${be.xFlip ? " H" : ""}${be.yFlip ? " V" : ""}`;
    renderBlockEditor();
  });
  blkCanvas.addEventListener("mouseleave", () => {
    state.blockHover = null;
    $("#blockHoverCaption").textContent = "Point at an 8×8 tile";
    renderBlockEditor();
  });
  blkCanvas.addEventListener("mousedown", (e) => {
    if (!state.tileset) return;
    const pos = getScaledCanvasPos(blkCanvas, e);
    const tx = Math.floor(pos.x / BLOCK_CELL);
    const ty = Math.floor(pos.y / BLOCK_CELL);
    if (tx < 0 || tx > 1 || ty < 0 || ty > 1) return;
    if (state.studioAction === "z2" && !e.altKey) {
      if (state.z2SubMode === "encounters" && getActiveMetatile()) {
        stampZ2MetatileIntoBlock();
        return;
      }
      if (state.z2Selection) {
        stampZ2IntoBlock(tx, ty);
        return;
      }
    }
    const doPaint = (state.studioAction === "paint" && !e.altKey) || e.shiftKey;
    if (doPaint) {
      stampBlockCell(tx, ty);
    } else {
      selectBlockCell(tx, ty);
    }
  });

  // --- Stage 4: 8×8 Tile Pixel Editor (drag paint + right-click eyedropper) ---
  const tileCanvas = $("#tileEditCanvas");
  tileCanvas.addEventListener("contextmenu", (e) => e.preventDefault());
  tileCanvas.addEventListener("mousedown", (e) => {
    if (!state.tileset) return;
    const pos = getScaledCanvasPos(tileCanvas, e);
    const px = Math.floor(pos.x / TILE_CELL);
    const py = Math.floor(pos.y / TILE_CELL);
    if (px < 0 || px > 7 || py < 0 || py > 7) return;
    if (e.button === 2 || e.altKey) {
      const ci = state.decodedTiles[state.editTileId]?.[py * 8 + px] ?? 0;
      state.selectedColorIdx = ci;
      renderTileEditor();
      renderPaletteEditor();
      return;
    }
    state.isTilePainting = true;
    state.tileStroke = { kind: "tileStroke", tileId: state.editTileId, changes: [] };
    paintTilePixel(px, py);
  });
  tileCanvas.addEventListener("mousemove", (e) => {
    if (!state.tileset) return;
    const pos = getScaledCanvasPos(tileCanvas, e);
    const px = Math.floor(pos.x / TILE_CELL);
    const py = Math.floor(pos.y / TILE_CELL);
    if (px < 0 || px > 7 || py < 0 || py > 7) return;
    state.tileHover = { px, py };
    const ci = state.decodedTiles[state.editTileId]?.[py * 8 + px] ?? 0;
    $("#tileHoverCaption").textContent = `Pixel (${px},${py}) • Color ${ci}`;
    if (state.isTilePainting) {
      paintTilePixel(px, py);
    } else {
      renderTileEditor();
    }
  });
  tileCanvas.addEventListener("mouseleave", () => {
    state.tileHover = null;
    $("#tileHoverCaption").textContent = "Drag to paint • Right-click to pick color";
    renderTileEditor();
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
      markLevelDirty();
      drawLevelCanvas();
    }
    if (state.isTilePainting && state.tileStroke && state.tileStroke.changes.length > 0) {
      pushTilesetUndo(state.tileStroke);
      renderTileLibrary();
      renderBlockLibrary();
      buildChunkPalette();
      drawLevelCanvas();
    }
    if (state.isZ2ChunkPainting && state.z2DragEntry) {
      const e = state.z2DragEntry;
      if (e.chunkChanges.length || e.addedBlocks.length || e.addedTiles.length || (e.paletteChanges && e.paletteChanges.length)) {
        pushTilesetUndo(e);
      }
      state.isZ2ChunkPainting = false;
      state.z2DragEntry = null;
      state.z2DragLastCell = null;
    }
    if (state.z2DragStart) {
      state.z2DragStart = null;
      if (state.z2Selection) {
        setStudioAction("z2");
        setStatus(`Z2 Stamp ready: Bank ${state.z2BankId} (${state.z2Selection.w}×${state.z2Selection.h}) — click a Chunk or Block cell to stamp`);
      }
    }
    state.tileStroke = null;
    state.isTilePainting = false;
    state.isChunkPainting = false;
    state.isPainting = false;
    state.draggingEntity = false;
  });

  $("#tilePreviewLine").onchange = (e) => {
    state.selectedPalLine = Number(e.target.value);
    renderTileEditor();
    renderTileLibrary();
    renderPaletteEditor();
  };

  ["rgbR", "rgbG", "rgbB"].forEach((id) => {
    $(`#${id}`).oninput = () => {
      const r = Number($("#rgbR").value);
      const g = Number($("#rgbG").value);
      const b = Number($("#rgbB").value);
      const word = (b << 9) | (g << 5) | (r << 1);
      const before = state.tileset.palettes[state.selectedPalLine][state.selectedColorIdx];
      if (before === word) return;
      pushTilesetUndo({ kind: "palette", line: state.selectedPalLine, index: state.selectedColorIdx, before, after: word });
      state.tileset.palettes[state.selectedPalLine][state.selectedColorIdx] = word;
      markTilesetDirty();
      rebuildPaletteCache();
      renderPaletteEditor();
      refreshStudioViews();
      renderTileLibrary();
      renderBlockLibrary();
      buildChunkPalette();
      drawLevelCanvas();
      if (state.activeTray === "z2") {
        renderZ2MetatileInspector();
        renderZ2Controls();
        renderZ2BankCanvas();
        renderZ2StampPreview();
      }
    };
  });

  $("#newChunkBtn").onclick = () => {
    if (state.tileset.chunks.length >= 256) return alert("Sonic 2 supports max 256 chunks per level.");
    const data = new Array(64).fill(0);
    state.tileset.chunks.push(data);
    const newId = state.tileset.chunks.length - 1;
    pushTilesetUndo({ kind: "newChunk", data: data.slice() });
    markTilesetDirty();
    buildChunkPalette();
    selectChunkInStudio(newId, true);
  };
  $("#newBlockBtn").onclick = () => {
    const data = [0, 0, 0, 0];
    state.tileset.blocks.push(data);
    state.editBlockId = state.tileset.blocks.length - 1;
    pushTilesetUndo({ kind: "newBlock", data: data.slice() });
    markTilesetDirty();
    renderBlockLibrary();
    refreshStudioViews();
  };
  $("#newTileBtn").onclick = () => {
    const data = new Uint8Array(64);
    state.decodedTiles.push(data);
    state.editTileId = state.decodedTiles.length - 1;
    pushTilesetUndo({ kind: "newTile", data: Array.from(data) });
    markTilesetDirty();
    renderTileLibrary();
    refreshStudioViews();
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

  $("#globalUndoBtn").onclick = undoActive;
  $("#globalRedoBtn").onclick = redoActive;
  $("#revertBtn").onclick = revertUnsaved;
  $("#saveBtn").onclick = saveAll;
  $("#buildBtn").onclick = () => runBuild(false);
  $("#playBtn").onclick = () => runBuild(true);
  $("#closeBuildDialogBtn").onclick = () => $("#buildDialog").close();

  window.addEventListener("beforeunload", (e) => {
    if (!isDirty()) return;
    e.preventDefault();
    e.returnValue = "";
  });

  window.addEventListener("keydown", (e) => {
    const tag = document.activeElement?.tagName;
    const isTyping = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      saveAll();
    } else if (!isTyping && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) redoActive();
      else undoActive();
    } else if (!isTyping && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      redoActive();
    } else if (!isTyping && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const k = e.key.toLowerCase();
      if (k === "1") switchMode("level");
      else if (k === "2") switchMode("studio");
      else if (k === "3") switchMode("world");
      else if (state.activeMode === "level") {
        if (k === "b") setTool("paint");
        else if (k === "v") setTool("inspect");
        else if (k === "e") setTool("erase");
        else if (k === "i") setTool("pick");
        else if (k === "r") setTool("rect");
        else if (k === "o") setTool("object");
        else if (k === "g") setTool("ring");
        else if (k === "s") setTool("start");
        else if (k === "x") setTool("end");
      }
    }
  });

  // Right-rail tabs (Chunks | Enemies)
  $$("[data-rail-tab]").forEach((btn) => {
    btn.onclick = () => switchRailTab(btn.dataset.railTab);
  });

  // Side-by-side tile compare controls
  const cmpModInput = $("#cmpModTileInput");
  if (cmpModInput) {
    cmpModInput.onchange = (e) => {
      state.cmpModTileId = Math.max(0, Math.min(state.decodedTiles.length - 1, Number(e.target.value) || 0));
      renderComparePanel();
    };
  }
  const cmpUseActive = $("#cmpUseActiveBtn");
  if (cmpUseActive) {
    cmpUseActive.onclick = () => {
      state.cmpModTileId = state.editTileId;
      state.cmpModPal = state.selectedPalLine;
      renderComparePanel();
    };
  }
  const cmpModPal = $("#cmpModPalSelect");
  if (cmpModPal) {
    cmpModPal.onchange = (e) => {
      state.cmpModPal = Number(e.target.value);
      renderComparePanel();
    };
  }
  const cmpRefSource = $("#cmpRefSource");
  if (cmpRefSource) {
    cmpRefSource.onchange = async (e) => {
      state.cmpRefSource = e.target.value;
      if (state.cmpRefSource === "z2") {
        await populateCompareBankSelect();
        if (!state.z2BankCache.has(state.cmpRefBankId)) {
          await loadZ2Bank(state.cmpRefBankId);
        }
      }
      renderComparePanel();
    };
  }
  const cmpRefBank = $("#cmpRefBankSelect");
  if (cmpRefBank) {
    cmpRefBank.onchange = async (e) => {
      state.cmpRefBankId = Number(e.target.value);
      if (!state.z2BankCache.has(state.cmpRefBankId)) {
        await loadZ2Bank(state.cmpRefBankId);
      }
      renderComparePanel();
    };
  }
  const cmpRefTile = $("#cmpRefTileInput");
  if (cmpRefTile) {
    cmpRefTile.onchange = (e) => {
      const maxId = state.cmpRefSource === "z2" ? 255 : Math.max(0, state.decodedTiles.length - 1);
      state.cmpRefTileId = Math.max(0, Math.min(maxId, Number(e.target.value) || 0));
      renderComparePanel();
    };
  }
  const cmpRefPal = $("#cmpRefPalSelect");
  if (cmpRefPal) {
    cmpRefPal.onchange = (e) => {
      state.cmpRefPal = Number(e.target.value);
      renderComparePanel();
    };
  }
  const cmpDiff = $("#cmpShowDiff");
  if (cmpDiff) {
    cmpDiff.onchange = (e) => {
      state.cmpShowDiff = e.target.checked;
      renderComparePanel();
    };
  }
  const cmpCopy = $("#cmpCopyRefBtn");
  if (cmpCopy) {
    cmpCopy.onclick = () => {
      const refPx = getRefTilePixels();
      const target = state.decodedTiles[state.cmpModTileId];
      if (!refPx || !target) return;
      pushTilesetUndo();
      for (let i = 0; i < 64; i++) target[i] = refPx[i];
      state.tileset.tiles_b64 = encodeTilesToB64(state.decodedTiles);
      state.chunkCacheFg.clear();
      state.chunkCacheBg.clear();
      markTilesetDirty();
      refreshStudioViews();
      drawLevelCanvas();
      setStatus(`Copied reference tile into Tile #${hex3(state.cmpModTileId)}.`);
    };
  }
  const cmpCanvas = $("#cmpModCanvas");
  if (cmpCanvas) {
    const paintCmp = (e) => {
      const rect = cmpCanvas.getBoundingClientRect();
      const cell = rect.width / 8;
      const tx = Math.max(0, Math.min(7, Math.floor((e.clientX - rect.left) / cell)));
      const ty = Math.max(0, Math.min(7, Math.floor((e.clientY - rect.top) / cell)));
      const tile = state.decodedTiles[state.cmpModTileId];
      if (!tile) return;
      const idx = ty * 8 + tx;
      if (e.button === 2) {
        state.selectedColorIdx = tile[idx];
        updateColorSlidersUI();
        return;
      }
      if (tile[idx] !== state.selectedColorIdx) {
        tile[idx] = state.selectedColorIdx;
        state.tileset.tiles_b64 = encodeTilesToB64(state.decodedTiles);
        state.chunkCacheFg.clear();
        state.chunkCacheBg.clear();
        markTilesetDirty();
        refreshStudioViews();
        drawLevelCanvas();
      }
    };
    cmpCanvas.addEventListener("contextmenu", (e) => e.preventDefault());
    cmpCanvas.addEventListener("mousedown", (e) => {
      if (e.button !== 2) {
        pushTilesetUndo();
        state.isCmpPainting = true;
      }
      paintCmp(e);
    });
    cmpCanvas.addEventListener("mousemove", (e) => {
      if (state.isCmpPainting) paintCmp(e);
    });
    window.addEventListener("mouseup", () => {
      state.isCmpPainting = false;
    });
  }
}

async function init() {
  populateZ2NesPalSelect();
  wireEvents();
  const z2ViewSel = $("#z2ViewModeSelect");
  if (z2ViewSel) {
    z2ViewSel.onchange = (e) => {
      state.z2ViewMode = e.target.value;
      renderZ2BankCanvas();
      renderZ2StampPreview();
      if (state.activeTray === "compare") renderComparePanel();
    };
  }
  const z2NesSel = $("#z2NesPalSelect");
  if (z2NesSel) {
    z2NesSel.onchange = (e) => {
      state.z2NesPalKey = e.target.value;
      renderZ2BankCanvas();
      renderZ2StampPreview();
      if (state.activeTray === "compare") renderComparePanel();
    };
  }
  const z2ScaleSel = $("#z2ImportScaleSelect");
  if (z2ScaleSel) {
    z2ScaleSel.onchange = (e) => {
      state.z2ImportScale = Number(e.target.value) || 1;
      renderZ2StampPreview();
      setStatus(`Import scale set to ${state.z2ImportScale}× (nearest-neighbor).`);
    };
  }
  const data = await apiGet("/api/world");
  state.world = data.config;
  state.objectNames = data.object_names;
  state.enemyCatalog = data.enemy_catalog || [];
  state.levelLimits = data.level_limits || null;
  state.zoneSlots = data.zone_slots;
  populateSelectors();
  await loadZoneAndAct(state.zoneId, state.act);
  renderLimitsPanel();
  renderEnemyPanel();
}

init().catch((err) => {
  console.error(err);
  setStatus(`Error: ${err.message}`);
});
