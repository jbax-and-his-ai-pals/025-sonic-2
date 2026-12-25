Barba the Dragon in Sonic 2 - Zone Start & Boss Save States (BlastEm)
=====================================================================

When you run "Play Barba Sonic 2.cmd", any missing save state files from this
folder are copied to:
  %LOCALAPPDATA%\blastem\sonic2-barba\

Existing save states in your BlastEm folder are never overwritten on normal
launch.

How to Load a Save State
------------------------
- Press `l` at any time during gameplay to load Quick Save (01_EHZ_start by
  default), OR
- Press `Esc` -> `Load State` -> choose `Slot 0` through `Slot 9` (the 10
  boss fights in campaign order), OR
- Pass any state number, name, or substring to the launcher, e.g.:
    "Play Barba Sonic 2.cmd" 03_CPZ_start
    "Play Barba Sonic 2.cmd" CPZ_boss
    "Play Barba Sonic 2.cmd" 1
  to copy that state into Quick Save (`l`) before starting BlastEm.

Named States (Campaign Order: Zone Start, Zone Boss)
----------------------------------------------------
  01_EHZ_start.state   - Western Hyrule Start
  02_EHZ_boss.state    - Western Hyrule Boss   (Slot 0)
  03_CPZ_start.state   - Parapa Palace Start
  04_CPZ_boss.state    - Parapa Palace Boss    (Slot 1)
  05_ARZ_start.state   - Eastern Hyrule Start
  06_ARZ_boss.state    - Eastern Hyrule Boss   (Slot 2)
  07_CNZ_start.state   - Nabooru Town Start
  08_CNZ_boss.state    - Nabooru Town Boss     (Slot 3)
  09_HTZ_start.state   - Death Mountain Start
  10_HTZ_boss.state    - Death Mountain Boss   (Slot 4)
  11_MCZ_start.state   - Maze Island Start
  12_MCZ_boss.state    - Maze Island Boss      (Slot 5)
  13_OOZ_start.state   - Parapa Desert Start
  14_OOZ_boss.state    - Parapa Desert Boss    (Slot 6)
  15_MTZ_start.state   - Three Eye Rock Start
  16_MTZ_boss.state    - Three Eye Rock Boss   (Slot 7)
  17_SCZ_start.state   - Ocean Crossing Start  (no boss fight)
  18_WFZ_start.state   - Valley of Death Start
  19_WFZ_boss.state    - Valley of Death Boss  (Slot 8)
  20_DEZ_start.state   - Great Palace Start
  21_DEZ_boss.state    - Great Palace Boss     (Slot 9)

Regenerate all states cleanly (always run after rebuilding the ROM) with:
  python tools/capture_boss_states.py
