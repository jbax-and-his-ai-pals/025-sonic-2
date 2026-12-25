"""Transform Zelda II (NES) ROM music to Sonic 2 SMPS format and WAV previews.

Runs the authentic Zelda II Bank 6 6502 sound driver straight out of `roms/z2.nes`,
traces all four NES APU channels (Pulse 1, Pulse 2, Triangle, Noise), extracts
authentic YM2612 FM voices and DAC drum samples directly from `s2disasm/sound/`,
and emits:
  1. Valid, Saxman-sized (<= 0x7C0 byte) SMPS `.asm` tracks for `s2disasm/sound/music/`.
  2. Standalone 44.1 kHz stereo `.wav` previews rendered with a 4-operator YM2612
     FM synthesizer + SN76489 square PSG + the real Sonic 2 DAC drum WAV samples.
"""
from __future__ import annotations

import argparse
import hashlib
import math
import re
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
CPU_CLK_NTSC = 1789773.0
NTSC_FPS = 60.0988
MAX_SMPS_SIZE = 0x7C0  # zStack - 0x40 in s2disasm/build.lua

NOTE_NAMES_SMPS = ["C", "Cs", "D", "Eb", "E", "F", "Fs", "G", "Ab", "A", "Bb", "B"]

# Sonic 2 SMPS note range: nC0 ($81) .. nBb7 ($DF)
# Wait: in s2disasm/_smps2asm_inc.asm, nC0 is MIDI 12 (32.7 Hz), so midi - 12 gives octave.
# To keep FM pitches crisp and inside SMPS safe range, clamp to MIDI 24 (C1) .. 96 (C7).
SMPS_MIDI_MIN = 24
SMPS_MIDI_MAX = 96

# ---------------------------------------------------------------------------
# Track definitions: Zelda II Bank 6 (area=$0707, eb=$EB) -> Sonic 2 slots
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TrackSpec:
    slug: str
    title: str
    area: int
    eb: int
    s2_file: str            # Target filename in s2disasm/sound/music/
    s2_label: str           # SMPS label prefix (e.g. EHZ)
    max_frames: int         # Max frames to trace before stopping
    loop_default: bool      # Whether track loops
    # Voice assignments: (source_asm, voice_hex_id)
    lead_voice: Tuple[str, int]
    harm_voice: Tuple[str, int]
    bass_voice: Tuple[str, int]
    sparkle_voice: Tuple[str, int]
    # Volume/transpose tuning (SMPS attenuation: LOWER = LOUDER)
    lead_vol: int = 0x07
    harm_vol: int = 0x0F
    bass_vol: int = 0x18
    sparkle_vol: int = 0x14
    echo_vol: int = 0x1F
    lead_trans: int = 0
    harm_trans: int = 0
    bass_trans: int = 0
    sparkle_oct_up: bool = True
    tick_frames: int = 2    # NTSC frames per SMPS tick (quantization unit)
    use_psg_double: bool = True
    use_echo: bool = True
    hihat_frames: int = 0   # >0 adds crisp Sonic 2 PSG3 hi-hat pulse every N frames
    boss_drum_frames: int = 0  # >0 fills silent NES noise with tasteful Sonic 2 DAC groove


TRACKS: Tuple[TrackSpec, ...] = (
    TrackSpec(
        slug="title",
        title="Title Screen",
        area=0, eb=0x01,
        s2_file="99 - Title Screen.asm",
        s2_label="Title",
        max_frames=1800,
        loop_default=False,
        lead_voice=("8D - SCZ.asm", 0x02),         # Sky Chase heroic brass
        harm_voice=("8B - MCZ.asm", 0x02),         # Mystic Cave lush organ/pad
        bass_voice=("8E - CPZ.asm", 0x04),         # CPZ tight bass
        sparkle_voice=("87 - ARZ.asm", 0x04),      # Aquatic Ruin crystal bell
        lead_vol=0x07, harm_vol=0x10, bass_vol=0x19, sparkle_vol=0x15, echo_vol=0x20,
        sparkle_oct_up=True,
        tick_frames=3,
        use_psg_double=True,
        use_echo=True,
        hihat_frames=12,
    ),
    TrackSpec(
        slug="overworld",
        title="Overworld (Hyrule)",
        area=0, eb=0x02,
        s2_file="82 - EHZ.asm",
        s2_label="EHZ",
        max_frames=2400,
        loop_default=True,
        lead_voice=("82 - EHZ.asm", 0x03),         # Iconic EHZ bright brass lead
        harm_voice=("82 - EHZ.asm", 0x05),         # EHZ warm synth harmony
        bass_voice=("92 - Special Stage.asm", 0x00),  # Special Stage punchy slap bass
        sparkle_voice=("82 - EHZ.asm", 0x04),      # EHZ marimba/bell sparkle
        lead_vol=0x06, harm_vol=0x0F, bass_vol=0x19, sparkle_vol=0x14, echo_vol=0x1F,
        sparkle_oct_up=True,
        tick_frames=2,
        use_psg_double=True,
        use_echo=True,
        hihat_frames=8,
    ),
    TrackSpec(
        slug="battle",
        title="Battle (Side-View)",
        area=0, eb=0x04,
        s2_file="86 - HTZ.asm",
        s2_label="HTZ",
        max_frames=1800,
        loop_default=True,
        lead_voice=("96 - Super Sonic.asm", 0x00), # Super Sonic electric lead
        harm_voice=("82 - EHZ.asm", 0x04),         # EHZ bright synth stab
        bass_voice=("93 - Boss.asm", 0x00),        # Boss driving FM bass
        sparkle_voice=("96 - Super Sonic.asm", 0x03),  # Super Sonic synth sparkle
        lead_vol=0x06, harm_vol=0x0E, bass_vol=0x18, sparkle_vol=0x14, echo_vol=0x1F,
        sparkle_oct_up=False,
        tick_frames=2,
        use_psg_double=True,
        use_echo=False,
        hihat_frames=6,
    ),
    TrackSpec(
        slug="town",
        title="Town (Nabooru)",
        area=1, eb=0x01,
        s2_file="89 - CNZ.asm",
        s2_label="CNZ",
        max_frames=2400,
        loop_default=True,
        lead_voice=("87 - ARZ.asm", 0x02),         # Aquatic Ruin flute/brass lead
        harm_voice=("8B - MCZ.asm", 0x02),         # Mystic Cave warm organ
        bass_voice=("8E - CPZ.asm", 0x04),         # CPZ tight bass
        sparkle_voice=("87 - ARZ.asm", 0x04),      # ARZ crystal chime
        lead_vol=0x07, harm_vol=0x10, bass_vol=0x1A, sparkle_vol=0x15, echo_vol=0x20,
        sparkle_oct_up=True,
        tick_frames=2,
        use_psg_double=True,
        use_echo=True,
        hihat_frames=10,
    ),
    TrackSpec(
        slug="palace",
        title="Palace (Parapa)",
        area=3, eb=0x02,
        s2_file="8E - CPZ.asm",
        s2_label="CPZ",
        max_frames=2400,
        loop_default=True,
        lead_voice=("8E - CPZ.asm", 0x00),         # Chemical Plant funky brass
        harm_voice=("8E - CPZ.asm", 0x01),         # CPZ lush synth harmony
        bass_voice=("8E - CPZ.asm", 0x04),         # CPZ FM bass
        sparkle_voice=("92 - Special Stage.asm", 0x01),  # Special Stage shimmering bell
        lead_vol=0x06, harm_vol=0x0E, bass_vol=0x18, sparkle_vol=0x13, echo_vol=0x1F,
        sparkle_oct_up=True,
        tick_frames=2,
        use_psg_double=True,
        use_echo=True,
        hihat_frames=8,
    ),
    TrackSpec(
        slug="boss",
        title="Palace Boss",
        area=3, eb=0x08,
        s2_file="93 - Boss.asm",
        s2_label="Boss",
        max_frames=1800,
        loop_default=True,
        lead_voice=("93 - Boss.asm", 0x01),        # Boss aggressive lead
        harm_voice=("93 - Boss.asm", 0x02),        # Boss metallic brass
        bass_voice=("93 - Boss.asm", 0x00),        # Boss tight bass
        sparkle_voice=("96 - Super Sonic.asm", 0x03),  # Super Sonic edge sparkle
        lead_vol=0x06, harm_vol=0x0E, bass_vol=0x17, sparkle_vol=0x13, echo_vol=0x1E,
        sparkle_oct_up=False,
        tick_frames=2,
        use_psg_double=True,
        use_echo=False,
        hihat_frames=6,
        boss_drum_frames=12,
    ),
    TrackSpec(
        slug="great_palace",
        title="Great Palace",
        area=5, eb=0x02,
        s2_file="8A - DEZ.asm",
        s2_label="DEZ",
        max_frames=2400,
        loop_default=True,
        lead_voice=("8B - MCZ.asm", 0x06),         # MCZ bold heroic brass
        harm_voice=("8A - DEZ.asm", 0x02),         # Death Egg dark synth
        bass_voice=("8A - DEZ.asm", 0x00),         # DEZ tight bass
        sparkle_voice=("8A - DEZ.asm", 0x05),      # DEZ crystal bell
        lead_vol=0x06, harm_vol=0x0F, bass_vol=0x19, sparkle_vol=0x14, echo_vol=0x1F,
        sparkle_oct_up=True,
        tick_frames=2,
        use_psg_double=True,
        use_echo=True,
        hihat_frames=8,
    ),
    TrackSpec(
        slug="final_boss",
        title="Final Boss (Thunderbird)",
        area=5, eb=0x40,
        s2_file="94 - Final Boss.asm",
        s2_label="EndBoss",
        max_frames=1800,
        loop_default=True,
        lead_voice=("96 - Super Sonic.asm", 0x00), # Super Sonic climax lead
        harm_voice=("93 - Boss.asm", 0x02),        # Boss brass harmony
        bass_voice=("93 - Boss.asm", 0x00),        # Boss FM bass
        sparkle_voice=("92 - Special Stage.asm", 0x01),  # Bright sparkling chime
        lead_vol=0x06, harm_vol=0x0E, bass_vol=0x17, sparkle_vol=0x13, echo_vol=0x1E,
        sparkle_oct_up=True,
        tick_frames=2,
        use_psg_double=True,
        use_echo=False,
        hihat_frames=6,
        boss_drum_frames=10,
    ),
)


