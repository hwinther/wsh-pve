#!/bin/sh
# Build a Solaris 9 sparc sysroot: runtime libs from the installed lab disk, headers and
# development bits from the Solaris 9 DVD's SVR4 packages (bzip2 cpio + pkgmap symlinks).
set -eu
G=${G:-/mnt/runs/gcc}; S=$G/sysroot; D=$G/dvd; M=$G/mnt
P=$D/Solaris_9/Product
rm -rf $S; mkdir -p $S $D $M
mountpoint -q $D || mount -o loop,ro ${DVD:-/mnt/os/iso/SOL_9_SPARC_DVD.iso} $D
L=$(losetup -r -f --show -P /mnt/os/disks/install-sol9-ss20.raw)
mount -t ufs -o ro,ufstype=sun ${L}p1 $M
for d in lib usr/lib usr/ccs/lib usr/include usr/sfw/lib; do
  mkdir -p $S/$(dirname $d); cp -a $M/$d $S/$d
done
umount $M; losetup -d $L
for p in SUNWhea SUNWarc SUNWlibm SUNWlibms SUNWcsl SUNWcslr SUNWtoo SUNWbtool; do
  [ -d $P/$p ] || { echo "no $p"; continue; }
  if [ -f $P/$p/archive/none.bz2 ]; then (cd $S && bzip2 -dc $P/$p/archive/none.bz2 | cpio -idmu --quiet 2>/dev/null || true); fi
  [ -d $P/$p/reloc ] && cp -a $P/$p/reloc/. $S/ 2>/dev/null || true
  python3 - $P/$p/pkgmap $S <<'PY'
import sys,os
m,root=sys.argv[1],sys.argv[2]
for line in open(m,errors='replace'):
    f=line.split()
    if len(f)<4 or f[1] not in ('s','l'): continue
    path,_,target=f[3].partition('=')
    dst=os.path.join(root,path.lstrip('/'))
    os.makedirs(os.path.dirname(dst),exist_ok=True)
    if os.path.lexists(dst): continue
    if f[1]=='s': os.symlink(target,dst)
    else:
        src=os.path.join(root,target.lstrip('/'))
        if os.path.exists(src): os.link(src,dst)
PY
  echo "pkg $p ok"
done
chmod -R u+rwX $S
du -sh $S; ls $S/usr/include | wc -l; ls $S/usr/include/stdio.h $S/usr/lib/values-Xa.o $S/usr/lib/libc.so $S/usr/lib/libm.so $S/usr/include/math.h
umount $D
