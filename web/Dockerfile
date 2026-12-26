# Browser SPARC: QEMU for WebAssembly (wasm64, TCG interpreter) for the four machines wisp runs on
# (qemu-system-sparc SS-5, -sparc64 sun4u, -x86_64 pc, -aarch64 virt), their firmware, wisp's kernels
# and xterm.js, for the page in docs/public/browser-sparc/. Everything comes from Debian packages
# (Debian's emscripten, Debian source packages for QEMU and its libraries, Debian's xterm.js and
# kernel source) and from the project's own apt repository (OpenBIOS and SeaBIOS from pve-qemu-kvm).
#
# Build context: the repository root, with the pve-qemu submodule checked out (its patches):
#   git submodule update --init submodules/pve-qemu
#   docker build -f web/Dockerfile --target dist -o web/dist .
# or web/build.sh, which also copies the result next to the page.
#
# Emscripten: QEMU 11.1's wasm64 build needs a recent one (its CI uses emsdk 4.0.10; trixie has 3.1.69),
# so the toolchain stage takes emscripten 6.0.5 from sid. Its dependencies (clang-21, python3.14,
# nodejs) come from sid with it, so the build tools are taken from sid as well. Debian's QEMU source
# (+ds) has no prebuilt Python wheels, firmware or device trees, so meson and QEMU's Python tooling
# come from Debian packages and the device trees are compiled (device-tree-compiler).
#
# sid comes from snapshot.debian.org at a fixed date (SID_SNAPSHOT): the build pins exact versions
# from it (QEMU and libffi in scripts/build-qemu.sh and build-deps.sh), which sid itself drops
# within weeks, and Emscripten's next major version would come in unannounced. Move the date and
# the pins together.
#
# The snapshot stage boots wisp to its prompt on native QEMUs built from the same tree and saves each
# machine as a migration stream, which the page loads with -incoming instead of booting (2.5 minutes
# of OpenBIOS and Linux under the interpreter in a browser on the SS-5, under a second resumed).
# The machines' options are in docs/public/browser-sparc/machines.json, which the page and the
# snapshot scripts both read.
#
# The display modes (phase 2: a canvas, web/patches/emscripten-display.patch) add wisp's
# framebuffer kernels (kernel-fb) for the four machines, and a games disk for them: fbDOOM
# for sun4u, the PC and Arm virt, built from the pinned source with e2e/wisp/doom/'s patches (with Debian's
# glibc compilers: the uClibc-ng toolchains of the wisp-fb release are images of their own) and
# Freedoom 0.13.0, both fetched and checked against e2e/wisp/doom/fetch.py's pinned SHA-256, and
# wshdemo (e2e/3dfx/demo) for all four, laid out by e2e/wisp/games.py.
ARG DEBIAN=debian:13
ARG SID_SNAPSHOT=20261124T150000Z

FROM ${DEBIAN} AS toolchain
ARG SID_SNAPSHOT
ENV DEBIAN_FRONTEND=noninteractive
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/debian.sources \
    && printf 'Types: deb deb-src\nURIs: http://snapshot.debian.org/archive/debian/%s\nSuites: sid\nComponents: main\nCheck-Valid-Until: no\nSigned-By: /usr/share/keyrings/debian-archive-keyring.pgp\n' "$SID_SNAPSHOT" \
        > /etc/apt/sources.list.d/sid.sources \
    && printf 'Package: *\nPin: release n=sid\nPin-Priority: 100\n' > /etc/apt/preferences.d/sid \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes -t sid emscripten meson ninja-build pkgconf \
        autoconf automake libtool libltdl-dev bison flex python3-venv libglib2.0-dev-bin git patch \
        python3-pycotap python3-qemu-qmp python3-setuptools python3-wheel python3-pip gcc libc6-dev \
        libglib2.0-dev zlib1g-dev libfdt-dev device-tree-compiler dpkg-dev xz-utils ca-certificates \
    && emcc --version | head -n 1

# JOBS, here and in the stages below: the parallel jobs (default: every processor).
FROM toolchain AS deps
ARG JOBS
COPY web/scripts/build-deps.sh /usr/local/bin/
RUN JOBS=${JOBS:-$(nproc)} build-deps.sh /work/deps && rm -rf /work/deps

