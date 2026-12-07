# SoftGPU's guest components for Windows 98 on qemu-3dfx, built from source: VMDisp9x (the display
# driver for QEMU's std VGA) with Open Watcom 1.9, VMHAL9x (its DirectDraw HAL) and Wine9x (WineD3D
# for DirectDraw and Direct3D 6 to 9) with mingw-w64 and NASM, wsh-pve's SGINST.EXE (the unattended
# installer), into one ISO and the corresponding source (retro-drivers/softgpu/build.sh). Build
# context: retro-drivers/softgpu/.
#
#   docker build -f retro-drivers/softgpu/Dockerfile --output type=local,dest=build/retro-drivers-softgpu retro-drivers/softgpu
#   (make retro-drivers-softgpu)
#
# Pins: the Debian image by digest and the toolchain packages by version (below), the upstream
# commits and the Open Watcom installer's sha256 in upstream.env, checked here. Not built: Mesa9x (the
# software renderer and the VMware SVGA3D driver: on qemu-3dfx OpenGL goes to the host through the
# qemu-3dfx drivers' qmfxgl32.dll), OpenGlide9x (qemu-3dfx has its own Glide) and SoftGPU's installer,
# which also installs Microsoft's redistributables (DirectX, the VC6 runtime, OpenGL95, DCOM95):
# nothing from Microsoft is on the media (check_media.py).
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2 AS build
ENV DEBIAN_FRONTEND=noninteractive
# mingw-w64 (GCC 14, win32 threads: the variant that needs no winpthread DLL) for i686, NASM, gcc
# for the build tools (fixlink, makeshared), make, Python, xorriso for the ISO, git and curl for the
# sources
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes \
       gcc-mingw-w64-i686-win32=14.2.0-19+27+b1 binutils-mingw-w64-i686=2.44-3+12+b1 \
       mingw-w64-i686-dev=12.0.0-5 nasm=2.16.03-1 \
       gcc libc6-dev make python3 xorriso git ca-certificates curl xz-utils \
    && rm -rf /var/lib/apt/lists/*
COPY upstream.env /sg/upstream.env
# Open Watcom 1.9: its Linux installer is an ELF program with a zip archive appended; only the Linux
# tools (static i386 programs), the headers and the 16/32-bit libraries are taken out of the zip
RUN . /sg/upstream.env \
    && curl -fsSL --retry 3 -o /tmp/ow "$OW_URL" \
    && echo "$OW_SHA256  /tmp/ow" | sha256sum -c - \
    && python3 -c 'import sys, zipfile; z = zipfile.ZipFile(sys.argv[1]); \
[z.extract(i, "/opt/watcom") for i in z.infolist() if i.filename.split("/")[0] in ("binl", "h", "lib286", "lib386")]' /tmp/ow \
    && chmod 755 /opt/watcom/binl/* \
    && rm /tmp/ow
# The upstream repositories at their pinned commits, with the submodules their gitlinks pin (full
# clones: the commit need not be a branch tip)
RUN . /sg/upstream.env \
    && for r in "vmdisp9x $VMDISP9X_URL $VMDISP9X_COMMIT" "vmhal9x $VMHAL9X_URL $VMHAL9X_COMMIT" \
                "wine9x $WINE9X_URL $WINE9X_COMMIT"; do \
         set -- $r; git clone --quiet "$2" "/upstream/$1" && git -C "/upstream/$1" checkout --quiet "$3" \
         && git -C "/upstream/$1" submodule update --init --quiet || exit 1; \
       done
COPY Dockerfile build.sh check_media.py mkinf.py sginst.c /sg/
RUN sh /sg/build.sh /out

FROM scratch
COPY --from=build /out/ /
