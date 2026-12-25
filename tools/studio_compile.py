"""Compile studio/ overrides (levels, tilesets, zone order, custom zones) into s2disasm."""
from __future__ import annotations

import base64
import json
import re
import struct
from pathlib import Path
from typing import Any

from sonic_codecs import compress_kosinski
from studio_data import (
    DEFAULT_CAMPAIGN_ZONES,
    S2_ZONE_SLOTS,
    ZONE_BY_ID,
    encode_layout_bytes,
    encode_objects,
    encode_rings,
    load_world_config,
)


def _s2_asm_act_label(zone_id: str, act: int) -> str:
    if zone_id in ("WFZ", "DEZ", "SCZ"):
        return zone_id
    if zone_id == "MTZ3":
        return "MTZ3"
    return f"{zone_id}{act}"


def _s2_asm_file_label(zone_id: str, act: int) -> str:
    if zone_id == "MTZ3":
        return "MTZ_3"
    return f"{zone_id}_{act}"


def _compile_tileset_override(ts_path: Path, out_dir: Path) -> dict[str, Path]:
    data = json.loads(ts_path.read_text(encoding="utf-8"))
    zid = data["zone_id"]
    out: dict[str, Path] = {}

    if "tiles_b64" in data:
        art_raw = base64.b64decode(data["tiles_b64"])
        p = out_dir / f"ArtKos_{zid}.kos"
        p.write_bytes(compress_kosinski(art_raw))
        out["art"] = p

    if "blocks" in data:
        b16_buf = bytearray()
        for blk in data["blocks"]:
            b16_buf.extend(struct.pack(">4H", *(int(w) & 0xFFFF for w in blk[:4])))
        p = out_dir / f"BM16_{zid}.kos"
        p.write_bytes(compress_kosinski(bytes(b16_buf)))
        out["b16"] = p

    if "chunks" in data:
        b128_buf = bytearray()
        for ch in data["chunks"]:
            b128_buf.extend(struct.pack(">64H", *(int(w) & 0xFFFF for w in ch[:64])))
        p = out_dir / f"BM128_{zid}.kos"
        p.write_bytes(compress_kosinski(bytes(b128_buf)))
        out["b128"] = p

    if "palettes" in data and len(data["palettes"]) >= 4:
        pal_words = []
        for line_idx in (1, 2, 3):
            line = data["palettes"][line_idx]
            pal_words.extend(int(w) & 0xFFFF for w in line[:16])
        p = out_dir / f"Pal_{zid}.bin"
        p.write_bytes(struct.pack(">48H", *pal_words))
        out["pal"] = p

    return out


def _compile_level_override(lvl_path: Path, out_dir: Path) -> dict[str, Any]:
    data = json.loads(lvl_path.read_text(encoding="utf-8"))
    zid = data["zone_id"]
    act = int(data["act"])
    key = f"{zid}_{act}"

    layout_raw = encode_layout_bytes(data["fg"], data["bg"])
    lvl_kos = out_dir / f"Level_{key}.kos"
    lvl_kos.write_bytes(compress_kosinski(layout_raw))

    objs_bin = out_dir / f"Objects_{key}.bin"
    objs_bin.write_bytes(encode_objects(data.get("objects", [])))

    rings_bin = out_dir / f"Rings_{key}.bin"
    rings_bin.write_bytes(encode_rings(data.get("rings", [])))

    start = data.get("start", {"x": 96, "y": 656})
    start_bin = out_dir / f"Start_{key}.bin"
    start_bin.write_bytes(struct.pack(">HH", int(start["x"]) & 0xFFFF, int(start["y"]) & 0xFFFF))

    return {
        "zone_id": zid,
        "act": act,
        "key": key,
        "bounds": data.get("bounds"),
        "layout": f"barba/studio/Level_{key}.kos",
        "objects": f"barba/studio/Objects_{key}.bin",
        "rings": f"barba/studio/Rings_{key}.bin",
        "start": f"barba/studio/Start_{key}.bin",
    }