# TCG: the WebAssembly build's TCG backend, tci (the interpreter) or wasm (web/patches/wasm-tcg/,
# the WebAssembly-emitting backend; the files keep their names, so a build is one or the other).
FROM deps AS qemu
ARG TCG=tci
ARG JOBS
COPY web/scripts/build-qemu.sh /usr/local/bin/
COPY submodules/pve-qemu.patch /src/pve-qemu.patch
COPY submodules/pve-qemu/debian/patches/ /src/pve-patches/
COPY web/patches/ /src/web-patches/
COPY web/devices/ /src/web-devices/
RUN TCG=$TCG JOBS=${JOBS:-$(nproc)} build-qemu.sh /work/qemu /src/pve-qemu.patch /out /native && rm -rf /work/qemu

# wisp's kernels with its interactive shell (e2e/wisp) for the four machines, as e2e/wisp/Dockerfile
# builds them: tier 1 for the serial shell, and kernel-fb (TIER_FB=1, without tier 2's own image)
# for the display modes. The SS-5's is uniprocessor
# (TIER_FB_UP=1): the SMP one's ticks overflow its stack under the interpreter in a browser.
# Arm virt's has a 100 Hz tick instead of 250 (TIER_FB_HZ100=1): there the interpreter spends nearly
# all its time on the ticks otherwise.
FROM ${DEBIAN} AS kernel
ARG JOBS
ENV DEBIAN_FRONTEND=noninteractive
RUN echo 'deb http://deb.debian.org/debian trixie-backports main' > /etc/apt/sources.list.d/backports.list \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes python3 make bc bison flex cpio rsync xz-utils \
        libelf-dev libssl-dev gcc libc6-dev gcc-sparc64-linux-gnu gcc-aarch64-linux-gnu patch \
    && apt-get install --no-install-recommends --assume-yes -t trixie-backports linux-source-7.3
COPY e2e/wisp/ /wisp/
RUN cd /wisp && TIER2=0 TIER_FB=1 TIER_FB_UP=1 TIER_FB_HZ100=1 JOBS=${JOBS:-$(nproc)} ./build.sh sparc32 sparc64 x86_64 aarch64 \
    && mkdir /kernels && for a in sparc32 sparc64 x86_64 aarch64; do \
        cp "out/$a/kernel" "/kernels/wisp-$a-kernel" && echo "wisp $a kernel: $(cat "out/$a/sizes")"; \
    done > /kernels-versions.txt \
    && for fb in sparc32 sparc64 x86_64 aarch64; do cp "out/$fb/kernel-fb" "/kernels/wisp-$fb-kernel-fb"; done

# wshdemo (e2e/3dfx/demo: the lit cube, the tunnel and the plasma through the software renderer
# e2e/3dfx/soft, with its frame rate on the screen and on the serial console) for the four machines,
# built by e2e/3dfx/demo/build-wisp.sh static against the nolibc and UAPI headers each
# wisp kernel's init was built with (out/<arch>/sysroot.tar.xz), with the kernel stage's compilers.
# The x86_64 build also runs `wshdemo -headless -check` here.
FROM kernel AS wshdemo
COPY e2e/3dfx/demo/ /src/e2e/3dfx/demo/
COPY e2e/3dfx/soft/ /src/e2e/3dfx/soft/
COPY e2e/3dfx/audio/ /src/e2e/3dfx/audio/
COPY e2e/wisp/audiosig.h /src/e2e/wisp/audiosig.h
RUN for d in sparc32 sparc64 x86_64 aarch64; do \
        sh /src/e2e/3dfx/demo/build-wisp.sh "$d" /wshdemo "/wisp/out/$d/sysroot.tar.xz" || exit 1; \
    done

# The games disk for the display modes: fbdoom for sun4u, the PC and Arm virt (static, glibc; the SS-5
# would need the uClibc-ng toolchain), both Freedoom WADs with Freedoom's licence and wshdemo for all
# four machines, laid out by e2e/wisp/games.py as for wsh-lab wisp-vm; fbdoom-source.tar.gz is
# the corresponding source of the GPL-2.0 executables (the pinned archive, the patches, build.sh), as
# in the wisp-fb release. wshdemo's source is this repository's e2e/3dfx (GPL-3).
FROM ${DEBIAN} AS games
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes python3 make patch gcc libc6-dev \
        gcc-sparc64-linux-gnu libc6-dev-sparc64-cross gcc-aarch64-linux-gnu libc6-dev-arm64-cross \
        squashfs-tools ca-certificates
