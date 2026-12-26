# The devices of the page's qemu-system-aarch64 (web/scripts/build-qemu.sh copies this to
# configs/devices/aarch64-softmmu/ and configures with it): the virt board with what the board itself
# selects (the PL011, virtio-mmio, the PCI Express host bridge), as QEMU's minimal.mak has it, and
# the PCI devices the display modes in docs/public/browser-sparc/machines.json attach. The build uses
# --without-default-devices, so nothing else comes in through a "default y".
include minimal.mak

# -device bochs-display: a linear framebuffer without VGA's legacy ports
CONFIG_BOCHS_DISPLAY=y
# -device virtio-keyboard-pci, virtio-mouse-pci
CONFIG_VIRTIO_PCI=y
CONFIG_VIRTIO_INPUT=y
# -drive if=virtio: the games disk
CONFIG_VIRTIO_BLK=y
# -device AC97: the sound card
CONFIG_AC97=y