# ---------------------------------------------------------------------------
# Minimal exact 6502 emulator for Zelda II Bank 6 sound driver
# ---------------------------------------------------------------------------
class NES6502:
    def __init__(self, bank6: bytes):
        self.mem = bytearray(0x10000)
        self.mem[0x8000:0xC000] = bank6
        self.a = 0
        self.x = 0
        self.y = 0
        self.sp = 0xFD
        self.p = 0x24
        self.pc = 0
        self.apu = [0] * 0x18
        self.apu_writes: List[Tuple[int, int]] = []

    def _nz(self, v: int) -> int:
        v &= 0xFF
        self.p = (self.p & ~0x82) | (0x80 if v & 0x80 else 0) | (0x02 if v == 0 else 0)
        return v

    def _c(self, cond: bool) -> None:
        self.p = (self.p | 1) if cond else (self.p & ~1)

    def _v(self, cond: bool) -> None:
        self.p = (self.p | 0x40) if cond else (self.p & ~0x40)

    def r(self, addr: int) -> int:
        addr &= 0xFFFF
        if 0x4000 <= addr <= 0x4017:
            return self.apu[addr - 0x4000]
        return self.mem[addr]

    def w(self, addr: int, val: int) -> None:
        addr &= 0xFFFF
        val &= 0xFF
        if 0x4000 <= addr <= 0x4017:
            self.apu[addr - 0x4000] = val
            self.apu_writes.append((addr, val))
        else:
            self.mem[addr] = val

    def r16(self, addr: int) -> int:
        return self.r(addr) | (self.r((addr + 1) & 0xFFFF) << 8)

    def r16zp(self, zp: int) -> int:
        return self.r(zp & 0xFF) | (self.r((zp + 1) & 0xFF) << 8)

    def push(self, v: int) -> None:
        self.mem[0x100 + self.sp] = v & 0xFF
        self.sp = (self.sp - 1) & 0xFF

    def pop(self) -> int:
        self.sp = (self.sp + 1) & 0xFF
        return self.mem[0x100 + self.sp]

    def _adc(self, m: int) -> None:
        c = self.p & 1
        s = self.a + m + c
        self._v(((~(self.a ^ m)) & (self.a ^ s) & 0x80) != 0)
        self._c(s > 0xFF)
        self.a = self._nz(s)

    def _sbc(self, m: int) -> None:
        self._adc(m ^ 0xFF)

    def _cmp(self, reg: int, m: int) -> None:
        d = reg - m
        self._c(d >= 0)
        self._nz(d & 0xFF)

    def _addr(self, mode: str) -> Tuple[int, int]:
        if mode == "#": return self.pc, 1
        if mode == "z": return self.r(self.pc), 1
        if mode == "zx": return (self.r(self.pc) + self.x) & 0xFF, 1
        if mode == "a": return self.r16(self.pc), 2
        if mode == "ax": return (self.r16(self.pc) + self.x) & 0xFFFF, 2
        if mode == "ay": return (self.r16(self.pc) + self.y) & 0xFFFF, 2
        if mode == "ix": return self.r16zp(self.r(self.pc) + self.x), 1
        if mode == "iy": return (self.r16zp(self.r(self.pc)) + self.y) & 0xFFFF, 1
        raise ValueError(mode)

    def call(self, addr: int, max_steps: int = 50000) -> int:
        sentinel = 0xFFFE
        self.push((sentinel >> 8) & 0xFF)
        self.push(sentinel & 0xFF)
        self.pc = addr
        steps = 0
        while self.pc != (sentinel + 1) and steps < max_steps:
            steps += 1
            op = self.r(self.pc)
            self.pc = (self.pc + 1) & 0xFFFF
            if op == 0xEA: pass
            elif op == 0x18: self._c(False)
            elif op == 0x38: self._c(True)
            elif op == 0xD8: self.p &= ~0x08
            elif op == 0xF8: self.p |= 0x08
            elif op == 0x78: self.p |= 0x04
            elif op == 0x58: self.p &= ~0x04
            elif op == 0xB8: self._v(False)
            elif op == 0x48: self.push(self.a)
            elif op == 0x68: self.a = self._nz(self.pop())
            elif op == 0x08: self.push(self.p | 0x30)
            elif op == 0x28: self.p = (self.pop() & ~0x10) | 0x20
            elif op == 0xAA: self.x = self._nz(self.a)
            elif op == 0xA8: self.y = self._nz(self.a)
            elif op == 0x8A: self.a = self._nz(self.x)
            elif op == 0x98: self.a = self._nz(self.y)
            elif op == 0x9A: self.sp = self.x
            elif op == 0xBA: self.x = self._nz(self.sp)
            elif op == 0xE8: self.x = self._nz(self.x + 1)
            elif op == 0xCA: self.x = self._nz(self.x - 1)
            elif op == 0xC8: self.y = self._nz(self.y + 1)
            elif op == 0x88: self.y = self._nz(self.y - 1)
            elif op == 0x0A: self._c(bool(self.a & 0x80)); self.a = self._nz(self.a << 1)
            elif op == 0x4A: self._c(bool(self.a & 1)); self.a = self._nz(self.a >> 1)
            elif op == 0x2A: c = self.p & 1; self._c(bool(self.a & 0x80)); self.a = self._nz((self.a << 1) | c)
            elif op == 0x6A: c = self.p & 1; self._c(bool(self.a & 1)); self.a = self._nz((self.a >> 1) | (c << 7))
            elif op == 0x60:
                lo = self.pop(); hi = self.pop()
                self.pc = ((hi << 8) | lo) + 1
            elif op == 0x20:
                target = self.r16(self.pc)
                ret = (self.pc + 1) & 0xFFFF
                self.push((ret >> 8) & 0xFF); self.push(ret & 0xFF)
                self.pc = target
            elif op == 0x4C:
                self.pc = self.r16(self.pc)
            elif op == 0x6C:
                ptr = self.r16(self.pc)
                lo = self.r(ptr)
                hi = self.r((ptr & 0xFF00) | ((ptr + 1) & 0xFF))
                self.pc = (hi << 8) | lo
            elif op in (0x10, 0x30, 0x50, 0x70, 0x90, 0xB0, 0xD0, 0xF0):
                rel = self.r(self.pc); self.pc = (self.pc + 1) & 0xFFFF
                if rel >= 128: rel -= 256
                take = {
                    0x10: not (self.p & 0x80), 0x30: bool(self.p & 0x80),
                    0x50: not (self.p & 0x40), 0x70: bool(self.p & 0x40),
                    0x90: not (self.p & 0x01), 0xB0: bool(self.p & 0x01),
                    0xD0: not (self.p & 0x02), 0xF0: bool(self.p & 0x02),
                }[op]
                if take:
                    self.pc = (self.pc + rel) & 0xFFFF
            elif op == 0xA9: self.a = self._nz(self.r(self.pc)); self.pc += 1
            elif op == 0xA5: self.a = self._nz(self.r(self.r(self.pc))); self.pc += 1
            elif op == 0xB5: self.a = self._nz(self.r((self.r(self.pc) + self.x) & 0xFF)); self.pc += 1
            elif op == 0xAD: self.a = self._nz(self.r(self.r16(self.pc))); self.pc += 2
            elif op == 0xBD: self.a = self._nz(self.r(self.r16(self.pc) + self.x)); self.pc += 2
            elif op == 0xB9: self.a = self._nz(self.r(self.r16(self.pc) + self.y)); self.pc += 2
            elif op == 0xA1: self.a = self._nz(self.r(self.r16zp(self.r(self.pc) + self.x))); self.pc += 1
            elif op == 0xB1: self.a = self._nz(self.r(self.r16zp(self.r(self.pc)) + self.y)); self.pc += 1
            elif op == 0xA2: self.x = self._nz(self.r(self.pc)); self.pc += 1
            elif op == 0xA6: self.x = self._nz(self.r(self.r(self.pc))); self.pc += 1
            elif op == 0xB6: self.x = self._nz(self.r((self.r(self.pc) + self.y) & 0xFF)); self.pc += 1
            elif op == 0xAE: self.x = self._nz(self.r(self.r16(self.pc))); self.pc += 2
            elif op == 0xBE: self.x = self._nz(self.r(self.r16(self.pc) + self.y)); self.pc += 2
            elif op == 0xA0: self.y = self._nz(self.r(self.pc)); self.pc += 1
            elif op == 0xA4: self.y = self._nz(self.r(self.r(self.pc))); self.pc += 1
            elif op == 0xB4: self.y = self._nz(self.r((self.r(self.pc) + self.x) & 0xFF)); self.pc += 1
            elif op == 0xAC: self.y = self._nz(self.r(self.r16(self.pc))); self.pc += 2
            elif op == 0xBC: self.y = self._nz(self.r(self.r16(self.pc) + self.x)); self.pc += 2
            elif op == 0x85: self.w(self.r(self.pc), self.a); self.pc += 1
            elif op == 0x95: self.w((self.r(self.pc) + self.x) & 0xFF, self.a); self.pc += 1
            elif op == 0x8D: self.w(self.r16(self.pc), self.a); self.pc += 2
            elif op == 0x9D: self.w(self.r16(self.pc) + self.x, self.a); self.pc += 2
            elif op == 0x99: self.w(self.r16(self.pc) + self.y, self.a); self.pc += 2
            elif op == 0x81: self.w(self.r16zp(self.r(self.pc) + self.x), self.a); self.pc += 1
            elif op == 0x91: self.w(self.r16zp(self.r(self.pc)) + self.y, self.a); self.pc += 1
            elif op == 0x86: self.w(self.r(self.pc), self.x); self.pc += 1
            elif op == 0x96: self.w((self.r(self.pc) + self.y) & 0xFF, self.x); self.pc += 1
            elif op == 0x8E: self.w(self.r16(self.pc), self.x); self.pc += 2
            elif op == 0x84: self.w(self.r(self.pc), self.y); self.pc += 1
            elif op == 0x94: self.w((self.r(self.pc) + self.x) & 0xFF, self.y); self.pc += 1
            elif op == 0x8C: self.w(self.r16(self.pc), self.y); self.pc += 2
            elif op in (0x69,0x65,0x75,0x6D,0x7D,0x79,0x61,0x71):
                a, sz = self._addr({0x69:"#",0x65:"z",0x75:"zx",0x6D:"a",0x7D:"ax",0x79:"ay",0x61:"ix",0x71:"iy"}[op])
                self._adc(self.r(a)); self.pc += sz
            elif op in (0xE9,0xE5,0xF5,0xED,0xFD,0xF9,0xE1,0xF1):
                a, sz = self._addr({0xE9:"#",0xE5:"z",0xF5:"zx",0xED:"a",0xFD:"ax",0xF9:"ay",0xE1:"ix",0xF1:"iy"}[op])
                self._sbc(self.r(a)); self.pc += sz
            elif op in (0x29,0x25,0x35,0x2D,0x3D,0x39,0x21,0x31):
                a, sz = self._addr({0x29:"#",0x25:"z",0x35:"zx",0x2D:"a",0x3D:"ax",0x39:"ay",0x21:"ix",0x31:"iy"}[op])
                self.a = self._nz(self.a & self.r(a)); self.pc += sz
            elif op in (0x09,0x05,0x15,0x0D,0x1D,0x19,0x01,0x11):
                a, sz = self._addr({0x09:"#",0x05:"z",0x15:"zx",0x0D:"a",0x1D:"ax",0x19:"ay",0x01:"ix",0x11:"iy"}[op])
                self.a = self._nz(self.a | self.r(a)); self.pc += sz
            elif op in (0x49,0x45,0x55,0x4D,0x5D,0x59,0x41,0x51):
                a, sz = self._addr({0x49:"#",0x45:"z",0x55:"zx",0x4D:"a",0x5D:"ax",0x59:"ay",0x41:"ix",0x51:"iy"}[op])
                self.a = self._nz(self.a ^ self.r(a)); self.pc += sz
            elif op in (0xC9,0xC5,0xD5,0xCD,0xDD,0xD9,0xC1,0xD1):
                a, sz = self._addr({0xC9:"#",0xC5:"z",0xD5:"zx",0xCD:"a",0xDD:"ax",0xD9:"ay",0xC1:"ix",0xD1:"iy"}[op])
                self._cmp(self.a, self.r(a)); self.pc += sz
            elif op in (0xE0,0xE4,0xEC):
                a, sz = self._addr({0xE0:"#",0xE4:"z",0xEC:"a"}[op])
                self._cmp(self.x, self.r(a)); self.pc += sz
            elif op in (0xC0,0xC4,0xCC):
                a, sz = self._addr({0xC0:"#",0xC4:"z",0xCC:"a"}[op])
                self._cmp(self.y, self.r(a)); self.pc += sz
            elif op in (0x24, 0x2C):
                a, sz = self._addr({0x24:"z",0x2C:"a"}[op])
                m = self.r(a)
                self.p = (self.p & ~0xC2) | (m & 0xC0) | (0x02 if (self.a & m) == 0 else 0)
                self.pc += sz
            elif op in (0xE6,0xF6,0xEE,0xFE):
                a, sz = self._addr({0xE6:"z",0xF6:"zx",0xEE:"a",0xFE:"ax"}[op])
                self.w(a, self._nz(self.r(a) + 1)); self.pc += sz
            elif op in (0xC6,0xD6,0xCE,0xDE):
                a, sz = self._addr({0xC6:"z",0xD6:"zx",0xCE:"a",0xDE:"ax"}[op])
                self.w(a, self._nz(self.r(a) - 1)); self.pc += sz
            elif op in (0x06,0x16,0x0E,0x1E):
                a, sz = self._addr({0x06:"z",0x16:"zx",0x0E:"a",0x1E:"ax"}[op])
                v = self.r(a); self._c(bool(v & 0x80)); self.w(a, self._nz(v << 1)); self.pc += sz
            elif op in (0x46,0x56,0x4E,0x5E):
                a, sz = self._addr({0x46:"z",0x56:"zx",0x4E:"a",0x5E:"ax"}[op])
                v = self.r(a); self._c(bool(v & 1)); self.w(a, self._nz(v >> 1)); self.pc += sz
            elif op in (0x26,0x36,0x2E,0x3E):
                a, sz = self._addr({0x26:"z",0x36:"zx",0x2E:"a",0x3E:"ax"}[op])
                v = self.r(a); c = self.p & 1; self._c(bool(v & 0x80)); self.w(a, self._nz((v << 1) | c)); self.pc += sz
            elif op in (0x66,0x76,0x6E,0x7E):
                a, sz = self._addr({0x66:"z",0x76:"zx",0x6E:"a",0x7E:"ax"}[op])
                v = self.r(a); c = self.p & 1; self._c(bool(v & 1)); self.w(a, self._nz((v >> 1) | (c << 7))); self.pc += sz
            else:
                raise RuntimeError(f"Unsupported opcode ${op:02X} at ${(self.pc-1)&0xFFFF:04X}")
        return steps


