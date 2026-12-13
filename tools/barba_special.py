"""Generate Barba Special Stage assets, Chaos Rupee, and Super Barba palette."""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

from barba_art import GENESIS_PAL0_RGB, load_z2_rom
from sonic_codecs import compress_nemesis, decompress_nemesis

# ---------------------------------------------------------------------------
# Palette helpers
# ---------------------------------------------------------------------------

def _bgr9_to_rgba(word: int) -> tuple[int, int, int, int]:
    r = ((word >> 1) & 0x7) * 36
    g = ((word >> 5) & 0x7) * 36
    b = ((word >> 9) & 0x7) * 36
    return (r, g, b, 255)


def _words_to_bin(words: list[int]) -> bytes:
    return b"".join(struct.pack(">H", w & 0x0EEE) for w in words)


def _bin_to_words(data: bytes) -> list[int]:
    return [struct.unpack(">H", data[i : i + 2])[0] for i in range(0, len(data), 2)]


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


def _write_png(path: Path, width: int, height: int, rgba_rows: list[list[tuple[int, int, int, int]]]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in rgba_rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


# ---------------------------------------------------------------------------
# 1. Special Stage Palettes (Zelda II / Barba themed + Green Rupees)
# ---------------------------------------------------------------------------

# Special Stage Main.bin (96 bytes = 3 palette lines):
#   Line 0: Great Palace / Cosmic Castle background & diamonds
#   Line 1: Barba (6=gold, 7=amber, 8=white, 12=red, 13=dark red, 14=cream, 15=tan) + Bombs
#   Line 2: HUD RUPEES gold + explosion
PAL_SS_LINE0 = [
    0x000, 0x0EE, 0x0AE, 0x06C, 0x204, 0x406, 0x202, 0x424,
    0x624, 0x842, 0xA64, 0xC86, 0xECA, 0x6EE, 0xEEE, 0xEEE,
]

PAL_SS_LINE1 = [
    0x400, 0x000, 0x600, 0xA22, 0xC42, 0xE64, 0x0AE, 0x08E,
    0xEEE, 0xAAA, 0x888, 0x444, 0x00E, 0x008, 0x8AE, 0x46A,
]

PAL_SS_LINE2 = [
    0x400, 0x000, 0x026, 0x04A, 0x06C, 0x08E, 0x0AE, 0x0CE,
    0xEEE, 0xECA, 0xCA8, 0x864, 0x00E, 0x008, 0x8AE, 0x46A,
]

# Zelda II Palace-themed track palettes (indices 1..6), with Green Rupees (10..13)
# Index 10 = 0xEEE (white highlight), 11 = 0x2E2 (bright green), 12 = 0x0A0 (mid green), 13 = 0x060 (dark green)
PAL_SS_STAGES = [
    # SS1: Parapa Palace (cobalt blue stone & gold trim)
    [0x000, 0xC82, 0x2AE, 0xA60, 0x28C, 0x26A, 0x840, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
    # SS2: Midoro Palace (emerald moss & bronze)
    [0x000, 0x284, 0x0AE, 0x062, 0x08C, 0x06A, 0x040, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
    # SS3: Island Palace (sandstone gold & crimson)
    [0x000, 0x28E, 0x66E, 0x06C, 0x44C, 0x22A, 0x04A, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
    # SS4: Maze Island (slate & royal violet)
    [0x000, 0xA6A, 0x4AE, 0x848, 0x28C, 0x26A, 0x626, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
    # SS5: Ocean Palace (deep sea teal & coral)
    [0x000, 0xAA0, 0x26E, 0x880, 0x04C, 0x02A, 0x660, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
    # SS6: Three-Eye Rock (obsidian & volcanic ember)
    [0x000, 0x446, 0x06E, 0x224, 0x04C, 0x02A, 0x222, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
    # SS7: Great Palace (royal crimson & solar gold)
    [0x000, 0x24C, 0x4CE, 0x02A, 0x2AE, 0x08C, 0x008, 0x0EE, 0x888, 0x444, 0xEEE, 0x2E2, 0x0A0, 0x060, 0x004, 0xEEE],
]


# ---------------------------------------------------------------------------
# 2. Super Barba Palette (replaces CyclingPal_SSTransformation, 128 bytes)
# ---------------------------------------------------------------------------
# Writes 4 words into Normal_palette+$18 (indices 12, 13, 14, 15):
#   Barba normal: 12=0x00E (bright red), 13=0x008 (dark red), 14=0x0AE (gold), 15=0x08E (amber)
#   Super Barba:  pulsing blazing solar-gold / white-hot dragon scales!
SUPER_BARBA_FRAMES = [
    # Fade-in frames 0..5 (0x00..0x28 in bytes)
    (0x00E, 0x008, 0x0AE, 0x08E),
    (0x24E, 0x02A, 0x2CE, 0x0AE),
    (0x48E, 0x24C, 0x4EE, 0x2CE),
    (0x6AE, 0x26E, 0x6EE, 0x4EE),
    (0x8CE, 0x4AE, 0xAEE, 0x6EE),
    (0xAEE, 0x6CE, 0xCEE, 0x8EE),
    # Normal Super Barba pulse loop frames 6..15 (0x30..0x78 in bytes)
    (0xCEE, 0x6CE, 0xEEE, 0xAEE),
    (0xEEE, 0x8EE, 0xEEE, 0xCEE),
    (0xAEE, 0x4AE, 0xEEE, 0x8EE),
    (0x6EE, 0x28E, 0xCEE, 0x6CE),
    (0x4EE, 0x06E, 0xAEE, 0x4AE),
    (0x6EE, 0x28E, 0xCEE, 0x6CE),
    (0xAEE, 0x4AE, 0xEEE, 0x8EE),
    (0xEEE, 0x8EE, 0xEEE, 0xCEE),
    (0xCEE, 0x6CE, 0xEEE, 0xAEE),
    (0xAEE, 0x4AE, 0xCEE, 0x8EE),
]


# ---------------------------------------------------------------------------
# 3. Special Stage Barba (Rear/3Q-Rear Half-Pipe Runner)
# ---------------------------------------------------------------------------
# Palette Line 1 indices for Special Stage Barba:
SS_TRANS = 0
SS_BLACK = 1
SS_GOLD = 6
SS_AMBER = 7
SS_WHITE = 8
SS_RED = 12
SS_DARK_RED = 13
SS_CREAM = 14
SS_TAN = 15

SS_BARBA_CHAR_MAP = {
    ".": SS_TRANS,
    "k": SS_BLACK,
    "w": SS_WHITE,
    "c": SS_CREAM,
    "t": SS_TAN,
    "r": SS_RED,
    "d": SS_DARK_RED,
    "g": SS_GOLD,
    "a": SS_AMBER,
}


def _draw_ss_barba_upright(pose: int) -> list[list[int]]:
    """Build a 32x40 rear-view running Barba frame (pose 0..3)."""
    w, h = 32, 40
    grid = [[0] * w for _ in range(h)]

    def put(x: int, y: int, c: int) -> None:
        if 0 <= x < w and 0 <= y < h:
            grid[y][x] = c

    def fill_ellipse(cx: float, cy: float, rx: float, ry: float, c: int) -> None:
        for y in range(int(cy - ry - 1), int(cy + ry + 2)):
            for x in range(int(cx - rx - 1), int(cx + rx + 2)):
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                    put(x, y, c)

    def outline() -> None:
        copy = [row[:] for row in grid]
        for y in range(h):
            for x in range(w):
                if copy[y][x] != 0:
                    continue
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and copy[ny][nx] != 0:
                        grid[y][x] = SS_BLACK
                        break

    bob = 0 if pose in (0, 2) else -1
    wing_dy = -1 if pose in (1, 3) else 1
    tail_dx = (-2, -1, 2, 1)[pose]

    # Dragon wings (left & right shoulders)
    for side in (-1, 1):
        wx0 = 16 + side * 7
        wy0 = 16 + bob + wing_dy
        for step in range(7):
            wx = wx0 + side * step
            wy = wy0 - step // 2
            for dy in range(0, 5 - step // 2):
                col = SS_RED if dy == 0 else (SS_GOLD if (step + dy) % 2 == 0 else SS_AMBER)
                put(wx, wy + dy, col)
                put(wx, wy + dy + 1, col)

    # Torso (broad muscular dragon back)
    fill_ellipse(15.5, 21 + bob, 6.6, 7.5, SS_RED)
    fill_ellipse(15.5, 23 + bob, 5.0, 5.5, SS_DARK_RED)
    fill_ellipse(15.5, 20 + bob, 5.0, 5.0, SS_RED)

    # Legs & clawed feet (alternating stride)
    left_up = pose == 0
    right_up = pose == 2
    for side, is_up in ((-1, left_up), (1, right_up)):
        lx = 15.5 + side * 4.5
        if is_up:
            fill_ellipse(lx, 29 + bob, 2.8, 3.4, SS_RED)
            fill_ellipse(lx, 32 + bob, 2.5, 2.2, SS_GOLD)  # raised foot sole
            put(int(lx) - 1, 34 + bob, SS_WHITE)
            put(int(lx) + 1, 34 + bob, SS_WHITE)
        elif pose in (1, 3):
            fill_ellipse(lx, 31 + bob, 2.6, 4.0, SS_DARK_RED if (side == -1 and pose == 1) or (side == 1 and pose == 3) else SS_RED)
            fill_ellipse(lx, 35 + bob, 2.6, 2.0, SS_RED)
            put(int(lx) - 1, 37 + bob, SS_WHITE)
            put(int(lx) + 1, 37 + bob, SS_WHITE)
        else:
            fill_ellipse(lx, 32 + bob, 2.7, 4.5, SS_RED)
            fill_ellipse(lx, 36 + bob, 2.7, 2.2, SS_DARK_RED)
            put(int(lx) - 1, 38 + bob, SS_WHITE)
            put(int(lx) + 1, 38 + bob, SS_WHITE)

    # Thick swaying dragon tail
    for t in range(10):
        ty = 26 + bob + t
        tx = 15.5 + tail_dx * (t / 9.0)
        rad = max(1.3, 3.0 - t * 0.17)
        fill_ellipse(tx, ty, rad, 1.4, SS_RED if t % 2 == 0 else SS_DARK_RED)
        if t >= 6:
            put(int(round(tx)), ty, SS_GOLD)

    # Horned dragon head (seen from behind/3Q)
    fill_ellipse(15.5, 10 + bob, 6.0, 5.2, SS_RED)
    fill_ellipse(15.5, 11 + bob, 4.4, 3.8, SS_DARK_RED)
    fill_ellipse(15.5, 9 + bob, 4.6, 3.6, SS_RED)

    # Iconic curved Barba horns (left & right)
    for side in (-1, 1):
        for s in range(7):
            hx = int(round(15.5 + side * (5 + s * 0.9)))
            hy = int(round(8 + bob - s * 0.85))
            c = SS_WHITE if s >= 3 else SS_CREAM
            put(hx, hy, c)
            put(hx, hy + 1, SS_CREAM if s >= 3 else SS_TAN)

    # Dorsal white spines running down head, neck, back, and tail
    for sy in range(6 + bob, 30 + bob, 3):
        sx = 15 + (1 if sy > 25 + bob and tail_dx > 0 else (-1 if sy > 25 + bob and tail_dx < 0 else 0))
        put(sx, sy, SS_WHITE)
        put(sx + 1, sy, SS_WHITE)
        put(sx, sy + 1, SS_CREAM)

    outline()
    return grid


def _draw_ss_barba_ball(frame: int) -> list[list[int]]:
    """Build a 24x24 curled Barba dragon-spin ball frame (frame 0 or 1)."""
    w, h = 24, 24
    grid = [[0] * w for _ in range(h)]
    cx, cy = 11.5, 11.5
    for y in range(h):
        for x in range(w):
            dist = math.hypot(x - cx, y - cy)
            if dist <= 9.2:
                ang = math.atan2(y - cy, x - cx) + frame * (math.pi / 4)
                stripe = math.sin(ang * 3)
                if dist > 7.8:
                    grid[y][x] = SS_DARK_RED
                elif stripe > 0.55:
                    grid[y][x] = SS_WHITE
                elif stripe > 0.1:
                    grid[y][x] = SS_GOLD
                else:
                    grid[y][x] = SS_RED
    # Outline
    copy = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            if copy[y][x] != 0:
                continue
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and copy[ny][nx] != 0:
                    grid[y][x] = SS_BLACK
                    break
    return grid


def _rotate_cw(grid: list[list[int]], deg_cw: float) -> list[list[int]]:
    """Rotate a grid clockwise around its center into a padded canvas."""
    sh, sw = len(grid), len(grid[0])
    size = max(sh, sw) + 8
    size = ((size + 7) // 8) * 8
    out = [[0] * size for _ in range(size)]
    rad = math.radians(deg_cw)
    ca, sa = math.cos(rad), math.sin(rad)
    scx, scy = (sw - 1) / 2.0, (sh - 1) / 2.0
    dcx, dcy = (size - 1) / 2.0, (size - 1) / 2.0
    for dy in range(size):
        for dx in range(size):
            rx, ry = dx - dcx, dy - dcy
            sx = int(round(rx * ca + ry * sa + scx))
            sy = int(round(-rx * sa + ry * ca + scy))
            if 0 <= sx < sw and 0 <= sy < sh:
                out[dy][dx] = grid[sy][sx]
    return out


def _pack_frame_pieces(grid: list[list[int]], ox: int, oy: int) -> tuple[list[bytes], list[tuple[int, int, int, int, int]]]:
    """Pack non-empty 8x8 tiles of a grid into column-major hardware sprite pieces (<=4x4)."""
    gh, gw = len(grid), len(grid[0])
    # Find tight bounding box of non-zero pixels
    min_x, min_y, max_x, max_y = gw, gh, -1, -1
    for y in range(gh):
        for x in range(gw):
            if grid[y][x] != 0:
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if max_x < 0:
        return [], []

    tx0 = min_x // 8
    ty0 = min_y // 8
    tx1 = max_x // 8
    ty1 = max_y // 8
    tw = tx1 - tx0 + 1
    th = ty1 - ty0 + 1

    # Mark which 8x8 tiles have any non-zero pixel
    nonempty = [[False] * tw for _ in range(th)]
    for ty in range(th):
        for tx in range(tw):
            px_x = (tx0 + tx) * 8
            px_y = (ty0 + ty) * 8
            nonempty[ty][tx] = any(
                grid[px_y + yy][px_x + xx] != 0 for yy in range(8) for xx in range(8)
            )

    # Greedily cover all non-empty 8x8 tiles with rectangles up to 4x4
    covered = [[False] * tw for _ in range(th)]
    tiles: list[bytes] = []
    pieces: list[tuple[int, int, int, int, int]] = []
    for ty in range(th):
        for tx in range(tw):
            if not nonempty[ty][tx] or covered[ty][tx]:
                continue
            # Find largest rectangle (pw <= 4, ph <= 4) with minimal wasted empty tiles
            best = (1, 1, 1)  # (nonempty_count, pw, ph)
            for pw in range(1, min(5, tw - tx + 1)):
                for ph in range(1, min(5, th - ty + 1)):
                    if any(covered[ty + dy][tx + dx] for dy in range(ph) for dx in range(pw)):
                        continue
                    ne = sum(1 for dy in range(ph) for dx in range(pw) if nonempty[ty + dy][tx + dx])
                    # Only pack 100% non-empty rectangles to minimize tile count
                    if ne == pw * ph and ne > best[0]:
                        best = (ne, pw, ph)
            _, pw, ph = best
            start_idx = len(tiles)
            for cx in range(pw):
                for cy in range(ph):
                    covered[ty + cy][tx + cx] = True
                    px_x = (tx0 + tx + cx) * 8
                    px_y = (ty0 + ty + cy) * 8
                    tile_rows = [
                        [grid[px_y + yy][px_x + xx] for xx in range(8)]
                        for yy in range(8)
                    ]
                    tiles.append(_encode_tile(tile_rows))
            pieces.append((ox + (tx0 + tx) * 8, oy + (ty0 + ty) * 8, pw, ph, start_idx))
    return tiles, pieces


def compile_special_stage_barba(s2_dir: Path, preview_path: Path | None = None) -> dict[str, int]:
    """Compile Special Stage Barba art, Map_obj09.asm, and DPLC_obj09.asm."""
    orig_art = decompress_nemesis(
        (s2_dir / "art" / "nemesis" / "Sonic and Tails animation frames in special stage.nem").read_bytes()
    )
    tails_tail_bytes = orig_art[0x183 * 32 :]

    upright = [_draw_ss_barba_upright(i) for i in range(4)]
    diagonal = [_rotate_cw(upright[i % 4], 45.0) for i in range(8)]
    horizontal = [_rotate_cw(upright[i], 90.0) for i in range(4)]
    balls = [_draw_ss_barba_ball(0), _draw_ss_barba_ball(1)]

    all_grids: list[tuple[list[list[int]], int, int]] = []
    for g in upright:
        all_grids.append((g, -len(g[0]) // 2, -len(g) // 2 - 4))
    for g in diagonal:
        all_grids.append((g, -len(g[0]) // 2, -len(g) // 2))
    for g in horizontal:
        all_grids.append((g, -len(g[0]) // 2, -len(g) // 2))
    for g in balls:
        all_grids.append((g, -len(g[0]) // 2, -len(g) // 2))

    # Segment tile limits matching dword_33AA2 ($58, $CC, $4D, $12 = $183 total)
    seg_ranges = [(0, 4, 0x58), (4, 12, 0xCC), (12, 16, 0x4D), (16, 18, 0x12)]
    seg_tiles: list[bytes] = []
    map_lines = ["Map_obj09:\tmappingsTable"]
    for i in range(18):
        map_lines.append(f"\tmappingsTableEntry.w\tMap_obj09_Barba_{i:02d}")
    map_lines.append("")

    dplc_entries: list[list[tuple[int, int]]] = []
    seg_counts: list[int] = []

    for s_idx, (f_start, f_end, max_tiles) in enumerate(seg_ranges):
        cur_seg: list[bytes] = []
        for fid in range(f_start, f_end):
            grid, ox, oy = all_grids[fid]
            ftiles, fpieces = _pack_frame_pieces(grid, ox, oy)
            seg_base = len(cur_seg)
            cur_seg.extend(ftiles)

            map_lines.append(f"Map_obj09_Barba_{fid:02d}:\tspriteHeader")
            for px, py, pw, ph, local_t in fpieces:
                map_lines.append(f"\tspritePiece\t{px}, {py}, {pw}, {ph}, ${local_t:X}, 0, 0, 0, 1")
            map_lines.append(f"Map_obj09_Barba_{fid:02d}_End\n")

            # DPLC entries (max 16 tiles per dplcEntry)
            total_f = len(ftiles)
            f_dplcs: list[tuple[int, int]] = []
            pos = 0
            while pos < total_f:
                cnt = min(16, total_f - pos)
                f_dplcs.append((cnt, seg_base + pos))
                pos += cnt
            dplc_entries.append(f_dplcs)

        if len(cur_seg) > max_tiles:
            raise ValueError(f"SS Barba segment {s_idx} exceeded {max_tiles} tiles ({len(cur_seg)})")
        seg_counts.append(len(cur_seg))
        while len(cur_seg) < max_tiles:
            cur_seg.append(b"\x00" * 32)
        seg_tiles.extend(cur_seg)

    barba_dir = s2_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)

    full_art = b"".join(seg_tiles) + tails_tail_bytes
    (barba_dir / "ArtNem_SpecialBarbaAndTails.nem").write_bytes(compress_nemesis(full_art))
    (barba_dir / "Map_obj09.asm").write_text("\n".join(map_lines) + "\n\teven\n", encoding="utf-8")

    # DPLC_obj09_sonic.asm (replaces .sonic_0..17 in Obj09_MapRUnc_345FA)
    dplc_lines = []
    for fid, entries in enumerate(dplc_entries):
        dplc_lines.append(f".sonic_{fid}:\tdplcHeader")
        for cnt, off in entries:
            dplc_lines.append(f"\tdplcEntry\t${cnt:X}, ${off:X}")
        dplc_lines.append(f".sonic_{fid}_End\n")
    (barba_dir / "DPLC_obj09_sonic.asm").write_text("\n".join(dplc_lines), encoding="utf-8")

    if preview_path is not None:
        # Render upright[0..3], diagonal[0], horizontal[0], ball[0] side-by-side
        pal_rgb = {i: _bgr9_to_rgba(w) for i, w in enumerate(PAL_SS_LINE1)}
        pal_rgb[0] = (24, 20, 36, 255)
        samples = [upright[0], upright[1], upright[2], upright[3], diagonal[0], horizontal[0], balls[0]]
        cell_w, cell_h = 56, 56
        canvas = [[(24, 20, 36, 255)] * (cell_w * len(samples)) for _ in range(cell_h)]
        for idx, g in enumerate(samples):
            ox = idx * cell_w + (cell_w - len(g[0])) // 2
            oy = (cell_h - len(g)) // 2
            for y, row in enumerate(g):
                for x, v in enumerate(row):
                    if v != 0:
                        canvas[oy + y][ox + x] = pal_rgb[v]
        _write_png(preview_path, cell_w * len(samples), cell_h, canvas)

    return {"segment_tiles": sum(seg_counts), "segment_counts": seg_counts}


# ---------------------------------------------------------------------------
# 4. Special Stage Rupees, Chaos Rupee, HUD, and Results
# ---------------------------------------------------------------------------

def _draw_rupee_grid(w: int, h: int, angle_mode: str, glint: int = 0) -> list[list[int]]:
    """Draw a faceted Zelda Rupee (or Chaos Rupee) in indices 10..13 (10=highlight, 11=bright, 12=mid, 13=dark)."""
    grid = [[0] * w for _ in range(h)]
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0

    # Horizontal scale by angle_mode (classic tall hexagonal Zelda Rupee proportions)
    x_scale = {"front": 1.0, "angled": 0.66, "edge": 0.32}[angle_mode]
    rx = max(1.5, (w * 0.34) * x_scale)
    ry = max(2.0, h * 0.46)
    bevel_y = ry * 0.46

    for y in range(h):
        dy = abs(y - cy)
        if dy > ry:
            continue
        if dy <= bevel_y:
            half_w = rx
        else:
            t = (dy - bevel_y) / max(0.5, (ry - bevel_y))
            half_w = rx * (1.0 - t)
        for x in range(w):
            dx = abs(x - cx)
            if dx <= half_w:
                edge_dist = half_w - dx
                # Crisp 1-2px bevel + faceted interior
                if edge_dist < 1.2 or dy > ry - 1.2:
                    if (x - cx) <= 0 and (y - cy) <= 0:
                        col = 10  # crisp top-left white highlight
                    elif (x - cx) > 0 and (y - cy) > 0:
                        col = 13  # bottom-right dark bevel
                    else:
                        col = 12 if (x - cx) > 0 else 11
                elif abs(x - cx) < half_w * 0.42 and abs(y - cy) < bevel_y * 0.72:
                    col = 10 if glint == 2 and y < cy else 11
                elif glint == 1 and (x - cx) < -half_w * 0.3 and (y - cy) < 0:
                    col = 10
                else:
                    col = 12
                grid[y][x] = col
    return grid


def _pack_column_major(grid: list[list[int]], tw: int, th: int) -> list[bytes]:
    tiles: list[bytes] = []
    for cx in range(tw):
        for cy in range(th):
            tile_rows = [[grid[cy * 8 + yy][cx * 8 + xx] for xx in range(8)] for yy in range(8)]
            tiles.append(_encode_tile(tile_rows))
    return tiles


def compile_special_stage_rupees_and_chaos_rupee(s2_dir: Path, preview_path: Path | None = None) -> dict[str, int]:
    """Compile ArtNem_SpecialRupees.nem (104 tiles) and ArtNem_SpecialChaosRupee.nem (46 tiles)."""
    # 1. Special Stage Rupees (matching obj5A_5B_60.asm exact tile slots = 104 tiles)
    ring_specs = [
        # Front (0..9): 3x 1x1, 4x 2x2, 3x 3x3
        ("front", 8, 8, 1, 1, 0), ("front", 8, 8, 1, 1, 1), ("front", 8, 8, 1, 1, 2),
        ("front", 16, 16, 2, 2, 0), ("front", 16, 16, 2, 2, 1), ("front", 16, 16, 2, 2, 2), ("front", 16, 16, 2, 2, 0),
        ("front", 24, 24, 3, 3, 0), ("front", 24, 24, 3, 3, 1), ("front", 24, 24, 3, 3, 2),
        # Angled (10..19): 3x 1x1, 1x 1x2, 3x 2x2, 2x 2x3, 1x 3x3
        ("angled", 8, 8, 1, 1, 0), ("angled", 8, 8, 1, 1, 1), ("angled", 8, 8, 1, 1, 2),
        ("angled", 8, 16, 1, 2, 0),
        ("angled", 16, 16, 2, 2, 0), ("angled", 16, 16, 2, 2, 1), ("angled", 16, 16, 2, 2, 2),
        ("angled", 16, 24, 2, 3, 0), ("angled", 16, 24, 2, 3, 1),
        ("angled", 24, 24, 3, 3, 0),
        # Edge (20..29): 3x 1x1, 4x 1x2, 3x 1x3
        ("edge", 8, 8, 1, 1, 0), ("edge", 8, 8, 1, 1, 1), ("edge", 8, 8, 1, 1, 2),
        ("edge", 8, 16, 1, 2, 0), ("edge", 8, 16, 1, 2, 1), ("edge", 8, 16, 1, 2, 2), ("edge", 8, 16, 1, 2, 0),
        ("edge", 8, 24, 1, 3, 0), ("edge", 8, 24, 1, 3, 1), ("edge", 8, 24, 1, 3, 2),
    ]
    rupee_tiles: list[bytes] = []
    for mode, pw, ph, tw, th, glint in ring_specs:
        g = _draw_rupee_grid(pw, ph, mode, glint)
        rupee_tiles.extend(_pack_column_major(g, tw, th))
    assert len(rupee_tiles) == 104

    # 2. Special Stage Chaos Rupee (matching obj59.asm exact tile slots = 46 tiles)
    chaos_specs = [
        ("front", 8, 8, 1, 1, 0), ("angled", 8, 8, 1, 1, 1), ("front", 8, 8, 1, 1, 2),
        ("front", 16, 16, 2, 2, 0), ("angled", 16, 16, 2, 2, 1), ("front", 16, 16, 2, 2, 2), ("angled", 16, 16, 2, 2, 0),
        ("front", 24, 24, 3, 3, 0), ("angled", 24, 24, 3, 3, 1), ("front", 24, 24, 3, 3, 2),
    ]
    chaos_tiles: list[bytes] = []
    for mode, pw, ph, tw, th, glint in chaos_specs:
        g = _draw_rupee_grid(pw, ph, mode, glint)
        chaos_tiles.extend(_pack_column_major(g, tw, th))
    assert len(chaos_tiles) == 46

    barba_dir = s2_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtNem_SpecialRupees.nem").write_bytes(compress_nemesis(b"".join(rupee_tiles)))
    (barba_dir / "ArtNem_SpecialChaosRupee.nem").write_bytes(compress_nemesis(b"".join(chaos_tiles)))

    if preview_path is not None:
        g_rupee = _draw_rupee_grid(24, 24, "front", 1)
        g_chaos = _draw_rupee_grid(24, 24, "front", 2)
        pal_green = {0: (24, 20, 36, 255), 10: (252, 252, 252, 255), 11: (72, 252, 72, 255), 12: (0, 180, 0, 255), 13: (0, 108, 0, 255)}
        pal_chaos = {0: (24, 20, 36, 255), 10: (252, 252, 252, 255), 11: (72, 252, 252, 255), 12: (0, 180, 252, 255), 13: (0, 108, 180, 255)}
        canvas = [[(24, 20, 36, 255)] * 64 for _ in range(32)]
        for y in range(24):
            for x in range(24):
                canvas[4 + y][4 + x] = pal_green[g_rupee[y][x]]
                canvas[4 + y][36 + x] = pal_chaos[g_chaos[y][x]]
        _write_png(preview_path, 64, 32, canvas)

    return {"rupee_tiles": len(rupee_tiles), "chaos_rupee_tiles": len(chaos_tiles)}


# 5x7 bold HUD letters for 'BARBA' (40x8, pal line 1) and 'RUPEES' (40x16, pal line 2)
_HUD_BARBA_40X8 = [
    "111111...11111..111111..111111...11111..",
    "1888881.1888881.1888881.1888881.1888881.",
    "1cc11c1.1cc1cc1.1cc11c1.1cc11c1.1cc1cc1.",
    "1rrrr1..1rrrrr1.1rrrr1..1rrrr1..1rrrrr1.",
    "1gg11g1.1gg1gg1.1gg1gg1.1gg11g1.1gg1gg1.",
    "1ddddd1.1dd1dd1.1dd1dd1.1ddddd1.1dd1dd1.",
    "111111..111.111.111.111.111111..111.111.",
    "........................................",
]

_HUD_RUPEES_40X16 = [
    "........................................",
    "11111..11.11.11111..11111.11111..11111..",
    "188881.18.18.188881.18888.18888.1888881.",
    "188181.18.18.188181.1881..1881..1881111.",
    "177171.17.17.177171.1771..1771..1771....",
    "177771.17.17.177771.17771.17771.177771..",
    "166661.16.16.166661.16661.16661..166661.",
    "166161.16.16.16611..1661..1661......161.",
    "155151.15.15.1551...1551..1551..1111551.",
    "155151.15555.1551...15555.15555.1555551.",
    "144141..1441.1441...14444.14444..144441.",
    "111.11...111.1111...11111.11111...11111.",
    "........................................",
    "........................................",
    "........................................",
    "........................................",
]


def compile_special_stage_hud(s2_dir: Path) -> dict[str, int]:
    """Patch ArtNem_SpecialHUD ('SONIC' -> 'BARBA', 'RINGS' -> 'RUPEES')."""
    raw = bytearray(
        decompress_nemesis(
            (s2_dir / "art" / "nemesis" / "Sonic and Miles number text from special stage.nem").read_bytes()
        )
    )

    # Tiles 0..4: BARBA (40x8, row-major 4x1 + 1x1)
    barba_map = {".": 0, "1": 1, "8": 8, "c": 14, "r": 12, "g": 6, "d": 13}
    for t in range(5):
        rows = [[barba_map[_HUD_BARBA_40X8[y][t * 8 + x]] for x in range(8)] for y in range(8)]
        raw[t * 32 : (t + 1) * 32] = _encode_tile(rows)

    # Tiles $A..$11 (4x2 column-major) + $3C..$3D (1x2 column-major): RUPEES (40x16)
    rupee_map = {".": 0, "1": 1, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8}
    slot_indices = [0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x3C, 0x3D]
    for col in range(5):
        for row_tile in range(2):
            tid = slot_indices[col * 2 + row_tile]
            rows = [
                [rupee_map[_HUD_RUPEES_40X16[row_tile * 8 + y][col * 8 + x]] for x in range(8)]
                for y in range(8)
            ]
            raw[tid * 32 : (tid + 1) * 32] = _encode_tile(rows)

    (s2_dir / "barba" / "ArtNem_SpecialHUD.nem").write_bytes(compress_nemesis(bytes(raw)))
    return {"hud_tiles": len(raw) // 32}


# ---------------------------------------------------------------------------
# 5. Special Stage Results (Chaos Rupees + 'BARBA GOT A CHAOS RUPEE' + 'SUPER BARBA')
# ---------------------------------------------------------------------------

def _draw_results_chaos_rupee_16x16(c_hi: int, c_bright: int, c_mid: int, c_dark: int) -> list[list[int]]:
    """Draw a 16x16 Chaos Rupee icon for the Special Stage Results screen."""
    g = [[0] * 16 for _ in range(16)]
    for y in range(1, 15):
        dy = abs(y - 7.5)
        if dy <= 3.5:
            hw = 5.2
        else:
            hw = 5.2 * (1.0 - (dy - 3.5) / 3.5)
        for x in range(1, 15):
            dx = abs(x - 7.5)
            if dx <= hw:
                if dx > hw - 1.1 or y in (1, 14):
                    g[y][x] = c_dark
                elif x < 7 and y < 7:
                    g[y][x] = c_hi
                elif x > 8 or y > 10:
                    g[y][x] = c_dark
                elif abs(x - 7.5) < 2.2 and abs(y - 7.5) < 2.8:
                    g[y][x] = c_bright
                else:
                    g[y][x] = c_mid
    return g


def _build_results_letters_map() -> dict[str, tuple[int, int]]:
    """Compute (vram_tile, width_tiles) for SpecialStage_ResultsLetters = 'ABCDGHILMPRSTUW.' + E,N,O."""
    letters = "ABCDGHILMPRSTUW."
    widths = {"I": 1, "M": 3, "W": 3, ".": 1}
    tile_map: dict[str, tuple[int, int]] = {}
    cur = 2  # ArtTile_VRAM_Start + 2
    for ch in letters:
        w = widths.get(ch, 2)
        h = 1 if ch == "." else 2
        tile_map[ch] = (cur, w)
        cur += w * h
    # E, N, O are pre-loaded from ArtNem_TitleCard / Results at $580, $584, $588
    tile_map["E"] = (0x580, 2)
    tile_map["N"] = (0x584, 2)
    tile_map["O"] = (0x588, 2)
    return tile_map


def _format_results_phrase(label: str, text: str, tile_map: dict[str, tuple[int, int]]) -> str:
    """Build a centered spriteHeader for Obj6F using SpecialStage_ResultsLetters."""
    total_px = 0
    for ch in text:
        if ch == " ":
            total_px += 8
        else:
            total_px += tile_map[ch][1] * 8
    x = -(total_px // 2)
    lines = [f"{label}:\tspriteHeader"]
    for ch in text:
        if ch == " ":
            x += 8
            continue
        tile, tw = tile_map[ch]
        th = 1 if ch == "." else 2
        lines.append(f"\tspritePiece\t{x}, 0, {tw}, {th}, ${tile:X}, 0, 0, 0, 1")
        x += tw * 8
    lines.append(f"{label}_End")
    return "\n".join(lines)


def compile_special_stage_results(s2_dir: Path) -> dict[str, int]:
    """Compile ArtNem_SpecialStageResults.nem (Chaos Rupees) and barba/Map_obj6F.asm."""
    raw = bytearray(
        decompress_nemesis(
            (s2_dir / "art" / "nemesis" / "Special stage results screen art and some emeralds.nem").read_bytes()
        )
    )
    # Replace the 3 2x2 Chaos Emerald icon blocks at tiles 0x14, 0x18, 0x1C with Chaos Rupees
    specs = [
        (0x14, (6, 5, 4, 3)),
        (0x18, (6, 7, 8, 9)),
        (0x1C, (6, 10, 11, 12)),
    ]
    for base, cols in specs:
        g = _draw_results_chaos_rupee_16x16(*cols)
        tiles = _pack_column_major(g, 2, 2)
        for idx, tbytes in enumerate(tiles):
            raw[(base + idx) * 32 : (base + idx + 1) * 32] = tbytes

    barba_dir = s2_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtNem_SpecialStageResults.nem").write_bytes(compress_nemesis(bytes(raw)))

    # Generate barba/Map_obj6F.asm preserving all non-text frames and updating text frames
    orig_map = (s2_dir / "mappings" / "sprite" / "obj6F.asm").read_text(encoding="utf-8")
    tmap = _build_results_letters_map()

    # Map original labels that use SpecialStage_ResultsLetters to updated Barba/Rupee text
    replacements = {
        "Map_obj6F_003A": _format_results_phrase("Map_obj6F_003A", "SPECIAL STAGE", tmap),
        "Map_obj6F_009C": _format_results_phrase("Map_obj6F_009C", "BARBA GOT A", tmap),
        "Map_obj6F_00E6": _format_results_phrase("Map_obj6F_00E6", "BARBA GOT A", tmap),
        "Map_obj6F_0130": _format_results_phrase("Map_obj6F_0130", "BARBA GOT A", tmap),
        "Map_obj6F_017A": _format_results_phrase("Map_obj6F_017A", "CHAOS RUPEE", tmap),
        "Map_obj6F_03F6": _format_results_phrase("Map_obj6F_03F6", "BARBA HAS ALL THE", tmap),
        "Map_obj6F_0468": _format_results_phrase("Map_obj6F_0468", "BARBA HAS ALL THE", tmap),
        "Map_obj6F_04DA": _format_results_phrase("Map_obj6F_04DA", "BARBA HAS ALL THE", tmap),
        "Map_obj6F_054C": _format_results_phrase("Map_obj6F_054C", "CHAOS RUPEES", tmap),
        "Map_obj6F_05B6": _format_results_phrase("Map_obj6F_05B6", "NOW BARBA CAN", tmap),
        "Map_obj6F_0610": _format_results_phrase("Map_obj6F_0610", "CHANGE INTO", tmap),
        "Map_obj6F_0662": _format_results_phrase("Map_obj6F_0662", "SUPER BARBA", tmap),
    }

    import re
    out_text = orig_map
    for label, new_block in replacements.items():
        pattern = re.compile(rf"^{label}:\s*spriteHeader.*?^{label}_End", re.M | re.S)
        out_text, count = pattern.subn(new_block, out_text, count=1)
        if count != 1:
            raise ValueError(f"Could not replace {label} in obj6F.asm")

    (barba_dir / "Map_obj6F.asm").write_text(out_text, encoding="utf-8")
    return {"results_tiles": len(raw) // 32, "updated_phrases": len(replacements)}


# ---------------------------------------------------------------------------
# 6. Top-level compiler
# ---------------------------------------------------------------------------

def compile_barba_special(z2_path: Path, s2_dir: Path, build_dir: Path | None = None) -> dict[str, object]:
    """Compile all Special Stage Barba, Rupee, Chaos Rupee, and Super Barba assets."""
    load_z2_rom(z2_path)  # verify clean z2.nes presence per repo convention
    barba_dir = s2_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)

    # Palettes
    pal_ss = PAL_SS_LINE0 + PAL_SS_LINE1 + PAL_SS_LINE2
    (barba_dir / "Pal_SS.bin").write_bytes(_words_to_bin(pal_ss))
    for i, stage_words in enumerate(PAL_SS_STAGES, start=1):
        (barba_dir / f"Pal_SS{i}.bin").write_bytes(_words_to_bin(stage_words))

    super_words = [w for quad in SUPER_BARBA_FRAMES for w in quad]
    (barba_dir / "Pal_SuperBarba.bin").write_bytes(_words_to_bin(super_words))

    barba_preview = (build_dir / "special-barba-preview.png") if build_dir else None
    rupee_preview = (build_dir / "special-rupees-preview.png") if build_dir else None

    ss_barba_info = compile_special_stage_barba(s2_dir, barba_preview)
    ss_rupees_info = compile_special_stage_rupees_and_chaos_rupee(s2_dir, rupee_preview)
    ss_hud_info = compile_special_stage_hud(s2_dir)
    ss_results_info = compile_special_stage_results(s2_dir)

    return {
        "ss_barba": ss_barba_info,
        "ss_rupees": ss_rupees_info,
        "ss_hud": ss_hud_info,
        "ss_results": ss_results_info,
        "super_barba_pal_bytes": len(super_words) * 2,
    }
