"""Compile Zone 11: GREAT PALACE (DEZ replacement) with Thunderbird & Dark Link."""
from __future__ import annotations

import struct
from pathlib import Path

from barba_art import (
    P_AMBER,
    P_BLACK,
    P_CREAM,
    P_DARK_RED,
    P_GOLD,
    P_RED,
    P_TAN,
    P_TRANS,
    P_WHITE,
    load_z2_rom,
)
from sonic_codecs import compress_kosinski, compress_nemesis
from z2_common import (
    analyze_level_pools,
    blit_nes_tile,
    encode_8x8_tile,
    grid_to_col_tiles,
    map_nes_tile_4bpp,
    outline_and_map,
    pack_bg_canvas_to_chunks,
    pad_canvas,
    resize_nearest,
    write_zone_preview,
    z2_sprite_2x1,
    z2_tile,
)

# Pitch obsidian inner sanctum void
GREAT_PALACE_SKY_BGR = 0x0000

# DEZ BG chunks: Rows 0..1 use 0x57, 0x4E, 0x53; Row 2 uses 0x5C, 0x5B; Rows 3..5 use 0x5A
GREAT_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0x57, (0, 1): 0x4E, (0, 2): 0x53,
    (1, 0): 0x5C, (1, 1): 0x5B,
    (2, 0): 0x5A,
}


def _build_palettes() -> bytes:
    """Build Great Palace palette (96B).

    Line 1 doubles as HUD, floor metallic trim, AND Dark Link's shadow-steel/crimson palette!
    """
    # Line 1: 1=black, 2..5=shadow slate/steel, 6=white, 7..10=HUD greys, 11..12=crimson, 13..15=gold/amber
    pal1 = [
        GREAT_PALACE_SKY_BGR, 0x0000, 0x0222, 0x0444, 0x0666, 0x0888, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0008, 0x000E, 0x00AE, 0x02CE, 0x006E,
    ]
    # Line 2: BG Great Palace obsidian-indigo columns (2..7), royal crimson stained glass (8..11), gold crests (12..15)
    pal2 = [
        GREAT_PALACE_SKY_BGR, 0x0000, 0x0202, 0x0424, 0x0646, 0x0868, 0x0A8A, 0x0224,
        0x0006, 0x000A, 0x000E, 0x022E, 0x008C, 0x00AE, 0x02CE, 0x04EE,
    ]
    # Line 3: FG Great Palace dark metallic-stone inner sanctum floor & walls (2..9) + crimson/gold trim (10..15)
    pal3 = [
        GREAT_PALACE_SKY_BGR, 0x0000, 0x0222, 0x0444, 0x0666, 0x0888, 0x0424, 0x0646,
        0x0868, 0x0AAA, 0x000A, 0x000E, 0x008C, 0x00AE, 0x02CE, 0x0224,
    ]
    return struct.pack(">48H", *(pal1 + pal2 + pal3))


