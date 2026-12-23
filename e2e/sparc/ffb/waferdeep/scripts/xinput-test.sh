#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Drives the X11 build under Xvfb with xdotool: walk, look down, dig, place,
# grab the mouse and turn, save, quit. Checks the save file and the messages.
set -e
Xvfb :9 -screen 0 1024x768x24 >/dev/null 2>&1 &
xvfb=$!
sleep 2
export DISPLAY=:9
rm -f xtest.wds
./waferdeep -q -s -o xtest.wds -r 30 > xtest.log 2>&1 &
game=$!
sleep 3
win=$(xdotool search --name "Wafer Deep" | head -1)
xdotool windowfocus --sync "$win" || true
xdotool keydown s; sleep 0.4; xdotool keyup s          # step back from the socket ring
xdotool keydown Down; sleep 0.5; xdotool keyup Down    # look down at the ground ahead
xdotool key x; sleep 0.3                               # dig a wafer block
xdotool key 2; xdotool key c; sleep 0.3                # place a wafer block back (slot 2)
xdotool mousemove --window "$win" 320 240 click 1; sleep 0.3   # grab the pointer
xdotool mousemove_relative -- 80 0; sleep 0.5           # turn right
xdotool key k; sleep 0.5                               # save
xdotool key q
wait $game || true
kill $xvfb 2>/dev/null || true
wait $xvfb 2>/dev/null || true
grep -E "WD_MSG|WD_DIG|WD_PLACE|WD_EXIT" xtest.log
size=$(wc -c < xtest.wds)
echo "save size: $size"
grep -q "WD_MSG SAVED" xtest.log && grep -q "^WD_DIG " xtest.log && grep -q "^WD_PLACE " xtest.log && [ "$size" -gt 121 ] && echo "XTEST PASSED" || { echo "XTEST FAILED"; exit 1; }