# ---------------------------------------------------------------------------
# Trace Zelda II song -> frame-by-frame (p1, p2, tri, noise) arrays
# ---------------------------------------------------------------------------
def _timer_to_midi(timer: int, is_triangle: bool = False) -> Optional[int]:
    if timer < 8:
        return None
    div = 32.0 if is_triangle else 16.0
    hz = CPU_CLK_NTSC / (div * (timer + 1))
    if hz < 27.5 or hz > 4186.0:
        return None
    midi = int(round(69.0 + 12.0 * math.log2(hz / 440.0)))
    return midi if 24 <= midi <= 108 else None


def _noise_to_dac(period: int, vol: int, mode: int) -> Optional[str]:
    if vol <= 0:
        return None
    if mode:
        return "dHiTom" if period <= 5 else "dMidTom"
    if period <= 3:
        return "dClap" if vol <= 8 else "dSnare"
    if period <= 6:
        return "dSnare"
    if period <= 10:
        return "dMidTom" if vol <= 9 else "dKick"
    return "dKick"


@dataclass
class TracedSong:
    spec: TrackSpec
    frames: int
    loop_frame: int
    p1: List[Optional[int]]     # MIDI note or None per frame
    p1_vol: List[int]           # 0..15
    p1_atk: List[bool]          # True on note attack frame
    p2: List[Optional[int]]
    p2_vol: List[int]
    p2_atk: List[bool]
    tri: List[Optional[int]]
    tri_atk: List[bool]
    dac: List[Optional[str]]    # Sonic 2 DAC drum name or None on trigger frame


