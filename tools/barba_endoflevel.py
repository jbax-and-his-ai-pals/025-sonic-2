"""Generate Barba end-of-level results text ('BARBA GOT') and Link/Barba signpost assets."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from barba_art import GENESIS_PAL0_RGB
from barba_title import _bgr9_to_rgb, _decode_barba_portrait
from sonic_codecs import compress_nemesis, decompress_nemesis

EXPECTED_RESULTS_TEXT_TILES = 68
EXPECTED_ORIG_SIGNPOST_TILES = 78
SIGNPOST_TILE_COUNT = 73

# Slot 22..25 ($05C6..$05C9) in ArtNem_ResultsText previously held the unused 'M' glyph.
RESULTS_B_TILE_START = 22
TITLECARD2_B_TILE_START = 4

# Pal_Grass line 3 (from grass_encounter.py), used for Link's portrait inside the signpost.
PAL_GRASS_3_WORDS = [
    0x0E84, 0x0020, 0x0000, 0x0246, 0x06AC, 0x0024, 0x0EEE, 0x006E,
    0x004C, 0x000A, 0x04CE, 0x0060, 0x0040, 0x0080, 0x02C2, 0x04E4,
]
PAL_GRASS_3_RGB = {i: (*_bgr9_to_rgb(w), 255) for i, w in enumerate(PAL_GRASS_3_WORDS)}

# Link (as the bad guy!) 40x24 portrait in Pal_Grass line 3 indices.
LINK_PAL3_MAP = {
    ".": 9,   # crimson villain backdrop
    "k": 2,   # black outline / shadow
    "d": 5,   # dark brown
    "h": 3,   # medium brown hair
    "s": 4,   # peach skin
    "w": 6,   # white (eyes / sword blade highlight)
    "o": 7,   # orange-gold
    "y": 10,  # bright gold
    "x": 1,   # deepest green
    "D": 11,  # dark green
    "g": 13,  # mid green
    "G": 14,  # bright green
    "L": 15,  # light green
    "R": 9,   # red eye iris
}

LINK_SIGNPOST_ART = [
    "kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk",
    "k...........kkkkkkkkkk.............kk..k",
    "k.........kkGGGGLLLLGGkk..........kwwk.k",
    "k.......kkGGGLLLLGGGGGGDk.........kwsk.k",
    "k......kGGGLLLGGGGGGGGGGgk........kwsk.k",
    "k.....kGGGLLGGGGGGGGGGGGGDk.......kwsk.k",
    "k....kDDGGGGGGGGDDDDDDDDDDk.......kwsk.k",
    "k...kDDgGGDDDDkkhhhhhhhhDDk.......kwsk.k",
    "k..kDDkDgDDkhhdddhhhdhhddhhk......kwsk.k",
    "k..kDk.kDkshdddkssssssdkddhk......kwsk.k",
    "k..kk..kskshdkkssssssskkdssk......kwsk.k",
    "k.....ksshsdswRksssswRsksshk......kwsk.k",
    "k.....ksshsdskwkssskwkssshk.......kwsk.k",
    "k......ksssdsssssdssssssssk.......kwsk.k",
    "k......kkssssskkkkkksssssk...kkkkkkyykkk",
    "k........ksssdssssssdsssk...kkyyyyyyyyyk",
    "k.....kkkkDDDDssssssDDDkkk..kkyyykkkkyyk",
    "k...kkGGGGGGDDkkkkkkDGGGGkk..kkk..kssk.k",
    "k..kGGGGGGGyhkkkkkkkkhyGGGGk.....ksssk.k",
    "k.kGGGGGGDdyyhyyyyyyhyGGGGGGk....ksssk.k",
    "k.kGGGGGDddyyhGGGGGGGGGGGGGGk...kGGGGk.k",
    "k.kGGGGDDdyyyGGGGGGGGGGGGGGGk...kGGGGk.k",
    "k.kGGGDDddyyGGGGGGGGGGGGGGGGk..kGGGGGGkk",
    "kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk",
]

TITLE_TO_PAL0 = {
    0: 0,
    1: 1,
    2: 13,
    6: 6,
    7: 14,
    8: 15,
    9: 13,
    10: 10,
    12: 12,
    13: 13,
    14: 6,
    15: 12,
}


def _decode_tile(raw32: bytes) -> list[list[int]]:
    return [
        [
            (raw32[y * 4 + x // 2] >> 4) if (x % 2 == 0) else (raw32[y * 4 + x // 2] & 0xF)
            for x in range(8)
        ]
        for y in range(8)
    ]


def _encode_tile(px_rows: list[list[int]]) -> bytes:
    buf = bytearray(32)
    for y in range(8):
        for x in range(0, 8, 2):
            buf[y * 4 + x // 2] = ((px_rows[y][x] & 0xF) << 4) | (px_rows[y][x + 1] & 0xF)
    return bytes(buf)


def _extract_piece(data: bytes, tile_start: int, pw: int, ph: int) -> list[list[int]]:
    grid = [[0] * (pw * 8) for _ in range(ph * 8)]
    t = tile_start
    for cx in range(pw):
        for cy in range(ph):
            tp = _decode_tile(data[t * 32 : (t + 1) * 32])
            for y in range(8):
                for x in range(8):
                    grid[cy * 8 + y][cx * 8 + x] = tp[y][x]
            t += 1
    return grid


def _grid_to_piece_bytes(grid: list[list[int]], x0: int, y0: int, pw: int, ph: int) -> bytes:
    out = bytearray()
    for cx in range(pw):
        for cy in range(ph):
            sub = [
                grid[y0 + cy * 8 + py][x0 + cx * 8 : x0 + cx * 8 + 8]
                for py in range(8)
            ]
            out.extend(_encode_tile(sub))
    return bytes(out)


def _write_png(path: Path, w: int, h: int, rows: list[list[tuple[int, int, int, int]]]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def compile_barba_results_text(
    s2disasm_dir: Path,
    preview_path: Path | None = None,
) -> dict[str, object]:
    """Generate ArtNem_ResultsText.nem with 'B' in slots 22..25 ($05C6..$05C9) for 'BARBA GOT'."""
    orig_res = decompress_nemesis(
        (s2disasm_dir / "art" / "nemesis" / "End of level results text.nem").read_bytes()
    )
    if len(orig_res) // 32 != EXPECTED_RESULTS_TEXT_TILES:
        raise ValueError(
            f"Expected {EXPECTED_RESULTS_TEXT_TILES} tiles in ResultsText, got {len(orig_res) // 32}"
        )

    tc2_raw = decompress_nemesis(
        (s2disasm_dir / "art" / "nemesis" / "Font using large broken letters.nem").read_bytes()
    )
    patched = bytearray(orig_res)
    b_start = TITLECARD2_B_TILE_START * 32
    b_bytes = tc2_raw[b_start : b_start + 4 * 32]
    patched[RESULTS_B_TILE_START * 32 : (RESULTS_B_TILE_START + 4) * 32] = b_bytes

    nem_bytes = compress_nemesis(bytes(patched))
    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtNem_ResultsText.nem").write_bytes(nem_bytes)

    if preview_path is not None:
        tc_raw = decompress_nemesis((barba_dir / "ArtNem_TitleCard.nem").read_bytes())
        _write_eol_preview(preview_path, tc_raw, bytes(patched))

    return {
        "results_text_tiles": EXPECTED_RESULTS_TEXT_TILES,
        "art_results_text_nem_bytes": len(nem_bytes),
    }


def _write_eol_preview(preview_path: Path, tc_raw: bytes, res_raw: bytes) -> None:
    w, h = 320, 96
    img = [[(36, 72, 216, 255)] * w for _ in range(h)]
    font_pal = {
        1: (0, 0, 0, 255),
        6: (252, 252, 252, 255),
        7: (216, 216, 216, 255),
        8: (180, 180, 180, 255),
    }
    num_pal = {1: (0, 0, 0, 255), 12: (252, 216, 0, 255), 13: (216, 180, 0, 255)}

    def get_tile(vram_tile: int) -> bytes:
        if 0x580 <= vram_tile < 0x5B0:
            i = vram_tile - 0x580
            return tc_raw[i * 32 : (i + 1) * 32]
        i = vram_tile - 0x5B0
        return res_raw[i * 32 : (i + 1) * 32]

    def blit_piece(x0: int, y0: int, pw: int, ph: int, tid: int, pal: dict[int, tuple[int, int, int, int]]) -> None:
        t = tid
        for cx in range(pw):
            for cy in range(ph):
                tp = _decode_tile(get_tile(t))
                for py in range(8):
                    for px in range(8):
                        v = tp[py][px]
                        if v and v in pal:
                            xx, yy = x0 + cx * 8 + px, y0 + cy * 8 + py
                            if 0 <= yy < h and 0 <= xx < w:
                                img[yy][xx] = pal[v]
                t += 1

    # "BARBA GOT"
    for dx, tid in (
        (-0x44, 0x5C6), (-0x34, 0x5B0), (-0x24, 0x5CC), (-0x14, 0x5C6), (-4, 0x5B0),
        (0x14, 0x5B8), (0x24, 0x588), (0x33, 0x5D4),
    ):
        blit_piece(160 + dx, 20, 2, 2, tid, font_pal)
    # "THROUGH"
    for dx, tid in (
        (-0x38, 0x5D4), (-0x28, 0x5BC), (-0x18, 0x5CC), (-8, 0x588), (8, 0x5D8), (0x18, 0x5B8), (0x28, 0x5BC),
    ):
        blit_piece(128 + dx, 38, 2, 2, tid, font_pal)
    # "ACT"
    for dx, tid in ((0, 0x5B0), (0x10, 0x5B4), (0x1F, 0x5D4)):
        blit_piece(192 + dx, 38, 2, 2, tid, font_pal)
    # "1"
    blit_piece(248, 26, 2, 4, 0x590, num_pal)

    scaled = [[px for px in row for _ in range(2)] for row in img for _ in range(2)]
    _write_png(preview_path, w * 2, h * 2, scaled)


def _build_signpost_grids(orig_raw: bytes) -> tuple[
    list[list[int]],
    list[list[int]],
    list[list[int]],
    list[list[int]],
    list[list[int]],
    list[list[int]],
    list[list[int]],
]:
    tails_edge = _extract_piece(orig_raw, 0x3A, 1, 4)
    tails_ctr = _extract_piece(orig_raw, 0x3E, 4, 4)

    # Clean silver bezel (48x32) with transparent 40x24 interior window (x=4..43, y=5..28).
    bezel_48x32 = [[0] * 48 for _ in range(32)]
    for y in range(32):
        for x in range(48):
            if x < 8:
                v = tails_edge[y][x]
            elif x < 40:
                v = tails_ctr[y][x - 8]
            else:
                v = tails_edge[y][47 - x]
            if x < 4 or x >= 44 or y < 5 or y >= 29:
                if v not in (0, 1, 6, 7, 8, 9):
                    v = 1 if y == 4 else 6
                bezel_48x32[y][x] = v

    edge_8x32 = _extract_piece(orig_raw, 0x1C, 1, 4)
    pole_8x16 = _extract_piece(orig_raw, 0x20, 1, 2)
    spin_orig = _extract_piece(orig_raw, 0x0C, 4, 4)

    # Barba portrait (48x32 in Pal_SonicTails)
    bp = _decode_barba_portrait()
    cropped = [row[4:54] for row in bp[0:48]]
    cw, ch = len(cropped[0]), len(cropped)
    barba_48x32 = [row[:] for row in bezel_48x32]
    for y in range(5, 29):
        for x in range(4, 44):
            barba_48x32[y][x] = 2 if (y in (5, 28) or x in (4, 43)) else 3
    for y in range(23):
        for x in range(37):
            sy = min(ch - 1, int(y * ch / 23))
            sx = min(cw - 1, int(x * cw / 37))
            v = cropped[sy][sx]
            if v != 0:
                barba_48x32[5 + y][4 + (37 - x)] = TITLE_TO_PAL0.get(v, 12)
    for x in range(4, 24):
        if barba_48x32[27][x] != 3:
            barba_48x32[28][x] = barba_48x32[27][x]
    for y in range(16, 29):
        if barba_48x32[y][5] in (12, 13, 1):
            barba_48x32[y][4] = barba_48x32[y][5]

    # Link portrait (40x24 in Pal_Grass line 3)
    assert len(LINK_SIGNPOST_ART) == 24 and all(len(r) == 40 for r in LINK_SIGNPOST_ART)
    link_40x24 = [[LINK_PAL3_MAP[ch] for ch in r] for r in LINK_SIGNPOST_ART]

    # 45-degree mid-spin frame (32x32 in Pal_SonicTails)
    pal3_to_pal0 = {
        1: 1, 2: 1, 3: 11, 4: 10, 5: 11, 6: 6, 7: 15, 9: 13, 10: 14, 11: 9, 13: 8, 14: 7, 15: 6,
    }
    spin_32x32 = [row[:] for row in spin_orig]
    for y in range(4, 29):
        for x in range(5, 28):
            if y == 4 or y == 28 or x == 27:
                continue
            bx = min(43, 4 + int((x - 5) * 40 / 22))
            by = min(28, 5 + int((y - 4) * 24 / 24))
            if (x + y) % 2 == 0:
                spin_32x32[y][x] = barba_48x32[by][bx]
            else:
                lv = link_40x24[min(23, y - 5)][min(39, int((x - 5) * 40 / 22))]
                spin_32x32[y][x] = pal3_to_pal0.get(lv, 1)

    return spin_32x32, edge_8x32, bezel_48x32, pole_8x16, barba_48x32, link_40x24, spin_orig


def _signpost_mappings_1p() -> str:
    return """Map_obj0D_a:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj0D_a_Barba