COPY e2e/wisp/ /wisp/
COPY --from=wshdemo /wshdemo/ /inputs/wshdemo/
RUN mkdir -p /inputs /games /tmp/src/fbdoom-source && python3 /wisp/doom/fetch.py /inputs \
    && FBDOOM_CROSS=x86_64-linux-gnu- sh /wisp/doom/build.sh x86_64 /inputs/fbDOOM-*.tar.gz /inputs/fbdoom-x86_64 \
    && sh /wisp/doom/build.sh sparc64 /inputs/fbDOOM-*.tar.gz /inputs/fbdoom-sparc64 \
    && FBDOOM_CROSS=aarch64-linux-gnu- sh /wisp/doom/build.sh aarch64 /inputs/fbDOOM-*.tar.gz /inputs/fbdoom-aarch64 \
    && cd /wisp && python3 games.py --binary x86_64=/inputs/fbdoom-x86_64 \
        --binary sparc64=/inputs/fbdoom-sparc64 --binary aarch64=/inputs/fbdoom-aarch64 \
        --wshdemo sparc32=/inputs/wshdemo/wshdemo-sparc32 --wshdemo sparc64=/inputs/wshdemo/wshdemo-sparc64 \
        --wshdemo x86_64=/inputs/wshdemo/wshdemo-x86_64 --wshdemo aarch64=/inputs/wshdemo/wshdemo-aarch64 \
        --cache /inputs --output /games/wisp-games.squashfs \
    && cp /inputs/fbDOOM-*.tar.gz /wisp/doom/build.sh /wisp/doom/README.md /tmp/src/fbdoom-source/ \
    && cp -r /wisp/doom/patches /tmp/src/fbdoom-source/ \
    && tar -C /tmp/src --owner=0 --group=0 --numeric-owner --mtime=@0 -czf /games/fbdoom-source.tar.gz fbdoom-source \
    && ls /inputs/fbDOOM-*.tar.gz /inputs/freedoom-*.zip | sed 's|.*/|games disk: |' > /games/versions-games.txt \
    && for d in /inputs/wshdemo/wshdemo-*; do echo "games disk: ${d##*/} $(sha256sum < "$d" | cut -c1-16)"; done >> /games/versions-games.txt

