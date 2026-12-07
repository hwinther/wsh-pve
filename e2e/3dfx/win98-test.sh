#!/usr/bin/env bash
# The qemu-3dfx pass-through in a real Windows 98 SE guest (e2e/3dfx/win98/): builds the test image,
# fetches the guest drivers that match the binary under test (the qemu-3dfx-drivers-<rev> release of
# this repository) and runs the harness (win98_test.py) in a container. The Windows disk is the
# operator's own, installed in a PVE VM with `cpu: pentium3`, 512 MB, `scsihw: lsi` with the disk on
# scsi0, `vga: std,mesa=1`, an rtl8139 NIC and AC97 (raw, one FAT32 partition); it is only read, and
# nothing from it leaves PRIVATE (see the 3dfx guide, "Testing in Windows 98").
#
#   e2e/3dfx/win98-test.sh --template DISK.raw --out OUT --private PRIVATE [options] [-- harness options]
#
#   --template FILE   the installed Windows 98 SE disk (read only)
#   --out DIR         logs and the summary: our own text only, fit for an upload
#   --private DIR     the disk copy and the screendumps (they show Windows: keep them on this host)
#   --qemu-bin FILE   test this qemu-system-x86_64-3dfx (e.g. scripts/check-qemu-3dfx-build.sh --out)
#                     instead of the published pve-qemu-kvm's; it is installed over the published one
#   --drivers ZIP     the guest drivers (default: gh release download qemu-3dfx-drivers-<rev>, the
#                     revision the binary names; needs gh and a token, GH_TOKEN in CI)
#   --openglide DEB   install this wsh-openglide package over the published one (e.g. one built with
#                     `make wsh-openglide`, for its dmabuf scanout)
#   --image NAME      the test image's tag (default wsh-3dfx-win98:local); --no-build uses it as it is
#   --docker CMD      docker or podman (default docker)
#   --pve CONTAINER   PVE starts the VM: run the harness in this PVE container (e2e/pve/Dockerfile,
#                     privileged) with `qm create`/`qm start` instead of starting QEMU itself. OUT and
#                     PRIVATE must be bind-mounted into it at the same paths (the disk copy is made in
#                     PRIVATE and attached to the VM by its path); the test programs and the harness
#                     are copied in from the test image, mtools is installed with apt, and --qemu-bin
#                     and --openglide are installed in the container. Display vnc or egl only.
#   --vmid N          the VM's ID with --pve (default 9398; must be free)
#   --softgpu ISO     SoftGPU media for the softgpu-* tests (retro-drivers/softgpu's
#                     softgpu-qemu3dfx-<n>.iso); "release" downloads the one win98/softgpu.py pins from
#                     the media release and checks its sha256. Give the tests with
#                     -- --tests softgpu-d3d9,softgpu-d3d8,softgpu-ddraw7,softgpu-opengl (local QEMU only)
#
# Harness options after --: --tests glide2,glide3,opengl (default auto; the demo's demo-glide2,
# demo-glide3 and demo-opengl only when named), --display sdl (starts Xvfb)
# or egl (QEMU's egl-headless display, which takes the Glide frames as a dmabuf; /dev/udmabuf is
# passed to the container when it exists, for Mesa's software renderer on a host without a GPU),
# --accel tcg|kvm, --cpu, --bench N, --timeout S; see win98_test.py --help. /dev/kvm is passed to
# the container when it exists. Exit status: the harness's (0 all passed, 1 a test failed, 2 setup,
# 77 the binary has no qemu-3dfx or can't show it headless).
set -euo pipefail

top=$(cd "$(dirname "$0")/../.." && pwd)
template="" out="" priv="" qbin="" drivers="" openglide="" image="wsh-3dfx-win98:local" build=1 docker=docker
pve="" vmid=9398 softgpu=""
die() { echo "win98-test.sh: $*" >&2; exit 2; }
while [ $# -gt 0 ]; do
    case "$1" in
        --template) template=${2:?}; shift 2 ;;
        --out) out=${2:?}; shift 2 ;;
        --private) priv=${2:?}; shift 2 ;;
        --qemu-bin) qbin=${2:?}; shift 2 ;;
        --drivers) drivers=${2:?}; shift 2 ;;
        --openglide) openglide=${2:?}; shift 2 ;;
        --image) image=${2:?}; shift 2 ;;
        --no-build) build=0; shift ;;
        --docker) docker=${2:?}; shift 2 ;;
        --pve) pve=${2:?}; shift 2 ;;
        --vmid) vmid=${2:?}; shift 2 ;;
        --softgpu) softgpu=${2:?}; shift 2 ;;
        --) shift; break ;;
        -h | --help) sed -n '2,/^set -euo/{/^set -euo/d;s/^# \{0,1\}//;p}' "$0"; exit 0 ;;
        *) die "unknown option '$1' (harness options go after --)" ;;
    esac
