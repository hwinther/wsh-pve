#!/bin/sh
# Build a Solaris 9 (default), 8 (REL=8), 7 (REL=7) or 2.6 (REL=26) sparc sysroot: runtime libs from the
# installed lab disk, headers and development bits from the install media's SVR4 packages (Solaris 9
# DVD: bzip2 cpio; Solaris 8 software CDs 1 and 2 and the Solaris 7 CD: zip; Solaris 2.6 CD:
# reloc.cpio.Z) plus the pkgmap symlinks. Runs as root on the lab host (or a privileged container).
set -eu
G=${G:-/mnt/runs/gcc}; REL=${REL:-9}; M=$G/mnt
case $REL in
9) S=${S:-$G/sysroot}; DISK=${DISK:-/mnt/os/disks/install-sol9-ss20.raw}
   MEDIA=${MEDIA:-/mnt/os/iso/SOL_9_SPARC_DVD.iso} ;;
8) S=${S:-$G/sysroot-sol8}; DISK=${DISK:-/mnt/os/disks/install-sol8-ss20.raw}
   MEDIA=${MEDIA:-"/mnt/os/iso/sun-solaris-8-0101-software-cd1-sparc.iso /mnt/os/iso/sun-solaris-8-0101-software-cd2-sparc.iso"} ;;
7) S=${S:-$G/sysroot-sol7}; DISK=${DISK:-/mnt/os/disks/install-sol7-ss20.raw}
   MEDIA=${MEDIA:-/mnt/os/iso/Sol7.399InstallationSparc.iso} ;;
26) S=${S:-$G/sysroot-sol26}; DISK=${DISK:-/mnt/os/disks/install-sol26-ss20.raw}
   MEDIA=${MEDIA:-/mnt/os/iso/solaris_2.6_598_sparc.iso} ;;
*) echo "REL must be 26, 7, 8 or 9"; exit 1 ;;
esac
rm -rf $S; mkdir -p $S $M
# root (tag 2) and, when /usr is its own slice (the 2.6 and 7 installs), usr (tag 4) from the Sun label
slice() { python3 -c 'import struct,sys
d=open(sys.argv[1],"rb").read(512); h,s=struct.unpack(">HH",d[436:440])
for i in range(8):
    if struct.unpack(">H",d[142+4*i:144+4*i])[0]==int(sys.argv[2]) and struct.unpack(">I",d[448+8*i:452+8*i])[0]:
        print(struct.unpack(">I",d[444+8*i:448+8*i])[0]*h*s*512); break' $DISK $1; }
L=$(losetup -r -f --show -o $(slice 2) $DISK); LU=""
mount -t ufs -o ro,ufstype=sun $L $M
U=$(slice 4)
if [ -n "$U" ]; then LU=$(losetup -r -f --show -o $U $DISK); mount -t ufs -o ro,ufstype=sun $LU $M/usr; fi
for d in lib usr/lib usr/ccs/lib usr/include usr/sfw/lib; do
  [ -e $M/$d ] || continue
  mkdir -p $S/$(dirname $d); cp -a $M/$d $S/$d
done
[ -z "$LU" ] || { umount $M/usr; losetup -d $LU; }
umount $M; losetup -d $L
n=0
for iso in $MEDIA; do
  n=$((n+1)); D=$G/media$n; mkdir -p $D
  mountpoint -q $D || mount -o loop,ro $iso $D
  P=$D/Solaris_$REL/Product; [ -d $P ] || P=$D/Solaris_2.${REL#2}/Product
  for p in SUNWhea SUNWarc SUNWlibm SUNWlibms SUNWcsl SUNWcslr SUNWtoo SUNWbtool; do
    [ -d $P/$p ] || continue
    A=$P/$p/archive
    if [ -f $A/none.bz2 ]; then (cd $S && bzip2 -dc $A/none.bz2 | cpio -idmu --quiet 2>/dev/null || true)
    elif [ -f $A/none ] && [ "$(head -c 2 $A/none)" = PK ]; then (cd $S && unzip -qo $A/none)
    elif [ -f $A/none ]; then (cd $S && cpio -idmu --quiet < $A/none 2>/dev/null || true)
    elif [ -f $P/$p/reloc.cpio.Z ]; then (cd $S && uncompress -c $P/$p/reloc.cpio.Z | cpio -idmu --quiet 2>/dev/null || true)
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
# Solaris 2.6 has values-X*.o only in /usr/ccs/lib, where a cross GCC does not look (the native one does)
for f in $S/usr/ccs/lib/values-X*.o; do [ -e $S/usr/lib/${f##*/} ] || ln -s ../ccs/lib/${f##*/} $S/usr/lib/; done
chmod -R u+rwX $S
du -sh $S; ls $S/usr/include | wc -l; ls $S/usr/include/stdio.h $S/usr/lib/values-Xa.o $S/usr/lib/libc.so $S/usr/lib/libm.so $S/usr/include/math.h