# The firmware from the published pve-qemu-kvm (the project's own patched build, the files a PVE VM
# uses): OpenBIOS for sparc32 and sparc64, SeaBIOS and the option ROMs QEMU's PC loads with -kernel
# (linuxboot_dma.bin) and always (kvmvapic.bin); the Arm virt machine boots its kernel directly. The
# displays have a ROM each: the cg3's and the Creator3D's FCode (QEMU,cgthree.bin and QEMU,ffb.bin,
# without the comma here because release assets can't have one; OpenBIOS runs the Creator3D's since
# its patch 0054) and the std VGA's BIOS, without which QEMU doesn't start (virt's bochs-display runs
# without one, romfile=: there is no firmware to run it). And xterm.js from
# Debian's libjs-xterm. Unpacked from the .debs without installing them.
FROM ${DEBIAN} AS files
ARG SID_SNAPSHOT
ENV DEBIAN_FRONTEND=noninteractive
COPY repo/conf/wsh-pve.gpg.key /tmp/wsh-pve.gpg.key
RUN apt-get update && apt-get install --no-install-recommends --assume-yes gnupg ca-certificates \
    && gpg --dearmor < /tmp/wsh-pve.gpg.key > /usr/share/keyrings/wsh-pve.gpg \
    && printf 'Types: deb\nURIs: https://debian.wshosting.no/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/wsh-pve.gpg\n' \
        > /etc/apt/sources.list.d/wsh-pve.sources \
    && printf 'Types: deb\nURIs: http://snapshot.debian.org/archive/debian/%s\nSuites: sid\nComponents: main\nCheck-Valid-Until: no\nSigned-By: /usr/share/keyrings/debian-archive-keyring.pgp\n' "$SID_SNAPSHOT" \
        > /etc/apt/sources.list.d/sid.sources \
    && printf 'Package: *\nPin: release n=sid\nPin-Priority: 100\n' > /etc/apt/preferences.d/sid \
    && apt-get update \
    && mkdir -p /files /tmp/debs && cd /tmp/debs \
    && apt-get download pve-qemu-kvm/trixie libjs-xterm/sid \
    && for d in ./*.deb; do dpkg-deb -x "$d" /tmp/root; done \
    && for f in openbios-sparc32 openbios-sparc64 bios-256k.bin linuxboot_dma.bin kvmvapic.bin \
        vgabios-stdvga.bin; do cp "/tmp/root/usr/share/kvm/$f" /files/; done \
    && cp /tmp/root/usr/share/kvm/QEMU,cgthree.bin /files/qemu-cgthree.bin \
    && cp /tmp/root/usr/share/kvm/QEMU,ffb.bin /files/qemu-ffb.bin \
    && cp /tmp/root/usr/share/javascript/xterm/xterm/lib/xterm.js \
        /tmp/root/usr/share/javascript/xterm/xterm/css/xterm.css /files/ \
    && for d in ./*.deb; do dpkg-deb -W --showformat='${Package} ${Version}\n' "$d"; done > /files/versions-files.txt

# Each machine at wisp's first prompt, booted with the page's options (make-snapshot.py), and the
# console transcript up to there. clock-check.py then resumes each with QEMU's main loop held up and
# fails the build if the guest's clock falls behind (web/patches/slavio-timer-missed-ticks.patch
# for the SS-5; the others keep time from clocks that read the virtual clock).
FROM qemu AS snapshot
COPY web/scripts/make-snapshot.py web/scripts/clock-check.py /usr/local/bin/
COPY docs/public/browser-sparc/machines.json /src/machines.json
COPY --from=kernel /kernels/ /page/
COPY --from=files /files/ /page/
COPY --from=games /games/wisp-games.squashfs /page/
# The interpreter is too slow to mix sound (a frame of wshdemo would take a minute): no cards there.
ARG TCG=tci
RUN if [ "$TCG" = wasm ]; then export SOUND=1; else export SOUND=0; fi; \
    for a in sparc32 sparc64 x86_64 aarch64; do \
        make-snapshot.py /src/machines.json "$a/all" /native /page /snap \
        && clock-check.py /src/machines.json "$a/all" /native /snap || exit 1; done

# The page's binary files (the assets of the `browser-sparc` release, see docs/public/browser-sparc/)
# and versions.txt with what went into them. The page looks for its audiodev line
# (web/patches/emscripten-sound.patch), which only a TCG=wasm build has: without it, it starts the
# machines without their sound cards, as their snapshots are then.
FROM ${DEBIAN} AS bundle
ARG TCG=tci
COPY --from=qemu /out/ /bundle/
COPY --from=kernel /kernels/ /bundle/
COPY --from=kernel /kernels-versions.txt /tmp/
COPY --from=files /files/ /tmp/files/
COPY --from=snapshot /snap/ /bundle/
COPY --from=games /games/wisp-games.squashfs /games/fbdoom-source.tar.gz /bundle/
COPY --from=games /games/versions-games.txt /tmp/
RUN cd /tmp/files && cp openbios-sparc32 openbios-sparc64 bios-256k.bin linuxboot_dma.bin kvmvapic.bin \
        vgabios-stdvga.bin qemu-cgthree.bin qemu-ffb.bin xterm.js xterm.css /bundle/ \
    && if [ "$TCG" = wasm ]; then echo 'audiodev: emscripten' >> /bundle/versions.txt; fi \
    && cat /tmp/kernels-versions.txt versions-files.txt /tmp/versions-games.txt >> /bundle/versions.txt \
    && cd /bundle && sha256sum qemu-system-* openbios-* *.bin wisp-* xterm.* fbdoom-* > SHA256SUMS \
    && ls -l /bundle && cat /bundle/versions.txt

FROM scratch AS dist
COPY --from=bundle /bundle/ /
