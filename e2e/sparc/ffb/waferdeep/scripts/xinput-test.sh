#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Drives the X11 build under Xvfb with xdotool: walk, look down, dig, place,
# grab the mouse and turn, save, quit. Checks the save file and the messages.
# Then the ending: with seven sockets lit (-lit 7) and endless blocks (-c), set
# the eighth shard, wait for the summary, close it with a key, play on, save
# and load. Checks the WD_WIN and WD_ENDING lines and the won state in the save.
set -e
Xvfb :9 -screen 0 1024x768x24 >/dev/null 2>&1 &
xvfb=$!
sleep 2
export DISPLAY=:9
# Waits until the game's loop runs (its first message) and has had a second at
# nearly its 30 frames/s, then focuses its window. A fixed sleep was not enough
# on a slow runner: keys sent earlier were lost, or held for so few frames that
# the player stayed at the socket ring.
ready() {
    i=0
    while ! grep -q "^WD_MSG FIND LUMEN" "$1" 2>/dev/null && [ $i -lt 200 ]; do
        sleep 0.1
        i=$((i + 1))
    done
    i=0
    while ! grep -qE "^WD_STATS fps=(2[5-9]|[3-9][0-9]) " "$1" && [ $i -lt 200 ]; do
        sleep 0.1
        i=$((i + 1))
    done
    win=$(xdotool search --onlyvisible --name "Wafer Deep" | head -1)
    xdotool windowfocus --sync "$win" || true
}
rm -f xtest.wds
# each game gets at most a minute, so a lost key fails the test instead of hanging it
timeout 60 ./waferdeep -q -s -o xtest.wds -r 30 > xtest.log 2>&1 &
game=$!
ready xtest.log
xdotool keydown s; sleep 0.4; xdotool keyup s          # step back from the socket ring
xdotool keydown Down; sleep 0.5; xdotool keyup Down    # look down at the ground ahead
xdotool key x; sleep 0.3                               # dig a wafer block
xdotool key 2; xdotool key c; sleep 0.3                # place a wafer block back (slot 2)
xdotool mousemove --window "$win" 320 240 click 1; sleep 0.3   # grab the pointer
xdotool mousemove_relative -- 80 0; sleep 0.5           # turn right
xdotool key k; sleep 0.5                               # save
xdotool key q
wait $game || true
grep -E "WD_MSG|WD_DIG|WD_PLACE|WD_EXIT" xtest.log || true
size=$(wc -c < xtest.wds)
echo "save size: $size"
ok=1
grep -q "WD_MSG SAVED" xtest.log && grep -q "^WD_DIG " xtest.log && grep -q "^WD_PLACE " xtest.log && [ "$size" -gt 147 ] || ok=0

# the ending
rm -f xend.wds
timeout 60 ./waferdeep -q -s -c -lit 7 -o xend.wds -r 30 > xend.log 2>&1 &
game=$!
ready xend.log
xdotool keydown Down; sleep 0.35; xdotool keyup Down   # look down at the last socket
xdotool key c; sleep 3.6                               # set the eighth shard; the summary comes up
xdotool key space; sleep 0.3                           # any key closes it
xdotool key c; sleep 0.3                               # play on: a brick on the lit socket
xdotool key x; sleep 0.3                               # and dig it again
xdotool key k; sleep 0.5                               # save
xdotool key l; sleep 0.5                               # load: still won
xdotool key q
wait $game || true
kill $xvfb 2>/dev/null || true
wait $xvfb 2>/dev/null || true
grep -E "WD_MSG|WD_WIN|WD_ENDING|WD_SUMMARY|WD_DIG|WD_PLACE|WD_LOAD|WD_EXIT" xend.log || true
# the save: version 2, and the won byte after the inventory
head=$(od -An -tu1 -j4 -N2 xend.wds | tr -s ' ')
wonb=$(od -An -tu1 -j74 -N1 xend.wds | tr -d ' ')
echo "ending save: version bytes$head, won $wonb"
grep -q "^WD_MSG SPIRE 8/8" xend.log && grep -q "^WD_WIN .*shards=8" xend.log &&
    grep -q "^WD_ENDING shown" xend.log && grep -q "^WD_SUMMARY SHARDS SET .*8/8" xend.log &&
    grep -q "^WD_ENDING dismissed" xend.log && grep -q "^WD_PLACE " xend.log &&
    grep -q "^WD_DIG " xend.log && grep -q "^WD_LOAD won=1" xend.log &&
    [ "$head" = " 0 2" ] && [ "$wonb" = 1 ] || ok=0
[ $ok = 1 ] && echo "XTEST PASSED" || { echo "XTEST FAILED"; tail -n 40 xtest.log xend.log; exit 1; }
