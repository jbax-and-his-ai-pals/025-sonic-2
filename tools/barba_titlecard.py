"""Generate Sonic 2 title card art with 'BARBA THE DRAGON' replacing 'SONIC THE HEDGEHOG'."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from sonic_codecs import compress_nemesis, decompress_nemesis

STH_TILE_START = 0x30  # $5B0 relative to ArtTile_ArtNem_TitleCard ($580)
STH_TILE_COUNT = 36    # $5B0..$5D3 (four 4x2 pieces + one 2x2 piece = 18x2 tiles)
EXPECTED_TITLECARD_TILES = 94

# Exact 5px-tall glyphs matching Sonic 2's title card subtitle font (index 1 = black).
# T, H, E, D, G, O, N are extracted/verified directly from ArtNem_TitleCard;
# B, A, R match the same 5px height, 2px vertical stems, and 1px horizontal strokes.
GLYPHS: dict[str, list[str]] = {
    "B": [
        "#######.",
        "##....##",
        "#######.",
        "##....##",
        "#######.",
    ],
    "A": [
        "..####..",
        ".##..##.",
        "########",
        "##....##",
        "##....##",
    ],
    "R": [
        "#######.",
        "##....##",
        "#######.",
        "##...##.",
        "##....##",
    ],
    "T": [
        "######",
        "..##..",
        "..##..",
        "..##..",
        "..##..",
    ],
    "H": [
        "##....##",
        "##....##",
        "########",
        "##....##",
        "##....##",
    ],
    "E": [
        "#######",
        "##.....",
        "######.",
        "##.....",
        "#######",
    ],
    "D": [
        "#######.",
        "##....##",
        "##....##",
        "##....##",
        "#######.",
    ],
    "G": [
        ".#######",
        "##......",
        "##..####",
        "##....##",
        ".#######",
    ],
    "O": [
        ".######.",
        "##....##",
        "##....##",
        "##....##",
        ".######.",
    ],
    "N": [
        "##...##",
        "###..##",
        "##.#.##",
        "##..###",
        "##...##",
    ],
}


def _encode_tile(px_rows: list[list[int]]) -> bytes:
    buf = bytearray(32)
    for ty in range(8):
        for tx in range(0, 8, 2):
            buf[ty * 4 + tx // 2] = ((px_rows[ty][tx] & 0xF) << 4) | (px_rows[ty][tx + 1] & 0xF)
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
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _render_subtitle_strip(text: str = "BARBA THE DRAGON") -> list[list[int]]:
    """Render 144x16 palette-index canvas (top 8 rows blank, bottom 8 rows hold 5px text)."""
    strip_w = 144
    strip_h = 16
    canvas = [[0] * strip_w for _ in range(strip_h)]

    letter_gap = 1
    word_gap = 5

    # Compute total rendered width so we can center cleanly inside the 144px sprite.
    words = text.split(" ")
    total_w = 0
    for wi, word in enumerate(words):
        if wi > 0:
            total_w += word_gap
        for ci, ch in enumerate(word):
            if ci > 0:
                total_w += letter_gap
            total_w += len(GLYPHS[ch][0])

    x_cur = (strip_w - total_w) // 2
    y_top = 8  # TC_STH places the 5px text at rows 0..4 of the bottom 8x8 tile row.
    for wi, word in enumerate(words):
        if wi > 0:
            x_cur += word_gap
        for ci, ch in enumerate(word):
            if ci > 0:
                x_cur += letter_gap
            glyph = GLYPHS[ch]
            gw = len(glyph[0])
            for gy, row_str in enumerate(glyph):
                for gx, pix in enumerate(row_str):
                    if pix != ".":
                        canvas[y_top + gy][x_cur + gx] = 1
            x_cur += gw

    return canvas


def _write_titlecard_preview(
    preview_path: Path,
    tc_raw: bytes,
    tc2_raw: bytes,
) -> None:
    """Render a 320x224 preview of the Western Hyrule Zone 1 / Barba the Dragon title card."""
    w, h = 320, 224
    blue = (36, 72, 216, 255)
    red = (252, 0, 0, 255)
    yellow = (252, 216, 0, 255)
    black = (0, 0, 0, 255)
    white = (252, 252, 252, 255)

    img = [[blue] * w for _ in range(h)]
    # Yellow bottom bar (y = 144..223, x >= 112)
    for y in range(144, h):
        for x in range(112, w):
            img[y][x] = yellow
    # Red left panel (x = 0..111) + sawtooth stripes at x = 112..119
    for y in range(h):
        for x in range(112):
            img[y][x] = red

    def blit_tile(tile_bytes: bytes, x0: int, y0: int, pal: dict[int, tuple[int, int, int, int]]) -> None:
        for py in range(8):
            yy = y0 + py
            if not (0 <= yy < h):
                continue
            for px in range(8):
                xx = x0 + px
                if not (0 <= xx < w):
                    continue
                b = tile_bytes[py * 4 + px // 2]
                c = (b >> 4) if (px % 2 == 0) else (b & 0xF)
                if c != 0 and c in pal:
                    img[yy][xx] = pal[c]

    def blit_piece(data: bytes, tile_base: int, x0: int, y0: int, pw: int, ph: int, pal: dict[int, tuple[int, int, int, int]]) -> None:
        t = tile_base
        for cx in range(pw):
            for cy in range(ph):
                blit_tile(data[t * 32 : (t + 1) * 32], x0 + cx * 8, y0 + cy * 8, pal)
                t += 1

    # Red sawtooth stripes at x = 112 (spriteScreenPositionXCentered(-48))
    stripe_pal = {1: black, 12: red}
    for sy in (-0x70, -0x50, -0x30, -0x10, 0x10, 0x30, 0x50):
        blit_piece(tc_raw, 0x54, 112, 112 + sy, 1, 4, stripe_pal)

    # Letter palette (1=black shadow, 6/7/8=white/light shading)
    letter_pal = {1: black, 6: white, 7: (216, 216, 216, 255), 8: (180, 180, 180, 255)}
    # TitleCardLetters_EHZ -> "WESTERN HYRULE"
    tc_ehz = [
        (-0x67, 3, tc2_raw, 0x4C),  # W
        (-0x50, 2, tc_raw, 0x00),   # E
        (-0x40, 2, tc2_raw, 0x3C),  # S
        (-0x30, 2, tc2_raw, 0x40),  # T
        (-0x20, 2, tc_raw, 0x00),   # E
        (-0x10, 2, tc2_raw, 0x38),  # R
        (0x00, 2, tc_raw, 0x04),    # N
        (0x20, 2, tc2_raw, 0x18),   # H
        (0x30, 2, tc2_raw, 0x56),   # Y
        (0x40, 2, tc2_raw, 0x38),   # R
        (0x50, 2, tc2_raw, 0x44),   # U
        (0x60, 2, tc2_raw, 0x26),   # L
        (0x70, 2, tc_raw, 0x00),    # E
    ]
    for dx, pw, src, tid in tc_ehz:
        blit_piece(src, tid, 160 + dx, 56, pw, 2, letter_pal)

    # "ZONE" at (160+40, 80)
    for dx, tid in ((1, 0x0C), (0x10, 0x08), (0x20, 0x04), (0x30, 0x00)):
        blit_piece(tc_raw, tid, 200 + dx, 80, 2, 2, letter_pal)

    # "1" at (160+104, 80)
    num_pal = {1: black, 12: yellow, 13: (216, 180, 0, 255)}
    blit_piece(tc_raw, 0x10, 264, 80, 2, 4, num_pal)

    # "BARBA THE DRAGON" at (160+72, 160)
    sub_pal = {1: black}
    for dx, pw, tid in ((-0x48, 4, 0x30), (-0x28, 4, 0x38), (-0x08, 4, 0x40), (0x18, 4, 0x48), (0x38, 2, 0x50)):
        blit_piece(tc_raw, tid, 232 + dx, 160, pw, 2, sub_pal)

    _write_png(preview_path, w, h, img)


def compile_barba_titlecard(s2disasm_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Generate ArtNem_TitleCard.nem with 'BARBA THE DRAGON' in the TC_STH slots."""
    orig_raw = decompress_nemesis((s2disasm_dir / "art" / "nemesis" / "Title card.nem").read_bytes())
    orig_tiles = len(orig_raw) // 32
    if orig_tiles != EXPECTED_TITLECARD_TILES:
        raise ValueError(f"Expected {EXPECTED_TITLECARD_TILES} tiles in Title card.nem, got {orig_tiles}")

    strip = _render_subtitle_strip("BARBA THE DRAGON")
    out_raw = bytearray(orig_raw)

    # Column-major 2-tile-tall packing across 18 columns (36 tiles at 0x30..0x53)
    for col in range(18):
        for ty in range(2):
            tile_idx = STH_TILE_START + col * 2 + ty
            px_rows = [strip[ty * 8 + py][col * 8 : (col + 1) * 8] for py in range(8)]
            out_raw[tile_idx * 32 : (tile_idx + 1) * 32] = _encode_tile(px_rows)

    nem_bytes = compress_nemesis(bytes(out_raw))
    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtNem_TitleCard.nem").write_bytes(nem_bytes)

    if preview_path is not None:
        tc2_raw = decompress_nemesis(
            (s2disasm_dir / "art" / "nemesis" / "Font using large broken letters.nem").read_bytes()
        )
        _write_titlecard_preview(preview_path, bytes(out_raw), tc2_raw)

    return {
        "titlecard_tiles": orig_tiles,
        "art_titlecard_nem_bytes": len(nem_bytes),
    }