\tmappingsTableEntry.w\tMap_obj0D_a_Barba
\tmappingsTableEntry.w\tMap_obj0D_a_Link
\tmappingsTableEntry.w\tMap_obj0D_a_Spin1
\tmappingsTableEntry.w\tMap_obj0D_a_Edge
\tmappingsTableEntry.w\tMap_obj0D_a_Spin2

Map_obj0D_a_Barba:\tspriteHeader
\tspritePiece\t-$18, -$10, 3, 4, $22, 0, 0, 0, 0
\tspritePiece\t0, -$10, 3, 4, $2E, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $20, 0, 0, 0, 0
Map_obj0D_a_Barba_End

Map_obj0D_a_Link:\tspriteHeader
\tspritePiece\t-$14, -$B, 3, 3, $3A, 0, 0, 3, 0
\tspritePiece\t4, -$B, 2, 3, $43, 0, 0, 3, 0
\tspritePiece\t-$18, -$10, 3, 1, $14, 0, 0, 0, 0
\tspritePiece\t0, -$10, 3, 1, $14, 1, 0, 0, 0
\tspritePiece\t-$18, 8, 3, 1, $17, 0, 0, 0, 0
\tspritePiece\t0, 8, 3, 1, $17, 1, 0, 0, 0
\tspritePiece\t-$18, -8, 1, 2, $1A, 0, 0, 0, 0
\tspritePiece\t$10, -8, 1, 2, $1A, 1, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $20, 0, 0, 0, 0
Map_obj0D_a_Link_End

