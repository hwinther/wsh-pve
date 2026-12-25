#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Deterministic screenshots and a benchmark with the headless build.
# Each shot is rendered twice; the two files must be identical.
set -e
mkdir -p shots
run() {
    name=$1; shift
    ./waferdeep-headless -w 640x480 "$@" -shot shots/$name.png
    ./waferdeep-headless -w 640x480 "$@" -shot shots/$name.again.png >/dev/null
    if cmp -s shots/$name.png shots/$name.again.png; then
        echo "WD_DETERMINISTIC $name ok $(md5sum < shots/$name.png | cut -c1-12)"
    else
        echo "WD_DETERMINISTIC $name DIFFERS"; exit 1
    fi
    rm shots/$name.again.png
}
run spire-day -cam 0 -tod 14000
run spire-night -cam 0 -tod 52000 -lit 5
run cave -cam 1 -tod 14000
run overview-dusk -cam 2 -tod 33200 -v 4
# the ending: the lit spire's beam by day and night, from afar, and the summary
run spire-lit-day -cam 0 -tod 14000 -lit 8
run spire-lit-night -cam 0 -tod 52000 -lit 8
run overview-lit-night -cam 2 -tod 52000 -v 4 -lit 8
run ending-summary -cam 3 -tod 52000 -lit 8 -ending
run spire-day-naive -cam 0 -tod 14000 -naive
echo "WD_GREEDY_VS_NAIVE $(python3 scripts/pngdiff.py shots/spire-day.png shots/spire-day-naive.png)"
# cave culling must not change these views (the camera is above ground, holes would show)
for v in spire-day overview-dusk; do
    ./waferdeep-headless -w 640x480 $(grep -o "^run $v .*" "$0" | cut -d' ' -f3-) -u -shot shots/$v.nocull.png >/dev/null
    echo "WD_CAVECULL $v $(python3 scripts/pngdiff.py shots/$v.png shots/$v.nocull.png)"
    ./waferdeep-headless -w 640x480 $(grep -o "^run $v .*" "$0" | cut -d' ' -f3-) -D -shot shots/$v.nocull.png >/dev/null
    echo "WD_DIRCULL $v $(python3 scripts/pngdiff.py shots/$v.png shots/$v.nocull.png)"
    rm shots/$v.nocull.png
done
./waferdeep-headless -wav shots/sfx.wav
for vd in 2 3 4; do ./waferdeep-headless -w 640x480 -v $vd -bench 120; done
# the beam's cost: the same orbit with the spire lit
./waferdeep-headless -w 640x480 -v 1 -bench 120 | grep -E "BENCH"
./waferdeep-headless -w 640x480 -v 1 -bench 120 -lit 8 | grep -E "BENCH"
./waferdeep-headless -w 640x480 -v 3 -bench 120 -D | grep -E "BENCH"
./waferdeep-headless -w 640x480 -v 3 -bench 120 -u -D | grep -E "BENCH"
./waferdeep-headless -w 640x480 -v 3 -bench 120 -naive -u -D | grep -E "BENCH"
