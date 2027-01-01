# The lab image with a LEMU branch's QEMU and firmware in place of the package's (sparc-lab-lemu.yml,
# e2e/sparc/README.md "LEMU branches"): qemu-system-sparc and qemu-system-sparc64 from lemu.sh in
# /usr/local/bin (before the package's /usr/bin in PATH) and the branch's own pc-bios images
# openbios-sparc32, openbios-sparc64, QEMU,tcx.bin, QEMU,cgthree.bin and, when the branch has them,
# openbios-sun4v and Sun's OpenBoot ultra5-obp-3.31.bin and ultra2-obp-3.25.bin over those in LAB_FIRMWARE
# (/usr/share/kvm), the -L directory where
# the scenarios' BIOS names are looked up (scenarios/_sparc64.py). Never the lab's OpenBIOS: the run
# tests the branch as it is. The other firmware (the Sun PROMs of sun4m) stays the package's, and so
# does ultra5-obp-3.31.bin for a branch without its own copy (the same image: LEMU's pc-bios copy and
# submodules/sparc's have the same git blob, 4d7b9e8d60).
#
# Build context: a directory with bin/ (the two binaries), firmware/ (the four images, openbios-sun4v and OpenBoot) and
# versions.txt (what was built):
#   docker build -f e2e/sparc/lemu.Dockerfile --build-arg LAB_IMAGE=wsh-sparc-lab -t wsh-sparc-lab:lemu <dir>
ARG LAB_IMAGE=wsh-sparc-lab
FROM ${LAB_IMAGE}
# --chmod: an Actions artifact drops the executable bit
COPY --chmod=0755 bin/qemu-system-sparc bin/qemu-system-sparc64 /usr/local/bin/
# The FCode of the Creator3D and the sunhme comes from the branch or not at all (versions.txt says which)
RUN rm -f /usr/share/kvm/QEMU,ffb.bin /usr/share/kvm/QEMU,hme.bin
# The whole directory: lemu.sh puts in it the four images and the optional ones
COPY firmware/ /usr/share/kvm/
COPY versions.txt /lab-lemu-versions.txt
# Fails here when a binary misses a library of the image or isn't the one PATH finds
RUN set -e; for b in qemu-system-sparc qemu-system-sparc64; do \
      [ "$(command -v "$b")" = "/usr/local/bin/$b" ]; "$b" --version | head -n 1; \
    done; \
    for f in openbios-sparc32 openbios-sparc64 QEMU,tcx.bin QEMU,cgthree.bin; do [ -s "/usr/share/kvm/$f" ]; done; \
    ls -l /usr/share/kvm/ultra5-obp-3.31.bin || echo "no ultra5-obp-3.31.bin: the OpenBoot cases fail"
