# Sonic 2 — Barba Edition

A Sega Genesis / Mega Drive ROM hack built via `s2disasm` that brings Barba (from *Zelda II*) and Hyrule-themed zones, bosses, loot, and title cards into *Sonic the Hedgehog 2*, alongside a local World Editor.

## Requirements

- Python 3
- Clean base ROMs placed in `roms/` (`roms/z2.nes`, `roms/sonic2.gen`, `roms/barba.nes`; `roms/` is gitignored)
- BlastEm (run `powershell -File tools/bootstrap.ps1` to download into `.tools/blastem/`, or have `blastem` on `PATH`)

## Build, Play & Edit

Build `play/sonic2-barba.gen`:

```bash
python tools/build.py
```

Play in BlastEm (auto-builds if missing and syncs `play/states/`):

```cmd
play\Play Barba Sonic 2.cmd
```

Launch the local World Editor (`tools/editor_server.py`):

```cmd
play\Launch World Editor.cmd
```

## Tests

```bash
python -m unittest discover -s tests -v
```

## Layout

| Folder | Contents |
| --- | --- |
| `tools/` | Python ROM builder (`build.py`), zone/boss/sprite compilers, and `editor_server.py` |
| `s2disasm/` | Sonic 2 disassembly and Lua build toolchain |
| `play/` | Built ROM (`sonic2-barba.gen`), BlastEm launcher, World Editor launcher, and save states |
| `tests/` | Build and codec unit tests |
| `roms/` | Base ROMs (gitignored) |
| `build/` | Intermediate build output |
