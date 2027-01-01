#!/bin/sh
# Builds qemu-system-sparc and qemu-system-sparc64 from a branch of LEMU (the owner's fork,
# hwinther/lemu) for the lab's guest tests of that branch (.github/workflows/sparc-lab-lemu.yml,
# e2e/sparc/README.md "LEMU branches"). Runs as root in the lab image (e2e/sparc/Dockerfile), whose
# pve-qemu-kvm brings the runtime libraries, so the binaries run in the lab image (lemu.Dockerfile
# puts them there).
#
#   lemu.sh <lemu tree> <build dir> <output dir>
#
# <lemu tree>: a checkout of the branch. LEMU is QEMU (11.1.9x) with its own additions; it is not the
# pve-qemu tree and takes no quilt series. The four subprojects the two targets need (keycodemapdb,
# berkeley-softfloat-3, berkeley-testfloat-3, dtc) come from `meson subprojects download` at the
# revisions the tree's subprojects/*.wrap pin, before configure. configure still runs with downloads
# on (its default): with --disable-download its Python venv is set up offline from python/wheels,
# which lacks qemu.qmp and wheel, and configure stops. --disable-werror: gcc 14 warns
# (-Wformat-truncation) in LEMU's system/mcp-image.c. --enable-dbus-display: the record cases feed
# the lab's tone into QEMU's input through the D-Bus display (AUDIO=dbus, scenarios/_sound.py), so a
# tree that can't build it (glib < 2.64 or no gdbus-codegen, from libglib2.0-dev) fails here, not in
# the lab.
#
# Environment: JOBS (default: nproc), PKGVERSION (the suffix `--version` shows, default wsh-lemu).
# Output: <output dir>/bin/qemu-system-sparc, qemu-system-sparc64 and qemu-version.txt (their
# --version), <output dir>/firmware/ the branch's own pc-bios images openbios-sparc32,
# openbios-sparc64, QEMU,tcx.bin and QEMU,cgthree.bin, and Sun's OpenBoot ultra5-obp-3.31.bin when
# the branch has it (LEMU since e4822c91a6; the same image as the one pve-qemu-kvm installs from
# submodules/sparc, which an older branch keeps using), and in the same way the Ultra 2's OpenBoot
# ultra2-obp-3.25.bin and openbios-sun4v (-M sun4v-ldom). The FCode of two devices, QEMU,ffb.bin (the
# Creator3D) and QEMU,hme.bin (a sunhme on PCI), is copied when the branch has it too, but never taken from the
# lab image: lemu.Dockerfile removes the image's copies, so a branch without one runs without one.
set -eu
TREE=$(cd "$1" && pwd)
mkdir -p "$2" "$3/bin" "$3/firmware"
BUILD=$(cd "$2" && pwd)
OUT=$(cd "$3" && pwd)
JOBS=${JOBS:-$(nproc)}
PKGVERSION=${PKGVERSION:-wsh-lemu}
FIRMWARE="openbios-sparc32 openbios-sparc64 QEMU,tcx.bin QEMU,cgthree.bin"
FIRMWARE_OPTIONAL="ultra5-obp-3.31.bin ultra2-obp-3.25.bin openbios-sun4v"
FIRMWARE_OWN="QEMU,ffb.bin QEMU,hme.bin"

log() { printf '%s\n' "lemu: $*" >&2; }

[ -f "$TREE/VERSION" ] && [ -f "$TREE/configure" ] || { log "$TREE is no QEMU tree"; exit 1; }
for f in $FIRMWARE; do
	[ -s "$TREE/pc-bios/$f" ] || { log "the branch has no pc-bios/$f"; exit 1; }
done

apt-get update -qq
# meson (Debian's) only for `meson subprojects download`: configure sets up the tree's own meson
apt-get install -y -qq --no-install-recommends build-essential ninja-build python3 python3-venv pkg-config \
	libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev libpng-dev libslirp-dev flex bison \
	libsystemd-dev uuid-dev meson git ca-certificates >/dev/null
git config --global --add safe.directory '*'

cd "$TREE"
meson subprojects download keycodemapdb berkeley-softfloat-3 berkeley-testfloat-3 dtc >&2
log "QEMU $(cat VERSION) at $(git rev-parse HEAD 2>/dev/null || echo '?')"

cd "$BUILD"
nice -n 10 "$TREE/configure" --target-list=sparc-softmmu,sparc64-softmmu \
	--disable-docs --disable-werror --disable-gtk --disable-sdl --disable-opengl --disable-capstone \
	--enable-png --enable-slirp --enable-dbus-display --with-pkgversion="$PKGVERSION" >/dev/null
nice -n 10 ninja -j"$JOBS" qemu-system-sparc qemu-system-sparc64

cp qemu-system-sparc qemu-system-sparc64 "$OUT/bin/"
for f in $FIRMWARE; do
	cp "$TREE/pc-bios/$f" "$OUT/firmware/"
done
for f in $FIRMWARE_OPTIONAL; do
	if [ -s "$TREE/pc-bios/$f" ]; then
		cp "$TREE/pc-bios/$f" "$OUT/firmware/"
	else
		log "the branch has no pc-bios/$f: the lab image's stays"
	fi
done
for f in $FIRMWARE_OWN; do
	if [ -s "$TREE/pc-bios/$f" ]; then
		cp "$TREE/pc-bios/$f" "$OUT/firmware/"
	else
		log "the branch has no pc-bios/$f: it runs without"
	fi
done
for b in qemu-system-sparc qemu-system-sparc64; do
	"$OUT/bin/$b" --version | head -n 1
done > "$OUT/bin/qemu-version.txt"
cat "$OUT/bin/qemu-version.txt" >&2