Map_obj0D_a_Spin1:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, 0, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $20, 0, 0, 0, 0
Map_obj0D_a_Spin1_End

Map_obj0D_a_Edge:\tspriteHeader
\tspritePiece\t-4, -$10, 1, 4, $10, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $20, 0, 0, 0, 0
Map_obj0D_a_Edge_End

Map_obj0D_a_Spin2:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, 0, 1, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $20, 0, 0, 0, 0
Map_obj0D_a_Spin2_End

\teven
"""


def _signpost_mappings_2p() -> str:
    return """Map_obj0D_b:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj0D_b_Barba
\tmappingsTableEntry.w\tMap_obj0D_b_Barba
\tmappingsTableEntry.w\tMap_obj0D_b_Link
\tmappingsTableEntry.w\tMap_obj0D_b_Spin1
\tmappingsTableEntry.w\tMap_obj0D_b_Edge
\tmappingsTableEntry.w\tMap_obj0D_b_Spin2

Map_obj0D_b_Barba:\tspriteHeader
\tspritePiece\t-$18, -$10, 3, 4, 0, 0, 0, 0, 0
\tspritePiece\t0, -$10, 3, 4, $C, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $214, 0, 0, 0, 0
Map_obj0D_b_Barba_End

Map_obj0D_b_Link:\tspriteHeader
\tspritePiece\t-$14, -$B, 3, 3, 8, 0, 0, 3, 0
\tspritePiece\t4, -$B, 2, 3, $11, 0, 0, 3, 0
\tspritePiece\t-$18, -$10, 3, 1, 0, 0, 0, 0, 0
\tspritePiece\t0, -$10, 3, 1, 0, 1, 0, 0, 0
\tspritePiece\t-$18, 8, 3, 1, 3, 0, 0, 0, 0
\tspritePiece\t0, 8, 3, 1, 3, 1, 0, 0, 0
\tspritePiece\t-$18, -8, 1, 2, 6, 0, 0, 0, 0
\tspritePiece\t$10, -8, 1, 2, 6, 1, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $214, 0, 0, 0, 0
Map_obj0D_b_Link_End

