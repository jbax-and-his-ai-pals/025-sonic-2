"""Compile Zone 6: MAZE ISLAND (MCZ replacement) from literal Zelda II assets in roms/z2.nes."""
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

# Deep subterranean Maze Island cavern void
MAZE_SKY_BGR = 0x0200

# MCZ BG layout is a clean 4x4 repeating 512x512 cavern backdrop
MAZE_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0x58, (0, 1): 0x5C, (0, 2): 0x63, (0, 3): 0x64,
    (1, 0): 0x65, (1, 1): 0x66, (1, 2): 0x6E, (1, 3): 0x6F,
    (2, 0): 0x73, (2, 1): 0x80, (2, 2): 0x86, (2, 3): 0xA3,
    (3, 0): 0xB0, (3, 1): 0xE7, (3, 2): 0xE8, (3, 3): 0xE9,
}


def _build_palettes() -> tuple[bytes, bytes, bytes]:
    """Build Maze Island palette (96B), torch/lantern cycle (8B), and boss palette (32B)."""
    # Line 1: HUD + dark cave timber & warm torchlight (index 11 cycled by PalCycle_MCZ)
    pal1 = [
        MAZE_SKY_BGR, 0x0000, 0x0246, 0x0468, 0x068A, 0x0024, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x00AE, 0x00EE, 0x0088, 0x006C, 0x0048,
    ]
    # Line 2: FG dark cavern slate & labyrinth rock (2..8) + mossy trench stone & amber (9..15)
    pal2 = [
        MAZE_SKY_BGR, 0x0000, 0x0422, 0x0644, 0x0866, 0x0A88, 0x0CAA, 0x0224,
        0x0446, 0x0042, 0x0264, 0x008E, 0x00AE, 0x02CE, 0x0222, 0x0004,
    ]
    # Line 3: BG subterranean stone (2..7), torch flames (8..11), cave emerald moss & shadows (12..15)
    pal3 = [
        MAZE_SKY_BGR, 0x0000, 0x0420, 0x0642, 0x0864, 0x0A86, 0x0222, 0x0444,
        0x004A, 0x006C, 0x00AE, 0x02EE, 0x0042, 0x0264, 0x0020, 0x0202,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_Lantern (4 words -> Line 1 index 11 torch flicker)
    lantern_cyc = struct.pack(">4H", 0x008C, 0x00AE, 0x02CE, 0x00AE)

    # Pal_MCZ_B (32B, Line 1 during boss fight)
    pal_boss = struct.pack(
        ">16H",
        MAZE_SKY_BGR, 0x0000, 0x0246, 0x0468, 0x068A, 0x0024, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x00AE, 0x00EE, 0x0088, 0x006C, 0x0048,
    )
    return pal_main, lantern_cyc, pal_boss


def _build_maze_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 512x512 Maze Island dark encounter cave BG from literal Zelda II Bank 11 & Bank 7 tiles."""
    w, h = 512, 512
    canvas: list[list[tuple[int, int]]] = [[(3, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b11(tid: int) -> list[list[int]]:
        return z2_tile(z2, 11, tid)

    rock_cm = {0: (3, 15), 1: (3, 1), 2: (3, 2), 3: (3, 4)}
    deep_cm = {0: (3, 6), 1: (3, 1), 2: (3, 2), 3: (3, 3)}
    pillar_cm = {0: (3, 2), 1: (3, 1), 2: (3, 4), 3: (3, 5)}
    torch_cm = {0: (3, 1), 1: (3, 1), 2: (3, 9), 3: (3, 11)}
    ledge_cm = {0: (3, 15), 1: (3, 1), 2: (3, 12), 3: (3, 13)}

    t_c64, t_c65 = b11(0x64), b11(0x65)
    t_b42, t_b43 = b7(0x42), b7(0x43)
    t_pil = b7(0x68)
    t_cap = b7(0x69)
    t_win_l, t_win_r = b7(0x6C), b7(0x6D)
    t_win_b = b7(0x6B)
    t_frieze = b7(0x75)

    # Fill subterranean labyrinth rock strata across 512x512
    for ty in range(64):
        for tx in range(64):
            if (ty // 16) % 2 == 0:
                src = t_c64 if (tx + ty) % 2 == 0 else t_c65
                cm = rock_cm
            else:
                src = t_b42 if ty % 2 == 0 else t_b43
                cm = deep_cm
            blit_nes_tile(canvas, tx * 8, ty * 8, src, cm, wrap_x=False)

    # Cave ceiling stalactite ledges & stone cornices every 128px vertically
    for y_band in (0, 128, 256, 384):
        for tx in range(64):
            blit_nes_tile(canvas, tx * 8, y_band, t_frieze, ledge_cm, wrap_x=False)

    # Fluted underground labyrinth pillars every 64px
    for px in range(16, w, 64):
        for yy in range(8, h, 8):
            if yy % 128 == 0:
                continue
            src = t_cap if (yy % 128 in (8, 120)) else t_pil
            blit_nes_tile(canvas, px, yy, src, pillar_cm, wrap_x=False)
            blit_nes_tile(canvas, px + 8, yy, src, pillar_cm, hflip=True, wrap_x=False)

    # Glowing encounter-cave torches & carved niches between pillars
    for bx in range(32, w, 64):
        for tier_y in (40, 168, 296, 424):
            blit_nes_tile(canvas, bx + 16, tier_y, t_win_l, torch_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 24, tier_y, t_win_r, torch_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 16, tier_y + 8, t_win_b, torch_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 24, tier_y + 8, t_win_b, torch_cm, hflip=True, wrap_x=False)

    return canvas


def _build_maze_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_MazeIsland, BM16_Maze, and BM128_Maze."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "MCZ.kos",
        s2_dir / "mappings" / "16x16" / "MCZ.kos",
        s2_dir / "mappings" / "128x128" / "MCZ.kos",
        [s2_dir / "level" / "layout" / "MCZ_1.kos", s2_dir / "level" / "layout" / "MCZ_2.kos"],
    )

    # Retexture MCZ FG rock & tunnel masonry tiles with literal Zelda II Bank 11 & Bank 7 cave blocks
    cave_a = map_nes_tile_4bpp(z2_tile(z2, 11, 0x64), {0: 2, 1: 1, 2: 4, 3: 6})
    cave_b = map_nes_tile_4bpp(z2_tile(z2, 11, 0x65), {0: 2, 1: 1, 2: 3, 3: 5})
    cave_c = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 2, 1: 1, 2: 3, 3: 5})
    cave_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 2, 1: 1, 2: 4, 3: 6})
    caves = (cave_a, cave_b, cave_c, cave_d)
    for tid in list(range(0x024, 0x028)) + list(range(0x038, 0x03C)) + list(range(0x0AC, 0x0BC)) + [0x0C2, 0x0C3]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = caves[tid % 4]

    # Pal 3 deep cavern backing (0x0EE, 0x0EF)
    deep_a = map_nes_tile_4bpp(z2_tile(z2, 11, 0x64), {0: 6, 1: 1, 2: 2, 3: 4})
    deep_b = map_nes_tile_4bpp(z2_tile(z2, 11, 0x65), {0: 6, 1: 1, 2: 2, 3: 3})
    for tid, blob in ((0x0EE, deep_a), (0x0EF, deep_b)):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = blob

    bg_canvas = _build_maze_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, MAZE_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_maze_enemies(z2: bytes) -> dict[str, tuple[bytes, list[list[int]]]]:
    """Build Maze Island enemies: Flasher (Bank 18 Bubble/Wisp) & Crawlton (Bank 25 Serpent)."""
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    # 1. Flasher (20 tiles): 0..5 body 3x2, 6..9 glow 2x2, 10..11 wing 1x2, plus 8 pad tiles
    bub_nes = z2_sprite_2x1(z2, 18, 0xC0, 0xC2)
    f_body = pad_canvas(outline_and_map(resize_nearest(bub_nes, 22, 16), cmap, shade_map=shade), 24, 16)
    f_glow = outline_and_map(bub_nes, {1: P_GOLD, 2: P_WHITE, 3: P_WHITE})
    wing = [[P_TRANS] * 8 for _ in range(16)]
    for y in range(2, 14):
        wing[y][3] = P_BLACK
        wing[y][4] = P_GOLD if y % 2 == 0 else P_WHITE
    flasher_tiles = grid_to_col_tiles(f_body) + grid_to_col_tiles(f_glow) + grid_to_col_tiles(wing) + [bytes(32)] * 8
    flasher_nem = compress_nemesis(b"".join(flasher_tiles))

    # 2. Crawlton (10 tiles): 0..5 head 3x2, 6..9 body segment 2x2 (Bank 25 dragon head + neck)
    head_nes = z2_sprite_2x1(z2, 25, 0x14, 0x16)
    seg_nes = z2_sprite_2x1(z2, 25, 0x0A, 0x0C)
    c_head = pad_canvas(outline_and_map(resize_nearest(head_nes, 20, 16), cmap, shade_map=shade), 24, 16)
    c_seg = outline_and_map(seg_nes, cmap, shade_map=shade)
    crawlton_nem = compress_nemesis(b"".join(grid_to_col_tiles(c_head) + grid_to_col_tiles(c_seg)))

    return {
        "ArtNem_MazeBubble.nem": (flasher_nem, f_body),
        "ArtNem_MazeSerpent.nem": (crawlton_nem, c_head),
    }


def compile_maze_island(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 6 (MAZE ISLAND) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, lantern_cyc, pal_boss = _build_palettes()
    (out_dir / "Pal_MazeIsland.bin").write_bytes(pal_main)
    (out_dir / "MazeIslandLantern.bin").write_bytes(lantern_cyc)
    (out_dir / "Pal_MazeIslandBoss.bin").write_bytes(pal_boss)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_maze_level_assets(z2, s2_dir)
    (out_dir / "MazeIsland.kos").write_bytes(art_kos)
    (out_dir / "MazeIslandBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "MazeIslandChunks128.kos").write_bytes(bm128_kos)

    enemies = _build_maze_enemies(z2)
    for fname, (blob, _) in enemies.items():
        (out_dir / fname).write_bytes(blob)

    if preview_path is not None:
        bg_canvas = _build_maze_bg_canvas(z2)
        write_zone_preview(
            preview_path,
            pal_main,
            bg_canvas,
            [enemies["ArtNem_MazeBubble.nem"][1], enemies["ArtNem_MazeSerpent.nem"][1]],
            bg_crop_h=200,
        )

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
    }
