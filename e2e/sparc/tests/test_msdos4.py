"""MS-DOS 4.00 (the msdos400 target: built from Microsoft's MIT-licensed source release) installed from its
floppy under the lab's own QEMU (the published pve-qemu-kvm), as tests/test_freedos.py installs FreeDOS:
the one real Microsoft DOS that may run in public CI.

The install floppy msdos400-disk1.img is the one the repository publishes as an asset of its `media`
release (targets_dos.MEDIA, its "url"; msdos4.py builds the same bytes from the source), the CD-ROM
driver floppy is made from the FreeDOS 1.4 Floppy Edition (answer_media.freedos_cdrom, checked against
targets_dos.MEDIA["freedos14-cdrom.img"]). The scenarios are the target's: FDISK, FORMAT C: /S and the
copy (dos4-install.py), the first boot (dos-firstboot.py: WSHIDLE.COM typed in with DEBUG, HimemX,
UDVD2 and SHSUCDX from the driver floppy, CONFIG.SYS, AUTOEXEC.BAT, the marker) and the check
(dos-boot-disk.py: VER 4.00, the marker, MEM, SHSUCDX's D:, idle below targets_dos.IDLE_BELOW % of a
core), with an empty CD drive on the secondary master as the target's profile has.

    docker run --rm -v "$PWD/out:/out" -e WSH_LAB_GUEST_TESTS=1 -e MSDOS4_OUT=/out \\
        --entrypoint python3 wsh-sparc-lab -m unittest -v tests/test_msdos4.py

  WSH_LAB_GUEST_TESTS=1  required: without it the test is skipped (it installs a guest and may download)

  MSDOS400_FLOPPY  msdos400-disk1.img (CI: the one fetch_media.py downloaded and checked); checked against
                   its pin, never downloaded over. Without it fetch_media.py downloads it into
                   MSDOS4_CACHE (default /tmp/wsh-lab-msdos4)
  FREEDOS_ZIP      FD14-FloppyEdition.zip, for the CD-ROM driver floppy (as in tests/test_freedos.py);
                   without it the pinned one is downloaded into MSDOS4_CACHE
  MSDOS4_ACCEL     tcg (default) or kvm
  MSDOS4_OUT       where the evidence and the installed disk (c.raw) go (default: a temporary
                   directory, removed when the test passes); the audio matrix (e2e/audio/audio_matrix.py
                   --dos-disk) and the DOS Glide test (e2e/3dfx/dos/dos_test.py --dos-disk) boot copies of
                   that disk
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import answer_media  # noqa: E402
import fetch_media  # noqa: E402
import lab  # noqa: E402
import targets_dos  # noqa: E402

sys.modules.setdefault("lab", lab)

GUEST_TESTS = os.environ.get("WSH_LAB_GUEST_TESTS") == "1"
FLOPPY = "msdos400-disk1.img"
CDROM = "freedos14-cdrom.img"


def cache_dir():
    d = os.environ.get("MSDOS4_CACHE", "/tmp/wsh-lab-msdos4")
    os.makedirs(d, exist_ok=True)
    return d


def install_floppy():
    """msdos400-disk1.img: MSDOS400_FLOPPY checked against its pin, else fetched by its URL."""
    if os.environ.get("MSDOS400_FLOPPY"):
        return fetch_media.checked(os.environ["MSDOS400_FLOPPY"], FLOPPY)
    return fetch_media.fetch(FLOPPY, cache_dir())


def cdrom_floppy():
    """freedos14-cdrom.img, made from the six package disks of the FreeDOS zip and checked by its sha256."""
    if os.environ.get("FREEDOS_ZIP"):
        zpath = fetch_media.checked(os.environ["FREEDOS_ZIP"], fetch_media.FREEDOS_ZIP_NAME)
    else:
        zpath = fetch_media.fetch(fetch_media.FREEDOS_ZIP_NAME, cache_dir())
    files = {}
    with zipfile.ZipFile(zpath) as zf:
        for n in range(1, 7):
            files[f"x86DSK{n:02d}.img"] = zf.read(targets_dos.MEDIA[f"freedos14-disk{n}.img"]["zip"])
    path = os.path.join(cache_dir(), CDROM)
    with open(path, "wb") as f:
        f.write(answer_media.freedos_cdrom(files))
    return fetch_media.checked(path, CDROM)


def qemu():
    for name in ("qemu-system-x86_64", "kvm"):
        if shutil.which(name):
            return shutil.which(name)
    raise unittest.SkipTest("no qemu-system-x86_64")


@unittest.skipUnless(GUEST_TESTS, "a guest install that may download its floppy; set WSH_LAB_GUEST_TESTS=1")
class MsDos4(unittest.TestCase):
    def test_install_from_floppy(self):
        q = qemu()
        t = targets_dos.TARGETS["msdos400"]
        floppy, cdrom = install_floppy(), cdrom_floppy()
        out = os.environ.get("MSDOS4_OUT") or tempfile.mkdtemp(prefix="wsh-lab-msdos4-")
        os.makedirs(out, exist_ok=True)
        disk = os.path.join(out, "c.raw")
        if os.path.exists(disk):
            os.unlink(disk)
        # the target's PC (X86_DOS with an empty CD drive on ide2) and its 1 GiB disk; the floppy drive
        # is there (empty) after the install too, for the first boot's driver floppy
        common = {"QEMU": q, "ACCEL": os.environ.get("MSDOS4_ACCEL", "tcg"), "DISK": disk,
                  "DISK_MB": str(int(t["disk"]["size"] * 1024)), "FB_VIDEO": "0",
                  "EXTRA": "-drive if=ide,index=2,media=cdrom"}
        no_floppy = {**common, "EXTRA": common["EXTRA"] + " -drive if=floppy,index=0,readonly=on"}
        sc = os.path.join(HERE, "scenarios")
        times = {}
        t0 = time.time()
        res = lab.run_scenario(os.path.join(sc, t["install"]["scenario"]), os.path.join(out, "install"),
                               {**common, **t["install"]["vars"], "FLOPPY": floppy}, no_ocr=True)
        self.assertEqual(res["code"], 0, res["status"])
        times["install"] = time.time() - t0
        t1 = time.time()
        res = lab.run_scenario(os.path.join(sc, t["firstboot"]["scenario"]), os.path.join(out, "firstboot"),
                               {**no_floppy, **t["firstboot"]["vars"], "SWAPS": f"floppy0={cdrom}",
                                "MARKER": "target=msdos400\nby=test_msdos4.py"}, no_ocr=True)
        self.assertEqual(res["code"], 0, res["status"])
        times["firstboot"] = time.time() - t1
        t2 = time.time()
        res = lab.run_scenario(os.path.join(sc, t["check"]["scenario"]), os.path.join(out, "check"),
                               {**no_floppy, **t["check"]["vars"], "CHECK": r"(?m)^target=msdos400$"},
                               no_ocr=True)
        self.assertEqual(res["code"], 0, res["status"])
        times["check"] = time.time() - t2
        print("\nMS-DOS 4.00 install %.0fs, first boot %.0fs, check %.0fs; evidence in %s"
              % (times["install"], times["firstboot"], times["check"], out), flush=True)
        if not os.environ.get("MSDOS4_OUT"):
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
