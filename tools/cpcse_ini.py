#!/usr/bin/env python3
"""The emulator's settings before it starts (make run, shot, mcp): build/cpcse-home/cpcse.ini.

    python3 -I tools/cpcse_ini.py KIT

Without the file: M4 on, its SD card = KIT/m4sd, PC key layout (each key types its character).
The emulator keeps its own settings there after that, with full paths (SD card folders, ROMs). When
the kit was moved, renamed or copied since, those still name the old folder, and the emulator would
start old programs from there: the old kit's paths become this kit's. Other folders, chosen in the
emulator, stay.
"""
import os
import sys

kit = os.path.abspath(sys.argv[1])
home = os.path.join(kit, "build", "cpcse-home")
ini = os.path.join(home, "cpcse.ini")
os.makedirs(home, exist_ok=True)

if not os.path.exists(ini):
    with open(ini, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(f"m4=1\nm4net=1\nm4folder={kit}/m4sd\nkeymapping=pc\n")
    sys.exit()

with open(ini, encoding="utf-8", errors="surrogateescape", newline="") as f:
    lines = f.read().split("\n")
values = dict(line.rstrip("\r").split("=", 1) for line in lines if "=" in line)

old = None      # the kit's folder when the emulator last wrote its settings
for key, tail in (("idefolder", "/build/cpcse-home/symide"), ("m4folder", "/m4sd")):
    if values.get(key, "").endswith(tail):
        old = values[key][:-len(tail)]
        break
if old and old != kit:
    moved = []
    for line in lines:
        key, eq, value = line.partition("=")
        moved.append(key + eq + kit + value[len(old):] if value.startswith(old + "/") else line)
    with open(ini + ".new", "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write("\n".join(moved))
    os.replace(ini + ".new", ini)
    print(f"the kit was in {old}: the emulator's folders are now in {kit}")
