Commit Wars (wshcnc)
====================
Real-Time Strategy (RTS) for 3dfx Voodoo (Glide 2 & Glide 3) and OpenGL 1.1 across
MS-DOS, Windows 9x/ME/2000/XP/10/11, and i386 Linux. Zero external asset files.

Factions
--------
  1. The Frontier Collective (Cyan & Gold - Hyperscale Cloud)
     +10% building armor, Alignment Spire laser tower, Opus Juggernaut quad-tread
     twin-cannon + missile self-healing tank, and `git push --force` orbital beam.
  2. The Open Weights Syndicate (Crimson & Copper - Bare-Metal Rebels)
     Faster build & light agent speed, Overclock Coil copper arc tower, Quantized
     Raider cloaked stealth tank, and `kill -9` OOM strike superweapon.

Shared air layer: Inference Orbiter (Foundry + Radar) and Packet Filter SAM AA.
Fortifications: Airgap Wall (blocks all) and Firewall Gate (allies pass, enemies blocked).
Shift+place walls/gates to chain a fort line. Sidebar shows the full tech tree; locked
items stay visible and greyed with requirement tooltips.

Operations Campaign
-------------------
  Two 4-mission arcs (Frontier Ops / Syndicate Ops) from the startup menu CAMPAIGN tab.
  Scripted briefings, tech gates, and objectives: wipe, destroy hubs, survive timer,
  capture structures, or hunt Weight Labs. Progress unlocks the next mission in-session.
  CLI: `-campaign frontier|syndicate -mission 1..4` jumps straight into an op.

Download
--------
Published builds (all four games, as a zip, a Linux tarball and a CD image, wsh-games-<rev>.iso)
are in the qemu-3dfx-drivers-<rev> releases: https://github.com/hwinther/wsh-pve/releases

Controls
--------
  Left-Click / Drag : Select unit, band-box squad, click Sidebar / Minimap
  Right-Click       : Move, Attack, Harvest Shards, Capture/Repair (Engineer), Cancel
  Shift + Click     : Add to selection / queue +5 AI Agents / chain Wall+Gate place
  Ctrl + 1..9       : Assign Control Group (1..9 selects, double-tap centers camera)
  W/A/S/D or Arrows : Scroll battlefield camera (or move cursor to screen edges)
  Q / E             : Rotate 3D camera yaw
  Mouse Wheel / +/- : Zoom 3D camera in / out
  D                 : Deploy selected Init Rig into Main Branch Hub
  A                 : Attack-Move cursor mode
  T                 : Select all friendly AI Agents of the selected type
  H / Space         : Center on Main Branch Hub / Jump to latest combat alert
  K                 : Toggle Modern Right-Click vs classic left-click controls
  P                 : Toggle Spectator Mode (AI vs AI: free camera, full map & radar)
  M                 : Open Interactive Skirmish Command Menu (Faction/Map/Size/Teams)
  Tab / C           : In Spectator Mode: cycle inspected player (P1..P4) / Auto-Cam
  F1 / F2           : New Skirmish as Frontier / Syndicate (keeps Map, Size & Mode)
  F3 / F4           : Cycle Map (1..5) / Cycle Map Size (128x128, 192x192, 256x256 Mega)
  F5 / F6           : Cycle Players & Mode (1v1, 4P FFA, 4P 2v2, 3P FFA) / AI Difficulty
  R / G / F / Esc   : Cycle resolution / Gamma / FPS counter / Cancel or Quit

CLI Flags
---------
  -api glide2|glide3|opengl   Select 3D backend
  -hostgl                     Run windowed on modern desktop OpenGL (Windows)
  -res WxH                    640x480..1600x1200 (Glide), up to 1920x1080 (OpenGL)
  -faction frontier|syndicate Choose player faction
  -diff easy|normal|hard      Choose Skirmish AI difficulty
  -map 1..5                   1=Silicon Crossing, 2=Dark Fiber Canyon, 3=Merge Crater,
                              4=Quadrant Nexus (4-way cross), 5=Twin Forks Basin
  -size 128|192|256           Map dimensions (128x128 Standard, 192x192 Large, 256x256 Mega)
  -players 2|3|4              Number of simultaneous armies on the battlefield
  -teams ffa|2v2              Free-For-All or 2v2 Coalitions (West SW+NW vs East NE+SE)
  -classic                    Start with classic left-click mouse scheme
  -quick / -nomenu            Skip startup Skirmish Command Menu and jump into match
  -campaign frontier|syndicate  Start Operations Campaign arc (implies -quick)
  -mission 1..4               Campaign mission index (with -campaign)
  -spectator / -auto          AI Spectator Mode (up to 4 AI armies, free cam + full radar)
  -check / -bench N           Deterministic pixel self-test / unthrottled benchmark
  -audiotest                  Verify procedural industrial synth soundtrack & SFX