def trace_z2_track(z2_rom: bytes, spec: TrackSpec) -> TracedSong:
    bank6 = z2_rom[16 + 6 * 0x4000 : 16 + 7 * 0x4000]
    emu = NES6502(bank6)
    emu.mem[0x0707] = spec.area
    emu.call(0x8000)
    emu.mem[0xEB] = spec.eb

    p1: List[Optional[int]] = []
    p1_vol: List[int] = []
    p1_atk: List[bool] = []
    p2: List[Optional[int]] = []
    p2_vol: List[int] = []
    p2_atk: List[bool] = []
    tri: List[Optional[int]] = []
    tri_atk: List[bool] = []
    dac: List[Optional[str]] = []

    seen_states: Dict[bytes, int] = {}
    loop_frame = 0
    started = False

    prev_p1: Optional[int] = None
    prev_p2: Optional[int] = None
    prev_tri: Optional[int] = None
    noise_cd = 0

    for f in range(spec.max_frames):
        emu.apu_writes.clear()
        emu.call(0x9000)

        active = emu.mem[0x07FB] != 0
        if active:
            started = True
        elif started:
            # Song ended cleanly (non-looping fanfare / title intro)
            break

        written = {addr: val for addr, val in emu.apu_writes}
        if noise_cd > 0:
            noise_cd -= 1

        # Pulse 1
        vol1 = emu.apu[0] & 0x0F
        if (emu.apu[0] & 0x10) == 0 and vol1 > 0:
            vol1 = min(15, vol1 + 4)  # hardware envelope approx
        t1 = emu.apu[2] | ((emu.apu[3] & 7) << 8)
        m1 = _timer_to_midi(t1, False) if vol1 > 0 and (emu.apu[0x15] & 1) else None
        atk1 = (m1 is not None) and (0x4003 in written or m1 != prev_p1)
        prev_p1 = m1

        # Pulse 2
        vol2 = emu.apu[4] & 0x0F
        if (emu.apu[4] & 0x10) == 0 and vol2 > 0:
            vol2 = min(15, vol2 + 4)
        t2 = emu.apu[6] | ((emu.apu[7] & 7) << 8)
        m2 = _timer_to_midi(t2, False) if vol2 > 0 and (emu.apu[0x15] & 2) else None
        atk2 = (m2 is not None) and (0x4007 in written or m2 != prev_p2)
        prev_p2 = m2

        # Triangle
        tri_lin = emu.apu[8] & 0x7F
        tt = emu.apu[10] | ((emu.apu[11] & 7) << 8)
        mt = _timer_to_midi(tt, True) if tri_lin > 0 and (emu.apu[0x15] & 4) else None
        atkt = (mt is not None) and (0x400B in written or mt != prev_tri)
        prev_tri = mt

        # Noise -> DAC drum hit
        drum: Optional[str] = None
        if 0x400F in written and noise_cd == 0:
            nvol = emu.apu[12] & 0x0F
            nmode = (emu.apu[14] >> 7) & 1
            nper = emu.apu[14] & 0x0F
            drum = _noise_to_dac(nper, nvol, nmode)
            if drum is not None:
                noise_cd = 3  # debounce rapid re-triggers
        # Tasteful Sonic 2 drum flair on tracks where NES noise is silent (e.g. Boss / Final Boss)
        if drum is None and spec.boss_drum_frames > 0 and (f % spec.boss_drum_frames == 0):
            beat = f // spec.boss_drum_frames
            if beat % 4 == 0:
                drum = "dKick"
            elif beat % 4 == 2:
                drum = "dSnare"
            elif beat % 8 == 7:
                drum = "dHiTom"
            elif beat % 8 == 3:
                drum = "dClap"

        p1.append(m1); p1_vol.append(vol1); p1_atk.append(atk1)
        p2.append(m2); p2_vol.append(vol2); p2_atk.append(atk2)
        tri.append(mt); tri_atk.append(atkt)
        dac.append(drum)

        # Detect exact song loop via driver RAM hash after intro settles
        if spec.loop_default and f >= 180 and (m1 is not None or mt is not None):
            sig = hashlib.blake2b(
                bytes(emu.mem[0xE0:0xF0]) + bytes(emu.mem[0x07A0:0x0800]),
                digest_size=12,
            ).digest()
            if sig in seen_states and (f - seen_states[sig]) >= 180:
                loop_frame = seen_states[sig]
                break
            seen_states[sig] = f

    return TracedSong(
        spec=spec,
        frames=len(p1),
        loop_frame=loop_frame,
        p1=p1, p1_vol=p1_vol, p1_atk=p1_atk,
        p2=p2, p2_vol=p2_vol, p2_atk=p2_atk,
        tri=tri, tri_atk=tri_atk,
        dac=dac,
    )


# ---------------------------------------------------------------------------
# Sonic 2 FM voice extraction directly from s2disasm/sound/music/*.asm
# ---------------------------------------------------------------------------
@dataclass
class FMVoice:
    src_file: str
    src_id: int
    algorithm: int
    feedback: int
    unused_bits: int
    detune: List[int]        # 4 ops (SMPS order: op4, op3, op2, op1 -> reversed for YM2612)
    coarse_freq: List[int]
    rate_scale: List[int]
    attack_rate: List[int]
    amp_mod: List[int]
    decay_rate1: List[int]
    decay_rate2: List[int]
    decay_level: List[int]
    release_rate: List[int]
    total_level: List[int]
    raw_lines: List[str]


_VOICE_CACHE: Dict[Tuple[str, int], FMVoice] = {}


