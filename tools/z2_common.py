"""Shared Zelda II -> Sonic 2 tile, BG chunk, sprite, and preview helpers."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from barba_art import (
    GENESIS_PAL0_RGB,
    P_BLACK,
    P_TRANS,
    Z2_CHR_OFFSET,
    _decode_nes_tile,
)
from sonic_codecs import decompress_kosinski


def z2_tile(z2: bytes, bank4k: int, tid: int) -> list[list[int]]:
    """Decode one 8x8 2bpp NES tile (values 0..3) from z2.nes."""
    off = Z2_CHR_OFFSET + bank4k * 4096 + tid * 16
    return _decode_nes_tile(z2[off : off + 16])


def z2_pair(z2: bytes, bank4k: int, tid: int) -> list[list[int]]:
    """Decode an 8x16 NES 8x16 sprite tile pair (tid + tid+1)."""
    return z2_tile(z2, bank4k, tid) + z2_tile(z2, bank4k, tid + 1)


def z2_sprite_2x1(z2: bytes, bank4k: int, tid_left: int, tid_right: int, *, flip_h: bool = False) -> list[list[int]]:
    """Compose a 16x16 NES metasprite from two 8x16 tile pairs."""
    l = z2_pair(z2, bank4k, tid_left)
    r = z2_pair(z2, bank4k, tid_right)
    grid = [a + b for a, b in zip(l, r)]
    return [row[::-1] for row in grid] if flip_h else grid


def encode_8x8_tile(grid8: list[list[int]]) -> bytes:
    """Encode an 8x8 palette-index grid (0..15) into a 32-byte 4bpp Genesis tile."""
    buf = bytearray(32)
    for py in range(8):
        for px in range(0, 8, 2):
            buf[py * 4 + px // 2] = ((grid8[py][px] & 0xF) << 4) | (grid8[py][px + 1] & 0xF)
    return bytes(buf)


def decode_4bpp_tile(td: bytes) -> list[list[int]]:
    """Decode a 32-byte 4bpp Genesis tile into an 8x8 grid."""
    return [
        [(td[y * 4 + x // 2] >> 4) if x % 2 == 0 else (td[y * 4 + x // 2] & 0xF) for x in range(8)]
        for y in range(8)
    ]


def grid_to_col_tiles(grid: list[list[int]]) -> list[bytes]:
    """Encode an (8*W)x(8*H) grid into column-major 32-byte 4bpp Genesis tiles."""
    h, w = len(grid), len(grid[0])
    assert w % 8 == 0 and h % 8 == 0
    tiles: list[bytes] = []
    for tx in range(w // 8):
        for ty in range(h // 8):
            sub = [grid[ty * 8 + py][tx * 8 : tx * 8 + 8] for py in range(8)]
            tiles.append(encode_8x8_tile(sub))
    return tiles


def tile_hflip(grid8: list[list[int]]) -> list[list[int]]:
    return [row[::-1] for row in grid8]


def tile_vflip(grid8: list[list[int]]) -> list[list[int]]:
    return grid8[::-1]


def resize_nearest(grid: list[list[int]], new_w: int, new_h: int) -> list[list[int]]:
    old_h, old_w = len(grid), len(grid[0])
    return [
        [
            grid[min(old_h - 1, (y * old_h) // new_h)][min(old_w - 1, (x * old_w) // new_w)]
            for x in range(new_w)
        ]
        for y in range(new_h)
    ]


def outline_and_map(
    nes_grid: list[list[int]],
    cmap: dict[int, int],
    *,
    shade_map: dict[int, int] | None = None,
) -> list[list[int]]:
    """Map 2-bit NES grid (0..3) to Genesis palette indices and add a crisp 1px black outline."""
    h, w = len(nes_grid), len(nes_grid[0])
    out = [[P_TRANS] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            v = nes_grid[y][x]
            if v == 0:
                if any(
                    0 <= nx < w and 0 <= ny < h and nes_grid[ny][nx] != 0
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    out[y][x] = P_BLACK
            else:
                c = cmap[v]
                if shade_map and v in shade_map and y + 1 < h and nes_grid[y + 1][x] == 0:
                    c = shade_map[v]
                out[y][x] = c
    return out


def pad_canvas(
    grid: list[list[int]],
    target_w: int,
    target_h: int,
    anchor: str = "center",
) -> list[list[int]]:
    h, w = len(grid), len(grid[0])
    out = [[P_TRANS] * target_w for _ in range(target_h)]
    ox = (target_w - w) // 2
    oy = (target_h - h) if anchor == "bottom" else (target_h - h) // 2
    for y in range(h):
        for x in range(w):
            if 0 <= oy + y < target_h and 0 <= ox + x < target_w:
                out[oy + y][ox + x] = grid[y][x]
    return out


def blit_nes_tile(
    canvas: list[list[tuple[int, int]]],
    ox: int,
    oy: int,
    nes_tile: list[list[int]],
    cmap: dict[int, tuple[int, int]],
    *,
    hflip: bool = False,
    vflip: bool = False,
    wrap_x: bool = True,
) -> None:
    """Blit an 8x8 NES tile onto a (pal_line, color_idx) canvas; col 0 skipped unless mapped non-0."""
    h, w = len(canvas), len(canvas[0])
    for y in range(8):
        yy = oy + y
        if not (0 <= yy < h):
            continue
        sy = 7 - y if vflip else y
        for x in range(8):
            xx = (ox + x) % w if wrap_x else (ox + x)
            if not (0 <= xx < w):
                continue
            sx = 7 - x if hflip else x
            val = cmap.get(nes_tile[sy][sx])
            if val is not None and val[1] != 0:
                canvas[yy][xx] = val


def map_nes_tile_4bpp(nes_tile: list[list[int]], cmap: dict[int, int]) -> bytes:
    """Directly map a 2bpp NES 8x8 tile (0..3) into a 4bpp Genesis tile."""
    return encode_8x8_tile([[cmap[nes_tile[y][x]] for x in range(8)] for y in range(8)])


def is_opaque_tile(td: bytes) -> bool:
    """Return True if a 4bpp 8x8 tile contains no transparent (0) pixels."""
    for b in td:
        if (b >> 4) == 0 or (b & 0xF) == 0:
            return False
    return True


def pack_bg_canvas_to_chunks(
    canvas: list[list[tuple[int, int]]],
    raw_tiles: bytearray,
    bm16: bytearray,
    bm128: bytearray,
    chunk_grid: dict[tuple[int, int], int],
    tile_pool: list[int],
    block_pool: list[int],
    *,
    high_pri: bool = False,
) -> tuple[int, int]:
    """Pack a BG pixel canvas into BG chunks using deduplicated tiles & 16x16 blocks.

    Returns (tiles_used, blocks_used).
    """
    zero_tile = bytes(32)
    for tid in tile_pool:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = zero_tile

    tile_lookup: dict[tuple[bytes, int], tuple[int, int, int]] = {
        (zero_tile, pl): (0, 0, 0) for pl in (0, 1, 2, 3)
    }
    tile_idx = 0
    block_cache: dict[bytes, int] = {}
    block_idx = 0
    pri_bit = 0x8000 if high_pri else 0

    def get_or_alloc_tile(grid8: list[list[int]], pal_line: int) -> tuple[int, int, int]:
        nonlocal tile_idx
        enc = encode_8x8_tile(grid8)
        hit = tile_lookup.get((enc, pal_line))
        if hit is not None:
            return hit
        if tile_idx >= len(tile_pool):
            raise ValueError(f"BG tile pool exhausted ({len(tile_pool)} slots)")
        tid = tile_pool[tile_idx]
        tile_idx += 1
        raw_tiles[tid * 32 : (tid + 1) * 32] = enc
        for hf in (0, 1):
            for vf in (0, 1):
                g = tile_hflip(grid8) if hf else grid8
                g = tile_vflip(g) if vf else g
                tile_lookup.setdefault((encode_8x8_tile(g), pal_line), (tid, hf, vf))
        return tid, 0, 0

    for (chunk_row, chunk_col), cid in chunk_grid.items():
        cdata = bytearray(128)
        for by in range(8):
            for bx in range(8):
                px_x = chunk_col * 128 + bx * 16
                px_y = chunk_row * 128 + by * 16
                twords: list[int] = []
                for ty in range(2):
                    for tx in range(2):
                        sub = [
                            canvas[px_y + ty * 8 + py][px_x + tx * 8 : px_x + tx * 8 + 8]
                            for py in range(8)
                        ]
                        pls = {pl for row in sub for pl, col in row if col != 0}
                        pl = min(pls) if pls else 1
                        grid8 = [[col for _, col in row] for row in sub]
                        tid, hf, vf = get_or_alloc_tile(grid8, pl)
                        twords.append(pri_bit | (pl << 13) | (vf << 12) | (hf << 11) | (tid & 0x7FF))
                bbytes = struct.pack(">4H", *twords)
                if bbytes == bytes(8):
                    bid = 0
                elif bbytes in block_cache:
                    bid = block_cache[bbytes]
                else:
                    if block_idx >= len(block_pool):
                        raise ValueError(f"BG block pool exhausted ({len(block_pool)} slots)")
                    bid = block_pool[block_idx]
                    block_idx += 1
                    bm16[bid * 8 : (bid + 1) * 8] = bbytes
                    block_cache[bbytes] = bid
                struct.pack_into(">H", cdata, (by * 8 + bx) * 2, bid)
        bm128[cid * 128 : (cid + 1) * 128] = cdata

    return tile_idx, block_idx


def _bgr9_to_rgba(pw: int) -> tuple[int, int, int, int]:
    r = ((pw & 0xE) >> 1) * 36
    g = (((pw >> 4) & 0xE) >> 1) * 36
    b = (((pw >> 8) & 0xE) >> 1) * 36
    return (r, g, b, 255)


def write_zone_preview(
    out_path: Path,
    pal_bytes: bytes,
    bg_canvas: list[list[tuple[int, int]]],
    sprites: list[list[list[int]]],
    *,
    bg_crop_h: int = 192,
) -> None:
    """Render a compact PNG preview: palette swatches + BG panorama strip + enemy sprites."""
    words = struct.unpack(f">{len(pal_bytes) // 2}H", pal_bytes)
    pals: dict[int, list[tuple[int, int, int, int]]] = {0: [GENESIS_PAL0_RGB[i] for i in range(16)]}
    for pl in range(1, 4):
        pals[pl] = [_bgr9_to_rgba(w) for w in words[(pl - 1) * 16 : pl * 16]]

    sky_col = pals[1][0]
    bg_w = min(384, len(bg_canvas[0]))
    bg_h = min(bg_crop_h, len(bg_canvas))
    w = bg_w
    h = 22 + bg_h + 44
    img = [[(20, 22, 28, 255) for _ in range(w)] for _ in range(h)]

    # Top palette bar (Lines 1..3)
    for idx, pw in enumerate(words):
        line, col = divmod(idx, 16)
        rgba = _bgr9_to_rgba(pw)
        for dy in range(4):
            for dx in range(8):
                img[3 + line * 5 + dy][4 + col * 9 + dx] = rgba

    # BG panorama crop
    for y in range(bg_h):
        for x in range(bg_w):
            pl, col = bg_canvas[y][x]
            img[22 + y][x] = sky_col if col == 0 else pals[pl][col]

    # Enemy sprites along bottom strip
    ox = 8
    oy = 22 + bg_h + 4
    for grid in sprites:
        for y, row in enumerate(grid):
            for x, val in enumerate(row):
                if val != 0 and oy + y < h and ox + x < w:
                    img[oy + y][ox + x] = GENESIS_PAL0_RGB[val]
        ox += len(grid[0]) + 12

    scale = 2
    raw = bytearray()
    for y in range(h):
        row_b = bytearray([0])
        for rgba in img[y]:
            row_b.extend(rgba * scale)
        for _ in range(scale):
            raw.extend(row_b)

    def chunk(tag: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + tag + d + struct.pack(">I", zlib.crc32(tag + d) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w * scale, h * scale, 8, 6, 0, 0, 0)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    )


def analyze_level_pools(
    art_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    layout_paths: list[Path],
    *,
    supp_art: tuple[Path, int] | None = None,
    supp_bm16: tuple[Path, int] | None = None,
    max_tiles: int | None = None,
    min_free_blocks: int = 0,
) -> tuple[bytearray, bytearray, bytearray, set[int], set[int], list[int], list[int]]:
    """Decompress Sonic 2 level assets, merge optional patches, and compute FG-free BG pools."""
    raw_tiles = bytearray(decompress_kosinski(art_kos_path.read_bytes()))
    if supp_art is not None:
        s_path, start_tile = supp_art
        s_bytes = decompress_kosinski(s_path.read_bytes())
        off = start_tile * 32
        if off + len(s_bytes) > len(raw_tiles):
            raw_tiles.extend(b"\x00" * (off + len(s_bytes) - len(raw_tiles)))
        raw_tiles[off : off + len(s_bytes)] = s_bytes
    if max_tiles is not None:
        raw_tiles = raw_tiles[: max_tiles * 32]

    bm16 = bytearray(decompress_kosinski(bm16_path.read_bytes()))
    if supp_bm16 is not None:
        b_path, byte_off = supp_bm16
        b_bytes = decompress_kosinski(b_path.read_bytes())
        if byte_off + len(b_bytes) > len(bm16):
            bm16.extend(b"\x00" * (byte_off + len(b_bytes) - len(bm16)))
        bm16[byte_off : byte_off + len(b_bytes)] = b_bytes

    bm128 = bytearray(decompress_kosinski(bm128_path.read_bytes()))

    fg_chunks: set[int] = set()
    for lp in layout_paths:
        ld = decompress_kosinski(lp.read_bytes())
        for r in range(16):
            fg_chunks.update(ld[r * 256 : r * 256 + 128])

    fg_blocks: set[int] = set()
    for cid in fg_chunks:
        cd = bm128[cid * 128 : (cid + 1) * 128]
        for i in range(64):
            fg_blocks.add(struct.unpack_from(">H", cd, i * 2)[0] & 0x3FF)

    n16 = len(bm16) // 8
    fg_tiles: set[int] = set()
    for bid in fg_blocks:
        if bid < n16:
            for i in range(4):
                fg_tiles.add(struct.unpack_from(">H", bm16, bid * 8 + i * 2)[0] & 0x7FF)

    ntiles = len(raw_tiles) // 32
    tile_pool = sorted(set(range(1, ntiles)) - fg_tiles)
    block_pool = sorted(set(range(1, n16)) - fg_blocks)
    while len(block_pool) < min_free_blocks and (len(bm16) // 8) < 0x300:
        bid = len(bm16) // 8
        bm16.extend(b"\x00" * 8)
        block_pool.append(bid)
    return raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool
