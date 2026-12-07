# The retro driver pack: WINVBE (display), WINUSB (USB, absolute pointer) and WINAUDIO (sound) for DOS
# and Windows 1.x-3.x, built from the pinned upstream commits with Open Watcom v2, NASM, mingw-w64
# (WINVBE.386's x86 emulator) and Python, into three 1.44 MB floppies and the corresponding source
# (retro-drivers/build.sh). Build context: retro-drivers/.
#
#   docker build -f retro-drivers/Dockerfile --output type=local,dest=build/retro-drivers retro-drivers
#   (make retro-drivers)
#
# Pins are in upstream.env: the commits and the Open Watcom archive's sha256, checked here. The
# Microsoft files in WINVBE's repository (WIN1X, WIN2X, WIN30, WIN31: fonts, grabbers, VDDVGA30.386,
# WIN.CNF) stay in the clone: only `git archive` of SRC/ and the licence files is built, there is no
# msfiles/ (so no Microsoft stock bitmaps), and build.sh fails when any file on the media isn't one it
# built or wrote, or has the bytes of a file of those folders. WINAUDIO's src/firmware (Intel and Sound
# Open Firmware DSP binaries, for the Windows 9x package) likewise stays in the clone.
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2 AS build
ENV DEBIAN_FRONTEND=noninteractive
# nasm, python3 (+ PIL for WINVBE's fonts and resources, pefile for its VxD), the DejaVu fonts its
# large system fonts are drawn from, mingw-w64 for i686 (WINVBE.386's emulator), mtools for the
# floppies, git and curl for the sources
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes \
       nasm python3 python3-pil python3-pefile fonts-dejavu-core gcc-mingw-w64-i686 binutils-mingw-w64-i686 \
       mtools git ca-certificates curl xz-utils \
    && rm -rf /var/lib/apt/lists/*
COPY upstream.env /retro/upstream.env
# Open Watcom v2: only the Linux x86-64 tools, the headers and the 16/32-bit libraries
RUN . /retro/upstream.env \
    && curl -fsSL --retry 3 -o /tmp/ow.tar.xz "$OW_URL" \
    && echo "$OW_SHA256  /tmp/ow.tar.xz" | sha256sum -c - \
    && mkdir -p /opt/watcom \
    && tar -xJf /tmp/ow.tar.xz -C /opt/watcom ./binl64 ./h ./lib286 ./lib386 \
    && rm /tmp/ow.tar.xz
# The upstream repositories at their pinned commits (full clones: the commit need not be a branch tip)
RUN . /retro/upstream.env \
    && git clone --quiet "$WINVBE_URL" /upstream/winvbe && git -C /upstream/winvbe checkout --quiet "$WINVBE_COMMIT" \
    && git clone --quiet "$WINUSB_URL" /upstream/winusb && git -C /upstream/winusb checkout --quiet "$WINUSB_COMMIT"     && git clone --quiet "$WINAUDIO_URL" /upstream/winaudio && git -C /upstream/winaudio checkout --quiet "$WINAUDIO_COMMIT"
COPY Dockerfile build.sh check_media.py /retro/
RUN WATCOM=/opt/watcom sh /retro/build.sh /out

FROM scratch
COPY --from=build /out/ /
