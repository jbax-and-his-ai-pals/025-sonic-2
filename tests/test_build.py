"""Verify s2disasm-built Sonic 2 Barba ROM header, checksum, DMA alignment, and DPLCs."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from build import build  # noqa: E402


def compute_genesis_checksum(rom: bytes) -> int:
    words = struct.unpack(f">{(len(rom) - 0x200) // 2}H", rom[0x200:])
    return sum(words) & 0xFFFF


class Sonic2BarbaRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path = build(ROOT)
        cls.rom = cls.rom_path.read_bytes()
        cls.art_bin = (ROOT / "s2disasm" / "barba" / "ArtUnc_Barba.bin").read_bytes()
        cls.map_bin = (ROOT / "s2disasm" / "barba" / "MapUnc_Barba.bin").read_bytes()
        cls.dplc_bin = (ROOT / "s2disasm" / "barba" / "MapRUnc_Barba.bin").read_bytes()

    def test_header_and_checksum(self) -> None:
        self.assertEqual(len(self.rom), 0x200000)
        rom_end = struct.unpack(">I", self.rom[0x1A4:0x1A8])[0]
        self.assertEqual(rom_end, len(self.rom) - 1)
        stored = struct.unpack(">H", self.rom[0x18E:0x190])[0]
        self.assertEqual(stored, compute_genesis_checksum(self.rom))

    def test_barba_dma_bank_alignment(self) -> None:
        art_addr = self.rom.find(self.art_bin)
        self.assertGreaterEqual(art_addr, 0x100000)
        self.assertEqual(art_addr % 0x20000, 0, "ArtUnc_Barba must start on a 128 KiB DMA bank boundary")
        self.assertLessEqual(
            (art_addr % 0x20000) + len(self.art_bin),
            0x20000,
            "ArtUnc_Barba must not cross a 128 KiB VDP DMA bank boundary",
        )

    def test_all_214_frames_dplc_and_mappings(self) -> None:
        art_addr = self.rom.find(self.art_bin)
        map_addr = self.rom.find(self.map_bin)
        dplc_addr = self.rom.find(self.dplc_bin)
        self.assertGreater(map_addr, 0)
        self.assertGreater(dplc_addr, 0)
        self.assertGreater(art_addr, 0)

        max_art_tiles = len(self.art_bin) // 32
        for fid in range(214):
            moff = struct.unpack(">H", self.rom[map_addr + fid * 2 : map_addr + fid * 2 + 2])[0]
            doff = struct.unpack(">H", self.rom[dplc_addr + fid * 2 : dplc_addr + fid * 2 + 2])[0]
            mcnt = struct.unpack(">H", self.rom[map_addr + moff : map_addr + moff + 2])[0]
            dcnt = struct.unpack(">H", self.rom[dplc_addr + doff : dplc_addr + doff + 2])[0]

            if fid == 0:
                self.assertEqual(mcnt, 0)
                self.assertEqual(dcnt, 0)
                continue

            self.assertGreater(mcnt, 0, f"Frame {fid:#x} has 0 mapping pieces")
            self.assertGreater(dcnt, 0, f"Frame {fid:#x} has 0 DPLC entries")

            loaded_tiles = 0
            for j in range(dcnt):
                w = struct.unpack(
                    ">H",
                    self.rom[dplc_addr + doff + 2 + j * 2 : dplc_addr + doff + 4 + j * 2],
                )[0]
                cnt = ((w >> 12) & 0xF) + 1
                tid = w & 0xFFF
                self.assertLessEqual(tid + cnt, max_art_tiles, f"Frame {fid:#x} DPLC tile out of range")
                loaded_tiles += cnt

            self.assertLessEqual(loaded_tiles, 32, f"Frame {fid:#x} loads {loaded_tiles} tiles (>32)")

            for j in range(mcnt):
                y_off, sz, w1, w2, x_off = struct.unpack(
                    ">bBHHh",
                    self.rom[map_addr + moff + 2 + j * 8 : map_addr + moff + 10 + j * 8],
                )
                pw = ((sz >> 2) & 3) + 1
                ph = (sz & 3) + 1
                tbase = w1 & 0x7FF
                self.assertLessEqual(
                    tbase + pw * ph,
                    loaded_tiles,
                    f"Frame {fid:#x} piece {j} reads beyond {loaded_tiles} DPLC tiles",
                )
                self.assertEqual(w2 & 0x7FF, tbase >> 1)

    def test_grass_level_assets_embedded(self) -> None:
        barba_dir = ROOT / "s2disasm" / "barba"
        for fname in (
            "Pal_Grass.bin",
            "GrassEncounter.kos",
            "GrassBlocks16.kos",
            "GrassChunks128.kos",
            "Objects_Grass_1.bin",
            "Objects_Grass_2.bin",
        ):
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")

    def test_barba_intro_assets_embedded(self) -> None:
        from sonic_codecs import decompress_enigma, decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        nem = (barba_dir / "ArtNem_BarbaIntro.nem").read_bytes()
        eni = (barba_dir / "MapEng_BarbaIntro.eni").read_bytes()
        pcm = (ROOT / "s2disasm" / "sound" / "PCM" / "generated" / "BARBA.pcm").read_bytes()

        self.assertGreater(self.rom.find(nem), 0, "ArtNem_BarbaIntro.nem not embedded in built ROM")
        self.assertGreater(self.rom.find(eni), 0, "MapEng_BarbaIntro.eni not embedded in built ROM")
        self.assertGreater(self.rom.find(pcm), 0, "BARBA.pcm not embedded in built ROM")

        raw_tiles = decompress_nemesis(nem)
        self.assertLessEqual(len(raw_tiles) // 32, 127)
        self.assertEqual(len(decompress_enigma(eni)), 40 * 28 * 2)
        self.assertLessEqual(len(pcm), 0x6174)

        runner_art = (barba_dir / "ArtUnc_BarbaIntroSprite.bin").read_bytes()
        runner_map = (barba_dir / "MapUnc_BarbaIntroSprite.bin").read_bytes()
        art_addr = self.rom.find(runner_art)
        map_addr = self.rom.find(runner_map)
        self.assertGreater(art_addr, 0, "ArtUnc_BarbaIntroSprite.bin not embedded in built ROM")
        self.assertGreater(map_addr, 0, "MapUnc_BarbaIntroSprite.bin not embedded in built ROM")
        self.assertEqual(
            art_addr // 0x20000,
            (art_addr + len(runner_art) - 1) // 0x20000,
            "ArtUnc_BarbaIntroSprite must not cross a 128 KiB VDP DMA bank boundary",
        )
        max_tiles = len(runner_art) // 32
        for fid in range(4):
            off = struct.unpack(">H", runner_map[fid * 2 : fid * 2 + 2])[0]
            mcnt = struct.unpack(">H", runner_map[off : off + 2])[0]
            self.assertGreater(mcnt, 0)
            for j in range(mcnt):
                _, sz, w1, w2, _ = struct.unpack(">bBHHh", runner_map[off + 2 + j * 8 : off + 10 + j * 8])
                pw = ((sz >> 2) & 3) + 1
                ph = (sz & 3) + 1
                tbase = w1 & 0x7FF
                self.assertLessEqual(tbase + pw * ph, max_tiles)
                self.assertEqual(w2 & 0x7FF, tbase >> 1)

    def test_barba_title_assets_embedded(self) -> None:
        from sonic_codecs import decompress_enigma, decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        title_nem = (barba_dir / "ArtNem_Title.nem").read_bytes()
        logo_eni = (barba_dir / "MapEng_TitleLogo.eni").read_bytes()
        sprites_nem = (barba_dir / "ArtNem_TitleSprites.nem").read_bytes()
        pal_bin = (barba_dir / "Pal_TitleBarba.bin").read_bytes()

        self.assertGreater(self.rom.find(title_nem), 0, "ArtNem_Title.nem not embedded in built ROM")
        self.assertGreater(self.rom.find(logo_eni), 0, "MapEng_TitleLogo.eni not embedded in built ROM")
        self.assertGreater(self.rom.find(sprites_nem), 0, "ArtNem_TitleSprites.nem not embedded in built ROM")
        self.assertGreater(self.rom.find(pal_bin), 0, "Pal_TitleBarba.bin not embedded in built ROM")

        self.assertLessEqual(len(decompress_nemesis(title_nem)) // 32, 0x150)
        self.assertLessEqual(len(decompress_nemesis(sprites_nem)) // 32, 0x2A2)
        self.assertEqual(len(decompress_enigma(logo_eni)), 40 * 28 * 2)
        self.assertEqual(len(pal_bin), 32)

    def test_barba_titlecard_assets_embedded(self) -> None:
        from sonic_codecs import decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        titlecard_nem = (barba_dir / "ArtNem_TitleCard.nem").read_bytes()
        self.assertGreater(self.rom.find(titlecard_nem), 0, "ArtNem_TitleCard.nem not embedded in built ROM")
        self.assertEqual(len(decompress_nemesis(titlecard_nem)) // 32, 94)

        # Verify TitleCardLetters_EHZ ("WESTERN HYRULE") and TC_EHZ mappings are compiled into the ROM
        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('titleLetters\t"WESTERN HYRULE"', s2_asm)
        self.assertNotIn("GRASS ENCOUNTER", s2_asm)

    def test_tails_removed_from_single_player(self) -> None:
        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('TextOptScr_BarbaAlone:\t\tmenutxt\t"  BARBA ALONE  "', s2_asm)
        self.assertIn("dc.l (1-1)<<24|(Player_option&$FFFFFF)", s2_asm)
        self.assertIn("move.w\t#1,(Player_mode).w\t; force Barba alone (no Tails sidekick)", s2_asm)
        self.assertNotIn("move.b\t#ObjID_ContinueChars,(Sidekick+id).w", s2_asm)
        self.assertIn("cmpi.w\t#$180,(MainCharacter+x_pos).w", s2_asm)

        # Level_SetPlayerMode assembled machine code:
        # tst.w ($FFD8).w ; bne.s +8 ; move.w #1,($FF70).w ; rts ; move.w #0,($FF70).w ; rts
        expected_set_player_mode = bytes.fromhex("4A78FFD8660831FC0001FF704E7531FC0000FF704E75")
        self.assertGreater(
            self.rom.find(expected_set_player_mode),
            0,
            "Level_SetPlayerMode machine code not found in built ROM",
        )

        # Options menu "  BARBA ALONE  " encoded menutxt bytes (length-1 = 0x0E)
        barba_alone_bytes = bytes.fromhex("0E00001F1E2F1F1E001E292C2B220000")
        self.assertGreater(
            self.rom.find(barba_alone_bytes),
            0,
            "BARBA ALONE menu text not found in built ROM",
        )

    def test_end_of_level_results_and_signpost_assets(self) -> None:
        from sonic_codecs import decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        results_nem = (barba_dir / "ArtNem_ResultsText.nem").read_bytes()
        signpost_nem = (barba_dir / "ArtNem_Signpost.nem").read_bytes()
        signpost_unc = (barba_dir / "ArtUnc_Signpost.bin").read_bytes()

        self.assertGreater(self.rom.find(results_nem), 0, "ArtNem_ResultsText.nem not embedded in built ROM")
        self.assertGreater(self.rom.find(signpost_nem), 0, "ArtNem_Signpost.nem not embedded in built ROM")
        self.assertGreater(self.rom.find(signpost_unc), 0, "ArtUnc_Signpost.bin not embedded in built ROM")

        res_raw = decompress_nemesis(results_nem)
        self.assertEqual(len(res_raw) // 32, 68)
        tc2_raw = decompress_nemesis(
            (ROOT / "s2disasm" / "art" / "nemesis" / "Font using large broken letters.nem").read_bytes()
        )
        self.assertEqual(res_raw[22 * 32 : 26 * 32], tc2_raw[4 * 32 : 8 * 32])

        sign_raw = decompress_nemesis(signpost_nem)
        self.assertEqual(sign_raw, signpost_unc)
        self.assertEqual(len(sign_raw) // 32, 73)

        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('EOL_Sonic:\tspriteHeader\t; BARBA GOT', s2_asm)
        self.assertIn('byte_1959B:\tdc.b\t$01, $02, $03, $04, $05, $00, $03, $04, $05, $FF', s2_asm)
        self.assertIn('include "barba/Map_obj0D_a.asm"', s2_asm)
        self.assertIn('include "barba/Map_obj0D_b.asm"', s2_asm)
        self.assertIn('include "barba/DPLC_obj0D.asm"', s2_asm)

    def test_link_boss_assets_embedded_and_sized(self) -> None:
        from sonic_codecs import decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        expected_tiles = {
            "ArtNem_EggpodEHZ.nem": 0x60,
            "ArtNem_Eggpod.nem": 0x60,
            "ArtNem_HTZBoss.nem": 0x6B,
            "ArtNem_OOZBoss.nem": 0xB5,
            "ArtNem_RobotnikUpper.nem": 0x18,
            "ArtNem_RobotnikRunning.nem": 0x4C,
            "ArtNem_RobotnikLower.nem": 0x1C,
        }
        for fname, tile_count in expected_tiles.items():
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")
            raw = decompress_nemesis(blob)
            self.assertEqual(len(raw) // 32, tile_count, f"{fname} tile count mismatch")

        # EHZ Link pilot ($30..$5F) must differ from standard Eggpod Link (Pal 3 green vs Pal 0 blue)
        ehz_raw = decompress_nemesis((barba_dir / "ArtNem_EggpodEHZ.nem").read_bytes())
        std_raw = decompress_nemesis((barba_dir / "ArtNem_Eggpod.nem").read_bytes())
        self.assertEqual(ehz_raw[: 0x28 * 32], std_raw[: 0x28 * 32])
        self.assertNotEqual(ehz_raw[0x30 * 32 :], std_raw[0x30 * 32 :])

        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('include "barba/Map_obj56_c.asm"', s2_asm)
        self.assertIn('include "barba/Map_objC6_a.asm"', s2_asm)
        self.assertIn("plreq ArtTile_ArtNem_Eggpod_1, ArtNem_EggpodEHZ", s2_asm)

    def test_zelda2_zone_roster_titlecards_and_levsel(self) -> None:
        from sonic_codecs import decompress_enigma

        barba_dir = ROOT / "s2disasm" / "barba"
        levsel_eni = (barba_dir / "MapEng_LevSel.eni").read_bytes()
        self.assertGreater(self.rom.find(levsel_eni), 0, "MapEng_LevSel.eni not embedded in built ROM")
        self.assertEqual(len(decompress_enigma(levsel_eni)), 40 * 28 * 2)

        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('include "barba/Map_TitleCards.asm"', s2_asm)
        for name in (
            "WESTERN HYRULE",
            "PARAPA PALACE",
            "EASTERN HYRULE",
            "NABOORU TOWN",
            "DEATH MOUNTAIN",
            "MAZE ISLAND",
            "PARAPA DESERT",
            "THREE EYE ROCK",
            "OCEAN CROSSING",
            "VALLEY OF DEATH",
            "GREAT PALACE",
        ):
            self.assertIn(f'titleLetters\t"{name}"', s2_asm)

    def test_zones_2_to_11_assets_embedded(self) -> None:
        barba_dir = ROOT / "s2disasm" / "barba"
        for fname in (
            # Zone 2: Parapa Palace
            "Pal_Parapa.bin",
            "Pal_ParapaWater.bin",
            "ParapaPalace.kos",
            "ParapaBlocks16.kos",
            "ParapaChunks128.kos",
            "ParapaAnimBack.bin",
            "ArtNem_Tektite.nem",
            "ArtNem_Octorok.nem",
            # Zone 3: Eastern Hyrule
            "Pal_EasternHyrule.bin",
            "Pal_EasternHyruleWater.bin",
            "Pal_EasternHyruleWaterCycle.bin",
            "EasternHyrule.kos",
            "EasternBlocks16.kos",
            "EasternChunks128.kos",
            "ArtNem_BagoBago.nem",
            "ArtNem_Acheman.nem",
            "ArtNem_Stalfos.nem",
            # Zone 4: Nabooru Town
            "Pal_Nabooru.bin",
            "Pal_NabooruBoss.bin",
            "NabooruTown.kos",
            "NabooruBlocks16.kos",
            "NabooruChunks128.kos",
            "ArtNem_NabooruRoundBumper.nem",
            "ArtNem_NabooruHexBumper.nem",
            "ArtNem_NabooruMiniBumper.nem",
            "ArtNem_IronKnuckle.nem",
            # Zone 5: Death Mountain
            "Pal_DeathMountain.bin",
            "DeathMountainLava.bin",
            "DeathMountain.kos",
            "DeathMountainBlocks16.kos",
            "DeathMountainChunks128.kos",
            "ArtNem_DeathBubble.nem",
            "ArtNem_DeathTektite.nem",
            "ArtNem_DeathHydra.nem",
            # Zone 6: Maze Island
            "Pal_MazeIsland.bin",
            "Pal_MazeIslandBoss.bin",
            "MazeIsland.kos",
            "MazeIslandBlocks16.kos",
            "MazeIslandChunks128.kos",
            "ArtNem_MazeBubble.nem",
            "ArtNem_MazeSerpent.nem",
            # Zone 7: Parapa Desert
            "Pal_ParapaDesert.bin",
            "Pal_ParapaDesertBoss.bin",
            "ParapaDesert.kos",
            "ParapaDesertBlocks16.kos",
            "ParapaDesertChunks128.kos",
            "ArtNem_DesertOctorok.nem",
            "ArtNem_DesertAche.nem",
            # Zone 8: Three Eye Rock
            "Pal_ThreeEyeRock.bin",
            "ThreeEyeRock.kos",
            "ThreeEyeBlocks16.kos",
            "ThreeEyeChunks128.kos",
            "ArtNem_ThreeEyeKnuckle.nem",
            "ArtNem_ThreeEyeFokka.nem",
            "ArtNem_ThreeEyeBubble.nem",
            # Zone 9: Ocean Crossing
            "Pal_OceanCrossing.bin",
            "OceanCrossing.kos",
            "OceanCrossingBlocks16.kos",
            "OceanCrossingChunks128.kos",
            "ArtNem_LinkRaft.nem",
            "ArtNem_RaftWake.nem",
            "ArtNem_SeaOctorok.nem",
            "ArtNem_SkyTektite.nem",
            "ArtNem_WingedMoa.nem",
            # Zone 10: Valley of Death
            "Pal_ValleyOfDeath.bin",
            "ValleyOfDeath.kos",
            "ValleyBlocks16.kos",
            "ValleyChunks128.kos",
            "ArtNem_ValleyWizzrobe.nem",
            # Zone 11: Great Palace
            "Pal_GreatPalace.bin",
            "GreatPalace.kos",
            "GreatPalaceBlocks16.kos",
            "GreatPalaceChunks128.kos",
            "ArtNem_Thunderbird.nem",
            "ArtNem_DarkLink.nem",
            "ArtNem_GreatPalaceWindow.nem",
        ):
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")

    def test_barba_rupees_assets_embedded(self) -> None:
        from sonic_codecs import decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        for fname, expected_tiles in (
            ("ArtNem_Ring.nem", 14),
            ("ArtNem_HUD.nem", 24),
            ("ArtNem_Powerups.nem", 60),
        ):
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")
            self.assertEqual(len(decompress_nemesis(blob)), expected_tiles * 32)

    def test_special_stage_barba_chaos_rupee_and_super_barba(self) -> None:
        from sonic_codecs import decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        for fname, expected_tiles in (
            ("ArtNem_SpecialBarbaAndTails.nem", 851),
            ("ArtNem_SpecialRupees.nem", 104),
            ("ArtNem_SpecialChaosRupee.nem", 46),
            ("ArtNem_SpecialHUD.nem", 62),
            ("ArtNem_SpecialStageResults.nem", 72),
        ):
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")
            self.assertEqual(len(decompress_nemesis(blob)), expected_tiles * 32)

        for fname in (
            "Pal_SS.bin",
            "Pal_SS1.bin",
            "Pal_SS2.bin",
            "Pal_SS3.bin",
            "Pal_SS4.bin",
            "Pal_SS5.bin",
            "Pal_SS6.bin",
            "Pal_SS7.bin",
            "Pal_SuperBarba.bin",
        ):
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")

        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('titleLetters\t"ABCDGHILMPRSTUW."', s2_asm)
        self.assertIn('specialText "RUPEES"', s2_asm)
        self.assertIn('include "barba/Map_obj09.asm"', s2_asm)
        self.assertIn('include "barba/DPLC_obj09_sonic.asm"', s2_asm)
        self.assertIn('include "barba/Map_obj6F.asm"', s2_asm)
        self.assertIn('lea\t(Normal_palette+$18).w,a1', s2_asm)
        self.assertIn('BINCLUDE\t"barba/Pal_SuperBarba.bin"', s2_asm)

    def test_zelda2_loot_and_palace_vault_embedded(self) -> None:
        from sonic_codecs import decompress_nemesis

        barba_dir = ROOT / "s2disasm" / "barba"
        for fname, expected_tiles in (
            ("ArtNem_Z2PBag.nem", 16),
            ("ArtNem_Z2BlueJar.nem", 16),
            ("ArtNem_Z2RedJar.nem", 16),
            ("ArtNem_Z2Fairy.nem", 16),
            ("ArtNem_Z2Doll.nem", 16),
            ("ArtNem_Z2Key.nem", 16),
            ("ArtNem_PalaceVault.nem", 49),
        ):
            blob = (barba_dir / fname).read_bytes()
            self.assertGreater(self.rom.find(blob), 0, f"{fname} not embedded in built ROM")
            self.assertEqual(len(decompress_nemesis(blob)), expected_tiles * 32)

        s2_asm = (ROOT / "s2disasm" / "s2.asm").read_text(encoding="utf-8", errors="ignore")
        self.assertIn('ArtNem_Capsule:\t\t\tBINCLUDE\t"barba/ArtNem_PalaceVault.nem"', s2_asm)
        self.assertIn('ArtNem_Flicky:\t\t\tBINCLUDE\t"barba/ArtNem_Z2Fairy.nem"', s2_asm)
        self.assertIn('ArtNem_Squirrel:\t\tBINCLUDE\t"barba/ArtNem_Z2PBag.nem"', s2_asm)


if __name__ == "__main__":
    unittest.main()
