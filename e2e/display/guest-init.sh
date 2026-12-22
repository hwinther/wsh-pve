#!/bin/busybox sh
# /init of the Linux guest of the x86 display matrix (e2e/display/display_matrix.py): a Debian kernel
# and this initramfs (busybox, kmstest and the DRM modules, build-guests.sh), no install.
#
# Kernel command line:
#   wsh.mods=a,b   module lists to load (/mods/<name>.list, made at build time with their
#                  dependencies in load order), e.g. bochs or virtio-gpu; none = text only
#   wsh.heads=N    after kmstest's modes, force the first N connectors on (sysfs status) and show
#                  one picture on each at once (`kmstest heads N`): QXL's extra monitors
#   wsh.fb=a,b     fbdev instead of DRM: modules to load (cirrusfb, vga16fb; vesafb is built in and
#                  takes the mode the kernel's boot set, vga=), then fbtest on /dev/fb0
#
# Phases, each a line on the serial console ending in " ready", after which the guest waits for a
# line from the harness (screendump and VNC frame taken):
#   text   the boot screen, VGA text before any DRM driver (720x400)
#   kmsN   kmstest's modes (kmstest.c)
# then powers off.
/bin/busybox --install -s /bin
export PATH=/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev

echo "DISPLAYTEST phase=text ready"
read -r _

mods=$(sed -n 's/.*wsh\.mods=\([^ ]*\).*/\1/p' /proc/cmdline | tr ',' ' ')
for m in $mods; do
    if [ ! -f "/mods/$m.list" ]; then
        echo "DISPLAYTEST note: no module list $m"
        continue
    fi
    while read -r ko args; do
        name=$(basename "$ko" .ko | tr - _)
        [ -d "/sys/module/$name" ] && continue  # a dependency of an earlier list
        insmod "$ko" $args 2>/dev/null || echo "DISPLAYTEST insmod failed: $ko"
    done < "/mods/$m.list"
done

if [ -n "$mods" ]; then
    i=0
    while [ ! -e /dev/dri/card0 ] && [ $i -lt 50 ]; do
        sleep 0.2
        i=$((i + 1))
    done
    sleep 1  # fbdev emulation takes the screen first; let it settle
    for f in /sys/class/drm/card0-*/status; do
        [ -e "$f" ] && echo "DISPLAYTEST connector $(basename "$(dirname "$f")") $(cat "$f")"
    done
    /bin/kmstest
    heads=$(sed -n 's/.*wsh\.heads=\([0-9]*\).*/\1/p' /proc/cmdline)
    if [ -n "$heads" ]; then
        n=0
        for f in $(ls -d /sys/class/drm/card0-*); do
            [ -e "$f/status" ] || continue
            n=$((n + 1))
            [ $n -le "$heads" ] && echo on > "$f/status"
        done
        sleep 1
        /bin/kmstest heads "$heads"
    fi
fi

fbmods=$(sed -n 's/.*wsh\.fb=\([^ ]*\).*/\1/p' /proc/cmdline | tr ',' ' ')
if [ -n "$fbmods" ]; then
    for m in $fbmods; do
        [ "$m" = vesafb ] && continue
        if [ -f "/mods/$m.list" ]; then
            while read -r ko args; do
                name=$(basename "$ko" .ko | tr - _)
                [ -d "/sys/module/$name" ] && continue
                insmod "$ko" $args 2>/dev/null || echo "DISPLAYTEST insmod failed: $ko"
            done < "/mods/$m.list"
        else
            echo "DISPLAYTEST note: no module list $m"
        fi
    done
    i=0
    while [ ! -e /dev/fb0 ] && [ $i -lt 25 ]; do
        sleep 0.2
        i=$((i + 1))
    done
    sleep 1
    [ -e /dev/fb0 ] || echo "DISPLAYTEST note: no /dev/fb0; platform devices: $(ls /sys/bus/platform/devices | tr '\n' ' ')"
    [ -e /dev/fb0 ] || echo "DISPLAYTEST note: modules $(cut -d' ' -f1 /proc/modules | tr '\n' ' ') screen_info $(hexdump -n 16 -e '16/1 "%02x"' /sys/kernel/boot_params/data 2>/dev/null)"
    drv=$(readlink /sys/class/graphics/fb0/device/driver 2>/dev/null)
    echo "DISPLAYTEST fbdrv ${drv##*/} name=$(cat /sys/class/graphics/fb0/name 2>/dev/null)"
    /bin/fbtest
fi
echo "DISPLAYTEST done"
sync
poweroff -f