Map_obj0D_b_Spin1:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, 0, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $214, 0, 0, 0, 0
Map_obj0D_b_Spin1_End

Map_obj0D_b_Edge:\tspriteHeader
\tspritePiece\t-4, -$10, 1, 4, 0, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $214, 0, 0, 0, 0
Map_obj0D_b_Edge_End

Map_obj0D_b_Spin2:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, 0, 1, 0, 0, 0
\tspritePiece\t-4, $10, 1, 2, $214, 0, 0, 0, 0
Map_obj0D_b_Spin2_End

\teven
"""


def _signpost_dplc_2p() -> str:
    return """DPLC_obj0D:\tmappingsTable
\tmappingsTableEntry.w\tDPLC_obj0D_Barba
\tmappingsTableEntry.w\tDPLC_obj0D_Barba
\tmappingsTableEntry.w\tDPLC_obj0D_Link
\tmappingsTableEntry.w\tDPLC_obj0D_Spin
\tmappingsTableEntry.w\tDPLC_obj0D_Edge
\tmappingsTableEntry.w\tDPLC_obj0D_Spin

DPLC_obj0D_Barba:\tdplcHeader
\tdplcEntry\t$C, $22
\tdplcEntry\t$C, $2E
DPLC_obj0D_Barba_End

DPLC_obj0D_Link:\tdplcHeader
\tdplcEntry\t8, $14
\tdplcEntry\t$F, $3A
DPLC_obj0D_Link_End