def load_s2_voice(s2disasm_dir: Path, asm_name: str, voice_id: int) -> FMVoice:
    key = (asm_name, voice_id)
    if key in _VOICE_CACHE:
        return _VOICE_CACHE[key]
    backup_path = s2disasm_dir.parent / "build" / "music_backup" / asm_name
    src_path = backup_path if backup_path.is_file() else (s2disasm_dir / "sound" / "music" / asm_name)
    txt = src_path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"(?m)^;\s*Voice\s+\$([0-9A-Fa-f]+)", txt)
    for i in range(1, len(blocks), 2):
        vid = int(blocks[i], 16)
        if vid != voice_id:
            continue
        body = blocks[i + 1]
        data: Dict[str, List[int]] = {}
        raw_lines: List[str] = []
        for field in (
            "Algorithm", "Feedback", "UnusedBits",
            "Detune", "CoarseFreq", "RateScale", "AttackRate",
            "AmpMod", "DecayRate1", "DecayRate2", "DecayLevel",
            "ReleaseRate", "TotalLevel",
        ):
            m = re.search(rf"(smpsVc{field}\s+([^\r\n]+))", body)
            if not m:
                raise ValueError(f"Missing smpsVc{field} in {asm_name} voice ${voice_id:02X}")
            raw_lines.append(m.group(1).strip())
            vals = [int(x.strip().lstrip("$"), 16) for x in m.group(2).split(",")]
            data[field] = vals
        # Strip any accidental $80 carrier bit if present in TotalLevel
        tl = [x & 0x7F for x in data["TotalLevel"]]
        v = FMVoice(
            src_file=asm_name,
            src_id=voice_id,
            algorithm=data["Algorithm"][0],
            feedback=data["Feedback"][0],
            unused_bits=data["UnusedBits"][0],
            detune=data["Detune"],
            coarse_freq=data["CoarseFreq"],
            rate_scale=data["RateScale"],
            attack_rate=data["AttackRate"],
            amp_mod=data["AmpMod"],
            decay_rate1=data["DecayRate1"],
            decay_rate2=data["DecayRate2"],
            decay_level=data["DecayLevel"],
            release_rate=data["ReleaseRate"],
            total_level=tl,
            raw_lines=raw_lines,
        )
        _VOICE_CACHE[key] = v
        return v
    raise ValueError(f"Voice ${voice_id:02X} not found in {asm_name}")