done
if [ -z "$template" ] || [ -z "$out" ] || [ -z "$priv" ]; then die "--template, --out and --private are required"; fi
[ -f "$template" ] || die "no template file at $template (docker reads it, so it may be root-only)"
[ -z "$qbin" ] || [ -x "$qbin" ] || die "no executable $qbin"
mkdir -p "$out" "$priv"
out=$(cd "$out" && pwd)
priv=$(cd "$priv" && pwd)
template=$(cd "$(dirname "$template")" && pwd)/$(basename "$template")

if [ "$build" = 1 ]; then
    # --pull refreshes only the base image; the layer that installs pve-qemu-kvm and wsh-openglide
    # stays cached until WSH_PACKAGES changes, so pass the versions the repository publishes now
    # (a run on 11.1.3-3+wsh6 still tested +wsh5's binary from the cache)
    pkgs=$(curl -fsS https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages 2> /dev/null         | awk '/^Package: (pve-qemu-kvm|wsh-openglide)$/ { p = $2 } /^Version:/ && p { printf "%s=%s ", p, $2; p = "" }') || true
    [ -n "$pkgs" ] || pkgs="unknown-$(date +%s)"
    echo "win98-test: building the image for: $pkgs"
    "$docker" build --pull --build-arg "WSH_PACKAGES=$pkgs" -f "$top/e2e/3dfx/win98/Dockerfile" -t "$image" "$top"
fi

mounts=(-v "$template:/w3d-in/template.raw:ro" -v "$out:/w3d-out" -v "$priv:/w3d-private")
install=""
if [ -n "$qbin" ]; then
    qbin=$(cd "$(dirname "$qbin")" && pwd)/$(basename "$qbin")
    mounts+=(-v "$qbin:/w3d-in/qemu-system-x86_64-3dfx:ro")
    # in the published binary's place: QEMU finds its firmware relative to its own path
    install="install -m 755 /w3d-in/qemu-system-x86_64-3dfx /usr/bin/qemu-system-x86_64-3dfx && "
fi
if [ -n "$openglide" ]; then
    [ -r "$openglide" ] || die "no wsh-openglide package at $openglide"
    openglide=$(cd "$(dirname "$openglide")" && pwd)/$(basename "$openglide")
    mounts+=(-v "$openglide:/w3d-in/wsh-openglide.deb:ro")
    install="${install}dpkg -i /w3d-in/wsh-openglide.deb > /dev/null && "
fi
run_in_image() { "$docker" run --rm "${mounts[@]}" --entrypoint sh "$image" -c "$install$1"; }
in_pve() { "$docker" exec -i "$pve" "$@"; }
qemu_version() { if [ -n "$pve" ]; then in_pve qemu-system-x86_64-3dfx --version; else run_in_image "qemu-system-x86_64-3dfx --version"; fi; }

if [ -n "$pve" ]; then
    in_pve test -d "$out" -a -d "$priv" || die "the PVE container $pve doesn't see $out and $priv (bind-mount them at the same paths)"
    if [ -n "$qbin" ]; then
        in_pve sh -c 'cat > /usr/bin/qemu-system-x86_64-3dfx.w3d && chmod 755 /usr/bin/qemu-system-x86_64-3dfx.w3d &&
            mv /usr/bin/qemu-system-x86_64-3dfx.w3d /usr/bin/qemu-system-x86_64-3dfx' < "$qbin"
    fi
    if [ -n "$openglide" ]; then
        in_pve sh -c 'cat > /tmp/wsh-openglide.deb && dpkg -i /tmp/wsh-openglide.deb > /dev/null && rm /tmp/wsh-openglide.deb' < "$openglide"
    fi
fi

# The revision the binary was built from names the guest drivers' release
rev=$(qemu_version | sed -n 's/.*qemu-3dfx@\([0-9a-f]\{7\}\)-.*/\1/p')
if [ -z "$rev" ]; then
    echo "SKIP: the binary has no qemu-3dfx (the optional 3dfx extra is missing)"
    exit 77
fi
if [ -z "$drivers" ]; then
    mkdir -p "$priv/release"
    gh release download "qemu-3dfx-drivers-$rev" -R hwinther/wsh-pve -p "qemu-3dfx-drivers-$rev.zip" \
        -D "$priv/release" --clobber
    drivers=$priv/release/qemu-3dfx-drivers-$rev.zip
