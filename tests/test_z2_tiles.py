"""Verify Zelda II encounter 16x16 metatiles, exact Mesen 2C02G NES colors, and studio API."""
from __future__ import annotations

import base64
import http.client
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from barba_art import _decode_nes_tile  # noqa: E402
from editor_server import StudioHandler  # noqa: E402
from z2_tiles import MESEN_2C02_PAL_RGB, read_z2_encounters  # noqa: E402


class Z2EncounterTilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = read_z2_encounters(ROOT)

    def test_encounters_available_and_palettes_exact(self) -> None:
        self.assertTrue(self.data["available"])
        self.assertEqual(len(self.data["nes_palette_rgb"]), 64)

        by_id = {e["id"]: e for e in self.data["encounters"]}
        self.assertIn("forest", by_id)
        self.assertIn("grass", by_id)

        forest = by_id["forest"]
        self.assertEqual(forest["bank"], 3)
        self.assertEqual(forest["palettes"][1], [0x0F, 0x17, 0x07, 0x08])
        self.assertEqual(forest["palettes"][2], [0x0F, 0x29, 0x19, 0x09])
        self.assertEqual(forest["palettes"][3], [0x0F, 0x30, 0x10, 0x00])

        grass = by_id["grass"]
        self.assertEqual(grass["bank"], 3)
        self.assertEqual(grass["palettes"][1], [0x21, 0x30, 0x00, 0x0F])
        self.assertEqual(grass["palettes"][2], [0x21, 0x29, 0x19, 0x09])
        self.assertEqual(grass["palettes"][3], [0x21, 0x30, 0x10, 0x00])

    def test_forest_and_grass_metatiles_render_exact_mesen_colors(self) -> None:
        bank3_raw = base64.b64decode(self.data["chr_bank3_b64"])
        self.assertEqual(len(bank3_raw), 4096)
        tiles = [_decode_nes_tile(bank3_raw[i * 16 : (i + 1) * 16]) for i in range(256)]
        nes_rgb = self.data["nes_palette_rgb"]
        by_id = {e["id"]: e for e in self.data["encounters"]}

        def render_rgb_set(enc: dict, mt_name: str) -> set[tuple[int, int, int]]:
            mt = next(m for m in enc["metatiles"] if m["name"] == mt_name)
            subpal = enc["palettes"][mt["pal"]]
            cols: set[tuple[int, int, int]] = set()
            for tid in mt["tiles"]:
                for row in tiles[tid]:
                    for v in row:
                        cols.add(tuple(nes_rgb[subpal[v]]))
            return cols

        # Forest Canopy: exact Mesen greens + black
        self.assertEqual(
            render_rgb_set(by_id["forest"], "Forest Canopy"),
            {(0, 0, 0), (136, 216, 0), (56, 135, 0), (11, 72, 0)},
        )
        # Tree Trunk: exact Mesen browns + dark olive
        self.assertEqual(
            render_rgb_set(by_id["forest"], "Tree Trunk"),
            {(153, 78, 0), (86, 29, 0), (51, 53, 0)},
        )
        # Dark Hedge: exact dark green + black
        self.assertEqual(
            render_rgb_set(by_id["forest"], "Dark Hedge"),
            {(0, 0, 0), (11, 72, 0)},
        )
        # Grass Ground: exact Mesen grass greens
        self.assertEqual(
            render_rgb_set(by_id["grass"], "Grass Ground"),
            {(136, 216, 0), (56, 135, 0), (11, 72, 0)},
        )
        # Cloud Left + Mid: sky + white + light grey
        self.assertEqual(
            render_rgb_set(by_id["grass"], "Cloud Left + Mid"),
            {(100, 176, 255), (255, 254, 255), (173, 173, 173)},
        )

    def test_row_major_tile_order(self) -> None:
        by_id = {e["id"]: e for e in self.data["encounters"]}
        forest_canopy = next(m for m in by_id["forest"]["metatiles"] if m["name"] == "Forest Canopy")
        # Row-major [TL, TR, BL, BR]
        self.assertEqual(forest_canopy["tiles"], [0x50, 0x52, 0x51, 0x53])
        grass_ground = next(m for m in by_id["grass"]["metatiles"] if m["name"] == "Grass Ground")
        self.assertEqual(grass_ground["tiles"], [0x36, 0x37, 0x36, 0x37])

    def test_http_api_encounters(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), StudioHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/api/z2/encounters")
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            payload = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(payload["available"])
            self.assertGreaterEqual(len(payload["encounters"]), 2)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
