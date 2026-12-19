#!/bin/sh
# Build a Solaris 9 (default) or Solaris 8 (REL=8) sparc sysroot: runtime libs from the installed lab
# disk, headers and development bits from the install media's SVR4 packages (Solaris 9 DVD: bzip2
# cpio; Solaris 8 software CDs 1 and 2: zip) plus the pkgmap symlinks. Runs as root on the lab host.
set -eu
G=${G:-/mnt/runs/gcc}; REL=${REL:-9}; M=$G/mnt
case $REL in
9) S=${S:-$G/sysroot}; DISK=${DISK:-/mnt/os/disks/install-sol9-ss20.raw}
   MEDIA=${MEDIA:-/mnt/os/iso/SOL_9_SPARC_DVD.iso} ;;
8) S=${S:-$G/sysroot-sol8}; DISK=${DISK:-/mnt/os/disks/install-sol8-ss20.raw}
   MEDIA=${MEDIA:-"/mnt/os/iso/sun-solaris-8-0101-software-cd1-sparc.iso /mnt/os/iso/sun-solaris-8-0101-software-cd2-sparc.iso"} ;;
*) echo "REL must be 8 or 9"; exit 1 ;;
esac
rm -rf $S; mkdir -p $S $M
L=$(losetup -r -f --show -P $DISK)
mount -t ufs -o ro,ufstype=sun ${L}p1 $M
for d in lib usr/lib usr/ccs/lib usr/include usr/sfw/lib; do
  [ -e $M/$d ] || continue
  mkdir -p $S/$(dirname $d); cp -a $M/$d $S/$d
done
umount $M; losetup -d $L
n=0
for iso in $MEDIA; do
  n=$((n+1)); D=$G/media$n; mkdir -p $D
  mountpoint -q $D || mount -o loop,ro $iso $D
  P=$D/Solaris_$REL/Product
  for p in SUNWhea SUNWarc SUNWlibm SUNWlibms SUNWcsl SUNWcslr SUNWtoo SUNWbtool; do
    [ -d $P/$p ] || continue
    A=$P/$p/archive
    if [ -f $A/none.bz2 ]; then (cd $S && bzip2 -dc $A/none.bz2 | cpio -idmu --quiet 2>/dev/null || true)
    elif [ -f $A/none ] && [ "$(head -c 2 $A/none)" = PK ]; then (cd $S && unzip -qo $A/none)
    elif [ -f $A/none ]; then (cd $S && cpio -idmu --quiet < $A/none 2>/dev/null || true)
    fi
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
  umount $D
done
chmod -R u+rwX $S
du -sh $S; ls $S/usr/include | wc -l; ls $S/usr/include/stdio.h $S/usr/lib/values-Xa.o $S/usr/lib/libc.so $S/usr/lib/libm.so $S/usr/include/math.h
