"""Build playable Sonic 2 Barba ROM via s2disasm from local z2.nes."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from barba_art import compile_barba_sprites, write_preview_sheet
from barba_endoflevel import compile_barba_results_text, compile_barba_signpost
from barba_intro import compile_barba_intro, compile_barba_intro_runner
from barba_loot import compile_barba_loot
from barba_rupees import compile_barba_rupees
from barba_special import compile_barba_special
from barba_title import compile_barba_title
from barba_titlecard import compile_barba_titlecard
from barba_zones import compile_barba_zones
from death_mountain import compile_death_mountain
from eastern_hyrule import compile_eastern_hyrule
from grass_encounter import compile_grass_encounter
from great_palace import compile_great_palace
from link_bosses import compile_link_bosses
from maze_island import compile_maze_island
from nabooru_town import compile_nabooru_town
from ocean_crossing import compile_ocean_crossing
from parapa_desert import compile_parapa_desert
from parapa_palace import compile_parapa_palace
from studio_compile import compile_studio_overrides
from three_eye_rock import compile_three_eye_rock
from valley_of_death import compile_valley_of_death
from z2_music import compile_z2_music

ROOT = Path(__file__).resolve().parents[1]
S2DISASM_DIR = ROOT / "s2disasm"
S2_BARBA_DIR = S2DISASM_DIR / "barba"


def _run_s2disasm_build() -> Path:
    lua_exe = S2DISASM_DIR / "build_tools" / "lua" / "lua.exe"
    if not lua_exe.is_file():
        raise FileNotFoundError(f"Missing s2disasm Lua runner: {lua_exe}")
    proc = subprocess.run(
        [str(lua_exe), "build.lua"],
        cwd=S2DISASM_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"s2disasm build failed (exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    built = S2DISASM_DIR / "s2built.bin"
    if not built.is_file():
        raise FileNotFoundError(f"s2disasm did not produce {built}")
    return built


def build(root: Path = ROOT) -> Path:
    z2_path = root / "roms" / "z2.nes"
    if not z2_path.is_file():
        raise FileNotFoundError(f"Missing clean Zelda II ROM: {z2_path}")

    art_unc, map_unc, map_runc, previews = compile_barba_sprites(z2_path)
    if len(art_unc) > 0x20000:
        raise ValueError(f"ArtUnc_Barba exceeds single 128 KiB DMA bank ({len(art_unc)} bytes)")

    barba_dir = root / "s2disasm" / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtUnc_Barba.bin").write_bytes(art_unc)
    (barba_dir / "MapUnc_Barba.bin").write_bytes(map_unc)
    (barba_dir / "MapRUnc_Barba.bin").write_bytes(map_runc)

    compile_grass_encounter(z2_path, root / "s2disasm", root / "build" / "grass-preview.png")
    zones_info = compile_barba_zones(root / "s2disasm")
    parapa_info = compile_parapa_palace(z2_path, root / "s2disasm", root / "build" / "parapa-preview.png")
    eastern_info = compile_eastern_hyrule(z2_path, root / "s2disasm", root / "build" / "eastern-preview.png")
    nabooru_info = compile_nabooru_town(z2_path, root / "s2disasm", root / "build" / "nabooru-preview.png")
    death_mountain_info = compile_death_mountain(z2_path, root / "s2disasm", root / "build" / "death-mountain-preview.png")
    maze_island_info = compile_maze_island(z2_path, root / "s2disasm", root / "build" / "maze-island-preview.png")
    parapa_desert_info = compile_parapa_desert(z2_path, root / "s2disasm", root / "build" / "parapa-desert-preview.png")
    three_eye_info = compile_three_eye_rock(z2_path, root / "s2disasm", root / "build" / "three-eye-preview.png")
    ocean_info = compile_ocean_crossing(z2_path, root / "s2disasm", root / "build" / "ocean-preview.png")
    valley_info = compile_valley_of_death(z2_path, root / "s2disasm", root / "build" / "valley-preview.png")
    great_palace_info = compile_great_palace(z2_path, root / "s2disasm", root / "build" / "great-palace-preview.png")
    intro_info = compile_barba_intro(
        root / "s2disasm",
        root / "build" / "intro_candidates",
        visual_choice="2",
        audio_choice="1",
    )
    intro_runner_info = compile_barba_intro_runner(
        z2_path,
        root / "s2disasm",
        root / "build" / "intro_candidates" / "barba_intro_runner.png",
    )
    intro_info.update(intro_runner_info)
    title_info = compile_barba_title(
        root / "s2disasm",
        root / "build" / "title-preview.png",
    )
    titlecard_info = compile_barba_titlecard(
        root / "s2disasm",
        root / "build" / "titlecard-preview.png",
    )
    results_text_info = compile_barba_results_text(
        root / "s2disasm",
        root / "build" / "eol-preview.png",
    )
    signpost_info = compile_barba_signpost(
        root / "s2disasm",
        root / "build" / "signpost-preview.png",
    )
    link_bosses_info = compile_link_bosses(
        z2_path,
        root / "s2disasm",
        root / "build" / "link-bosses-preview.png",
    )
    rupees_info = compile_barba_rupees(
        root / "s2disasm",
        root / "build" / "rupees-preview.png",
    )
    special_info = compile_barba_special(
        z2_path,
        root / "s2disasm",
        root / "build",
    )
    loot_info = compile_barba_loot(
        z2_path,
        root / "s2disasm",
        root / "build" / "loot-preview.png",
    )
    studio_info = compile_studio_overrides(root)
    music_info = compile_z2_music(
        z2_path,
        root / "s2disasm",
        root / "build" / "music",
        write_rom_asm=True,
        render_wavs=False,
    )

    built_bin = _run_s2disasm_build()
    out_bytes = built_bin.read_bytes()

    build_dir = root / "build"
    play_dir = root / "play"
    build_dir.mkdir(parents=True, exist_ok=True)
    play_dir.mkdir(parents=True, exist_ok=True)

    out_rom = build_dir / "sonic2-barba.gen"
    play_rom = play_dir / "sonic2-barba.gen"
    shutil.copyfile(built_bin, out_rom)
    shutil.copyfile(built_bin, play_rom)

    sheet_path = build_dir / "barba-sheet.png"
    write_preview_sheet(previews, sheet_path)

    report = {
        "pipeline": "s2disasm",
        "source_z2_sha256": hashlib.sha256(z2_path.read_bytes()).hexdigest(),
        "output_sha256": hashlib.sha256(out_bytes).hexdigest(),
        "output_size": len(out_bytes),
        "header_checksum": f"0x{int.from_bytes(out_bytes[0x18E:0x190], 'big'):04X}",
        "art_bytes": len(art_unc),
        "art_tiles": len(art_unc) // 32,
        "map_bytes": len(map_unc),
        "dplc_bytes": len(map_runc),
        "intro": intro_info,
        "title": title_info,
        "titlecard": titlecard_info,
        "rupees": rupees_info,
        "special": special_info,
        "loot": loot_info,
        "results_text": results_text_info,
        "signpost": signpost_info,
        "link_bosses": link_bosses_info,
        "zones": zones_info,
        "parapa_palace": parapa_info,
        "eastern_hyrule": eastern_info,
        "nabooru_town": nabooru_info,
        "death_mountain": death_mountain_info,
        "maze_island": maze_island_info,
        "parapa_desert": parapa_desert_info,
        "three_eye_rock": three_eye_info,
        "ocean_crossing": ocean_info,
        "valley_of_death": valley_info,
        "great_palace": great_palace_info,
        "music": music_info,
    }
    (build_dir / "build-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return out_rom


if __name__ == "__main__":
    rom_path = build()
    print(f"Built {rom_path}")