DPLC_obj0D_Spin:\tdplcHeader
\tdplcEntry\t$10, 0
DPLC_obj0D_Spin_End

DPLC_obj0D_Edge:\tdplcHeader
\tdplcEntry\t4, $10
DPLC_obj0D_Edge_End

\teven
"""


def _write_signpost_preview(
    preview_path: Path,
    bezel_48x32: list[list[int]],
    link_40x24: list[list[int]],
    barba_48x32: list[list[int]],
    spin_32x32: list[list[int]],
    edge_8x32: list[list[int]],
    pole_8x16: list[list[int]],
) -> None:
    w, h = 56 * 4, 64
    img = [[(40, 60, 100, 255)] * w for _ in range(h)]

    def blit(grid: list[list[int]], x0: int, y0: int, pal: dict[int, tuple[int, int, int, int]]) -> None:
        for y, row in enumerate(grid):
            for x, v in enumerate(row):
                if v != 0:
                    img[y0 + y][x0 + x] = pal[v]

    blit(bezel_48x32, 4, 8, GENESIS_PAL0_RGB)
    blit(link_40x24, 8, 13, PAL_GRASS_3_RGB)
    blit(pole_8x16, 24, 40, GENESIS_PAL0_RGB)

    blit(barba_48x32, 60, 8, GENESIS_PAL0_RGB)
    blit(pole_8x16, 80, 40, GENESIS_PAL0_RGB)

    blit(spin_32x32, 124, 8, GENESIS_PAL0_RGB)
    blit(pole_8x16, 136, 40, GENESIS_PAL0_RGB)

    blit(edge_8x32, 192, 8, GENESIS_PAL0_RGB)
    blit(pole_8x16, 192, 40, GENESIS_PAL0_RGB)

    scaled = [[px for px in row for _ in range(4)] for row in img for _ in range(4)]
    _write_png(preview_path, w * 4, h * 4, scaled)


def compile_barba_signpost(
    s2disasm_dir: Path,
    preview_path: Path | None = None,
) -> dict[str, object]:
    """Generate Link & Barba signpost art (1P Nemesis + 2P raw) and Obj0D mappings/DPLCs."""
    orig_raw = decompress_nemesis((s2disasm_dir / "art" / "nemesis" / "Signpost.nem").read_bytes())
    if len(orig_raw) // 32 != EXPECTED_ORIG_SIGNPOST_TILES:
        raise ValueError(
            f"Expected {EXPECTED_ORIG_SIGNPOST_TILES} tiles in Signpost.nem, got {len(orig_raw) // 32}"
        )

    spin_32x32, edge_8x32, bezel_48x32, pole_8x16, barba_48x32, link_40x24, _ = _build_signpost_grids(orig_raw)

    # Pack tiles into exact layout (73 tiles, keeping Pole at $20..$21 for 2P init):
    # $00..$0F (16): 45-deg spin (4x4)
    # $10..$13 (4):  Edge (1x4)
    # $14..$1B (8):  Silver bezel (3x1 top, 3x1 bottom, 1x2 side)
    # $1C..$1F (4):  Empty padding
    # $20..$21 (2):  Pole (1x2)
    # $22..$39 (24): Barba (3x4 + 3x4)
    # $3A..$48 (15): Link 40x24 interior (3x3 + 2x3)
    raw_tiles = bytearray()
    raw_tiles.extend(_grid_to_piece_bytes(spin_32x32, 0, 0, 4, 4))      # $00..$0F
    raw_tiles.extend(_grid_to_piece_bytes(edge_8x32, 0, 0, 1, 4))       # $10..$13
    raw_tiles.extend(_grid_to_piece_bytes(bezel_48x32, 0, 0, 3, 1))     # $14..$16 (top)
    raw_tiles.extend(_grid_to_piece_bytes(bezel_48x32, 0, 24, 3, 1))    # $17..$19 (bottom)
    raw_tiles.extend(_grid_to_piece_bytes(bezel_48x32, 0, 8, 1, 2))     # $1A..$1B (side)
    raw_tiles.extend(b"\x00" * (4 * 32))                                # $1C..$1F (padding)
    raw_tiles.extend(_grid_to_piece_bytes(pole_8x16, 0, 0, 1, 2))       # $20..$21
    raw_tiles.extend(_grid_to_piece_bytes(barba_48x32, 0, 0, 3, 4))     # $22..$2D
    raw_tiles.extend(_grid_to_piece_bytes(barba_48x32, 24, 0, 3, 4))    # $2E..$39
    raw_tiles.extend(_grid_to_piece_bytes(link_40x24, 0, 0, 3, 3))      # $3A..$42
    raw_tiles.extend(_grid_to_piece_bytes(link_40x24, 24, 0, 2, 3))     # $43..$48

    assert len(raw_tiles) == SIGNPOST_TILE_COUNT * 32
    nem_bytes = compress_nemesis(bytes(raw_tiles))

    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtUnc_Signpost.bin").write_bytes(bytes(raw_tiles))
    (barba_dir / "ArtNem_Signpost.nem").write_bytes(nem_bytes)
    (barba_dir / "Map_obj0D_a.asm").write_text(_signpost_mappings_1p(), encoding="ascii")
    (barba_dir / "Map_obj0D_b.asm").write_text(_signpost_mappings_2p(), encoding="ascii")
    (barba_dir / "DPLC_obj0D.asm").write_text(_signpost_dplc_2p(), encoding="ascii")

    if preview_path is not None:
        _write_signpost_preview(
            preview_path,
            bezel_48x32,
            link_40x24,
            barba_48x32,
            spin_32x32,
            edge_8x32,
            pole_8x16,
        )

    return {
        "signpost_tiles": SIGNPOST_TILE_COUNT,
        "art_signpost_nem_bytes": len(nem_bytes),
        "art_signpost_unc_bytes": len(raw_tiles),
    }
