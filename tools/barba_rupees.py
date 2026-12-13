"""Generate Zelda Rupee sprite, HUD 'RUPEES' label, and 10-Rupee monitor icon."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from sonic_codecs import compress_nemesis, decompress_nemesis
from z2_common import decode_4bpp_tile, encode_8x8_tile

# Palette Line 1 indices consistent across all Barba levels:
#   0 = transparent
#   1 = black outline (0x000)
#   6 = white highlight (0xEEE)
#   9 = dark rupee green bevel (0x0080, patched into all 96B Pal_*.bin)
#   A = bright rupee green (0x02E2, patched into all 96B Pal_*.bin)
#   C = HUD gold (0x0EE / 0x0CE, used by HUD text)
RUPEE_GREEN_DARK_BGR = 0x0080
RUPEE_GREEN_BRIGHT_BGR = 0x02E2

RUPEE_CHAR_MAP = {
    ".": 0,
    "1": 1,
    "6": 6,
    "9": 9,
    "A": 10,
    "C": 12,
}

# Frame 0: 16x16 front-facing hexagonal Rupee (tiles 0..3, column-major 2x2)
RUPEE_FRONT_16X16 = [
    ".......11.......",
    "......16A1......",
    ".....16AA1......",
    "....16AAAA1.....",
    "...16A666A91....",
    "...16A6AAA91....",
    "...1AA6AAA91....",
    "...1AA6AAA91....",
    "...1AA6AAA91....",
    "...1AA6AAA91....",
    "...1AAA99991....",
    "....1AA9991.....",
    ".....1A991......",
    "......1991......",
    ".......11.......",
    "................",
]

# Frame 1: 16x16 3/4 angled Rupee (tiles 4..7, column-major 2x2; Frame 3 is hflip)
RUPEE_ANGLED_16X16 = [
    ".......11.......",
    "......16A1......",
    ".....16AA91.....",
    ".....16AA91.....",
    "....16A6AA91....",
    "....16A6AA91....",
    "....1AA6AA91....",
    "....1AA6AA91....",
    "....1AA6AA91....",
    "....1AA6AA91....",
    "....1AAA9991....",
    ".....1AA991.....",
    ".....1AA991.....",
    "......1991......",
    ".......11.......",
    "................",
]

# Frame 2: 8x16 edge-on Rupee (tiles 8..9, column-major 1x2)
RUPEE_EDGE_8X16 = [
    "...11...",
    "..16A1..",
    "..16A1..",
    "..1691..",
    "..1691..",
    "..1691..",
    "..1691..",
    "..1691..",
    "..1691..",
    "..1691..",
    "..1A91..",
    "..1A91..",
    "..1991..",
    "..1991..",
    "...11...",
    "........",
]

# Sparkle: 16x16 (tiles 10..13, column-major 2x2; rotated via hflip/vflip in mappings)
RUPEE_SPARKLE_16X16 = [
    "....1.......A...",
    "....9.......9...",
    "....A.......1...",
    "...161.....9....",
    "..19691...1A9...",
    "19A666A9...9....",
    "..19691.........",
    "...161..........",
    "....1.......1...",
    "....9.......9...",
    "...1A1.....1A1..",
    ".19A6A91...969..",
    "...1A1.....1A1..",
    "1...9.......9...",
    "....1.......1...",
    "................",
]

# 12x12 inner screen for the 10-Rupee monitor icon (replaces the inner ring in tiles 0x24..0x27)
MONITOR_RUPEE_12X12 = [
    "111116A11111",
    "11116AAA1111",
    "1116A66A9111",
    "1116A6AA9111",
    "111AA6AA9111",
    "111AA6AA9111",
    "111AA6AA9111",
    "111AA6AA9111",
    "111AAA999111",
    "1111AA991111",
    "111119911111",
    "111111111111",
]

# HUD 'U', 'P', 'E' glyphs (8x16 each, matching Sonic 2 HUD.nem italic slant: C=gold, 1=shadow)
HUD_U_8X16 = [
    "........",
    ".CC1.CC1",
    ".CC1.CC1",
    ".CC1.CC1",
    ".CC1.CC1",
    ".CC1.CC1",
    "CC1.CC1.",
    "CC1.CC1.",
    "CC1.CC1.",
    "CCCCCC1.",
    ".CCCC1..",
    ".1111...",
    "........",
    "........",
    "........",
    "........",
]

HUD_P_8X16 = [
    "........",
    ".CCCCC1.",
    ".CCCCCC1",
    ".CC11CC1",
    ".CC1.CC1",
    ".CCCCCC1",
    "CCCCC1..",
    "CC111...",
    "CC1.....",
    "CC1.....",
    "CC1.....",
    "111.....",
    "........",
    "........",
    "........",
    "........",
]

HUD_E_8X16 = [
    "........",
    ".CCCCCC1",
    ".CCCCCC1",
    ".CC11111",
    ".CC1....",
    ".CCCCC1.",
    "CCCCC1..",
    "CC1111..",
    "CC1.....",
    "CCCCCC1.",
    "CCCCCC1.",
    "1111111.",
    "........",
    "........",
    "........",
    "........",
]


def _parse_grid(rows: list[str]) -> list[list[int]]:
    return [[RUPEE_CHAR_MAP[ch] for ch in row] for row in rows]


def _grid_to_col_tiles(grid: list[list[int]]) -> list[bytes]:
    h, w = len(grid), len(grid[0])
    assert w % 8 == 0 and h % 8 == 0
    tiles: list[bytes] = []
    for tx in range(w // 8):
        for ty in range(h // 8):
            sub = [grid[ty * 8 + py][tx * 8 : tx * 8 + 8] for py in range(8)]
            tiles.append(encode_8x8_tile(sub))
    return tiles


def build_rupee_ring_art() -> bytes:
    """Build 14-tile uncompressed 4bpp art for ArtNem_Ring (spinning Rupee + sparkle)."""
    tiles: list[bytes] = []
    tiles.extend(_grid_to_col_tiles(_parse_grid(RUPEE_FRONT_16X16)))
    tiles.extend(_grid_to_col_tiles(_parse_grid(RUPEE_ANGLED_16X16)))
    tiles.extend(_grid_to_col_tiles(_parse_grid(RUPEE_EDGE_8X16)))
    tiles.extend(_grid_to_col_tiles(_parse_grid(RUPEE_SPARKLE_16X16)))
    assert len(tiles) == 14
    return b"".join(tiles)


def build_hud_rupees_art(orig_hud_nem: bytes) -> bytes:
    """Patch HUD.nem tiles 10..15 ('ING') to 'UPE' so tiles 8..15 + $16 + 0 spell 'RUPEES'."""
    raw = bytearray(decompress_nemesis(orig_hud_nem))
    assert len(raw) == 24 * 32
    upe_tiles = (
        _grid_to_col_tiles(_parse_grid(HUD_U_8X16))
        + _grid_to_col_tiles(_parse_grid(HUD_P_8X16))
        + _grid_to_col_tiles(_parse_grid(HUD_E_8X16))
    )
    assert len(upe_tiles) == 6
    for idx, tile_bytes in enumerate(upe_tiles):
        off = (10 + idx) * 32
        raw[off : off + 32] = tile_bytes
    return bytes(raw)


def build_monitor_rupee_art(orig_powerups_nem: bytes) -> bytes:
    """Patch Monitor and contents.nem tiles $24..$27 (10-Ring icon) to a 10-Rupee icon."""
    raw = bytearray(decompress_nemesis(orig_powerups_nem))
    assert len(raw) == 60 * 32

    # Decode the existing 16x16 icon (tiles $24..$27, column-major 2x2)
    t_tl = decode_4bpp_tile(raw[0x24 * 32 : 0x25 * 32])
    t_bl = decode_4bpp_tile(raw[0x25 * 32 : 0x26 * 32])
    t_tr = decode_4bpp_tile(raw[0x26 * 32 : 0x27 * 32])
    t_br = decode_4bpp_tile(raw[0x27 * 32 : 0x28 * 32])
    canvas = [t_tl[y] + t_tr[y] for y in range(8)] + [t_bl[y] + t_br[y] for y in range(8)]

    inner = _parse_grid(MONITOR_RUPEE_12X12)
    for y in range(12):
        for x in range(12):
            canvas[2 + y][2 + x] = inner[y][x]

    new_tiles = _grid_to_col_tiles(canvas)
    for idx, tile_bytes in enumerate(new_tiles):
        off = (0x24 + idx) * 32
        raw[off : off + 32] = tile_bytes
    return bytes(raw)


def _write_preview_png(
    ring_raw: bytes,
    hud_raw: bytes,
    mon_raw: bytes,
    out_path: Path,
) -> None:
    pal = {
        0: (32, 48, 80, 255),
        1: (0, 0, 0, 255),
        6: (255, 255, 255, 255),
        9: (0, 144, 0, 255),
        10: (36, 252, 36, 255),
        12: (248, 224, 32, 255),
    }

    def blit_tile(img: list[list[tuple[int, int, int, int]]], tid_raw: bytes, ox: int, oy: int, hflip: bool = False) -> None:
        g = decode_4bpp_tile(tid_raw)
        for y in range(8):
            for x in range(8):
                sx = 7 - x if hflip else x
                c = g[y][sx]
                if c != 0:
                    img[oy + y][ox + x] = pal.get(c, (255, 0, 255, 255))

    w, h = 140, 64
    img = [[pal[0]] * w for _ in range(h)]

    # Row 1: Front, Angled, Edge, Angled(flip), Sparkle, Monitor icon
    for tx in range(2):
        for ty in range(2):
            blit_tile(img, ring_raw[(tx * 2 + ty) * 32 : (tx * 2 + ty + 1) * 32], 8 + tx * 8, 8 + ty * 8)
            blit_tile(img, ring_raw[(4 + tx * 2 + ty) * 32 : (4 + tx * 2 + ty + 1) * 32], 28 + tx * 8, 8 + ty * 8)
            blit_tile(img, ring_raw[(4 + (1 - tx) * 2 + ty) * 32 : (4 + (1 - tx) * 2 + ty + 1) * 32], 60 + tx * 8, 8 + ty * 8, hflip=True)
            blit_tile(img, ring_raw[(10 + tx * 2 + ty) * 32 : (10 + tx * 2 + ty + 1) * 32], 80 + tx * 8, 8 + ty * 8)
            blit_tile(img, mon_raw[(0x24 + tx * 2 + ty) * 32 : (0x24 + tx * 2 + ty + 1) * 32], 104 + tx * 8, 8 + ty * 8)
    for ty in range(2):
        blit_tile(img, ring_raw[(8 + ty) * 32 : (8 + ty + 1) * 32], 48, 8 + ty * 8)

    # Row 2: HUD "RUPEES" (tiles 8..15, $16..$17, 0..1)
    hud_seq = [8, 9, 10, 11, 12, 13, 14, 15, 22, 23, 0, 1]
    for col in range(6):
        for ty in range(2):
            tid = hud_seq[col * 2 + ty]
            blit_tile(img, hud_raw[tid * 32 : (tid + 1) * 32], 8 + col * 8, 36 + ty * 8)

    # Scale 3x for crisp inspection
    scale = 3
    sw, sh = w * scale, h * scale
    raw_rows = bytearray()
    for y in range(sh):
        raw_rows.append(0)
        row = img[y // scale]
        for x in range(sw):
            r, g, b, a = row[x // scale]
            raw_rows.extend((r, g, b, a))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", sw, sh, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw_rows))) + chunk(b"IEND", b"")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(png)


def compile_barba_rupees(s2disasm_dir: Path, preview_path: Path | None = None) -> dict[str, int]:
    """Compile rupee sprites, HUD 'RUPEES' label, and 10-Rupee monitor icon into s2disasm/barba/."""
    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)

    ring_raw = build_rupee_ring_art()
    hud_raw = build_hud_rupees_art((s2disasm_dir / "art" / "nemesis" / "HUD.nem").read_bytes())
    mon_raw = build_monitor_rupee_art((s2disasm_dir / "art" / "nemesis" / "Monitor and contents.nem").read_bytes())

    ring_nem = compress_nemesis(ring_raw)
    hud_nem = compress_nemesis(hud_raw)
    mon_nem = compress_nemesis(mon_raw)

    (barba_dir / "ArtNem_Ring.nem").write_bytes(ring_nem)
    (barba_dir / "ArtNem_HUD.nem").write_bytes(hud_nem)
    (barba_dir / "ArtNem_Powerups.nem").write_bytes(mon_nem)

    # Patch unused HUD grey slots 9 & 10 in Palette Line 1 of every 96-byte level palette
    # so Rupees render in Zelda green across all zones without affecting HUD gold text.
    patched_palettes = 0
    for pal_path in sorted(barba_dir.glob("Pal_*.bin")):
        if pal_path.name == "Pal_TitleBarba.bin":
            continue
        data = bytearray(pal_path.read_bytes())
        if len(data) == 96:
            struct.pack_into(">HH", data, 9 * 2, RUPEE_GREEN_DARK_BGR, RUPEE_GREEN_BRIGHT_BGR)
            pal_path.write_bytes(bytes(data))
            patched_palettes += 1

    if preview_path is not None:
        _write_preview_png(ring_raw, hud_raw, mon_raw, preview_path)

    return {
        "ring_nem_bytes": len(ring_nem),
        "hud_nem_bytes": len(hud_nem),
        "powerups_nem_bytes": len(mon_nem),
        "patched_palettes": patched_palettes,
    }
