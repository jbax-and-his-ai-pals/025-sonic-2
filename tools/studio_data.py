"""Sonic 2 / Barba World & Tile Studio data model, binary decoders, and encoders."""
from __future__ import annotations

import base64
import json
import re
import struct
from pathlib import Path
from typing import Any

from sonic_codecs import compress_kosinski, decompress_kosinski

ROOT = Path(__file__).resolve().parents[1]
S2_DIR = ROOT / "s2disasm"
STUDIO_DIR = ROOT / "studio"

# Sonic 2 internal zone table order (17 entries, 0x00..0x10)
S2_ZONE_SLOTS: list[dict[str, Any]] = [
    {"id": "EHZ", "s2_id": 0x00, "s2_const": "emerald_hill_zone", "default_title": "WESTERN HYRULE", "default_levsel": "WESTERN HYRULE", "acts": 2, "unused": False},
    {"id": "Z01", "s2_id": 0x01, "s2_const": "zone_1", "default_title": "CUSTOM ZONE 1", "default_levsel": "CUSTOM ZONE 1", "acts": 2, "unused": True},
    {"id": "WZ",  "s2_id": 0x02, "s2_const": "wood_zone", "default_title": "WOOD ZONE", "default_levsel": "WOOD ZONE", "acts": 2, "unused": True},
    {"id": "Z03", "s2_id": 0x03, "s2_const": "zone_3", "default_title": "CUSTOM ZONE 3", "default_levsel": "CUSTOM ZONE 3", "acts": 2, "unused": True},
    {"id": "MTZ", "s2_id": 0x04, "s2_const": "metropolis_zone", "default_title": "THREE EYE ROCK", "default_levsel": "THREE EYE ROCK", "acts": 2, "unused": False},
    {"id": "MTZ3","s2_id": 0x05, "s2_const": "metropolis_zone_2", "default_title": "THREE EYE ROCK", "default_levsel": "THREE EYE ROCK", "acts": 1, "unused": False},
    {"id": "WFZ", "s2_id": 0x06, "s2_const": "wing_fortress_zone", "default_title": "VALLEY OF DEATH", "default_levsel": "VALLEY DEATH", "acts": 1, "unused": False},
    {"id": "HTZ", "s2_id": 0x07, "s2_const": "hill_top_zone", "default_title": "DEATH MOUNTAIN", "default_levsel": "DEATH MOUNTAIN", "acts": 2, "unused": False},
    {"id": "HPZ", "s2_id": 0x08, "s2_const": "hidden_palace_zone", "default_title": "HIDDEN PALACE", "default_levsel": "HIDDEN PALACE", "acts": 2, "unused": True},
    {"id": "Z09", "s2_id": 0x09, "s2_const": "zone_9", "default_title": "CUSTOM ZONE 9", "default_levsel": "CUSTOM ZONE 9", "acts": 2, "unused": True},
    {"id": "OOZ", "s2_id": 0x0A, "s2_const": "oil_ocean_zone", "default_title": "PARAPA DESERT", "default_levsel": "PARAPA DESERT", "acts": 2, "unused": False},
    {"id": "MCZ", "s2_id": 0x0B, "s2_const": "mystic_cave_zone", "default_title": "MAZE ISLAND", "default_levsel": "MAZE ISLAND", "acts": 2, "unused": False},
    {"id": "CNZ", "s2_id": 0x0C, "s2_const": "casino_night_zone", "default_title": "NABOORU TOWN", "default_levsel": "NABOORU TOWN", "acts": 2, "unused": False},
    {"id": "CPZ", "s2_id": 0x0D, "s2_const": "chemical_plant_zone", "default_title": "PARAPA PALACE", "default_levsel": "PARAPA PALACE", "acts": 2, "unused": False},
    {"id": "DEZ", "s2_id": 0x0E, "s2_const": "death_egg_zone", "default_title": "GREAT PALACE", "default_levsel": "GREAT PALACE", "acts": 1, "unused": False},
    {"id": "ARZ", "s2_id": 0x0F, "s2_const": "aquatic_ruin_zone", "default_title": "EASTERN HYRULE", "default_levsel": "EASTERN HYRULE", "acts": 2, "unused": False},
    {"id": "SCZ", "s2_id": 0x10, "s2_const": "sky_chase_zone", "default_title": "OCEAN CROSSING", "default_levsel": "OCEAN CROSSING", "acts": 1, "unused": False},
]

ZONE_BY_ID: dict[str, dict[str, Any]] = {z["id"]: z for z in S2_ZONE_SLOTS}

