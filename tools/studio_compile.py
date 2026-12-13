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


def _patch_bin_include(asm_text: str, label: str, new_rel_path: str) -> str:
    pattern = rf"^({re.escape(label)}:\s*BINCLUDE\s*\")([^\"]+)(\".*)$"
    return re.sub(pattern, rf"\g<1>{new_rel_path}\g<3>", asm_text, count=1, flags=re.M)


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

    if custom_order:
        asm_text = _patch_level_order(asm_text, cfg["campaign_order"])

    asm_path.write_text(asm_text, encoding="utf-8")

    return {
        "active": True,
        "levels": [l["key"] for l in compiled_levels],
        "tilesets": compiled_tilesets,
        "custom_order": custom_order,
    }
