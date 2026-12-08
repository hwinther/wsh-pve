# The lab image with a LEMU branch's QEMU and firmware in place of the package's (sparc-lab-lemu.yml,
# e2e/sparc/README.md "LEMU branches"): qemu-system-sparc and qemu-system-sparc64 from lemu.sh in
# /usr/local/bin (before the package's /usr/bin in PATH) and the branch's own pc-bios images
# openbios-sparc32, openbios-sparc64, QEMU,tcx.bin and QEMU,cgthree.bin over those in LAB_FIRMWARE
# (/usr/share/kvm). Never the lab's OpenBIOS: the run tests the branch as it is. The other firmware
# (the Sun PROMs) stays the package's.
#
# Build context: a directory with bin/ (the two binaries), firmware/ (the four images) and
# versions.txt (what was built):
#   docker build -f e2e/sparc/lemu.Dockerfile --build-arg LAB_IMAGE=wsh-sparc-lab -t wsh-sparc-lab:lemu <dir>
ARG LAB_IMAGE=wsh-sparc-lab
FROM ${LAB_IMAGE}
# --chmod: an Actions artifact drops the executable bit
COPY --chmod=0755 bin/qemu-system-sparc bin/qemu-system-sparc64 /usr/local/bin/
COPY firmware/openbios-sparc32 firmware/openbios-sparc64 firmware/QEMU,tcx.bin firmware/QEMU,cgthree.bin /usr/share/kvm/
COPY versions.txt /lab-lemu-versions.txt
# Fails here when a binary misses a library of the image or isn't the one PATH finds
RUN set -e; for b in qemu-system-sparc qemu-system-sparc64; do \
      [ "$(command -v "$b")" = "/usr/local/bin/$b" ]; "$b" --version | head -n 1; \
    done