DEFAULT_CAMPAIGN_ZONES = ["EHZ", "CPZ", "ARZ", "CNZ", "HTZ", "MCZ", "OOZ", "MTZ", "SCZ", "WFZ", "DEZ"]

# Exact asset paths in s2disasm/ for each zone's graphics & collision
ZONE_ASSETS: dict[str, dict[str, str]] = {
    "EHZ":  {"pal": "barba/Pal_Grass.bin",          "art": "barba/GrassEncounter.kos",    "b16": "barba/GrassBlocks16.kos",          "b128": "barba/GrassChunks128.kos",          "col1": "collision/EHZ and HTZ primary 16x16 collision index.kos", "col2": "collision/EHZ and HTZ secondary 16x16 collision index.kos"},
    "CPZ":  {"pal": "barba/Pal_Parapa.bin",         "art": "barba/ParapaPalace.kos",      "b16": "barba/ParapaBlocks16.kos",         "b128": "barba/ParapaChunks128.kos",         "col1": "collision/CPZ and DEZ primary 16x16 collision index.kos", "col2": "collision/CPZ and DEZ secondary 16x16 collision index.kos"},
    "ARZ":  {"pal": "barba/Pal_EasternHyrule.bin",  "art": "barba/EasternHyrule.kos",     "b16": "barba/EasternBlocks16.kos",        "b128": "barba/EasternChunks128.kos",        "col1": "collision/ARZ primary 16x16 collision index.kos",         "col2": "collision/ARZ secondary 16x16 collision index.kos"},
    "CNZ":  {"pal": "barba/Pal_Nabooru.bin",        "art": "barba/NabooruTown.kos",       "b16": "barba/NabooruBlocks16.kos",        "b128": "barba/NabooruChunks128.kos",        "col1": "collision/CNZ primary 16x16 collision index.kos",         "col2": "collision/CNZ secondary 16x16 collision index.kos"},
    "HTZ":  {"pal": "barba/Pal_DeathMountain.bin",  "art": "barba/DeathMountain.kos",     "b16": "barba/DeathMountainBlocks16.kos",  "b128": "barba/DeathMountainChunks128.kos",  "col1": "collision/EHZ and HTZ primary 16x16 collision index.kos", "col2": "collision/EHZ and HTZ secondary 16x16 collision index.kos"},
    "MCZ":  {"pal": "barba/Pal_MazeIsland.bin",     "art": "barba/MazeIsland.kos",        "b16": "barba/MazeIslandBlocks16.kos",     "b128": "barba/MazeIslandChunks128.kos",     "col1": "collision/MCZ primary 16x16 collision index.kos",         "col2": "collision/MCZ secondary 16x16 collision index.kos"},
    "OOZ":  {"pal": "barba/Pal_ParapaDesert.bin",   "art": "barba/ParapaDesert.kos",      "b16": "barba/ParapaDesertBlocks16.kos",   "b128": "barba/ParapaDesertChunks128.kos",   "col1": "collision/OOZ primary 16x16 collision index.kos",         "col2": "collision/OOZ secondary 16x16 collision index.kos"},
    "MTZ":  {"pal": "barba/Pal_ThreeEyeRock.bin",   "art": "barba/ThreeEyeRock.kos",      "b16": "barba/ThreeEyeBlocks16.kos",       "b128": "barba/ThreeEyeChunks128.kos",       "col1": "collision/MTZ primary 16x16 collision index.kos",         "col2": "collision/MTZ secondary 16x16 collision index.kos"},
    "MTZ3": {"pal": "barba/Pal_ThreeEyeRock.bin",   "art": "barba/ThreeEyeRock.kos",      "b16": "barba/ThreeEyeBlocks16.kos",       "b128": "barba/ThreeEyeChunks128.kos",       "col1": "collision/MTZ primary 16x16 collision index.kos",         "col2": "collision/MTZ secondary 16x16 collision index.kos"},
    "SCZ":  {"pal": "barba/Pal_OceanCrossing.bin",  "art": "barba/OceanCrossing.kos",     "b16": "barba/OceanCrossingBlocks16.kos",  "b128": "barba/OceanCrossingChunks128.kos",  "col1": "collision/WFZ and SCZ primary 16x16 collision index.kos", "col2": "collision/WFZ and SCZ secondary 16x16 collision index.kos"},
    "WFZ":  {"pal": "barba/Pal_ValleyOfDeath.bin",  "art": "barba/ValleyOfDeath.kos",     "b16": "barba/ValleyBlocks16.kos",         "b128": "barba/ValleyChunks128.kos",         "col1": "collision/WFZ and SCZ primary 16x16 collision index.kos", "col2": "collision/WFZ and SCZ secondary 16x16 collision index.kos"},
    "DEZ":  {"pal": "barba/Pal_GreatPalace.bin",    "art": "barba/GreatPalace.kos",       "b16": "barba/GreatPalaceBlocks16.kos",    "b128": "barba/GreatPalaceChunks128.kos",    "col1": "collision/CPZ and DEZ primary 16x16 collision index.kos", "col2": "collision/CPZ and DEZ secondary 16x16 collision index.kos"},
    # Unused / custom slots default to Western Hyrule (EHZ) or HPZ art until customized
    "Z01":  {"pal": "barba/Pal_Grass.bin",          "art": "barba/GrassEncounter.kos",    "b16": "barba/GrassBlocks16.kos",          "b128": "barba/GrassChunks128.kos",          "col1": "collision/EHZ and HTZ primary 16x16 collision index.kos", "col2": "collision/EHZ and HTZ secondary 16x16 collision index.kos"},
    "WZ":   {"pal": "barba/Pal_Grass.bin",          "art": "barba/GrassEncounter.kos",    "b16": "barba/GrassBlocks16.kos",          "b128": "barba/GrassChunks128.kos",          "col1": "collision/EHZ and HTZ primary 16x16 collision index.kos", "col2": "collision/EHZ and HTZ secondary 16x16 collision index.kos"},
    "Z03":  {"pal": "barba/Pal_Grass.bin",          "art": "barba/GrassEncounter.kos",    "b16": "barba/GrassBlocks16.kos",          "b128": "barba/GrassChunks128.kos",          "col1": "collision/EHZ and HTZ primary 16x16 collision index.kos", "col2": "collision/EHZ and HTZ secondary 16x16 collision index.kos"},
    "HPZ":  {"pal": "barba/Pal_Parapa.bin",         "art": "barba/ParapaPalace.kos",      "b16": "barba/ParapaBlocks16.kos",         "b128": "barba/ParapaChunks128.kos",         "col1": "collision/CPZ and DEZ primary 16x16 collision index.kos", "col2": "collision/CPZ and DEZ secondary 16x16 collision index.kos"},
    "Z09":  {"pal": "barba/Pal_Grass.bin",          "art": "barba/GrassEncounter.kos",    "b16": "barba/GrassBlocks16.kos",          "b128": "barba/GrassChunks128.kos",          "col1": "collision/EHZ and HTZ primary 16x16 collision index.kos", "col2": "collision/EHZ and HTZ secondary 16x16 collision index.kos"},
}