# ---------------------------------------------------------------------------
# Quantize frame traces into SMPS events & encode compact SMPS .asm
# ---------------------------------------------------------------------------
def _midi_to_smps_note(midi: Optional[int], transpose: int = 0) -> str:
    if midi is None:
        return "nRst"
    m = midi + transpose
    while m < SMPS_MIDI_MIN:
        m += 12
    while m > SMPS_MIDI_MAX:
        m -= 12
    # In Sonic 2 SMPS2ASM: nC0 is MIDI 12 (32.7 Hz) -> oct = (m // 12) - 1
    name = NOTE_NAMES_SMPS[m % 12]
    octv = (m // 12) - 1
    return f"n{name}{octv}"


def _quantize_melody(
    notes: Sequence[Optional[int]],
    attacks: Sequence[bool],
    step: int,
    transpose: int = 0,
) -> List[Tuple[str, int]]:
    """Return list of (smps_token, duration_ticks) with `smpsNoAttack` for long notes."""
    events: List[Tuple[str, int]] = []
    n = len(notes)
    idx = 0
    while idx < n:
        win_n = notes[idx : idx + step]
        win_a = attacks[idx : idx + step]
        # Pick the first attacked note in this window, else majority/first non-None
        chosen: Optional[int] = None
        has_atk = False
        for m, a in zip(win_n, win_a):
            if a and m is not None:
                chosen = m
                has_atk = True
                break
        if chosen is None:
            for m in win_n:
                if m is not None:
                    chosen = m
                    break
        tok = _midi_to_smps_note(chosen, transpose)
        if not events:
            events.append((tok, 1))
        elif tok == events[-1][0] and (not has_atk or tok == "nRst"):
            # Extend previous note/rest
            prev_t, prev_d = events[-1]
            events[-1] = (prev_t, prev_d + 1)
        else:
            events.append((tok, 1))
        idx += step

    # Split durations > 0x7F using smpsNoAttack (SMPS duration byte max is 0x7F)
    out: List[Tuple[str, int]] = []
    for tok, dur in events:
        first = True
        rem = dur
        while rem > 0:
            chunk = min(0x70, rem)
            if first:
                out.append((tok, chunk))
                first = False
            else:
                out.append(("smpsNoAttack" if tok != "nRst" else "nRst", chunk))
            rem -= chunk
    return out


def _quantize_dac(dacs: Sequence[Optional[str]], step: int) -> List[Tuple[str, int]]:
    events: List[Tuple[str, int]] = []
    n = len(dacs)
    idx = 0
    while idx < n:
        win = dacs[idx : idx + step]
        hit = next((d for d in win if d is not None), None)
        tok = hit if hit is not None else "nRst"
        if events and tok == "nRst" and events[-1][0] == "nRst":
            events[-1] = ("nRst", events[-1][1] + 1)
        elif events and tok == "nRst" and events[-1][0] != "nRst":
            # Keep drum duration equal to distance to next hit (compact!)
            events[-1] = (events[-1][0], events[-1][1] + 1)
        else:
            events.append((tok, 1))
        idx += step

    out: List[Tuple[str, int]] = []
    for tok, dur in events:
        rem = dur
        first = True
        while rem > 0:
            chunk = min(0x70, rem)
            out.append((tok if first else "nRst", chunk))
            first = False
            rem -= chunk
    return out


def _encode_stream(events: Sequence[Tuple[str, int]]) -> List[str]:
    """Encode (token, duration) pairs into compact SMPS `dc.b` lines."""
    if not events:
        return ["\tdc.b\tnRst, $01"]
    tokens: List[str] = []
    last_dur: Optional[int] = None
    for tok, dur in events:
        tokens.append(tok)
        if dur != last_dur:
            tokens.append(f"${dur:02X}")
            last_dur = dur
    lines: List[str] = []
    for i in range(0, len(tokens), 12):
        lines.append("\tdc.b\t" + ", ".join(tokens[i : i + 12]))
    return lines


def _estimate_stream_bytes(events: Sequence[Tuple[str, int]]) -> int:
    total = 0
    last_dur: Optional[int] = None
    for _tok, dur in events:
        total += 1
        if dur != last_dur:
            total += 1
            last_dur = dur
    return total


def _fit_to_buffer(song: TracedSong, s2disasm_dir: Path, max_bytes: int = MAX_SMPS_SIZE - 0x40) -> Tuple[int, List[Tuple[str, int]], List[Tuple[str, int]], List[Tuple[str, int]], List[Tuple[str, int]]]:
    """Quantize and automatically coarsen tick_frames if needed to fit SMPS Z80 buffer."""
    spec = song.spec
    # Overhead: header (48) + 4 voices (100) + jump/stop/pan/vol/mod/psg3 (~72)
    overhead = 220
    for step in (spec.tick_frames, spec.tick_frames + 1, spec.tick_frames + 2, 5, 6, 8):
        p1_ev = _quantize_melody(song.p1, song.p1_atk, step, spec.lead_trans)
        p2_ev = _quantize_melody(song.p2, song.p2_atk, step, spec.harm_trans)
        tr_ev = _quantize_melody(song.tri, song.tri_atk, step, spec.bass_trans)
        dc_ev = _quantize_dac(song.dac, step)
        est = overhead + (
            _estimate_stream_bytes(p1_ev)
            + _estimate_stream_bytes(p2_ev)
            + _estimate_stream_bytes(tr_ev)
            + _estimate_stream_bytes(dc_ev)
        )
        if est <= max_bytes:
            return step, p1_ev, p2_ev, tr_ev, dc_ev

    # Fallback: trim trailing frames cleanly at a beat boundary until it fits
    step = 4
    limit = len(song.p1)
    while limit > 120:
        limit = (limit * 3) // 4
        p1_ev = _quantize_melody(song.p1[:limit], song.p1_atk[:limit], step, spec.lead_trans)
        p2_ev = _quantize_melody(song.p2[:limit], song.p2_atk[:limit], step, spec.harm_trans)
        tr_ev = _quantize_melody(song.tri[:limit], song.tri_atk[:limit], step, spec.bass_trans)
        dc_ev = _quantize_dac(song.dac[:limit], step)
        est = overhead + (
            _estimate_stream_bytes(p1_ev)
            + _estimate_stream_bytes(p2_ev)
            + _estimate_stream_bytes(tr_ev)
            + _estimate_stream_bytes(dc_ev)
        )
        if est <= max_bytes:
            return step, p1_ev, p2_ev, tr_ev, dc_ev
    raise RuntimeError(f"Could not fit {spec.slug} into SMPS buffer ({max_bytes} bytes)")


def _smps_tempo_byte(step_frames: int) -> int:
    # In Sonic 2 SMPS, base tick rate = 60Hz * (256 - tempo) / 256 (with dividingTiming = 1).
    # We want 1 SMPS tick = step_frames NTSC frames, so target_hz = 60 / step_frames.
    # (256 - tempo) / 256 = 1 / step_frames  =>  tempo = round(256 * (1 - 1/step_frames))
    if step_frames <= 1:
        return 0x00
    t = int(round(256.0 * (1.0 - 1.0 / step_frames)))
    return max(0x01, min(0xF8, t))


def render_smps_asm(song: TracedSong, s2disasm_dir: Path) -> str:
    spec = song.spec
    lbl = spec.s2_label
    step, p1_ev, p2_ev, tr_ev, dc_ev = _fit_to_buffer(song, s2disasm_dir)
    tempo = _smps_tempo_byte(step)

    v_lead = load_s2_voice(s2disasm_dir, *spec.lead_voice)
    v_harm = load_s2_voice(s2disasm_dir, *spec.harm_voice)
    v_bass = load_s2_voice(s2disasm_dir, *spec.bass_voice)
    v_sparkle = load_s2_voice(s2disasm_dir, *spec.sparkle_voice)

    use_psg = spec.use_psg_double
    use_echo = spec.use_echo
    use_hihat = spec.hihat_frames > 0
    # FM1=Lead, FM2=Harmony, FM3=Bass, FM4=Sparkle/Bell, optional FM5=Stereo Echo
    fm_chans = 5 if use_echo else 4
    # PSG1=Lead double, PSG2=Harmony double, optional PSG3=Hi-hat noise groove
    psg_chans = (2 if use_psg else 0) + (1 if use_hihat else 0)

    end_cmd = f"\tsmpsJump\t{lbl}_{{ch}}_Loop" if spec.loop_default else "\tsmpsStop"
    hh_ticks = max(2, int(round(spec.hihat_frames / max(1, step)))) if use_hihat else 0

    lines: List[str] = [
        f"; ============================================================================",
        f"; Zelda II (NES) -> Sonic 2 SMPS Hybrid Soundfont Conversion",
        f"; Track: {spec.title} (bank6 area={spec.area}, eb=${spec.eb:02X})",
        f"; Auto-generated by tools/z2_music.py from roms/z2.nes",
        f"; Voices: Lead={spec.lead_voice[0]} v${spec.lead_voice[1]:02X}, "
        f"Harm={spec.harm_voice[0]} v${spec.harm_voice[1]:02X}, "
        f"Bass={spec.bass_voice[0]} v${spec.bass_voice[1]:02X}, "
        f"Sparkle={spec.sparkle_voice[0]} v${spec.sparkle_voice[1]:02X}",
        f"; Quantization: {step} NTSC frames/tick (tempo $01, ${tempo:02X})",
        f"; ============================================================================",
        f"{lbl}_Header:",
        f"\tsmpsHeaderStartSong 2",
        f"\tsmpsHeaderVoice\t{lbl}_Voices",
        f"\tsmpsHeaderChan\t${fm_chans + 1:02X}, ${psg_chans:02X}",
        f"\tsmpsHeaderTempo\t$01, ${tempo:02X}",
        "",
        f"\tsmpsHeaderDAC\t{lbl}_DAC",
        f"\tsmpsHeaderFM\t{lbl}_FM1, $00, ${spec.lead_vol:02X}",
        f"\tsmpsHeaderFM\t{lbl}_FM2, $00, ${spec.harm_vol:02X}",
        f"\tsmpsHeaderFM\t{lbl}_FM3, $00, ${spec.bass_vol:02X}",
        f"\tsmpsHeaderFM\t{lbl}_FM4, ${12 if spec.sparkle_oct_up else 0:02X}, ${spec.sparkle_vol:02X}",
    ]
    if use_echo:
        lines.append(f"\tsmpsHeaderFM\t{lbl}_FM5, $00, ${spec.echo_vol:02X}")
    if use_psg:
        lines.append(f"\tsmpsHeaderPSG\t{lbl}_PSG1, $DC, $04, $00, fTone_03")
        lines.append(f"\tsmpsHeaderPSG\t{lbl}_PSG2, $DC, $06, $00, fTone_01")
    if use_hihat:
        lines.append(f"\tsmpsHeaderPSG\t{lbl}_PSG3, $00, $05, $00, fTone_02")

    # DAC
    lines += [
        "",
        f"{lbl}_DAC:",
        f"{lbl}_DAC_Loop:",
        *_encode_stream(dc_ev),
        end_cmd.format(ch="DAC"),
    ]

    # FM1 (Lead — centered, subtle Genesis vibrato)
    lines += [
        "",
        f"{lbl}_FM1:",
        "\tsmpsSetvoice\t$00",
        "\tsmpsPan\t\tpanCenter, $00",
        "\tsmpsModSet\t$14, $01, $02, $02",
        f"{lbl}_FM1_Loop:",
        *_encode_stream(p1_ev),
        end_cmd.format(ch="FM1"),
    ]

    # FM2 (Harmony — right panned)
    lines += [
        "",
        f"{lbl}_FM2:",
        "\tsmpsSetvoice\t$01",
        "\tsmpsPan\t\tpanRight, $00",
        f"{lbl}_FM2_Loop:",
        *_encode_stream(p2_ev),
        end_cmd.format(ch="FM2"),
    ]

    # FM3 (Bass — tighter, pulled back so melody shines!)
    lines += [
        "",
        f"{lbl}_FM3:",
        "\tsmpsSetvoice\t$02",
        "\tsmpsPan\t\tpanCenter, $00",
        f"{lbl}_FM3_Loop:",
        *_encode_stream(tr_ev),
        end_cmd.format(ch="FM3"),
    ]

    # FM4 (Sparkle / Bell / Marimba — 4th Sonic 2 instrument sharing FM1 melody!)
    lines += [
        "",
        f"{lbl}_FM4:",
        "\tsmpsSetvoice\t$03",
        "\tsmpsPan\t\tpanLeft, $00",
        f"\tsmpsJump\t{lbl}_FM1_Loop",
    ]

    # FM5 (Optional Genesis stereo echo of Lead)
    if use_echo:
        lines += [
            "",
            f"{lbl}_FM5:",
            "\tsmpsSetvoice\t$00",
            "\tsmpsPan\t\tpanLeft, $00",
            "\tsmpsModSet\t$0A, $01, $02, $02",
            "\tdc.b\t\tnRst, $02",
            f"\tsmpsJump\t{lbl}_FM1_Loop",
        ]

    # PSG1 / PSG2 (bright square doubling of lead & harmony — shares FM1/FM2 data!)
    if use_psg:
        lines += [
            "",
            f"{lbl}_PSG1:",
            f"\tsmpsJump\t{lbl}_FM1_Loop",
            "",
            f"{lbl}_PSG2:",
            f"\tsmpsJump\t{lbl}_FM2_Loop",
        ]

    # PSG3 (Sonic 2-style crisp white-noise hi-hat pulse!)
    if use_hihat:
        half = max(1, hh_ticks // 2)
        rest = max(1, hh_ticks - half)
        lines += [
            "",
            f"{lbl}_PSG3:",
            "\tsmpsPSGform\t$E7",
            f"{lbl}_PSG3_Loop:",
            f"\tdc.b\t\tnCs3, ${half:02X}, nRst, ${rest:02X}",
            f"\tsmpsJump\t{lbl}_PSG3_Loop",
        ]

    # Voices block (verbatim from Sonic 2 s2disasm!)
    lines += ["", f"{lbl}_Voices:"]
    for idx, v in enumerate((v_lead, v_harm, v_bass, v_sparkle)):
        lines.append(f";\tVoice ${idx:02X} (from {v.src_file} v${v.src_id:02X})")
        for rl in v.raw_lines:
            lines.append(f"\t{rl}")
        lines.append("")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Standalone 4-op YM2612 FM + SN76489 PSG + Sonic 2 DAC WAV renderer
# ---------------------------------------------------------------------------
def _load_dac_wav(path: Path, target_sr: int) -> List[float]:
    if not path.is_file():
        return []
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        sw = w.getsampwidth()
        ch = w.getnchannels()
        raw = w.readframes(n)
    if sw == 1:
        samples = [(b - 128) / 128.0 for b in raw[::ch]]
    elif sw == 2:
        vals = struct.unpack(f"<{len(raw)//2}h", raw)
        samples = [v / 32768.0 for v in vals[::ch]]
    else:
        return []
    if sr == target_sr or not samples:
        return samples
    # Linear resample
    ratio = sr / target_sr
    out_n = int(len(samples) / ratio)
    out = [0.0] * out_n
    for i in range(out_n):
        pos = i * ratio
        j = int(pos)
        frac = pos - j
        s0 = samples[j] if j < len(samples) else 0.0
        s1 = samples[j + 1] if (j + 1) < len(samples) else s0
        out[i] = s0 + (s1 - s0) * frac
    return out


# YM2612 operator routing (standard alg 0..7): returns carrier indices (0-based in op1..op4 order)
_YM_CARRIERS = {
    0: (3,),
    1: (3,),
    2: (3,),
    3: (3,),
    4: (1, 3),
    5: (1, 2, 3),
    6: (1, 2, 3),
    7: (0, 1, 2, 3),
}

_DAC_FILE_MAP = {
    "dKick": "Kick.wav",
    "dSnare": "Snare.wav",
    "dClap": "Clap.wav",
    "dHiTom": "Tom.wav",
    "dMidTom": "Tom.wav",
    "dLowTom": "Tom.wav",
}


def _op_mult(m: int) -> float:
    return 0.5 if m == 0 else float(m)


def _synth_fm_note(
    voice: FMVoice,
    freq: float,
    dur_samples: int,
    sr: int,
    gain: float = 0.25,
) -> List[float]:
    """Render a single note using the Sonic 2 YM2612 4-operator FM patch."""
    if dur_samples <= 0:
        return []
    # Reverse SMPS order (op4, op3, op2, op1) -> YM2612 (op1, op2, op3, op4)
    mult = [_op_mult(x) for x in reversed(voice.coarse_freq)]
    ar = list(reversed(voice.attack_rate))
    dr1 = list(reversed(voice.decay_rate1))
    sl = list(reversed(voice.decay_level))
    tl = list(reversed(voice.total_level))
    dt = list(reversed(voice.detune))
    alg = voice.algorithm & 7
    fb_amt = (2 ** (voice.feedback - 1)) * 0.08 if voice.feedback > 0 else 0.0
    carriers = _YM_CARRIERS[alg]

    # Precompute simple envelope parameters per op
    op_amp = [10.0 ** (-(t * 0.75) / 20.0) for t in tl]
    atk_s = [max(0.001, 0.28 * ((32 - min(31, a)) / 31.0) ** 2.2) for a in ar]
    dec_r = [max(0.1, d * 0.45) for d in dr1]
    sus_lvl = [max(0.08, 1.0 - (s / 15.0) * 0.85) for s in sl]

    # Subtle detune ratio
    dt_ratio = [1.0 + ((d & 3) * (-1.0 if (d & 4) else 1.0) * 0.0012) for d in dt]

    # Modulation index scale per operator
    w_base = [2.0 * math.pi * freq * mult[i] * dt_ratio[i] / sr for i in range(4)]
    out = [0.0] * dur_samples
    ph = [0.0, 0.0, 0.0, 0.0]
    fb_prev = 0.0
    inv_sr = 1.0 / sr
    rel_len = min(dur_samples, max(1, int(0.025 * sr)))
    norm = gain / len(carriers)

    # Local bindings for speed
    sin = math.sin
    a0, a1, a2, a3 = op_amp
    k0, k1, k2, k3 = atk_s
    r0, r1, r2, r3 = dec_r
    s0, s1, s2, s3 = sus_lvl
    wb0, wb1, wb2, wb3 = w_base

    for n in range(dur_samples):
        t = n * inv_sr
        # Fast ADSR approximations
        e0 = (t / k0) if t < k0 else (s0 + (1.0 - s0) * math.exp(-(t - k0) * r0))
        e1 = (t / k1) if t < k1 else (s1 + (1.0 - s1) * math.exp(-(t - k1) * r1))
        e2 = (t / k2) if t < k2 else (s2 + (1.0 - s2) * math.exp(-(t - k2) * r2))
        e3 = (t / k3) if t < k3 else (s3 + (1.0 - s3) * math.exp(-(t - k3) * r3))
        env_end = 1.0 if n < dur_samples - rel_len else (dur_samples - n) / rel_len

        o0 = a0 * e0 * sin(ph[0] + fb_amt * fb_prev)
        fb_prev = o0
        if alg == 0:
            o1 = a1 * e1 * sin(ph[1] + o0 * 2.8)
            o2 = a2 * e2 * sin(ph[2] + o1 * 2.6)
            sig = a3 * e3 * sin(ph[3] + o2 * 2.6)
        elif alg == 1:
            o1 = a1 * e1 * sin(ph[1])
            o2 = a2 * e2 * sin(ph[2] + (o0 + o1) * 2.2)
            sig = a3 * e3 * sin(ph[3] + o2 * 2.5)
        elif alg == 2:
            o1 = a1 * e1 * sin(ph[1])
            o2 = a2 * e2 * sin(ph[2] + o1 * 2.4)
            sig = a3 * e3 * sin(ph[3] + (o0 + o2) * 2.4)
        elif alg == 3:
            o1 = a1 * e1 * sin(ph[1] + o0 * 2.6)
            o2 = a2 * e2 * sin(ph[2])
            sig = a3 * e3 * sin(ph[3] + (o1 + o2) * 2.3)
        elif alg == 4:
            o1 = a1 * e1 * sin(ph[1] + o0 * 2.8)
            o2 = a2 * e2 * sin(ph[2])
            o3 = a3 * e3 * sin(ph[3] + o2 * 2.8)
            sig = o1 + o3
        elif alg == 5:
            mod = o0 * 2.5
            sig = a1 * e1 * sin(ph[1] + mod) + a2 * e2 * sin(ph[2] + mod) + a3 * e3 * sin(ph[3] + mod)
        elif alg == 6:
            o1 = a1 * e1 * sin(ph[1] + o0 * 2.6)
            sig = o1 + a2 * e2 * sin(ph[2]) + a3 * e3 * sin(ph[3])
        else:
            sig = o0 + a1 * e1 * sin(ph[1]) + a2 * e2 * sin(ph[2]) + a3 * e3 * sin(ph[3])

        out[n] = sig * norm * env_end
        ph[0] += wb0; ph[1] += wb1; ph[2] += wb2; ph[3] += wb3
    return out


def _events_to_spans(notes: Sequence[Optional[int]], attacks: Sequence[bool], transpose: int = 0) -> List[Tuple[int, int, int]]:
    """Collapse frame arrays into (start_frame, end_frame, midi) note spans."""
    spans: List[Tuple[int, int, int]] = []
    cur_m: Optional[int] = None
    cur_s = 0
    for f, (m, a) in enumerate(zip(notes, attacks)):
        if m is not None:
            tm = m + transpose
            while tm < SMPS_MIDI_MIN:
                tm += 12
            while tm > SMPS_MIDI_MAX:
                tm -= 12
            if cur_m is None:
                cur_m = tm; cur_s = f
            elif a or tm != cur_m:
                spans.append((cur_s, f, cur_m))
                cur_m = tm; cur_s = f
        else:
            if cur_m is not None:
                spans.append((cur_s, f, cur_m))
                cur_m = None
    if cur_m is not None:
        spans.append((cur_s, len(notes), cur_m))
    return spans


def render_wav_preview(song: TracedSong, s2disasm_dir: Path, out_wav: Path, sr: int = 22050) -> Path:
    """Render a stereo WAV preview using real Sonic 2 FM voices + PSG + DAC WAVs."""
    spec = song.spec
    fps = NTSC_FPS
    spf = sr / fps
    total_samples = int(song.frames * spf) + int(0.5 * sr)
    left = [0.0] * total_samples
    right = [0.0] * total_samples

    v_lead = load_s2_voice(s2disasm_dir, *spec.lead_voice)
    v_harm = load_s2_voice(s2disasm_dir, *spec.harm_voice)
    v_bass = load_s2_voice(s2disasm_dir, *spec.bass_voice)
    v_sparkle = load_s2_voice(s2disasm_dir, *spec.sparkle_voice)

    def mix_spans(spans: List[Tuple[int, int, int]], voice: FMVoice, gain: float, pan_l: float, pan_r: float) -> None:
        for s_f, e_f, midi in spans:
            freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
            start = int(s_f * spf)
            dur = max(1, int((e_f - s_f) * spf))
            buf = _synth_fm_note(voice, freq, dur, sr, gain=gain)
            end = min(total_samples, start + len(buf))
            for i in range(start, end):
                v = buf[i - start]
                left[i] += v * pan_l
                right[i] += v * pan_r

    p1_spans = _events_to_spans(song.p1, song.p1_atk, spec.lead_trans)
    p2_spans = _events_to_spans(song.p2, song.p2_atk, spec.harm_trans)
    tr_spans = _events_to_spans(song.tri, song.tri_atk, spec.bass_trans)
    sp_spans = _events_to_spans(song.p1, song.p1_atk, spec.lead_trans + (12 if spec.sparkle_oct_up else 0))

    # Rebalanced hybrid mix: clear melody front-and-center, tight supportive bass!
    mix_spans(p1_spans, v_lead, 0.48, 0.90, 0.90)
    mix_spans(sp_spans, v_sparkle, 0.16, 0.90, 0.35)
    mix_spans(p2_spans, v_harm, 0.28, 0.40, 0.92)
    mix_spans(tr_spans, v_bass, 0.14, 0.85, 0.85)

    # Optional Genesis stereo echo of lead
    if spec.use_echo:
        echo_frames = 3
        e_spans = [(s + echo_frames, e + echo_frames, m) for s, e, m in p1_spans]
        mix_spans(e_spans, v_lead, 0.08, 0.85, 0.28)

    # Optional PSG square doubling on lead & harmony (authentic SN76489 brightness)
    if spec.use_psg_double:
        for s_f, e_f, midi in p1_spans:
            freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
            start = int(s_f * spf)
            dur = max(1, int((e_f - s_f) * spf))
            end = min(total_samples, start + dur)
            step = freq / sr
            ph = 0.0
            for i in range(start, end):
                sq = 0.055 if ph < 0.5 else -0.055
                left[i] += sq
                right[i] += sq
                ph += step
                if ph >= 1.0:
                    ph -= 1.0
        for s_f, e_f, midi in p2_spans:
            freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
            start = int(s_f * spf)
            dur = max(1, int((e_f - s_f) * spf))
            end = min(total_samples, start + dur)
            step = freq / sr
            ph = 0.0
            for i in range(start, end):
                sq = 0.025 if ph < 0.5 else -0.025
                left[i] += sq * 0.5
                right[i] += sq * 0.9
                ph += step
                if ph >= 1.0:
                    ph -= 1.0

    # Crisp Sonic 2 PSG3 white-noise hi-hat texture
    if spec.hihat_frames > 0:
        import random as _rand
        rng = _rand.Random(0x52C2)
        hat_len = max(1, int(0.028 * sr))
        hat_env = [0.055 * math.exp(-i / (0.008 * sr)) for i in range(hat_len)]
        prev_n = 0.0
        for f in range(0, song.frames, spec.hihat_frames):
            start = int(f * spf)
            end = min(total_samples, start + hat_len)
            for i in range(start, end):
                raw_n = rng.uniform(-1.0, 1.0)
                hp = raw_n - prev_n * 0.85  # high-pass shimmer like SN76489 noise
                prev_n = raw_n
                v = hp * hat_env[i - start]
                left[i] += v * 0.75
                right[i] += v * 0.85

    # Real Sonic 2 DAC drum WAV samples
    dac_dir = s2disasm_dir / "sound" / "DAC"
    dac_cache: Dict[str, List[float]] = {}
    for dname, fname in _DAC_FILE_MAP.items():
        dac_cache[dname] = _load_dac_wav(dac_dir / fname, sr)

    for f, dname in enumerate(song.dac):
        if not dname or dname not in dac_cache:
            continue
        smp = dac_cache[dname]
        if not smp:
            continue
        gain = 0.30 if dname == "dKick" else (0.24 if dname == "dSnare" else 0.18)
        start = int(f * spf)
        end = min(total_samples, start + len(smp))
        for i in range(start, end):
            v = smp[i - start] * gain
            left[i] += v
            right[i] += v

    # Normalize & soft-clip to 16-bit PCM stereo WAV
    peak = max(1e-6, max(max(abs(x) for x in left), max(abs(x) for x in right)))
    scale = 0.88 / peak
    pcm = bytearray()
    for l, r in zip(left, right):
        il = max(-32767, min(32767, int(l * scale * 32767.0)))
        ir = max(-32767, min(32767, int(r * scale * 32767.0)))
        pcm += struct.pack("<hh", il, ir)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(pcm))
    return out_wav


def compile_z2_music(
    z2_path: Path,
    s2disasm_dir: Path,
    preview_dir: Path,
    *,
    write_rom_asm: bool = True,
    render_wavs: bool = True,
    slugs: Optional[Sequence[str]] = None,
) -> Dict[str, dict]:
    z2_rom = z2_path.read_bytes()
    selected = [t for t in TRACKS if not slugs or t.slug in slugs]
    # Preload all referenced Sonic 2 FM voices before any target .asm file is overwritten
    for spec in selected:
        for v_ref in (spec.lead_voice, spec.harm_voice, spec.bass_voice, spec.sparkle_voice):
            load_s2_voice(s2disasm_dir, *v_ref)
    summary: Dict[str, dict] = {}
    for spec in selected:
        song = trace_z2_track(z2_rom, spec)
        info: dict = {
            "title": spec.title,
            "s2_file": spec.s2_file,
            "frames": song.frames,
            "seconds": round(song.frames / NTSC_FPS, 2),
            "loop_frame": song.loop_frame,
            "dac_hits": sum(1 for d in song.dac if d is not None),
        }
        if write_rom_asm:
            asm_text = render_smps_asm(song, s2disasm_dir)
            asm_path = s2disasm_dir / "sound" / "music" / spec.s2_file
            asm_path.write_text(asm_text, encoding="utf-8")
            info["asm_path"] = str(asm_path)
        if render_wavs:
            wav_path = preview_dir / f"{spec.slug}.wav"
            render_wav_preview(song, s2disasm_dir, wav_path)
            info["wav_path"] = str(wav_path)
        summary[spec.slug] = info
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert Zelda II NES music to Sonic 2 SMPS & WAV previews.")
    parser.add_argument("--tracks", nargs="*", help="Optional subset of track slugs to build")
    parser.add_argument("--no-asm", action="store_true", help="Skip writing SMPS .asm files into s2disasm")
    parser.add_argument("--no-wav", action="store_true", help="Skip rendering .wav previews")
    args = parser.parse_args()

    res = compile_z2_music(
        ROOT / "roms" / "z2.nes",
        ROOT / "s2disasm",
        ROOT / "build" / "music",
        write_rom_asm=not args.no_asm,
        render_wavs=not args.no_wav,
        slugs=args.tracks,
    )
    for slug, info in res.items():
        print(f"{slug:14s} -> {info['s2_file']:24s}  {info['seconds']:5.2f}s  loop@{info['loop_frame']:4d}  dac={info['dac_hits']:3d}")


if __name__ == "__main__":
    main()
