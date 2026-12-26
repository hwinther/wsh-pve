# openbios-sparc32 and the cg3 FCode ROM (QEMU,cgthree.bin) built from the OpenBIOS commit that QEMU
# ships, with the patches in patches/. debian/rules (pve-qemu.patch) installs each over QEMU's
# prebuilt image when build/openbios has it.
#
# openbios-sparc64 is built from the same commit as an optional extra: with every patch in patches/
# but the -sun4v- ones, including those named *-sparc64-*, which the sparc32 build leaves out. If that
# build fails the image still has the sparc32 files and no openbios-sparc64, and the package keeps
# QEMU's.
#
# openbios-sun4v, the firmware of -M sun4v-ldom (pve-qemu's sun4v-ldom machine, from LEMU), is
# built from plain OpenBIOS with only the -sun4v- patches (0043, Tiago Costa's sun4v port), as LEMU
# builds it and as its author tested it. It is an optional extra too: if it fails the package
# has no openbios-sun4v and -M sun4v-ldom has no firmware.
#
# QEMU,m64B.bin, the expansion ROM of the ati-rage-pro (-vga ati on sun4u, pve-qemu wsh/0221), is
# m64/m64.fth tokenized, also an optional extra: LEMU's machines/sun4u/m64 (tenox7/lemu cfe1ff6fa7),
# UltraViolet's FCode by Andy Taylor under the MIT licence (m64/LICENSE). OpenBIOS runs it with
# patch 0046.
#
# QEMU,cgsix.bin, the FCode ROM of the cg6 (-vga cg6 on sun4m, pve-qemu wsh/0256), is
# cgsix/cgsix.fs tokenized, also an optional extra: LEMU's machines/sun4m/cgsix (tenox7/lemu #30,
# 3cc3119ab6), adapted from OpenBIOS's cgthree.fs, GPL-2.0-only.
#
# QEMU,ffb.bin, the FCode PROM of the Creator3D (-vga ffb on sun4u, pve-qemu wsh/0333), is
# ffb/ffb.fth tokenized, also an optional extra: written for wsh-pve from the open drivers' view of
# the card, MIT. Sun's OpenBoot 3.31 runs it from the card's UPA slot and draws its console with it,
# and so does OpenBIOS on sparc64 with patch 0054 (0053 for its register access).
#
# QEMU,hme.bin, the expansion ROM of a sunhme in a PCI slot of sun4u under Sun's OpenBoot (pve-qemu
# wsh/0470), is hme/hme.fth tokenized, also an optional extra: written for wsh-pve from the open
# drivers, MIT.
#
#   docker build --output type=local,dest=build/openbios -f openbios/Dockerfile openbios
#
# OPENBIOS_REF must match roms/openbios in the QEMU that pve-qemu builds (11.1.3: e5ac46dd24).
FROM debian:13 AS build
ARG OPENBIOS_REF=e5ac46dd24e6216c36aa80462af25457e7029440
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential gcc-sparc64-linux-gnu binutils-sparc64-linux-gnu fcode-utils xsltproc \
      git ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/openbios/openbios.git /src && git -C /src checkout "$OPENBIOS_REF"
COPY patches/ /patches/
COPY m64/ /m64/
COPY cgsix/ /cgsix/
COPY ffb/ /ffb/
# sparc64 and sun4v: copies of the clean tree, before the sparc32 build touches it
RUN cp -a /src /src64 && cp -a /src /src4v
WORKDIR /src
# The build tokenizes drivers/cgthree.fs (toke) into obj-sparc32/QEMU,cgthree.bin
RUN git apply $(ls /patches/*.patch | grep -v -e '-sparc64-' -e '-sun4v-') \
    && ./config/scripts/switch-arch sparc32 \
    && make build-verbose \
    && mkdir /out \
    && cp obj-sparc32/openbios-builtin.elf /out/openbios-sparc32 \
    && cp obj-sparc32/QEMU,cgthree.bin /out/
WORKDIR /src64
RUN if git apply $(ls /patches/*.patch | grep -v -- '-sun4v-') \
        && ./config/scripts/switch-arch sparc64 \
        && make build-verbose; then \
      cp obj-sparc64/openbios-builtin.elf /out/openbios-sparc64; \
    else \
      echo "WARNING: openbios-sparc64 not built, the package keeps QEMU's"; \
    fi
WORKDIR /src4v
RUN if git apply $(ls /patches/*.patch | grep -- '-sun4v-') \
        && ./config/scripts/switch-arch sun4v \
        && make build-verbose; then \
      cp obj-sun4v/openbios-builtin.elf /out/openbios-sun4v; \
    else \
      echo "WARNING: openbios-sun4v not built, -M sun4v-ldom has no firmware"; \
    fi
WORKDIR /m64
RUN if toke -o m64.rom m64.fth; then \
      cp m64.rom /out/QEMU,m64B.bin; \
    else \
      echo "WARNING: QEMU,m64B.bin not built, -vga ati on sun4u has no expansion ROM"; \
    fi
WORKDIR /cgsix
RUN if toke -o cgsix.rom cgsix.fs; then \
      cp cgsix.rom /out/QEMU,cgsix.bin; \
    else \
      echo "WARNING: QEMU,cgsix.bin not built, -vga cg6 on sun4m has no FCode ROM"; \
    fi
WORKDIR /ffb
RUN if toke -o ffb.rom ffb.fth; then \
      cp ffb.rom /out/QEMU,ffb.bin; \
    else \
      echo "WARNING: QEMU,ffb.bin not built, -vga ffb on sun4u has no FCode PROM"; \
    fi
COPY hme/ /hme/
WORKDIR /hme
# QEMU writes the card's VPD at 0x800, past the image
RUN if toke -o hme.rom hme.fth && [ "$(stat -c %s hme.rom)" -le 2048 ]; then \
      cp hme.rom /out/QEMU,hme.bin; \
    else \
      echo "WARNING: QEMU,hme.bin not built, a sunhme in a PCI slot has no FCode under OpenBoot"; \
    fi

FROM scratch
COPY --from=build /out/ /