# Hardware / engine limits grounded in s2disasm/s2.constants.asm
LEVEL_LIMITS: dict[str, Any] = {
    "layout_cols": 128,
    "layout_rows": 16,
    "chunk_px": 128,
    "max_width_px": 128 * 128,   # 16,384 px
    "max_height_px": 16 * 128,   # 2,048 px
    "max_chunks": 256,           # Chunk_Table: ds.b $8000 (256 * 128B)
    "max_blocks": 768,           # Block_Table: ds.w $C00 (768 * 8B)
    "recommended_max_tiles": 960,  # ArtTile_ArtKos_LevelArt=$0000; keep below object/signpost art ($0434)
    "screen_w": 320,
    "screen_h": 224,
    "signpost_default_offset_x": 160,  # Center of 320px screen past xend
    "max_rings_per_group": 8,
    "max_xend": 0x3FFF,
    "max_yend": 0x0800,
}

# Complete catalog of ported Zelda II enemies & bosses mapped to true s2.constants.asm ObjIDs
ENEMY_CATALOG: list[dict[str, Any]] = [
    # Grass / Forest Encounter (Western Hyrule / EHZ)
    {"id": 0x5C, "name": "Blue Bot", "s2_name": "Masher", "home_zone": "EHZ", "category": "Overworld", "art": "ArtNem_Bot.nem", "behavior": "Leaping slime (vertical pop-up)"},
    {"id": 0x9D, "name": "Moblin", "s2_name": "Coconuts", "home_zone": "EHZ", "category": "Overworld", "art": "ArtNem_Moblin.nem", "behavior": "Throws projectiles from height"},
    {"id": 0x4B, "name": "Ache", "s2_name": "Buzzer", "home_zone": "EHZ", "category": "Overworld", "art": "ArtNem_Ache.nem", "behavior": "Flying bat, swoops & shoots"},
    # Parapa Palace (CPZ)
    {"id": 0xA5, "name": "Octorok", "s2_name": "Spiny", "home_zone": "CPZ", "category": "Palace", "art": "ArtNem_Octorok.nem", "behavior": "Ground shooter (floor)"},
    {"id": 0xA6, "name": "Octorok (Wall)", "s2_name": "SpinyOnWall", "home_zone": "CPZ", "category": "Palace", "art": "ArtNem_Octorok.nem", "behavior": "Wall-mounted shooter"},
    {"id": 0xA7, "name": "Tektite", "s2_name": "Grabber", "home_zone": "CPZ", "category": "Palace", "art": "ArtNem_Tektite.nem", "behavior": "Drops from ceiling to grab"},
    # Eastern Hyrule (ARZ)
    {"id": 0x8C, "name": "Acheman", "s2_name": "Whisp", "home_zone": "ARZ", "category": "Swamp / Ruins", "art": "ArtNem_Acheman.nem", "behavior": "Chasing flying bat-man"},
    {"id": 0x8D, "name": "Stalfos", "s2_name": "GrounderInWall", "home_zone": "ARZ", "category": "Swamp / Ruins", "art": "ArtNem_Stalfos.nem", "behavior": "Bursts from wall & patrols"},
    {"id": 0x91, "name": "Bago-Bago", "s2_name": "ChopChop", "home_zone": "ARZ", "category": "Swamp / Ruins", "art": "ArtNem_BagoBago.nem", "behavior": "Leaping skeleton fish"},
    # Nabooru Town (CNZ)
    {"id": 0xC8, "name": "Iron Knuckle", "s2_name": "Crawl", "home_zone": "CNZ", "category": "Town / Guard", "art": "ArtNem_IronKnuckle.nem", "behavior": "Shielded knight; front blocks hits"},
    # Death Mountain (HTZ)
    {"id": 0x94, "name": "Death Mtn Hydra", "s2_name": "Rexon", "home_zone": "HTZ", "category": "Mountain", "art": "ArtNem_DeathHydra.nem", "behavior": "Segmented lava/rock serpent"},
    {"id": 0x92, "name": "Death Mtn Tektite", "s2_name": "Spiker", "home_zone": "HTZ", "category": "Mountain", "art": "ArtNem_DeathTektite.nem", "behavior": "Launches spike projectile"},
    {"id": 0x95, "name": "Death Mtn Bubble", "s2_name": "Sol", "home_zone": "HTZ", "category": "Mountain", "art": "ArtNem_DeathBubble.nem", "behavior": "Orbiting fireball core"},
    # Maze Island (MCZ)
    {"id": 0x9E, "name": "Maze Serpent", "s2_name": "Crawlton", "home_zone": "MCZ", "category": "Maze", "art": "ArtNem_MazeSerpent.nem", "behavior": "Lunging wall/ground serpent"},
    {"id": 0xA3, "name": "Maze Bubble", "s2_name": "Flasher", "home_zone": "MCZ", "category": "Maze", "art": "ArtNem_MazeBubble.nem", "behavior": "Flashing electrified orb"},
    # Parapa Desert (OOZ)
    {"id": 0x4A, "name": "Desert Octorok", "s2_name": "Octus", "home_zone": "OOZ", "category": "Desert", "art": "ArtNem_DesertOctorok.nem", "behavior": "Hovering shooter"},
    {"id": 0x50, "name": "Desert Ache", "s2_name": "Aquis", "home_zone": "OOZ", "category": "Desert", "art": "ArtNem_DesertAche.nem", "behavior": "Flying swooper & projectile"},
    # Three Eye Rock (MTZ)
    {"id": 0xA1, "name": "Fokka", "s2_name": "Slicer", "home_zone": "MTZ", "category": "Dark Palace", "art": "ArtNem_ThreeEyeFokka.nem", "behavior": "Flying sword-throwing knight"},
    {"id": 0x9F, "name": "Three-Eye Knuckle", "s2_name": "Shellcracker", "home_zone": "MTZ", "category": "Dark Palace", "art": "ArtNem_ThreeEyeKnuckle.nem", "behavior": "Long-reach armored knight"},
    {"id": 0xA4, "name": "Three-Eye Bubble", "s2_name": "Asteron", "home_zone": "MTZ", "category": "Dark Palace", "art": "ArtNem_ThreeEyeBubble.nem", "behavior": "Explodes into radial sparks"},
    # Ocean Crossing (SCZ)
    {"id": 0x9A, "name": "Sea Octorok", "s2_name": "Turtloid", "home_zone": "SCZ", "category": "Ocean", "art": "ArtNem_SeaOctorok.nem", "behavior": "Gliding sea shooter"},
    {"id": 0x99, "name": "Sky Tektite", "s2_name": "Nebula", "home_zone": "SCZ", "category": "Ocean", "art": "ArtNem_SkyTektite.nem", "behavior": "Aerial divebomber"},
    # Valley of Death (WFZ)
    {"id": 0xAD, "name": "Wizzrobe Base", "s2_name": "CluckerBase", "home_zone": "WFZ", "category": "Valley", "art": "ArtNem_ValleyWizzrobe.nem", "behavior": "Stationary spell turret"},
    {"id": 0xAE, "name": "Wizzrobe", "s2_name": "Clucker", "home_zone": "WFZ", "category": "Valley", "art": "ArtNem_ValleyWizzrobe.nem", "behavior": "Pop-up magic shooter"},
    # Bosses
    {"id": 0x56, "name": "Link Boss (EHZ)", "s2_name": "EHZBoss", "home_zone": "EHZ", "category": "Boss", "art": "ArtNem_EggpodEHZ.nem", "behavior": "Western Hyrule Act 2 boss"},
    {"id": 0x5D, "name": "Link Boss (CPZ)", "s2_name": "CPZBoss", "home_zone": "CPZ", "category": "Boss", "art": "ArtNem_Eggpod.nem", "behavior": "Parapa Palace boss"},
    {"id": 0x89, "name": "Link Boss (ARZ)", "s2_name": "ARZBoss", "home_zone": "ARZ", "category": "Boss", "art": "ArtNem_Eggpod.nem", "behavior": "Eastern Hyrule boss"},
    {"id": 0x51, "name": "Link Boss (CNZ)", "s2_name": "CNZBoss", "home_zone": "CNZ", "category": "Boss", "art": "ArtNem_Eggpod.nem", "behavior": "Nabooru Town boss"},
    {"id": 0x52, "name": "Link Boss (HTZ)", "s2_name": "HTZBoss", "home_zone": "HTZ", "category": "Boss", "art": "ArtNem_HTZBoss.nem", "behavior": "Death Mountain boss"},
    {"id": 0x57, "name": "Link Boss (MCZ)", "s2_name": "MCZBoss", "home_zone": "MCZ", "category": "Boss", "art": "ArtNem_Eggpod.nem", "behavior": "Maze Island boss"},
    {"id": 0x55, "name": "Link Boss (OOZ)", "s2_name": "OOZBoss", "home_zone": "OOZ", "category": "Boss", "art": "ArtNem_OOZBoss.nem", "behavior": "Parapa Desert boss"},
    {"id": 0x54, "name": "Link Boss (MTZ)", "s2_name": "MTZBoss", "home_zone": "MTZ", "category": "Boss", "art": "ArtNem_Eggpod.nem", "behavior": "Three Eye Rock boss"},
]

