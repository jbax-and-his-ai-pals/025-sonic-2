Barba the Dragon in Sonic 2 - Link Boss Save States (BlastEm)
==============================================================

When you run "Play Barba Sonic 2.cmd", any missing save state files from this
folder are copied to:
  %LOCALAPPDATA%\blastem\sonic2-barba\

Existing save states in your BlastEm folder are never overwritten on normal
launch.

How to Load a Boss Fight in BlastEm
-----------------------------------
- Press `l` at any time during gameplay to load Quick Save (Slot 0: EHZ2 Link
  Boss by default), OR
- Press `Esc` -> `Load State` -> choose `Slot 0` through `Slot 9` (or `Quick`).
- Optional CLI shortcut: pass a slot number 0-9 to the launcher, e.g.:
    "Play Barba Sonic 2.cmd" 9
  to copy that slot to Quick Save (`l`) before starting BlastEm.

Slots
-----
  Slot 0 (`quicksave`): EHZ2 - Green Tunic Link in Drill Car Eggpod (20 Rings)
  Slot 1:               CPZ2 - Blue Mail Link in Water Eggpod (20 Rings)
  Slot 2:               HTZ2 - Link in Lava-Proof Dome Eggpod (20 Rings)
  Slot 3:               ARZ2 - Blue Mail Link in Hammer & Pillars Eggpod (20 Rings)
  Slot 4:               MCZ2 - Blue Mail Link in Drill Digger Eggpod (20 Rings)
  Slot 5:               CNZ2 - Blue Mail Link in Electric Eggpod (20 Rings)
  Slot 6:               MTZ3 - Blue Mail Link in Rotating Orb Eggpod (20 Rings)
  Slot 7:               OOZ2 - Link Submarine Boss (20 Rings)
  Slot 8:               WFZ1 - Full-Body Zelda II Link + Laser Boss (20 Rings)
  Slot 9:               DEZ1 - Full-Body Zelda II Link / Death Egg Robot (20 Rings)

Regenerate all states cleanly with:
  python tools/capture_boss_states.py