def _build_great_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 384x384 Great Palace inner sanctum BG from literal Zelda II Bank 23, 21, & 7 tiles."""
    w, h = 384, 384
    canvas: list[list[tuple[int, int]]] = [[(2, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b23(tid: int) -> list[list[int]]:
        return z2_tile(z2, 23, tid)

    wall_cm = {0: (2, 2), 1: (2, 1), 2: (2, 3), 3: (2, 4)}
    dark_cm = {0: (2, 7), 1: (2, 1), 2: (2, 2), 3: (2, 3)}
    pillar_cm = {0: (2, 2), 1: (2, 1), 2: (2, 4), 3: (2, 6)}
    gold_cm = {0: (2, 2), 1: (2, 1), 2: (2, 13), 3: (2, 14)}
    crimson_win_cm = {0: (2, 1), 1: (2, 1), 2: (2, 9), 3: (2, 10)}

    t_b23_64, t_b23_65 = b23(0x64), b23(0x65)
    t_b7_42, t_b7_43 = b7(0x42), b7(0x43)
    t_pil, t_cap = b7(0x68), b7(0x69)
    t_win_l, t_win_r, t_win_b = b7(0x6C), b7(0x6D), b7(0x6B)
    t_frieze = b7(0x75)
    t_truss = b7(0x45)

    for ty in range(48):
        src = (t_b23_64 if ty % 2 == 0 else t_b23_65) if (ty // 16) % 2 == 0 else (t_b7_42 if ty % 2 == 0 else t_b7_43)
        cm = wall_cm if (ty // 16) % 2 == 0 else dark_cm
        for tx in range(w // 8):
            blit_nes_tile(canvas, tx * 8, ty * 8, src, cm, wrap_x=False)

    for yy in (0, 120, 248, 376):
        for tx in range(w // 8):
            blit_nes_tile(canvas, tx * 8, yy, t_frieze, gold_cm, wrap_x=False)

    # Tall obsidian sanctum pillars every 64px
    for px in range(8, w, 64):
        for yy in range(8, h, 8):
            if yy % 128 in (0, 120):
                continue
            src = t_cap if (yy % 128 in (8, 112)) else t_pil
            blit_nes_tile(canvas, px, yy, src, pillar_cm, wrap_x=False)
            blit_nes_tile(canvas, px + 8, yy, src, pillar_cm, hflip=True, wrap_x=False)

    # Glowing crimson stained glass & royal gold crests in each bay
    for bx in range(24, w, 64):
        for tier_y in (40, 168, 296):
            blit_nes_tile(canvas, bx + 12, tier_y, t_win_l, crimson_win_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 20, tier_y, t_win_r, crimson_win_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 12, tier_y + 8, t_win_b, crimson_win_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 20, tier_y + 8, t_win_b, crimson_win_cm, hflip=True, wrap_x=False)
            for dx in range(4, 36, 8):
                blit_nes_tile(canvas, bx + dx, tier_y + 32, t_truss, gold_cm, wrap_x=False)

    return canvas


def _build_great_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile standalone GreatPalace.kos, GreatPalaceBlocks16.kos, GreatPalaceChunks128.kos."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "CPZ_DEZ.kos",
        s2_dir / "mappings" / "16x16" / "CPZ_DEZ.kos",
        s2_dir / "mappings" / "128x128" / "CPZ_DEZ.kos",
        [s2_dir / "level" / "layout" / "DEZ.kos"],
        max_tiles=0x326,
    )

    # Retexture DEZ FG metallic/stone plates into Great Palace inner sanctum stone & iron
    stone_a = map_nes_tile_4bpp(z2_tile(z2, 23, 0x64), {0: 2, 1: 1, 2: 3, 3: 5})
    stone_b = map_nes_tile_4bpp(z2_tile(z2, 23, 0x65), {0: 2, 1: 1, 2: 3, 3: 4})
    stone_c = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 2, 1: 1, 2: 6, 3: 8})
    stone_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x45), {0: 2, 1: 1, 2: 7, 3: 9})
    stones = (stone_a, stone_b, stone_c, stone_d)
    for tid in [0x003, 0x006, 0x00E, 0x010, 0x02C, 0x02D, 0x02E, 0x049, 0x04A, 0x04B, 0x04C, 0x04E, 0x077, 0x0C8, 0x295]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = stones[tid % 4]

    # Pal 1 dark iron floor trims (0x012, 0x06E, 0x06F)
    trim_a = map_nes_tile_4bpp(z2_tile(z2, 7, 0x75), {0: 2, 1: 1, 2: 4, 3: 14})
    trim_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 2, 1: 1, 2: 3, 3: 4})
    for tid, blob in ((0x012, trim_a), (0x06E, trim_b), (0x06F, trim_b)):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = blob

    bg_canvas = _build_great_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, GREAT_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _extract_bank17_thunderbird(z2: bytes) -> list[list[int]]:
    """Extract the 64x24px Thunderbird boss mural from z2.nes Bank 17 ($00..$27)."""
    grid = [[0] * 64 for _ in range(24)]
    for tr in range(3):
        for tc in range(8):
            t = z2_tile(z2, 17, tr * 16 + tc)
            for y in range(8):
                for x in range(8):
                    grid[tr * 8 + y][tc * 8 + x] = t[y][x]
    return grid


def _build_thunderbird(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build Thunderbird (ObjAF Silver Sonic replacement, <= 217 tiles) from z2.nes Bank 17."""
    tb_raw = _extract_bank17_thunderbird(z2)
    # Trim blank side margins (keep cols 2..61 -> 60x24) and scale into 64x40 wingspan!
    tb_crop = [row[2:62] for row in tb_raw]
    # Wings-down flap: shift wing tips (cols <16 or >=44) down by 3px
    tb_flap = [[0] * 60 for _ in range(24)]
    for y in range(24):
        for x in range(60):
            sy = y - 3 if (x < 18 or x >= 42) else y
            if 0 <= sy < 24:
                tb_flap[y][x] = tb_crop[sy][x]

    cmap = {1: P_DARK_RED, 2: P_WHITE, 3: P_GOLD}
    shade = {1: P_RED, 3: P_AMBER}
    f_spread = pad_canvas(outline_and_map(resize_nearest(tb_crop, 60, 36), cmap, shade_map=shade), 64, 40)
    f_flap = pad_canvas(outline_and_map(resize_nearest(tb_flap, 60, 36), cmap, shade_map=shade), 64, 40)
    # Highlight Thunderbird's fierce eyes in crimson/white
    for yy in (24, 25):
        for xx in (27, 28, 35, 36):
            if f_spread[yy][xx] != P_TRANS:
                f_spread[yy][xx] = P_RED
            if f_flap[yy][xx] != P_TRANS:
                f_flap[yy][xx] = P_RED

    # Swooping lunge pose (48x40)
    f_swoop = pad_canvas(outline_and_map(resize_nearest(tb_crop, 44, 38), cmap, shade_map=shade), 48, 40)

    # Fireball spin-dash vortex (32x32)
    vortex = [[P_TRANS] * 32 for _ in range(32)]
    for y in range(32):
        for x in range(32):
            d2 = (x - 15.5) ** 2 + (y - 15.5) ** 2
            if 180 <= d2 <= 235:
                vortex[y][x] = P_BLACK
            elif 95 <= d2 < 180:
                vortex[y][x] = P_RED if (x + y) % 3 else P_DARK_RED
            elif 25 <= d2 < 95:
                vortex[y][x] = P_GOLD
            elif d2 < 25:
                vortex[y][x] = P_WHITE

    # Small fireball feather spark (8x8)
    spark = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            spark[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED

    # Layout:
    #   0..39:   f_spread (left 4x5 = 20, right 4x5 = 20)
    #   40..79:  f_flap   (left 4x5 = 20, right 4x5 = 20)
    #   80..109: f_swoop  (left 3x5 = 15, right 3x5 = 15)
    #   110..125: vortex  (4x4 = 16)
    #   126:     spark    (1x1 = 1)
    # Total = 127 tiles (<= 217!)
    sp_l = [r[:32] for r in f_spread]
    sp_r = [r[32:] for r in f_spread]
    fl_l = [r[:32] for r in f_flap]
    fl_r = [r[32:] for r in f_flap]
    sw_l = [r[:24] for r in f_swoop]
    sw_r = [r[24:] for r in f_swoop]
    tiles = (
        grid_to_col_tiles(sp_l) + grid_to_col_tiles(sp_r)
        + grid_to_col_tiles(fl_l) + grid_to_col_tiles(fl_r)
        + grid_to_col_tiles(sw_l) + grid_to_col_tiles(sw_r)
        + grid_to_col_tiles(vortex)
        + [encode_8x8_tile(spark)]
    )

    asm_lines = ["Map_objAF_a:\tmappingsTable"]
    frame_labels = [
        "Map_TB_Spread", "Map_TB_Flap", "Map_TB_Spread",
        "Map_TB_Swoop", "Map_TB_Flap", "Map_TB_Spread",
        "Map_TB_Vortex", "Map_TB_Vortex", "Map_TB_Vortex",
    ] + ["Map_TB_Spark"] * 14
    for lbl in frame_labels:
        asm_lines.append(f"\tmappingsTableEntry.w\t{lbl}")
    asm_lines.extend([
        "",
        "Map_TB_Spread:\tspriteHeader",
        "\tspritePiece\t-$20, -$18, 4, 4, 0, 0, 0, 0, 0",
        "\tspritePiece\t-$20, 8, 4, 1, $10, 0, 0, 0, 0",
        "\tspritePiece\t0, -$18, 4, 4, $14, 0, 0, 0, 0",
        "\tspritePiece\t0, 8, 4, 1, $24, 0, 0, 0, 0",
        "Map_TB_Spread_End",
        "",
        "Map_TB_Flap:\tspriteHeader",
        "\tspritePiece\t-$20, -$18, 4, 4, $28, 0, 0, 0, 0",
        "\tspritePiece\t-$20, 8, 4, 1, $38, 0, 0, 0, 0",
        "\tspritePiece\t0, -$18, 4, 4, $3C, 0, 0, 0, 0",
        "\tspritePiece\t0, 8, 4, 1, $4C, 0, 0, 0, 0",
        "Map_TB_Flap_End",
        "",
        "Map_TB_Swoop:\tspriteHeader",
        "\tspritePiece\t-$18, -$18, 3, 4, $50, 0, 0, 0, 0",
        "\tspritePiece\t-$18, 8, 3, 1, $5C, 0, 0, 0, 0",
        "\tspritePiece\t0, -$18, 3, 4, $5F, 0, 0, 0, 0",
        "\tspritePiece\t0, 8, 3, 1, $6B, 0, 0, 0, 0",
        "Map_TB_Swoop_End",
        "",
        "Map_TB_Vortex:\tspriteHeader",
        "\tspritePiece\t-$10, -$10, 4, 4, $6E, 0, 0, 0, 0",
        "Map_TB_Vortex_End",
        "",
        "Map_TB_Spark:\tspriteHeader",
        "\tspritePiece\t-4, -4, 1, 1, $7E, 0, 0, 0, 0",
        "Map_TB_Spark_End",
        "",
        "\teven",
        "",
    ])
    return compress_nemesis(b"".join(tiles)), "\n".join(asm_lines), f_spread


def _build_dark_link(z2: bytes) -> tuple[bytes, str, bytes, list[list[int]]]:
    """Build Dark Link Colossus (ObjC7 Death Egg Robot, <= 327 tiles) + Great Palace window (8 tiles)."""
    # Extract Link Bank 0 full standing sprite (16x32)
    link_top = z2_sprite_2x1(z2, 0, 0x00, 0x02)
    link_bot = z2_sprite_2x1(z2, 0, 0x04, 0x06)
    link_full = link_top + link_bot

    # Map Link into towering 64x96 Dark Link torso+head & Pal 1 shadow steel/crimson:
    # Pal 1 indices: 1=black outline, 2=deep shadow, 3=dark steel, 4=mid steel, 5=highlight steel, 12=crimson, 14=gold
    def render_shadow(nes_g: list[list[int]], w: int, h: int, *, pal1: bool) -> list[list[int]]:
        scaled = resize_nearest(nes_g, w, h)
        if pal1:
            c_outline, c_body, c_skin, c_trim, c_eye = 1, 3, 4, 14, 12
        else:
            c_outline, c_body, c_skin, c_trim, c_eye = 1, 9, 8, 12, 6
        out = [[0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                v = scaled[y][x]
                if v == 0:
                    if any(0 <= nx < w and 0 <= ny < h and scaled[ny][nx] != 0 for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))):
                        out[y][x] = c_outline
                elif v == 1:
                    out[y][x] = c_body
                elif v == 2:
                    out[y][x] = c_skin
                else:
                    out[y][x] = c_trim if y < h // 3 else c_outline
        return out

    # 1. Head (Pal 0, 24x32 = 3x4 = 12 tiles -> $00..$0B)
    head = pad_canvas(render_shadow(link_top, 24, 28, pal1=False), 24, 32)
    # Glowing crimson eye + white glint facing left
    for yy in (12, 13):
        head[yy][8] = P_RED
        head[yy][9] = P_WHITE

    # 2. Giant Dark Link Torso (Pal 1, 64x64 = four 4x4 pieces = 64 tiles -> $0C..$4B)
    torso = pad_canvas(render_shadow(link_full[:24], 56, 60, pal1=True), 64, 64)
    # Carve glowing crimson Triforce emblem on Dark Link's dark chestplate
    for dy in range(10):
        hw = dy // 2 + 1
        for dx in range(-hw, hw + 1):
            torso[26 + dy][32 + dx] = 12 if (dy < 5 or abs(dx) > 1) else 14

    # 3. Dark Gauntlet Fist (Pal 1, 32x32 = 16 tiles -> $4C..$5B)
    fist = [[0] * 32 for _ in range(32)]
    for y in range(4, 28):
        for x in range(4, 28):
            if y in (4, 27) or x in (4, 27):
                fist[y][x] = 1
            elif x <= 9:
                fist[y][x] = 12  # Crimson blade knuckles
            else:
                fist[y][x] = 3 if (x + y) % 4 else 4

    # 4. Dark Shadow Boot / Foot (Pal 1, 32x32 = 16 tiles -> $5C..$6B)
    boot = [[0] * 32 for _ in range(32)]
    for y in range(6, 30):
        for x in range(4, 28):
            if y in (6, 29) or x in (4, 27):
                boot[y][x] = 1
            elif y >= 24:
                boot[y][x] = 2
            elif y <= 10:
                boot[y][x] = 14
            else:
                boot[y][x] = 3

    # 5. Dark Shoulder Pauldron / Cape (Pal 1, 32x24 = 12 tiles -> $6C..$77)
    pauldron = [[0] * 32 for _ in range(24)]
    for y in range(2, 22):
        for x in range(2, 30):
            if y in (2, 21) or x in (2, 29):
                pauldron[y][x] = 1
            elif y <= 6:
                pauldron[y][x] = 12
            else:
                pauldron[y][x] = 3

    # 6. Dark Energy Bomb (Pal 1, 16x24 = 6 tiles -> $78..$7D)
    bomb = [[0] * 16 for _ in range(24)]
    for y in range(4, 20):
        for x in range(2, 14):
            d2 = (x - 7.5) ** 2 + (y - 11.5) ** 2
            if 28 <= d2 <= 42:
                bomb[y][x] = 1
            elif 10 <= d2 < 28:
                bomb[y][x] = 12
            elif d2 < 10:
                bomb[y][x] = 14

    # 7. Triforce Target Crosshair (Pal 0, 32x32 = 16 tiles -> $7E..$8D)
    target = [[0] * 32 for _ in range(32)]
    for i in range(32):
        for b in (0, 1, 30, 31):
            if (i // 4) % 2 == 0:
                target[b][i] = P_RED
                target[i][b] = P_RED
    for dy in range(12):
        hw = dy // 2
        target[10 + dy][16 - hw] = P_GOLD
        target[10 + dy][16 + hw] = P_GOLD
    for x in range(10, 23):
        target[22][x] = P_GOLD

    # 8. Flame / Explosion Spark (Pal 1, 16x16 = 4 tiles -> $8E..$91, plus 1x1 dot $92)
    exp16 = [[0] * 16 for _ in range(16)]
    for y in range(2, 14):
        for x in range(2, 14):
            d2 = (x - 7.5) ** 2 + (y - 7.5) ** 2
            if d2 <= 12:
                exp16[y][x] = 14
            elif d2 <= 32:
                exp16[y][x] = 12
    dot8 = [[0] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            dot8[y][x] = P_RED

    tiles = (
        grid_to_col_tiles(head)          # $00..$0B (12t)
        + grid_to_col_tiles([r[:32] for r in torso[:32]])   # $0C..$1B (16t)
        + grid_to_col_tiles([r[32:] for r in torso[:32]])   # $1C..$2B (16t)
        + grid_to_col_tiles([r[:32] for r in torso[32:]])   # $2C..$3B (16t)
        + grid_to_col_tiles([r[32:] for r in torso[32:]])   # $3C..$4B (16t)
        + grid_to_col_tiles(fist)        # $4C..$5B (16t)
        + grid_to_col_tiles(boot)        # $5C..$6B (16t)
        + grid_to_col_tiles(pauldron)    # $6C..$77 (12t)
        + grid_to_col_tiles(bomb)        # $78..$7D (6t)
        + grid_to_col_tiles(target)      # $7E..$8D (16t)
        + grid_to_col_tiles(exp16)       # $8E..$91 (4t)
        + [encode_8x8_tile(dot8)]        # $92 (1t)
    )  # Total = 147 tiles (<= 327!)

    asm = """Map_objC7:\tmappingsTable
\tmappingsTableEntry.w\tMap_DL_Head
\tmappingsTableEntry.w\tMap_DL_Pauldron
\tmappingsTableEntry.w\tMap_DL_Pauldron
\tmappingsTableEntry.w\tMap_DL_Torso
\tmappingsTableEntry.w\tMap_DL_Fist
\tmappingsTableEntry.w\tMap_DL_Pauldron
\tmappingsTableEntry.w\tMap_DL_Shoulders
\tmappingsTableEntry.w\tMap_DL_Boot
\tmappingsTableEntry.w\tMap_DL_Boot
\tmappingsTableEntry.w\tMap_DL_Boot
\tmappingsTableEntry.w\tMap_DL_Boot
\tmappingsTableEntry.w\tMap_DL_Boot
\tmappingsTableEntry.w\tMap_DL_Bomb
\tmappingsTableEntry.w\tMap_DL_Bomb
\tmappingsTableEntry.w\tMap_DL_Target
\tmappingsTableEntry.w\tMap_DL_Dot
\tmappingsTableEntry.w\tMap_DL_Exp
\tmappingsTableEntry.w\tMap_DL_Exp
\tmappingsTableEntry.w\tMap_DL_Exp
\tmappingsTableEntry.w\tMap_DL_Exp
\tmappingsTableEntry.w\tMap_DL_ExpDot
\tmappingsTableEntry.w\tMap_DL_Dot
\tmappingsTableEntry.w\tMap_DL_Exp

Map_DL_Head:\tspriteHeader
\tspritePiece\t0, -$18, 3, 4, 0, 0, 0, 0, 0
Map_DL_Head_End

Map_DL_Torso:\tspriteHeader
\tspritePiece\t-$20, -$20, 4, 4, $C, 0, 0, 1, 0
\tspritePiece\t0, -$20, 4, 4, $1C, 0, 0, 1, 0
\tspritePiece\t-$20, 0, 4, 4, $2C, 0, 0, 1, 0
\tspritePiece\t0, 0, 4, 4, $3C, 0, 0, 1, 0
Map_DL_Torso_End

Map_DL_Fist:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, $4C, 0, 0, 1, 0
Map_DL_Fist_End

Map_DL_Boot:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, $5C, 0, 0, 1, 0
Map_DL_Boot_End

Map_DL_Pauldron:\tspriteHeader
\tspritePiece\t-$10, -$C, 4, 3, $6C, 0, 0, 1, 0
Map_DL_Pauldron_End

Map_DL_Shoulders:\tspriteHeader
\tspritePiece\t-$20, -$C, 4, 3, $6C, 0, 0, 1, 0
\tspritePiece\t0, -$C, 4, 3, $6C, 1, 0, 1, 0
Map_DL_Shoulders_End

Map_DL_Bomb:\tspriteHeader
\tspritePiece\t-8, -$C, 2, 3, $78, 0, 0, 1, 0
Map_DL_Bomb_End

Map_DL_Target:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, $7E, 0, 0, 0, 0
Map_DL_Target_End

Map_DL_Dot:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $92, 0, 0, 0, 0
Map_DL_Dot_End

Map_DL_Exp:\tspriteHeader
\tspritePiece\t-$10, -$10, 2, 2, $8E, 0, 0, 1, 0
\tspritePiece\t0, -$10, 2, 2, $8E, 1, 0, 1, 0
\tspritePiece\t-$10, 0, 2, 2, $8E, 0, 1, 1, 0
\tspritePiece\t0, 0, 2, 2, $8E, 1, 1, 1, 0
Map_DL_Exp_End

Map_DL_ExpDot:\tspriteHeader
\tspritePiece\t-8, -8, 2, 2, $8E, 0, 0, 0, 0
Map_DL_ExpDot_End

\teven
"""

    # DEZWindow (8 tiles = 2x4 stained-glass Great Palace window)
    t_win_l = z2_tile(z2, 7, 0x6C)
    t_win_r = z2_tile(z2, 7, 0x6D)
    t_win_b = z2_tile(z2, 7, 0x6B)
    win_cmap = {0: 1, 1: 1, 2: 12, 3: 14}
    win_tiles = [
        map_nes_tile_4bpp(t_win_l, win_cmap),
        map_nes_tile_4bpp(t_win_b, win_cmap),
        map_nes_tile_4bpp(t_win_r, win_cmap),
        map_nes_tile_4bpp([r[::-1] for r in t_win_b], win_cmap),
    ] * 2
    win_nem = compress_nemesis(b"".join(win_tiles))

    # Preview composite of Dark Link head + torso
    dl_preview = [[0] * 64 for _ in range(96)]
    for y in range(32):
        for x in range(24):
            dl_preview[y][20 + x] = head[y][x]
    for y in range(64):
        for x in range(64):
            if torso[y][x] != 0:
                dl_preview[32 + y][x] = P_BLACK if torso[y][x] in (1, 2, 3) else (P_RED if torso[y][x] == 12 else P_WHITE)

    return compress_nemesis(b"".join(tiles)), asm, win_nem, dl_preview


def compile_great_palace(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 11 (GREAT PALACE) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main = _build_palettes()
    (out_dir / "Pal_GreatPalace.bin").write_bytes(pal_main)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_great_level_assets(z2, s2_dir)
    (out_dir / "GreatPalace.kos").write_bytes(art_kos)
    (out_dir / "GreatPalaceBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "GreatPalaceChunks128.kos").write_bytes(bm128_kos)

    tb_nem, tb_asm, tb_grid = _build_thunderbird(z2)
    (out_dir / "ArtNem_Thunderbird.nem").write_bytes(tb_nem)
    (out_dir / "Map_Thunderbird.asm").write_text(tb_asm, encoding="ascii")

    dl_nem, dl_asm, win_nem, dl_grid = _build_dark_link(z2)
    (out_dir / "ArtNem_DarkLink.nem").write_bytes(dl_nem)
    (out_dir / "Map_DarkLink.asm").write_text(dl_asm, encoding="ascii")
    (out_dir / "ArtNem_GreatPalaceWindow.nem").write_bytes(win_nem)

    if preview_path is not None:
        bg_canvas = _build_great_bg_canvas(z2)
        write_zone_preview(preview_path, pal_main, bg_canvas, [tb_grid, dl_grid], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
        "thunderbird_nem_bytes": len(tb_nem),
        "dark_link_nem_bytes": len(dl_nem),
    }