# Common Sonic 2 / Barba Object IDs for human-readable labels in the editor
OBJECT_NAMES: dict[int, str] = {
    0x03: "Layer Switcher",
    0x0B: "CPZ/Parapa Staircase",
    0x0D: "Signpost / Goal",
    0x11: "Bridge",
    0x14: "Seesaw",
    0x15: "Swinging Platform",
    0x16: "Collapsing Platform",
    0x18: "Moving Platform",
    0x19: "OOZ/Desert Platform",
    0x1B: "Speed Booster",
    0x1D: "Springboard",
    0x1E: "Water / Spin Tube",
    0x26: "Monitor / Item Box",
    0x28: "Invisible Solid",
    0x2B: "Floating Platform",
    0x32: "Spikes",
    0x33: "Spring (Red/Yellow)",
    0x3E: "Palace Vault (Capsule)",
    0x40: "Pressure Spring",
    0x41: "Diagonal Spring",
    0x79: "Starpost (Checkpoint)",
    **{e["id"]: f"{e['name']} ({e['s2_name']})" for e in ENEMY_CATALOG},
    0x8E: "Stalfos (Wall 2)",
}


def genesis_word_to_rgb(w: int) -> list[int]:
    """Convert 16-bit Genesis 0x0BGR word to [R, G, B] (0..255)."""
    r = (w >> 1) & 7
    g = (w >> 5) & 7
    b = (w >> 9) & 7
    return [round(r * 255 / 7), round(g * 255 / 7), round(b * 255 / 7)]


