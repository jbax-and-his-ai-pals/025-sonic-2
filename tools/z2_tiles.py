"""On-demand Zelda II CHR bank reader for the Barba World & Tile Studio.

All NES pixels are read live from the user's local ``roms/z2.nes`` file;
no original ROM graphics are written to the repository.
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from barba_art import Z2_CHR_OFFSET, load_z2_rom

CHR_BANK_SIZE = 4096  # 256 8x8 2bpp tiles * 16 bytes
CHR_BANK_COUNT = 32

# Human-readable labels grounded in this repo's Zelda II zone & sprite compilers.
Z2_BANK_LABELS: dict[int, str] = {
    0: "Link, HUD & Loot Items",
    3: "Overworld Encounters (Grass, Forest, Swamp, Cave)",
    4: "Overworld Enemies (Octorok / Leever / Bot)",
    5: "Town Masonry, Roofs & Windows (Nabooru)",
    7: "Palace Stone, Pillars & Arches",
    9: "Grass Encounter Terrain, Clouds & Peaks",
    10: "Swamp & Ruin Enemies (Stalfos / Acheman)",
    11: "Death Mountain / Volcanic Rock & Caves",
    13: "Forest Encounter Trees, Foliage & Boardwalk",
    14: "Ocean Raft Logs & Water Details",
    17: "Great Palace Thunderbird Mural & Bosses",
    18: "Palace Enemies (Iron Knuckle / Bubble / Moa)",
    19: "Parapa & Midoro Palace Interior",
    21: "Three-Eye Rock / Dark Palace Masonry",
    22: "Palace Knights (Fokka)",
    23: "Great Palace Inner Sanctum",
    25: "Barba / Boss Dragon Sprites",
}

# Which Zelda II CHR banks each Sonic 2 zone pulls its literal tiles from.
ZONE_Z2_BANKS: dict[str, list[int]] = {
    "EHZ":  [3, 9, 13, 11, 7],
    "CPZ":  [7, 19, 21],
    "ARZ":  [9, 13, 7],
    "CNZ":  [5, 7],
    "HTZ":  [11, 9, 7],
    "MCZ":  [11, 7, 9],
    "OOZ":  [9, 7, 11],
    "MTZ":  [21, 7, 19],
    "MTZ3": [21, 7, 19],
    "SCZ":  [9, 3, 14],
    "WFZ":  [21, 11, 9, 7],
    "DEZ":  [23, 17, 21, 7],
    "Z01":  [9, 13, 3, 7],
    "WZ":   [9, 13, 7],
    "Z03":  [9, 7, 11],
    "HPZ":  [7, 19, 23],
    "Z09":  [9, 7, 5],
}

# Curated quick-jump encounter tile presets (bank + recommended palette line + note)
ZONE_ENCOUNTER_PRESETS: dict[str, list[dict[str, Any]]] = {
    "EHZ": [
        {"label": "Grass Ground & Clouds", "bank": 9, "pal_line": 2, "note": "Zelda II Grass Encounter ($A0..$A3 ground, $B3..$B8 clouds, $64..$65 stone)"},
        {"label": "Forest Trees & Foliage", "bank": 13, "pal_line": 2, "note": "Forest Encounter trunks, canopy leaves, boardwalk & undergrowth"},
        {"label": "Encounter Sky & Shore", "bank": 3, "pal_line": 1, "note": "Sky accents, horizon water & grass encounter details"},
        {"label": "Forest/Hill Caves & Rock", "bank": 11, "pal_line": 2, "note": "Rock ledges, caves & mountain background edges"},
        {"label": "Overworld Enemy Art", "bank": 4, "pal_line": 0, "note": "Reference tiles for Bot, Octorok, Moblin & Leever"},
    ],
}

# Default 4-color mapping from NES 2bpp value (0,1,2,3) -> Genesis palette line index
# These match the general role of each zone's palette lines where possible, and users
# can click any swatch to remap on the fly.
DEFAULT_ZONE_PAL_LINE: dict[str, int] = {
    "EHZ": 2,
    "CPZ": 3,
    "ARZ": 2,
    "CNZ": 3,
    "HTZ": 2,
    "MCZ": 2,
    "OOZ": 2,
    "MTZ": 2,
    "MTZ3": 2,
    "SCZ": 2,
    "WFZ": 2,
    "DEZ": 2,
}


def list_z2_banks(root: Path) -> dict[str, Any]:
    """Return bank catalog metadata and per-zone preset bank lists."""
    z2_path = root / "roms" / "z2.nes"
    available = z2_path.is_file()
    banks: list[dict[str, Any]] = []
    chr_count = CHR_BANK_COUNT

    if available:
        raw = z2_path.read_bytes()
        chr_count = max(0, (len(raw) - Z2_CHR_OFFSET) // CHR_BANK_SIZE)
        for b in range(chr_count):
            base = Z2_CHR_OFFSET + b * CHR_BANK_SIZE
            non_empty = sum(
                1 for t in range(256) if any(raw[base + t * 16 : base + (t + 1) * 16])
            )
            label = Z2_BANK_LABELS.get(b, f"CHR Bank {b}")
            banks.append({
                "id": b,
                "label": label,
                "non_empty": non_empty,
                "curated": b in Z2_BANK_LABELS,
            })

    return {
        "available": available,
        "bank_count": chr_count if available else 0,
        "banks": banks,
        "zone_presets": ZONE_Z2_BANKS,
        "encounter_presets": ZONE_ENCOUNTER_PRESETS,
        "zone_default_pal_line": DEFAULT_ZONE_PAL_LINE,
    }


def read_z2_bank(bank_id: int, root: Path) -> dict[str, Any]:
    """Return one 4KB Zelda II CHR bank (256 literal 8x8 2bpp tiles) as base64."""
    z2_path = root / "roms" / "z2.nes"
    if not z2_path.is_file():
        raise FileNotFoundError(f"Missing local Zelda II ROM at {z2_path}")

    z2 = load_z2_rom(z2_path)
    chr_count = (len(z2) - Z2_CHR_OFFSET) // CHR_BANK_SIZE
    if not (0 <= bank_id < chr_count):
        raise ValueError(f"CHR bank {bank_id} out of range (0..{chr_count - 1})")

    start = Z2_CHR_OFFSET + bank_id * CHR_BANK_SIZE
    chunk = z2[start : start + CHR_BANK_SIZE]
    return {
        "bank_id": bank_id,
        "label": Z2_BANK_LABELS.get(bank_id, f"CHR Bank {bank_id}"),
        "tile_count": 256,
        "chr_b64": base64.b64encode(chunk).decode("ascii"),
    }


# Exact 64-color Mesen 2C02G NTSC RGB palette (matching MesenCE screenshots 100%)
MESEN_2C02_PAL_RGB: list[list[int]] = [
    [102, 102, 102], [0, 42, 136],   [20, 18, 167],  [59, 0, 164],
    [92, 0, 126],    [110, 0, 64],   [108, 6, 0],    [86, 29, 0],
    [51, 53, 0],     [11, 72, 0],    [0, 82, 0],     [0, 79, 8],
    [0, 64, 77],     [0, 0, 0],      [0, 0, 0],      [0, 0, 0],
    [173, 173, 173], [21, 95, 217],  [66, 64, 255],  [117, 39, 254],
    [160, 26, 204],  [183, 30, 123], [181, 49, 32],  [153, 78, 0],
    [107, 109, 0],   [56, 135, 0],   [12, 147, 0],   [0, 143, 50],
    [0, 124, 141],   [0, 0, 0],      [0, 0, 0],      [0, 0, 0],
    [255, 254, 255], [100, 176, 255],[146, 144, 255],[198, 118, 255],
    [243, 106, 255], [254, 110, 204],[254, 129, 112],[234, 158, 34],
    [188, 190, 0],   [136, 216, 0],  [92, 228, 48],  [69, 224, 130],
    [72, 205, 222],  [79, 79, 79],   [0, 0, 0],      [0, 0, 0],
    [255, 254, 255], [192, 223, 255],[211, 210, 255],[232, 200, 255],
    [251, 194, 255], [254, 196, 234],[254, 204, 197],[247, 216, 165],
    [228, 229, 148], [207, 239, 150],[189, 244, 171],[179, 243, 204],
    [181, 235, 242], [184, 184, 184],[0, 0, 0],      [0, 0, 0],
]

DEFAULT_ENCOUNTER_BY_ZONE: dict[str, str] = {
    "EHZ": "forest",
    "ARZ": "swamp",
    "OOZ": "desert",
    "HTZ": "cave",
    "WFZ": "cave",
    "MCZ": "grass",
}

# Authentic Zelda II 16x16 encounter metatiles in row-major [TL, TR, BL, BR] CHR Bank 3 tile order.
_ENCOUNTER_DEFS: list[dict[str, Any]] = [
    {
        "id": "forest",
        "label": "Forest Encounter",
        "prg_pal_offset": 0x0404E,
        "bank": 3,
        "metatiles": [
            {"name": "Forest Canopy",      "tiles": [0x50, 0x52, 0x51, 0x53], "pal": 2, "bg_transparent": False, "solid": 3},
            {"name": "Canopy Bottom Edge", "tiles": [0x50, 0x52, 0x54, 0x55], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Forest Ground",      "tiles": [0x48, 0x4A, 0x49, 0x4B], "pal": 2, "bg_transparent": False, "solid": 3},
            {"name": "Dark Hedge",         "tiles": [0x78, 0x78, 0x79, 0x79], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Tree Trunk",         "tiles": [0x44, 0x46, 0x45, 0x47], "pal": 1, "bg_transparent": False, "solid": 0},
            {"name": "Tree Stump / Top",   "tiles": [0x33, 0x34, 0x45, 0x47], "pal": 1, "bg_transparent": False, "solid": 0},
            {"name": "Black Backdrop",     "tiles": [0xF4, 0xF4, 0xF4, 0xF4], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Rock Left",          "tiles": [0x88, 0x8A, 0x89, 0x8B], "pal": 3, "bg_transparent": False, "solid": 3},
            {"name": "Rock Mid",           "tiles": [0x8A, 0x8A, 0x8B, 0x8B], "pal": 3, "bg_transparent": False, "solid": 3},
            {"name": "Rock Right",         "tiles": [0x8A, 0x8C, 0x8B, 0x8D], "pal": 3, "bg_transparent": False, "solid": 3},
            {"name": "Cliff Wall Top",     "tiles": [0xA7, 0xA9, 0xA8, 0xAA], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Cliff Wall Body",    "tiles": [0xA8, 0xAA, 0xA8, 0xAA], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Bridge Left",        "tiles": [0x28, 0x29, 0x2C, 0x2C], "pal": 1, "bg_transparent": False, "solid": 1},
            {"name": "Bridge Right",       "tiles": [0x2A, 0x2B, 0x2C, 0x2C], "pal": 1, "bg_transparent": False, "solid": 1},
            {"name": "Fence / Rail",       "tiles": [0x68, 0x68, 0x69, 0x69], "pal": 1, "bg_transparent": False, "solid": 0},
        ],
    },
    {
        "id": "grass",
        "label": "Grass Encounter",
        "prg_pal_offset": 0x0403E,
        "bank": 3,
        "metatiles": [
            {"name": "Grass Ground",          "tiles": [0x36, 0x37, 0x36, 0x37], "pal": 2, "bg_transparent": True, "solid": 3},
            {"name": "Tall Grass Lower",      "tiles": [0x4C, 0x4C, 0x4D, 0x4D], "pal": 2, "bg_transparent": True, "solid": 0},
            {"name": "Tall Grass Upper",      "tiles": [0x4E, 0x4E, 0x4F, 0x4F], "pal": 2, "bg_transparent": True, "solid": 0},
            {"name": "Tall Grass Left Blade", "tiles": [0x4E, 0xF4, 0x4F, 0xF4], "pal": 2, "bg_transparent": True, "solid": 0},
            {"name": "Tall Grass Right Blade","tiles": [0xF4, 0x4E, 0xF4, 0x4F], "pal": 2, "bg_transparent": True, "solid": 0},
            {"name": "Cloud Left + Mid",      "tiles": [0xB3, 0xB5, 0xB4, 0xB6], "pal": 3, "bg_transparent": True, "solid": 0},
            {"name": "Cloud Mid",             "tiles": [0xB5, 0xB5, 0xB6, 0xB6], "pal": 3, "bg_transparent": True, "solid": 0},
            {"name": "Cloud Mid + Right",     "tiles": [0xB5, 0xB7, 0xB6, 0xB8], "pal": 3, "bg_transparent": True, "solid": 0},
            {"name": "Cloud Left Cap",        "tiles": [0xB3, 0xF4, 0xB4, 0xF4], "pal": 3, "bg_transparent": True, "solid": 0},
            {"name": "Cloud Right Cap",       "tiles": [0xB7, 0xF4, 0xB8, 0xF4], "pal": 3, "bg_transparent": True, "solid": 0},
            {"name": "Boulder Left",          "tiles": [0x88, 0x8A, 0x89, 0x8B], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Boulder Mid",           "tiles": [0x8A, 0x8A, 0x8B, 0x8B], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Boulder Right",         "tiles": [0x8A, 0x8C, 0x8B, 0x8D], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Cliff Wall Top",        "tiles": [0xA7, 0xA9, 0xA8, 0xAA], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Cliff Wall Body",       "tiles": [0xA8, 0xAA, 0xA8, 0xAA], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Rock Pillar Top",       "tiles": [0x40, 0x42, 0x41, 0x43], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Rock Pillar Body",      "tiles": [0x40, 0x42, 0x40, 0x42], "pal": 1, "bg_transparent": True, "solid": 3},
            {"name": "Empty Sky",             "tiles": [0xF4, 0xF4, 0xF4, 0xF4], "pal": 2, "bg_transparent": True, "solid": 0},
        ],
    },
    {
        "id": "swamp",
        "label": "Swamp Encounter",
        "prg_pal_offset": 0x0405E,
        "bank": 3,
        "metatiles": [
            {"name": "Swamp Canopy",       "tiles": [0x50, 0x52, 0x51, 0x53], "pal": 2, "bg_transparent": True,  "solid": 3},
            {"name": "Canopy Edge",        "tiles": [0x50, 0x52, 0x54, 0x55], "pal": 2, "bg_transparent": True,  "solid": 0},
            {"name": "Swamp Ground",       "tiles": [0x48, 0x4A, 0x49, 0x4B], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Tree Trunk",         "tiles": [0x44, 0x46, 0x45, 0x47], "pal": 1, "bg_transparent": False, "solid": 0},
            {"name": "Tall Grass Lower",   "tiles": [0x4C, 0x4C, 0x4D, 0x4D], "pal": 2, "bg_transparent": True,  "solid": 0},
            {"name": "Tall Grass Upper",   "tiles": [0x4E, 0x4E, 0x4F, 0x4F], "pal": 2, "bg_transparent": True,  "solid": 0},
            {"name": "Swamp Water Surface","tiles": [0x98, 0x98, 0x99, 0x99], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Deep Swamp Water",   "tiles": [0x99, 0x99, 0x99, 0x99], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Cloud Left + Mid",   "tiles": [0xB3, 0xB5, 0xB4, 0xB6], "pal": 3, "bg_transparent": True,  "solid": 0},
            {"name": "Cloud Mid + Right",  "tiles": [0xB5, 0xB7, 0xB6, 0xB8], "pal": 3, "bg_transparent": True,  "solid": 0},
        ],
    },
    {
        "id": "desert",
        "label": "Desert & Shore",
        "prg_pal_offset": 0x0407E,
        "bank": 3,
        "metatiles": [
            {"name": "Desert Sand",        "tiles": [0x36, 0x37, 0x36, 0x37], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Desert Cobble",      "tiles": [0x48, 0x4A, 0x49, 0x4B], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Ocean Water Surface","tiles": [0x98, 0x98, 0x99, 0x99], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Deep Water",         "tiles": [0x99, 0x99, 0x99, 0x99], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Bridge Left",        "tiles": [0x28, 0x29, 0x2C, 0x2C], "pal": 1, "bg_transparent": True,  "solid": 1},
            {"name": "Bridge Right",       "tiles": [0x2A, 0x2B, 0x2C, 0x2C], "pal": 1, "bg_transparent": True,  "solid": 1},
            {"name": "Bridge Edge",        "tiles": [0x2C, 0x2E, 0x2D, 0x2F], "pal": 1, "bg_transparent": True,  "solid": 1},
            {"name": "Boulder Left",       "tiles": [0x88, 0x8A, 0x89, 0x8B], "pal": 1, "bg_transparent": True,  "solid": 3},
            {"name": "Boulder Mid",        "tiles": [0x8A, 0x8A, 0x8B, 0x8B], "pal": 1, "bg_transparent": True,  "solid": 3},
            {"name": "Boulder Right",      "tiles": [0x8A, 0x8C, 0x8B, 0x8D], "pal": 1, "bg_transparent": True,  "solid": 3},
            {"name": "Cloud Left + Mid",   "tiles": [0xB3, 0xB5, 0xB4, 0xB6], "pal": 3, "bg_transparent": True,  "solid": 0},
            {"name": "Cloud Mid + Right",  "tiles": [0xB5, 0xB7, 0xB6, 0xB8], "pal": 3, "bg_transparent": True,  "solid": 0},
        ],
    },
    {
        "id": "cave",
        "label": "Cave / Mountain",
        "prg_pal_offset": 0x0401E,
        "bank": 3,
        "metatiles": [
            {"name": "Cave Wall 1",        "tiles": [0xA1, 0xA2, 0x9F, 0xA0], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Cave Wall 2",        "tiles": [0x9D, 0x9F, 0x9E, 0xA0], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Cave Wall 3",        "tiles": [0xA1, 0xA2, 0xA3, 0xA4], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Cave Wall 4",        "tiles": [0x9D, 0x9E, 0xA3, 0xA4], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Cave Brick",         "tiles": [0x9A, 0x9A, 0x9B, 0x9B], "pal": 1, "bg_transparent": False, "solid": 3},
            {"name": "Lava Surface",       "tiles": [0x98, 0x98, 0x99, 0x99], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Deep Lava",          "tiles": [0x99, 0x99, 0x99, 0x99], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Column Body",        "tiles": [0x84, 0x86, 0x84, 0x86], "pal": 1, "bg_transparent": False, "solid": 0},
            {"name": "Column Bottom",      "tiles": [0x84, 0x86, 0x85, 0x87], "pal": 1, "bg_transparent": False, "solid": 0},
            {"name": "Statue",             "tiles": [0xAF, 0xB1, 0xB0, 0xB2], "pal": 3, "bg_transparent": False, "solid": 0},
            {"name": "Ladder",             "tiles": [0x6E, 0x6F, 0x6E, 0x6F], "pal": 1, "bg_transparent": True,  "solid": 0},
            {"name": "Fence",              "tiles": [0x38, 0x3A, 0x39, 0x3B], "pal": 1, "bg_transparent": True,  "solid": 0},
        ],
    },
    {
        "id": "graveyard",
        "label": "Graveyard",
        "prg_pal_offset": 0x0406E,
        "bank": 3,
        "metatiles": [
            {"name": "Dead Tree Top",      "tiles": [0x3C, 0xF4, 0x3D, 0xF4], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Dead Tree Trunk",    "tiles": [0x3D, 0xF4, 0x3D, 0xF4], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Branch Right",       "tiles": [0x3C, 0xF4, 0x3D, 0x3E], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Branch High",        "tiles": [0x3D, 0x3F, 0x3D, 0xF4], "pal": 2, "bg_transparent": False, "solid": 0},
            {"name": "Cross",              "tiles": [0xAD, 0xF4, 0xAE, 0xF4], "pal": 3, "bg_transparent": False, "solid": 0},
            {"name": "Gravestone",         "tiles": [0xBA, 0xBC, 0xBB, 0xBD], "pal": 3, "bg_transparent": False, "solid": 3},
            {"name": "Ground",             "tiles": [0x36, 0x37, 0x36, 0x37], "pal": 1, "bg_transparent": False, "solid": 3},
        ],
    },
]


def _read_prg_pal4(prg: bytes, offset: int) -> list[list[int]]:
    raw = prg[offset : offset + 16]
    return [list(raw[i * 4 : (i + 1) * 4]) for i in range(4)]


def read_z2_encounters(root: Path) -> dict[str, Any]:
    """Return authentic Zelda II 16x16 encounter metatiles, PRG palettes, and CHR Bank 3."""
    z2_path = root / "roms" / "z2.nes"
    if not z2_path.is_file():
        return {"available": False}

    z2 = load_z2_rom(z2_path)
    prg = z2[16:Z2_CHR_OFFSET]
    bank3_start = Z2_CHR_OFFSET + 3 * CHR_BANK_SIZE
    chr_bank3 = z2[bank3_start : bank3_start + CHR_BANK_SIZE]

    encounters: list[dict[str, Any]] = []
    for edef in _ENCOUNTER_DEFS:
        palettes = _read_prg_pal4(prg, edef["prg_pal_offset"])
        encounters.append({
            "id": edef["id"],
            "label": edef["label"],
            "bank": edef["bank"],
            "bg_nes": palettes[0][0],
            "palettes": palettes,
            "metatiles": [dict(mt) for mt in edef["metatiles"]],
        })

    return {
        "available": True,
        "nes_palette_rgb": MESEN_2C02_PAL_RGB,
        "chr_bank3_b64": base64.b64encode(chr_bank3).decode("ascii"),
        "default_encounter_by_zone": DEFAULT_ENCOUNTER_BY_ZONE,
        "encounters": encounters,
    }