ZONE_TILESET_LABELS: dict[str, dict[str, str]] = {
    "EHZ":  {"art": "ArtKos_GrassEncounter", "b16": "BM16_Grass",          "b128": "BM128_Grass",          "pal": "Pal_Grass"},
    "CPZ":  {"art": "ArtKos_ParapaPalace",   "b16": "BM16_Parapa",         "b128": "BM128_Parapa",         "pal": "Pal_CPZ"},
    "ARZ":  {"art": "ArtKos_EasternHyrule",  "b16": "BM16_EasternHyrule",  "b128": "BM128_EasternHyrule",  "pal": "Pal_ARZ"},
    "CNZ":  {"art": "ArtKos_NabooruTown",    "b16": "BM16_NabooruTown",    "b128": "BM128_NabooruTown",    "pal": "Pal_CNZ"},
    "HTZ":  {"art": "ArtKos_DeathMountain",  "b16": "BM16_DeathMountain",  "b128": "BM128_DeathMountain",  "pal": "Pal_HTZ"},
    "MCZ":  {"art": "ArtKos_MazeIsland",     "b16": "BM16_MazeIsland",     "b128": "BM128_MazeIsland",     "pal": "Pal_MCZ"},
    "OOZ":  {"art": "ArtKos_ParapaDesert",   "b16": "BM16_ParapaDesert",   "b128": "BM128_ParapaDesert",   "pal": "Pal_OOZ"},
    "MTZ":  {"art": "ArtKos_ThreeEyeRock",   "b16": "BM16_ThreeEyeRock",   "b128": "BM128_ThreeEyeRock",   "pal": "Pal_MTZ"},
    "MTZ3": {"art": "ArtKos_ThreeEyeRock",   "b16": "BM16_ThreeEyeRock",   "b128": "BM128_ThreeEyeRock",   "pal": "Pal_MTZ"},
    "SCZ":  {"art": "ArtKos_OceanCrossing",  "b16": "BM16_OceanCrossing",  "b128": "BM128_OceanCrossing",  "pal": "Pal_SCZ"},
    "WFZ":  {"art": "ArtKos_ValleyOfDeath",  "b16": "BM16_ValleyOfDeath",  "b128": "BM128_ValleyOfDeath",  "pal": "Pal_WFZ"},
    "DEZ":  {"art": "ArtKos_GreatPalace",    "b16": "BM16_GreatPalace",    "b128": "BM128_GreatPalace",    "pal": "Pal_DEZ"},
}


def _patch_bin_include(asm_text: str, label: str, new_rel_path: str) -> str:
    # Supports both `Label: BINCLUDE "path"` and `Label label *\n\tBINCLUDE "path"`
    pattern_inline = rf"^({re.escape(label)}:\s*BINCLUDE\s*\")([^\"]+)(\".*)$"
    updated, count = re.subn(pattern_inline, rf"\g<1>{new_rel_path}\g<3>", asm_text, count=1, flags=re.M)
    if count:
        return updated
    pattern_block = rf"^({re.escape(label)}\s+label\s+\*[^\n]*\n\s*BINCLUDE\s*\")([^\"]+)(\".*)$"
    return re.sub(pattern_block, rf"\g<1>{new_rel_path}\g<3>", asm_text, count=1, flags=re.M)


def _fmt_asm_word(val: int) -> str:
    v = int(val)
    if v < 0:
        return f"-${abs(v):X}"
    return f"${v:X}"


def _patch_level_size(asm_text: str, zone_id: str, act: int, bounds: dict[str, int]) -> str:
    """Update a single act's (xstart, xend, ystart, yend) entry in LevelSize."""
    slot_idx = next((i for i, z in enumerate(S2_ZONE_SLOTS) if z["id"] == zone_id), None)
    if slot_idx is None or act not in (1, 2):
        return asm_text
    target_idx = slot_idx * 2 + (act - 1)

    m = re.search(r"(LevelSize:\s*zoneOrderedTable[^\n]*\n)(.*?)(\n\s*zoneTableEnd)", asm_text, re.S)
    if not m:
        return asm_text

    body = m.group(2)
    entry_re = re.compile(
        r"(\tzoneTableEntry\.w\s+)([^\s,]+)(\s*,\s*)([^\s,]+)(\s*,\s*)([^\s,]+)(\s*,\s*)([^\s;]+)"
    )
    matches = list(entry_re.finditer(body))
    if target_idx >= len(matches):
        return asm_text

    em = matches[target_idx]
    xs = _fmt_asm_word(bounds.get("xstart", 0))
    xe = _fmt_asm_word(bounds.get("xend", 0x2800))
    ys = _fmt_asm_word(bounds.get("ystart", 0))
    ye = _fmt_asm_word(bounds.get("yend", 0x720))
    repl = f"{em.group(1)}{xs}{em.group(3)}{xe}{em.group(5)}{ys}{em.group(7)}{ye}"
    new_body = body[: em.start()] + repl + body[em.end() :]
    return asm_text[: m.start(2)] + new_body + asm_text[m.end(2) :]


def _patch_start_location(asm_text: str, zone_id: str, act: int, new_rel_path: str) -> str:
    """Update a single act's zoneTableBinEntry path in StartLocations."""
    slot_idx = next((i for i, z in enumerate(S2_ZONE_SLOTS) if z["id"] == zone_id), None)
    if slot_idx is None or act not in (1, 2):
        return asm_text
    target_idx = slot_idx * 2 + (act - 1)

    m = re.search(r"(StartLocations:\s*zoneOrderedTable[^\n]*\n)(.*?)(\n\s*zoneTableEnd)", asm_text, re.S)
    if not m:
        return asm_text

    body = m.group(2)
    entry_re = re.compile(r'(\tzoneTableBinEntry\s+2\s*,\s*")([^"]+)(")')
    matches = list(entry_re.finditer(body))
    if target_idx >= len(matches):
        return asm_text

    em = matches[target_idx]
    repl = f'{em.group(1)}{new_rel_path}{em.group(3)}'
    new_body = body[: em.start()] + repl + body[em.end() :]
    return asm_text[: m.start(2)] + new_body + asm_text[m.end(2) :]