def _act_file_stem(zone_id: str, act: int) -> str:
    if zone_id in ("WFZ", "DEZ", "SCZ"):
        return zone_id
    if zone_id == "MTZ3":
        return "MTZ_3"
    return f"{zone_id}_{act}"


def _s2_level_layout_path(s2_dir: Path, zone_id: str, act: int) -> Path:
    stem = _act_file_stem(zone_id, act)
    p = s2_dir / "level" / "layout" / f"{stem}.kos"
    if p.is_file():
        return p
    return s2_dir / "level" / "layout" / "EHZ_1.kos"


def _s2_objects_path(s2_dir: Path, zone_id: str, act: int) -> Path:
    if zone_id == "EHZ":
        return s2_dir / "barba" / f"Objects_Grass_{act}.bin"
    if zone_id == "MTZ3":
        return s2_dir / "level" / "objects" / "MTZ_3.bin"
    p = s2_dir / "level" / "objects" / f"{zone_id}_{act}.bin"
    if p.is_file():
        return p
    return s2_dir / "level" / "objects" / "EHZ_1.bin"


def _s2_rings_path(s2_dir: Path, zone_id: str, act: int) -> Path:
    if zone_id == "MTZ3":
        return s2_dir / "level" / "rings" / "MTZ_3.bin"
    p = s2_dir / "level" / "rings" / f"{zone_id}_{act}.bin"
    if p.is_file():
        return p
    return s2_dir / "level" / "rings" / "EHZ_1.bin"