fi
[ -r "$drivers" ] || die "no guest drivers at $drivers"
drivers=$(cd "$(dirname "$drivers")" && pwd)/$(basename "$drivers")
mounts+=(-v "$drivers:/w3d-in/drivers.zip:ro")
echo "qemu-3dfx $rev, guest drivers $(basename "$drivers")"

sgarg=()
if [ -n "$softgpu" ]; then
    [ -z "$pve" ] || die "--softgpu runs with the harness's own QEMU, not --pve"
    if [ "$softgpu" = release ]; then
        pin() { python3 -c "import sys; sys.path.insert(0, '$top/e2e/3dfx/win98'); import softgpu; print(softgpu.SOFTGPU_MEDIA['$1'])"; }
        name=$(pin name)
        mkdir -p "$priv/release"
        gh release download media -R hwinther/wsh-pve -p "$name" -D "$priv/release" --clobber
        softgpu=$priv/release/$name
        echo "$(pin sha256)  $softgpu" | sha256sum -c - > /dev/null || die "$name doesn't have the pinned sha256"
    fi
    [ -r "$softgpu" ] || die "no SoftGPU media at $softgpu"
    softgpu=$(cd "$(dirname "$softgpu")" && pwd)/$(basename "$softgpu")
    mounts+=(-v "$softgpu:/w3d-in/$(basename "$softgpu"):ro")
    sgarg=(--softgpu "/w3d-in/$(basename "$softgpu")")
    echo "SoftGPU media $(basename "$softgpu")"
fi

if [ -n "$pve" ]; then
    # The test programs from the image, the harness and the scene from this checkout; mtools from apt
    # (the image has PVE's enterprise repository too, which refuses a node without a subscription)
    in_pve sh -c 'rm -rf /root/w3d && mkdir -p /root/w3d'
    "$docker" run --rm --entrypoint tar "$image" -C /w3d -cf - bin | in_pve tar -xf - -C /root/w3d
    (cd "$top" && tar -cf - e2e/3dfx/win98 packages/wsh-openglide/tests/scene.h packages/wsh-openglide/tests/lfb2d.h) | in_pve tar -xf - -C /root/w3d
    in_pve sh -c 'command -v mcopy > /dev/null || { export DEBIAN_FRONTEND=noninteractive;
        apt-get update -qq 2>&1 | grep -v enterprise.proxmox.com; apt-get install --no-install-recommends --assume-yes -qq mtools > /dev/null; }'
    # This run's copy of the disk, made from the image (the template may be readable by root only)
    echo "win98-test: copying the template to $priv/disk.raw"
    "$docker" run --rm -v "$template:/w3d-in/template.raw:ro" -v "$priv:/w3d-private" --entrypoint cp "$image" \
        --sparse=always /w3d-in/template.raw /w3d-private/disk.raw
    [ "$drivers" = "$priv/drivers.zip" ] || cp "$drivers" "$priv/drivers.zip"
    drivers=$priv/drivers.zip
    status=0
    in_pve python3 /root/w3d/e2e/3dfx/win98/win98_test.py --pve "$vmid" --template "$priv/disk.raw" --in-place \
        --drivers "$drivers" --bin /root/w3d/bin --out "$out" --private "$priv" "$@" || status=$?
    in_pve chmod -R a+rX "$out" || true
    exit "$status"
fi

devices=()
[ ! -e /dev/kvm ] || devices=(--device /dev/kvm)
[ ! -e /dev/udmabuf ] || devices+=(--device /dev/udmabuf)
xvfb=""
case " $* " in
    *" --display sdl "* | *" --display=sdl "*)
        # -extension Composite: a 32-bit visual gives BadMatch (e2e/3dfx/test.sh); a screen larger than
        # the guest's desktop, or the SDL window comes out smaller than it
        xvfb="(Xvfb :42 -screen 0 1920x1200x24 -extension Composite -nolisten tcp > /w3d-out/xvfb.log 2>&1 &) && sleep 2 && export DISPLAY=:42 SDL_VIDEODRIVER=x11 && "
        ;;
esac
status=0
"$docker" run --rm "${devices[@]}" "${mounts[@]}" --entrypoint sh "$image" -c \
    "$install${xvfb}exec python3 /w3d/e2e/3dfx/win98/win98_test.py --template /w3d-in/template.raw \
    --drivers /w3d-in/drivers.zip --out /w3d-out --private /w3d-private \"\$@\"" win98-test "${sgarg[@]}" "$@" || status=$?
# the container wrote as root: the summary and logs readable for the caller (an artifact upload)
"$docker" run --rm -v "$out:/w3d-out" --entrypoint chmod "$image" -R a+rX /w3d-out || true
exit "$status"