def _patch_level_order(asm_text: str, campaign_order: list[str]) -> str:
    """Update LevelOrder table so each act in campaign_order transitions to the next."""
    if not campaign_order:
        return asm_text

    # Map each (zone_id, act) -> next Sonic 2 zone_act constant or -1 (ending)
    next_map: dict[tuple[str, int], str] = {}
    for idx, key in enumerate(campaign_order):
        zid, act_s = key.rsplit("_", 1)
        act = int(act_s)
        if idx + 1 < len(campaign_order):
            nzid, nact_s = campaign_order[idx + 1].rsplit("_", 1)
            nact = int(nact_s)
            slot = ZONE_BY_ID.get(nzid)
            if slot:
                if nzid == "MTZ3":
                    next_map[(zid, act)] = "metropolis_zone_act_3"
                else:
                    next_map[(zid, act)] = f"{slot['s2_const']}_act_{nact}"
        else:
            next_map[(zid, act)] = "-1"

    m = re.search(r"(LevelOrder:\s*zoneOrderedTable[^\n]*\n)(.*?)(\n\s*zoneTableEnd)", asm_text, re.S)
    if not m:
        return asm_text

    lines: list[str] = []
    for z in S2_ZONE_SLOTS:
        zid = z["id"]
        lines.append(f"\t; {zid}")
        for act in (1, 2):
            target = next_map.get((zid, act), "0")
            if zid == "MTZ3" and act == 1:
                target = next_map.get(("MTZ3", 1), "sky_chase_zone_act_1")
            lines.append(f"\tzoneTableEntry.w  {target:<28}; Act {act}")
    new_block = m.group(1) + "\n".join(lines) + m.group(3)
    return asm_text[: m.start()] + new_block + asm_text[m.end() :]


def compile_studio_overrides(root: Path) -> dict[str, Any]:
    """Compile any studio/ edits into s2disasm/barba/studio/ and patch s2.asm if needed."""
    studio_dir = root / "studio"
    if not studio_dir.is_dir():
        return {"active": False, "levels": [], "tilesets": []}

    s2_dir = root / "s2disasm"
    out_dir = s2_dir / "barba" / "studio"
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = load_world_config(root)
    compiled_levels: list[dict[str, Any]] = []
    compiled_tilesets: list[str] = []

    levels_dir = studio_dir / "levels"
    if levels_dir.is_dir():
        for p in sorted(levels_dir.glob("*.json")):
            compiled_levels.append(_compile_level_override(p, out_dir))

    tilesets_dir = studio_dir / "tilesets"
    ts_files: dict[str, dict[str, Path]] = {}
    if tilesets_dir.is_dir():
        for p in sorted(tilesets_dir.glob("*.json")):
            res = _compile_tileset_override(p, out_dir)
            if res:
                zid = p.stem
                ts_files[zid] = res
                compiled_tilesets.append(zid)

    # Check if campaign order differs from default
    default_order: list[str] = []
    for zid in DEFAULT_CAMPAIGN_ZONES:
        for a in range(1, int(ZONE_BY_ID[zid]["acts"]) + 1):
            default_order.append(f"{zid}_{a}")
    custom_order = cfg.get("campaign_order", default_order) != default_order

    if not compiled_levels and not compiled_tilesets and not custom_order:
        return {"active": False, "levels": [], "tilesets": []}

    asm_path = s2_dir / "s2.asm"
    asm_text = asm_path.read_text(encoding="utf-8", errors="ignore")

    for lvl in compiled_levels:
        zid = lvl["zone_id"]
        act = lvl["act"]
        lvl_lbl = f"Level_{_s2_asm_act_label(zid, act)}"
        obj_lbl = f"Objects_{_s2_asm_file_label(zid, act)}"
        rng_lbl = f"Rings_{_s2_asm_file_label(zid, act)}"
        asm_text = _patch_bin_include(asm_text, lvl_lbl, lvl["layout"])
        asm_text = _patch_bin_include(asm_text, obj_lbl, lvl["objects"])
        asm_text = _patch_bin_include(asm_text, rng_lbl, lvl["rings"])
        asm_text = _patch_start_location(asm_text, zid, act, lvl["start"])
        if lvl.get("bounds"):
            asm_text = _patch_level_size(asm_text, zid, act, lvl["bounds"])

    for zid, res in ts_files.items():
        labels = ZONE_TILESET_LABELS.get(zid)
        if not labels:
            continue
        for asset_key, path_obj in res.items():
            lbl = labels.get(asset_key)
            if lbl:
                asm_text = _patch_bin_include(asm_text, lbl, f"barba/studio/{path_obj.name}")

    if custom_order:
        asm_text = _patch_level_order(asm_text, cfg["campaign_order"])

    asm_path.write_text(asm_text, encoding="utf-8")

    return {
        "active": True,
        "levels": [l["key"] for l in compiled_levels],
        "tilesets": compiled_tilesets,
        "custom_order": custom_order,
    }