def _s2_startpos_path(s2_dir: Path, zone_id: str, act: int) -> Path:
    if zone_id == "MTZ3":
        return s2_dir / "startpos" / "MTZ_3.bin"
    p = s2_dir / "startpos" / f"{zone_id}_{act}.bin"
    if p.is_file():
        return p
    return s2_dir / "startpos" / "EHZ_1.bin"


def _parse_level_sizes(s2_dir: Path) -> dict[str, dict[str, int]]:
    """Parse LevelSize table from s2disasm/s2.asm into { 'EHZ_1': {xstart, xend, ystart, yend}, ... }."""
    text = (s2_dir / "s2.asm").read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"LevelSize:\s*zoneOrderedTable.*?\n(.*?)\n\s*zoneTableEnd", text, re.S)
    sizes: dict[str, dict[str, int]] = {}
    if not m:
        return sizes
    entries = re.findall(
        r"zoneTableEntry\.w\s+([^\s,]+)\s*,\s*([^\s,]+)\s*,\s*([^\s,]+)\s*,\s*([^\s;]+)",
        m.group(1),
    )

    def _val(tok: str) -> int:
        tok = tok.strip()
        neg = tok.startswith("-")
        if neg:
            tok = tok[1:]
        v = int(tok[1:], 16) if tok.startswith("$") else int(tok, 10)
        return -v if neg else v

    idx = 0
    for z in S2_ZONE_SLOTS:
        for act in (1, 2):
            if idx >= len(entries):
                break
            xs, xe, ys, ye = (_val(t) for t in entries[idx])
            sizes[f"{z['id']}_{act}"] = {
                "xstart": xs,
                "xend": xe,
                "ystart": ys,
                "yend": ye,
            }
            idx += 1
    return sizes


def load_world_config(root: Path = ROOT) -> dict[str, Any]:
    """Load studio/world_config.json, or initialize default Barba 11-zone config."""
    cfg_path = root / "studio" / "world_config.json"
    if cfg_path.is_file():
        return json.loads(cfg_path.read_text(encoding="utf-8"))

    zones: list[dict[str, Any]] = []
    campaign_order: list[str] = []
    for zid in DEFAULT_CAMPAIGN_ZONES:
        slot = ZONE_BY_ID[zid]
        n_acts = int(slot["acts"])
        acts = [
            {
                "act": a,
                "key": f"{zid}_{a}",
                "name": f"Act {a}",
                "status": "wip",
                "modified": False,
            }
            for a in range(1, n_acts + 1)
        ]
        for a in acts:
            campaign_order.append(a["key"])
        zones.append({
            "id": zid,
            "s2_id": slot["s2_id"],
            "title": slot["default_title"],
            "levsel": slot["default_levsel"],
            "status": "wip",
            "graphics_status": "wip",
            "tileset_source": zid,
            "custom": False,
            "acts": acts,
        })

    return {
        "version": 1,
        "zones": zones,
        "campaign_order": campaign_order,
        "available_slots": [z["id"] for z in S2_ZONE_SLOTS if z["unused"]],
    }


