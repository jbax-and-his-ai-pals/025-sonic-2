"""Verify Kosinski and Nemesis round-trip codecs and Grass Encounter assets."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from grass_encounter import (  # noqa: E402
    TREE_AND_BUSH_CLEAR_BLOCKS,
    Z2_SKY_BGR,
)
from sonic_codecs import (  # noqa: E402
    compress_enigma,
    compress_kosinski,
    compress_nemesis,
    decompress_enigma,
    decompress_kosinski,
    decompress_nemesis,
)


class SonicCodecTests(unittest.TestCase):
    def test_enigma_round_trip(self) -> None:
        orig = (ROOT / "s2disasm" / "mappings" / "misc" / "SEGA mappings.eni").read_bytes()
        raw = decompress_enigma(orig)
        self.assertEqual(len(raw), 40 * 28 * 2)
        self.assertEqual(decompress_enigma(compress_enigma(raw)), raw)

    def test_sega_nemesis_round_trip(self) -> None:
        orig = (ROOT / "s2disasm" / "art" / "nemesis" / "SEGA.nem").read_bytes()
        raw = decompress_nemesis(orig)
        self.assertEqual(len(raw), 127 * 32)
        self.assertEqual(decompress_nemesis(compress_nemesis(raw)), raw)

    def test_ehz_kosinski_round_trip(self) -> None:
        orig = (ROOT / "s2disasm" / "art" / "kosinski" / "EHZ_HTZ.kos").read_bytes()
        raw = decompress_kosinski(orig)
        self.assertEqual(decompress_kosinski(compress_kosinski(raw)), raw)

    def test_generated_grass_and_badnik_streams(self) -> None:
        barba_dir = ROOT / "s2disasm" / "barba"
        grass_kos = (barba_dir / "GrassEncounter.kos").read_bytes()
        grass_raw = decompress_kosinski(grass_kos)
        self.assertEqual(len(grass_raw), 914 * 32)

        for fname, expected_tiles in (
            ("ArtNem_Ache.nem", 22),
            ("ArtNem_Bot.nem", 21),
            ("ArtNem_Moblin.nem", 26),
            ("ArtNem_BarbaLife.nem", 12),
            ("ArtNem_GrassSpikes.nem", 8),
        ):
            raw = decompress_nemesis((barba_dir / fname).read_bytes())
            self.assertEqual(len(raw), expected_tiles * 32, fname)

        pulse = (barba_dir / "GrassPulseBall.bin").read_bytes()
        self.assertEqual(len(pulse), 256)
        self.assertEqual(pulse[:64], pulse[64:128])
        self.assertEqual(pulse[:64], pulse[128:192])
        self.assertEqual(pulse[:64], pulse[192:256])
        self.assertEqual(pulse[:64], grass_raw[0x158 * 32 : 0x15A * 32])

    def test_grass_trees_removed_clouds_and_goriyas_grounded(self) -> None:
        barba_dir = ROOT / "s2disasm" / "barba"
        pal = struct.unpack(">48H", (barba_dir / "Pal_Grass.bin").read_bytes())
        for idx in (0, 16, 32):
            self.assertEqual(pal[idx], Z2_SKY_BGR)

        bm16 = decompress_kosinski((barba_dir / "GrassBlocks16.kos").read_bytes())
        bm128 = decompress_kosinski((barba_dir / "GrassChunks128.kos").read_bytes())
        num_blocks = len(bm16) // 8
        self.assertLessEqual(num_blocks, 0x2F1)

        for bid in TREE_AND_BUSH_CLEAR_BLOCKS:
            self.assertEqual(bm16[bid * 8 : (bid + 1) * 8], bytes(8), f"Tree/bush block {bid} not cleared")

        # Underground solid block 269 must preserve high-priority bit so retracting spikes hide behind it
        w269 = struct.unpack_from(">4H", bm16, 269 * 8)
        self.assertTrue(all((w >> 15) == 1 for w in w269), f"Block 269 missing high priority: {w269}")

        # Non-solid cave wall block 210 keeps recessed Checkers tiles (0x158/0x159), not FG earth
        w210 = [w & 0x7FF for w in struct.unpack_from(">4H", bm16, 210 * 8)]
        self.assertEqual(w210, [0x158, 0x158, 0x159, 0x159])

        for cid in range(0xF8, 0x100):
            cdata = bm128[cid * 128 : (cid + 1) * 128]
            for i in range(64):
                bid = struct.unpack_from(">H", cdata, i * 2)[0] & 0x3FF
                self.assertLess(bid, num_blocks, f"BG chunk {cid:#x} references invalid block {bid}")

        for act in (1, 2):
            orig = (ROOT / "s2disasm" / "level" / "objects" / f"EHZ_{act}.bin").read_bytes()
            mod = (barba_dir / f"Objects_Grass_{act}.bin").read_bytes()
            self.assertEqual(len(orig), len(mod))
            goriya_count = 0
            for off in range(0, len(orig) - 6, 6):
                ox, oy, oid, _ = struct.unpack_from(">HHBB", orig, off)
                mx, my, mid, _ = struct.unpack_from(">HHBB", mod, off)
                if ox == 0xFFFF:
                    break
                self.assertEqual(oid, mid)
                if oid == 0x9D:
                    goriya_count += 1
                    self.assertGreater(my & 0xFFF, oy & 0xFFF, f"Act {act} Goriya at x={mx} not grounded")
            self.assertGreater(goriya_count, 0)


if __name__ == "__main__":
    unittest.main()
