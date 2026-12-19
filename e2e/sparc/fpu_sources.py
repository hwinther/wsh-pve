"""The sources the fpu matrix (scenarios/fpu.py) builds in the guest: GMP and MPFR release tarballs and
Kahan's paranoia from netlib, pinned by size, sha256 and sha512. Standard library only.

They live on the lab host in SOURCE_DIR under the media directory (--iso), put there once with

    python3 fetch_media.py /mnt/os/iso/other-os/src gmp-6.3.0.tar.xz mpfr-4.2.2.tar.xz paranoia.c

and checked against these pins on every run (fpu.py refuses a file that doesn't match), so the weekly
run neither downloads nor trusts an unpinned file. The pins are of the files whose signatures were
checked when they were added (2026-12-19): gmp-6.3.0.tar.xz.sig (Niels Möller, RSA key
343C2FF0FBEE5EC2EDBEF399F3599FF828C67298) and mpfr-4.2.2.tar.xz.asc (Vincent Lefevre) with
gpgv against the GNU keyring (https://ftp.gnu.org/gnu/gnu-keyring.gpg); netlib's paranoia.c has no
signature.
"""

SOURCE_DIR = "other-os/src"  # under the lab's media directory (matrix.py --iso)

SOURCES = {
    "gmp-6.3.0.tar.xz": {
        "title": "GMP 6.3.0 (gmplib.org)", "size": 2094196,
        "sha256": "a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898",
        "sha512": "e85a0dab5195889948a3462189f0e0598d331d3457612e2d3350799dba2e2443"
                  "16d256f8161df5219538eb003e4b5343f989aaa00f96321559063ed8c8f29fd2",
        "url": "https://gmplib.org/download/gmp/gmp-6.3.0.tar.xz"},
    "mpfr-4.2.2.tar.xz": {
        "title": "MPFR 4.2.2 (mpfr.org)", "size": 1505596,
        "sha256": "b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01",
        "sha512": "eb9e7f51b5385fb349cc4fba3a45ffdf0dd53be6dfc74932dc01258158a10514"
                  "667960c530c47dd9dfc5aa18be2bd94859d80499844c5713710581e6ac6259a9",
        "url": "https://www.mpfr.org/mpfr-4.2.2/mpfr-4.2.2.tar.xz"},
    "paranoia.c": {
        "title": "Kahan's Paranoia in C (netlib)", "size": 58985,
        "sha256": "5f92be0469bc33594bae11dff3f9b755b1c7a52d1c85f8b3bc211afebbd75230",
        "sha512": "13a3310c31c6a0790c8caadb7d344827cb92bb90ab1d59fe285432cd742abbe2"
                  "4f008cc0f4a4907d8af21bc767c02b2fdc6202426000d504906675cea28cf9ec",
        "url": "https://www.netlib.org/paranoia/paranoia.c"},
}