def save_world_config(cfg: dict[str, Any], root: Path = ROOT) -> None:
    studio_dir = root / "studio"
    studio_dir.mkdir(parents=True, exist_ok=True)
    (studio_dir / "world_config.json").write_text(
        json.dumps(cfg, indent=2) + "\n",
        encoding="utf-8",
    )


def decode_palette(zone_id: str, root: Path = ROOT) -> list[list[int]]:
    """Return 4x16 Genesis 0x0BGR words (Line 0 Barba/Sonic + Lines 1..3 zone)."""
    s2_dir = root / "s2disasm"
    ts_override = root / "studio" / "tilesets" / f"{zone_id}.json"
    if ts_override.is_file():
        data = json.loads(ts_override.read_text(encoding="utf-8"))
        if "palettes" in data:
            return data["palettes"]

    # Line 0: SonicAndTails.bin (32 bytes = 16 words)
    line0_bytes = (s2_dir / "art" / "palettes" / "SonicAndTails.bin").read_bytes()[:32]
    line0 = list(struct.unpack(">16H", line0_bytes))

    assets = ZONE_ASSETS.get(zone_id, ZONE_ASSETS["EHZ"])
    pal_bytes = (s2_dir / assets["pal"]).read_bytes()
    words = list(struct.unpack(f">{len(pal_bytes) // 2}H", pal_bytes))
    # Pad/trim to 48 words (lines 1, 2, 3)
    while len(words) < 48:
        words.append(0)
    lines = [
        line0,
        words[0:16],
        words[16:32],
        words[32:48],
    ]
    # In-game backdrop color (index 0) uses the zone's sky color from line 1[0]
    lines[0][0] = lines[1][0]
    return lines


def decode_tileset(zone_id: str, root: Path = ROOT) -> dict[str, Any]:
    """Decode palettes, 8x8 tiles (base64), 16x16 blocks, 128x128 chunks, and collision."""
    s2_dir = root / "s2disasm"
    ts_override = root / "studio" / "tilesets" / f"{zone_id}.json"
    if ts_override.is_file():
        return json.loads(ts_override.read_text(encoding="utf-8"))

    assets = ZONE_ASSETS.get(zone_id, ZONE_ASSETS["EHZ"])
    palettes = decode_palette(zone_id, root)

    art_raw = decompress_kosinski((s2_dir / assets["art"]).read_bytes())
    b16_raw = decompress_kosinski((s2_dir / assets["b16"]).read_bytes())
    b128_raw = decompress_kosinski((s2_dir / assets["b128"]).read_bytes())

    n_blocks = len(b16_raw) // 8
    blocks = [
        list(struct.unpack_from(">4H", b16_raw, i * 8))
        for i in range(n_blocks)
    ]

    n_chunks = len(b128_raw) // 128
    chunks = [
        list(struct.unpack_from(">64H", b128_raw, i * 128))
        for i in range(n_chunks)
    ]

    col1: list[int] = []
    col2: list[int] = []
    col1_path = s2_dir / assets["col1"]
    col2_path = s2_dir / assets["col2"]
    if col1_path.is_file():
        col1 = list(decompress_kosinski(col1_path.read_bytes()))
    if col2_path.is_file():
        col2 = list(decompress_kosinski(col2_path.read_bytes()))

    return {
        "zone_id": zone_id,
        "palettes": palettes,
        "tiles_b64": base64.b64encode(art_raw).decode("ascii"),
        "tile_count": len(art_raw) // 32,
        "blocks": blocks,
        "chunks": chunks,
        "col1": col1,
        "col2": col2,
    }


def save_tileset(zone_id: str, payload: dict[str, Any], root: Path = ROOT) -> None:
    ts_dir = root / "studio" / "tilesets"
    ts_dir.mkdir(parents=True, exist_ok=True)
    (ts_dir / f"{zone_id}.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )


def decode_rings(raw: bytes) -> list[dict[str, Any]]:
    rings: list[dict[str, Any]] = []
    pos = 0
    while pos + 4 <= len(raw):
        x, yw = struct.unpack_from(">HH", raw, pos)
        if x == 0xFFFF:
            break
        vertical = bool((yw >> 15) & 1)
        count = ((yw >> 12) & 7) + 1
        y = yw & 0x0FFF
        rings.append({"x": x, "y": y, "count": count, "vertical": vertical})
        pos += 4
    return rings


def encode_rings(rings: list[dict[str, Any]]) -> bytes:
    buf = bytearray()
    for r in sorted(rings, key=lambda item: (item["x"], item["y"])):
        x = max(0, min(0xFFFE, int(r["x"])))
        y = max(0, min(0x0FFF, int(r["y"])))
        cnt = max(1, min(8, int(r.get("count", 1)))) - 1
        vert = 1 if r.get("vertical") else 0
        yw = (vert << 15) | (cnt << 12) | y
        buf.extend(struct.pack(">HH", x, yw))
    buf.extend(b"\xFF\xFF")
    return bytes(buf)


def decode_objects(raw: bytes) -> list[dict[str, Any]]:
    objs: list[dict[str, Any]] = []
    pos = 0
    while pos + 6 <= len(raw):
        x, yw, oid, sub = struct.unpack_from(">HHBB", raw, pos)
        if x == 0xFFFF:
            break
        objs.append({
            "x": x,
            "y": yw & 0x0FFF,
            "respawn": bool((yw >> 15) & 1),
            "y_flip": bool((yw >> 14) & 1),
            "x_flip": bool((yw >> 13) & 1),
            "remember": bool((yw >> 12) & 1),
            "id": oid,
            "subtype": sub,
            "name": OBJECT_NAMES.get(oid, f"Obj ${oid:02X}"),
        })
        pos += 6
    return objs


def encode_objects(objs: list[dict[str, Any]]) -> bytes:
    buf = bytearray()
    for o in sorted(objs, key=lambda item: (item["x"], item["y"])):
        x = max(0, min(0xFFFE, int(o["x"])))
        y = max(0, min(0x0FFF, int(o["y"])))
        yw = y
        if o.get("respawn"):
            yw |= 1 << 15
        if o.get("y_flip"):
            yw |= 1 << 14
        if o.get("x_flip"):
            yw |= 1 << 13
        if o.get("remember"):
            yw |= 1 << 12
        oid = max(0, min(255, int(o["id"])))
        sub = max(0, min(255, int(o.get("subtype", 0))))
        buf.extend(struct.pack(">HHBB", x, yw, oid, sub))
    buf.extend(b"\xFF\xFF\x00\x00\x00\x00")
    return bytes(buf)


def decode_level(zone_id: str, act: int, root: Path = ROOT) -> dict[str, Any]:
    """Load level layout (FG/BG 128x16), bounds, startpos, objects, and rings."""
    key = f"{zone_id}_{act}"
    lvl_override = root / "studio" / "levels" / f"{key}.json"
    if lvl_override.is_file():
        return json.loads(lvl_override.read_text(encoding="utf-8"))

    s2_dir = root / "s2disasm"
    layout_raw = decompress_kosinski(_s2_level_layout_path(s2_dir, zone_id, act).read_bytes())
    # 16 rows x (128 FG bytes + 128 BG bytes) = 4096 bytes
    fg: list[list[int]] = []
    bg: list[list[int]] = []
    for row in range(16):
        base = row * 256
        fg.append(list(layout_raw[base : base + 128]))
        bg.append(list(layout_raw[base + 128 : base + 256]))

    sizes = _parse_level_sizes(s2_dir)
    bounds = sizes.get(key, {"xstart": 0, "xend": 0x2800, "ystart": 0, "yend": 0x720})

    sp_bytes = _s2_startpos_path(s2_dir, zone_id, act).read_bytes()
    sx, sy = struct.unpack(">HH", sp_bytes[:4])

    objs = decode_objects(_s2_objects_path(s2_dir, zone_id, act).read_bytes())
    rings = decode_rings(_s2_rings_path(s2_dir, zone_id, act).read_bytes())

    return {
        "key": key,
        "zone_id": zone_id,
        "act": act,
        "fg": fg,
        "bg": bg,
        "bounds": bounds,
        "start": {"x": sx, "y": sy},
        "objects": objs,
        "rings": rings,
    }


def encode_layout_bytes(fg: list[list[int]], bg: list[list[int]]) -> bytes:
    buf = bytearray(4096)
    for row in range(16):
        base = row * 256
        fg_row = fg[row] if row < len(fg) else [0] * 128
        bg_row = bg[row] if row < len(bg) else [0] * 128
        for col in range(128):
            buf[base + col] = fg_row[col] & 0xFF
            buf[base + 128 + col] = bg_row[col] & 0xFF
    return bytes(buf)


def save_level(zone_id: str, act: int, payload: dict[str, Any], root: Path = ROOT) -> None:
    lvl_dir = root / "studio" / "levels"
    lvl_dir.mkdir(parents=True, exist_ok=True)
    key = f"{zone_id}_{act}"
    payload["key"] = key
    payload["zone_id"] = zone_id
    payload["act"] = act
    (lvl_dir / f"{key}.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
