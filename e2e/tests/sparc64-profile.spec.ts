import { expect, type Page, test } from '@playwright/test'

import {
  addHardware,
  closeAddMenu,
  escapeRegExp,
  NODE,
  openAddMenu,
  PASSWORD,
  type Pve,
  pveApi,
  pveExec,
  pveManagerHasAtiMemory,
  pveManagerHasFfbRes,
  pveManagerHasSparc64Ati,
  pveManagerHasSparc64Audio,
  pveManagerHasSparc64Ffb,
  pveManagerHasSparc64OpenBoot,
  pveManagerHasSun4vLdom,
  pveManagerHasUltra2,
  pveManagerHidesLdomExtras,
  pveManagerHidesSparcFwDisks,
  qemuAccepts,
  qemuHasFfbModes,
  qemuHasOpenBootImage,
  qemuHasSun4vLdom,
  qemuServerHasSparc64Ati,
  qemuServerHasSparc64AtiMemory,
  qemuServerHasSparc64FfbRes,
  qemuServerHasSparc64OpenBoot,
  qemuServerHasSun4vLdom,
  qemuServerHasUltra2,
  qemuServerRefusesLdomExtras,
  showcmd,
  SMOKE,
  vmConfFile,
  writeConfFile,
} from './_pve'

// The sparc64 profile (submodules/SPARC.md, "sparc64 (sun4u)"): sun4u with OpenBIOS, one CPU, up to
// 8192 MB, disks and CD-ROMs on the built-in IDE, the boot device as `-boot order=c|d` instead of
// bootindex (which OpenBIOS can't follow), no balloon device, at most four NICs (PCI bus B), the NIC
// models NetBSD drives, displays std/ati/serial0/none (ati, the ATI Rage Pro, with the Sun keyboard and
// mouse: sun-keyboard=on). Sun's OpenBoot 3.31 (bios: ultra5-obp-3.31.bin) is the other firmware, with
// 256, 512, 768 or 1024 MB and the boot order as its boot-device. What qemu-server accepts and builds for
// it, what it refuses, and the wizard and Hardware editors that offer only it.
//
// The sparc64 logical domain profile (submodules/SPARC.md, "sun4v-ldom"): machine sun4v-ldom with
// openbios-sun4v, up to 4 CPUs and 4096 MB, disks and CD-ROMs as virtual disks on scsi0 to scsi15,
// NICs as virtual network devices (model vnet), the hypervisor console on serial0 and no display.
//
// The Sun Ultra 2 profile (submodules/SPARC.md, "The Sun Ultra 2 through PVE"): machine ultra2 with
// Sun's OpenBoot 3.25 only (these tests start no Ultra 2 with it), one CPU or two, four memory
// sizes, disks and CD-ROMs on the board's SCSI (scsi0 to scsi15 without scsi7), one sunhme, the cg6.

const ISO_NAME = 'e2e-sparc64.iso'
const ISO = `local:iso/${ISO_NAME}`

let pve: Pve

test.beforeAll(async () => {
  const { code, output } = await pveExec([
    'sh',
    '-c',
    `mkdir -p /var/lib/vz/template/iso && truncate -s 1M /var/lib/vz/template/iso/${ISO_NAME}`,
  ])
  expect(code, output).toBe(0)
})

test.beforeEach(async ({ request }) => {
  pve = await pveApi(request)
})

test.afterEach(async () => {
  const vms = await pve.get<{ status: string; vmid: number }[]>(`/nodes/${NODE}/qemu`)
  for (const { status, vmid } of vms) {
    if (status === 'running') await pveExec(['qm', 'stop', String(vmid)])
    await pve.delete(`/nodes/${NODE}/qemu/${vmid}?purge=1&destroy-unreferenced-disks=1`)
  }
})

async function createVm(params: Record<string, number | string>): Promise<number> {
  const vmid = Number(await pve.get<string>('/cluster/nextid'))
  const upid = await pve.post<string>(`/nodes/${NODE}/qemu`, { vmid, ...params })
  const path = `/nodes/${NODE}/tasks/${encodeURIComponent(upid)}/status`
  await expect
    .poll(async () => (await pve.get<{ status: string }>(path)).status, { intervals: [250], timeout: 30_000 })
    .toBe('stopped')
  const { exitstatus } = await pve.get<{ exitstatus: string }>(path)
  expect(exitstatus, `task ${upid}`).toBe('OK')
  return vmid
}

/** What the create wizard submits for sparc64 with an install CD (no boot order: the API's default). */
const WIZARD_LAYOUT = {
  arch: 'sparc64',
  ide0: 'local:0.0625,format=raw',
  ide2: `${ISO},media=cdrom`,
  memory: 512,
  name: 'sparc64-profile',
  net0: 'sunhme,bridge=vmbr0',
  ostype: 'other',
}

/** The `-boot` argument of a `qm showcmd --pretty` output. */
function bootArg(cmd: string): string | undefined {
  const line = cmd.split('\n').find((l) => l.trimStart().startsWith("-boot '"))
  return line?.trim().slice("-boot '".length).split("'")[0]
}

test.describe('sparc64, created through the API', () => {
  test('the wizard layout: IDE disk and CD-ROM, the CD boots first, no bootindex or balloon', SMOKE, async () => {
    const vmid = await createVm(WIZARD_LAYOUT)

    // the install CD first: OpenBIOS boots one device and doesn't fall back to the next
    expect(await vmConfFile(vmid)).toMatch(/^boot: order=ide2;ide0;net0$/m)

    const cmd = await showcmd(vmid)
    expect(cmd).toMatch(/^\/usr\/bin\/qemu-system-sparc64 \\$/m)
    expect(cmd).toContain("-machine 'accel=tcg,type=sun4u+pve0'")
    expect(bootArg(cmd)).toMatch(/^order=d,menu=on,/)
    expect(cmd).toContain("-smp '1,sockets=1,cores=1,maxcpus=1'")
    expect(cmd).toContain('-vga std')
    expect(cmd).toContain('-m 512')
    // OpenBIOS is passed even without a bios: line, so a stray OpenBoot image can't take over
    expect(cmd).toContain('-bios openbios-sparc64')
    expect(cmd).toContain("-device 'ide-hd,bus=ide.0,unit=0,drive=drive-ide0,id=ide0,")
    expect(cmd).toMatch(/-device 'ide-cd,bus=ide.1,unit=0,drive=drive-ide2,id=ide2,[^']*physical_block_size=512'/)
    expect(cmd).toMatch(/-device 'sunhme,mac=[\dA-F:]+,netdev=net0,id=net0,bus=pciB'/)
    for (const absent of [
      'bootindex',
      'virtio-balloon',
      'lsi',
      'scsi-',
      '-cpu',
      'usb-tablet',
      'vmgenid',
      'sun-keyboard',
    ])
      expect(cmd).not.toContain(absent)

    const qemu = await qemuAccepts(vmid)
    expect(qemu.code, qemu.output).toBe(0)
  })

  test('the ATI Rage Pro (vga ati): -vga ati, VNC, the Sun keyboard and mouse, and QEMU takes it', async () => {
    test.skip(!(await qemuServerHasSparc64Ati()), 'the installed qemu-server has no vga ati on sparc64 yet')
    const vmid = await createVm({ ...WIZARD_LAYOUT, serial0: 'socket', vga: 'ati' })

    const cmd = await showcmd(vmid)
    expect(cmd).toContain('-vga ati')
    expect(cmd).toContain(`-vnc 'unix:/var/run/qemu-server/${vmid}.vnc,password=on'`)
    // the keyboard comes with the card, there is no option of its own
    expect(cmd).toContain("-machine 'accel=tcg,type=sun4u+pve0,sun-keyboard=on'")
    expect(cmd).not.toContain('-nographic')

    // QEMU builds the card (its FCode ROM QEMU,m64B.bin from the package) and the two su ports
    const qemu = await qemuAccepts(vmid)
    expect(qemu.code, qemu.output).toBe(0)

    // back to std: no Sun keyboard
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'std' })
    const std = await showcmd(vmid)
    expect(std).toContain('-vga std')
    expect(std).not.toContain('sun-keyboard')
  })

  test('the Rage Pro with 8 MiB (vga ati,memory=8): -global ati-rage-pro.vram-mb=8, and QEMU takes it', async () => {
    test.skip(!(await qemuServerHasSparc64AtiMemory()), 'the installed qemu-server has no Rage Pro video memory yet')
    const vmid = await createVm({ ...WIZARD_LAYOUT, serial0: 'socket', vga: 'ati,memory=8' })

    const cmd = await showcmd(vmid)
    expect(cmd).toContain('-vga ati')
    expect(cmd).toContain('ati-rage-pro.vram-mb=8')

    // the card's realize takes the size (pve-qemu wsh/0241 refuses anything but 2, 4, 6 or 8)
    const qemu = await qemuAccepts(vmid)
    expect(qemu.code, qemu.output).toBe(0)

    // without memory: QEMU's default of 4 MiB
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'ati' })
    expect(await showcmd(vmid)).not.toContain('vram-mb')
  })

  test('a Rage Pro video memory other than 4, 6 or 8 MiB is refused on create and update', async () => {
    test.skip(!(await qemuServerHasSparc64AtiMemory()), 'the installed qemu-server has no Rage Pro video memory yet')
    const message = 'sparc64: the ATI Rage Pro (vga ati) takes 4, 6 or 8 MiB of video memory (vga memory), not 16'

    const next = Number(await pve.get<string>('/cluster/nextid'))
    const refused = await pve.refused('POST', `/nodes/${NODE}/qemu`, {
      ...WIZARD_LAYOUT,
      vga: 'ati,memory=16',
      vmid: next,
    })
    expect(refused.message).toContain(message)

    const vmid = await createVm({ ...WIZARD_LAYOUT, vga: 'ati' })
    const update = await pve.refused('PUT', `/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'ati,memory=16' })
    expect(update.message).toContain(message)
    expect(await vmConfFile(vmid)).toMatch(/^vga: ati$/m)
  })

  test("the Creator3D's largest mode (vga ffb,res=max): -global sun-ffb.*, and QEMU takes it", async () => {
    test.skip(!(await qemuServerHasSparc64FfbRes()), 'the installed qemu-server has no Creator3D video modes yet')
    const vmid = await createVm({ ...WIZARD_LAYOUT, serial0: 'socket', vga: 'ffb,res=max' })

    const cmd = await showcmd(vmid)
    expect(cmd).toContain('-vga ffb')
    expect(cmd).toContain('sun-ffb.width=1920')
    expect(cmd).toContain('sun-ffb.height=1200')
    expect(cmd).toContain('sun-ffb.refresh=75')

    // the card's realize takes the mode (pve-qemu wsh/0351 refuses one the real card hasn't)
    if (await qemuHasFfbModes()) {
      const qemu = await qemuAccepts(vmid)
      expect(qemu.code, qemu.output).toBe(0)
    }

    // a size alone: no refresh, QEMU takes the size's highest rate
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'ffb,res=1600x1200' })
    const size = await showcmd(vmid)
    expect(size).toContain('sun-ffb.width=1600')
    expect(size).not.toContain('sun-ffb.refresh')

    // without res: the card's default, 1152x900 at 66 Hz
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'ffb' })
    expect(await showcmd(vmid)).not.toContain('sun-ffb.')
  })

  test("a video mode the real Creator3D hasn't, or res= on another display, is refused", async () => {
    test.skip(!(await qemuServerHasSparc64FfbRes()), 'the installed qemu-server has no Creator3D video modes yet')
    const message = "sparc64: the Creator3D (vga ffb) has no video mode '1920x1200x85'"

    const next = Number(await pve.get<string>('/cluster/nextid'))
    const refused = await pve.refused('POST', `/nodes/${NODE}/qemu`, {
      ...WIZARD_LAYOUT,
      vga: 'ffb,res=1920x1200x85',
      vmid: next,
    })
    expect(refused.message).toContain(message)

    const vmid = await createVm({ ...WIZARD_LAYOUT, vga: 'ffb' })
    const update = await pve.refused('PUT', `/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'ffb,res=2048x1536' })
    expect(update.message).toContain("has no video mode '2048x1536'")
    const std = await pve.refused('PUT', `/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'std,res=1280x1024' })
    expect(std.message).toContain("vga: 'res' is only for 'ffb' (the Creator3D), not for 'std'")
    expect(await vmConfFile(vmid)).toMatch(/^vga: ffb$/m)
  })

  test("Sun's OpenBoot 3.31: -bios, the boot order as boot-device, its memory sizes, and QEMU takes it", async () => {
    test.skip(!(await qemuServerHasSparc64OpenBoot()), 'the installed qemu-server has no OpenBoot on sparc64 yet')
    const vmid = await createVm({
      ...WIZARD_LAYOUT,
      bios: 'ultra5-obp-3.31.bin',
      memory: 1024,
      serial0: 'socket',
      vga: 'ati',
    })
    const config = `/nodes/${NODE}/qemu/${vmid}/config`

    const cmd = await showcmd(vmid)
    expect(cmd).toContain('-bios ultra5-obp-3.31.bin')
    // OpenBoot takes the boot order as its boot-device (the CD on ide2 is its `cdrom` alias), not
    // QEMU's boot letter, which names only the cdrom alias or OpenBoot's default
    expect(cmd).toContain("-prom-env 'boot-device=cdrom disk0'")
    expect(bootArg(cmd)).toMatch(/^menu=on,/)
    expect(cmd).toContain('-m 1024')
    expect(cmd).toContain('-vga ati')
    // the sunhme is the board's own NIC (OpenBoot's network@1,1), not a card on pciB
    expect(cmd).toMatch(/-net 'nic,model=sunhme,macaddr=[\dA-F:]+,netdev=net0'/)
    expect(cmd).not.toContain('bus=pciB')
    if (await qemuHasOpenBootImage()) {
      const qemu = await qemuAccepts(vmid)
      expect(qemu.code, qemu.output).toBe(0)
    }

    // the CD ejected: the disk alone
    await pve.put(config, { ide2: 'none,media=cdrom' })
    expect(await showcmd(vmid)).toContain("-prom-env 'boot-device=disk0'")

    // its memory: 256 MB sides, at most four
    for (const memory of [256, 512, 768]) {
      await pve.put(config, { memory })
      expect(await showcmd(vmid)).toContain(`-m ${memory}`)
    }
    for (const memory of [640, 2048]) {
      expect((await pve.refused('PUT', config, { memory })).message).toContain(
        `sparc64: Sun's OpenBoot (ultra5-obp-3.31.bin) takes 256, 512, 768, 1024 MB of memory, not ${memory}`,
      )
    }
    // back to OpenBIOS with 2048 MB in one go
    await pve.put(config, { delete: 'bios', memory: 2048 })
    const openbios = await showcmd(vmid)
    expect(openbios).toContain('-bios openbios-sparc64')
    expect(openbios).not.toContain('-prom-env')
  })

  test('the CD ejected (or the disk first in the boot order): the disk boots', async () => {
    const vmid = await createVm(WIZARD_LAYOUT)
    const config = `/nodes/${NODE}/qemu/${vmid}/config`

    await pve.put(config, { ide2: 'none,media=cdrom' })
    expect(bootArg(await showcmd(vmid))).toMatch(/^order=c,/)

    await pve.put(config, { boot: 'order=ide0;ide2', ide2: `${ISO},media=cdrom` })
    expect(bootArg(await showcmd(vmid))).toMatch(/^order=c,/)

    // only the network in the boot order: QEMU's default (the disk), no network boot
    await pve.put(config, { boot: 'order=net0' })
    expect(bootArg(await showcmd(vmid))).toMatch(/^menu=on,/)
  })

  test('a serial console on ttya (vga serial0)', async () => {
    const vmid = await createVm({ ...WIZARD_LAYOUT, serial0: 'socket', vga: 'serial0' })

    const cmd = await showcmd(vmid)
    expect(cmd).toContain(`-chardev 'socket,id=serial0,path=/var/run/qemu-server/${vmid}.serial0,server=on,wait=off'`)
    expect(cmd).toContain('-serial chardev:serial0')
    expect(cmd).toContain('-nographic')
    expect(cmd).not.toContain('isa-serial')
    expect(bootArg(cmd)).toMatch(/^order=d,/)

    const qemu = await qemuAccepts(vmid)
    expect(qemu.code, qemu.output).toBe(0)
  })

  test('four NICs of the allowed models fill PCI bus B, and QEMU takes them', async () => {
    // Before the profile the virtio-balloon (no bus given) took one of pciB's four slots too, and
    // QEMU refused the fourth NIC: "PCI: no slot/function available for rtl8139".
    const vmid = await createVm({
      ...WIZARD_LAYOUT,
      net1: 'virtio,bridge=vmbr0',
      net2: 'e1000,bridge=vmbr0',
      net3: 'rtl8139,bridge=vmbr0',
    })
    const cmd = await showcmd(vmid)
    for (const model of ['sunhme', 'virtio-net-pci', 'e1000', 'rtl8139'])
      expect(cmd).toMatch(new RegExp(`-device '${model},[^']*bus=pciB'`))

    const qemu = await qemuAccepts(vmid)
    expect(qemu.code, qemu.output).toBe(0)

    // ne2k_pci in place of one of them
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { net3: 'ne2k_pci,bridge=vmbr0' })
    const ne2k = await qemuAccepts(vmid)
    expect(ne2k.code, ne2k.output).toBe(0)
  })
})

test.describe('refused combinations', () => {
  const cases: { name: string; params: Record<string, number | string>; message: string | RegExp }[] = [
    {
      message: "sparc64: scsi0 can't be used, disks and CD-ROMs go on the built-in IDE (ide0 to ide3)",
      name: 'a SCSI disk (OpenBIOS has no lsi driver)',
      params: { scsi0: 'local:0.0625,format=raw' },
    },
    {
      message: "sparc64: scsi2 can't be used, disks and CD-ROMs go on the built-in IDE (ide0 to ide3)",
      name: 'a SCSI CD-ROM (the old wizard default)',
      params: { scsi2: `${ISO},media=cdrom` },
    },
    {
      message: "sparc64: virtio0 can't be used, disks and CD-ROMs go on the built-in IDE (ide0 to ide3)",
      name: 'a virtio-blk disk (OpenBIOS can not boot it)',
      params: { virtio0: 'local:0.0625,format=raw' },
    },
    {
      message: "sparc64: sata0 can't be used, disks and CD-ROMs go on the built-in IDE (ide0 to ide3)",
      name: 'a SATA disk',
      params: { sata0: 'local:0.0625,format=raw' },
    },
    {
      message: 'sparc64: only one CPU is supported (sockets 1, cores 1), not 2',
      name: '2 cores',
      params: { cores: 2 },
    },
    {
      message: 'sparc64: only one CPU is supported (sockets 1, cores 1), not 2',
      name: '2 sockets',
      params: { sockets: 2 },
    },
    {
      // 8192 MB since pve-qemu-kvm 11.1.3-2+wsh16; the published qemu-server may still cap at 3072
      message: /sparc64: sun4u takes at most (3072|8192) MB of memory, not 9216/,
      name: '9216 MB (more than tested)',
      params: { memory: 9216 },
    },
    {
      // sun4v-ldom and ultra2 listed since the qemu-servers that offer them
      message: /sparc64: machine 'sun4v' is not supported, use (one of: )?sun4u(, sun4v-ldom, ultra2| or sun4v-ldom)?/,
      name: 'sun4v',
      params: { machine: 'sun4v' },
    },
    {
      // OpenBoot listed since the qemu-server that offers it
      message:
        /sparc64: firmware \(bios\) 'openbios-sparc32' is not supported, use (one of: )?openbios-sparc64(, ultra5-obp-3\.31\.bin)?/,
      name: 'the sparc32 OpenBIOS',
      params: { bios: 'openbios-sparc32' },
    },
    {
      message: "sparc64: 'cpu' can't be set, the machine's default CPU is used",
      name: 'a CPU type',
      params: { cpu: 'kvm64' },
    },
    {
      // ati since the qemu-server that offers the ATI Rage Pro, ffb since the one with the Creator3D
      message: /sparc64: display \(vga\) 'cirrus' is not supported, use one of: std, (ati, )?(ffb, )?serial0, none/,
      name: 'a display other than std, ati, serial0 or none',
      params: { vga: 'cirrus' },
    },
    {
      message:
        "sparc64: network device model 'pcnet' is not supported, use one of: sunhme, virtio, e1000, rtl8139, ne2k_pci",
      name: 'pcnet (no NetBSD driver)',
      params: { net0: 'pcnet,bridge=vmbr0' },
    },
    {
      message: 'sparc64: at most 4 network devices fit on PCI bus B, not 5 (net0, net1, net2, net3, net4)',
      name: 'a fifth NIC',
      params: Object.fromEntries([0, 1, 2, 3, 4].map((i) => [`net${i}`, 'sunhme,bridge=vmbr0'])),
    },
    {
      message: 'sparc64: the QEMU guest agent is not supported',
      name: 'the guest agent',
      params: { agent: 1 },
    },
  ]

  for (const c of cases) {
    test(`create: ${c.name}`, async () => {
      const vmid = Number(await pve.get<string>('/cluster/nextid'))
      const refused = await pve.refused('POST', `/nodes/${NODE}/qemu`, {
        arch: 'sparc64',
        memory: 512,
        vmid,
        ...c.params,
      })
      expect(refused.message).toMatch(c.message)
      const { code } = await pveExec(['test', '-e', `/etc/pve/qemu-server/${vmid}.conf`])
      expect(code, 'no config is left behind').not.toBe(0)
    })
  }

  for (const [arch, extra, message] of [
    ['x86_64', {}, "vga: 'ati' (the ATI Rage Pro) is only supported on sparc64 (sun4u), not on x86_64"],
    ['aarch64', {}, "vga: 'ati' (the ATI Rage Pro) is only supported on sparc64 (sun4u), not on aarch64"],
    [
      'sparc',
      { memory: 256 },
      "sparc: display (vga) 'ati' is not supported, use one of: cg3, tcx, none, serial0, serial1",
    ],
  ] as const) {
    test(`create: vga ati on ${arch} (the Rage Pro is sun4u's)`, async () => {
      test.skip(!(await qemuServerHasSparc64Ati()), 'the installed qemu-server has no vga ati yet')
      const vmid = Number(await pve.get<string>('/cluster/nextid'))
      const refused = await pve.refused('POST', `/nodes/${NODE}/qemu`, {
        arch,
        memory: 512,
        vga: 'ati',
        vmid,
        ...extra,
      })
      expect(refused.message).toContain(message)
      const { code } = await pveExec(['test', '-e', `/etc/pve/qemu-server/${vmid}.conf`])
      expect(code, 'no config is left behind').not.toBe(0)
    })
  }

  test('update: vga ati on an x86_64 VM is refused', async () => {
    test.skip(!(await qemuServerHasSparc64Ati()), 'the installed qemu-server has no vga ati yet')
    const vmid = await createVm({ memory: 512, name: 'x86-no-ati' })
    expect((await pve.refused('PUT', `/nodes/${NODE}/qemu/${vmid}/config`, { vga: 'ati' })).message).toContain(
      "vga: 'ati' (the ATI Rage Pro) is only supported on sparc64 (sun4u), not on x86_64",
    )
  })

  test('update: the result must still match the profile', async () => {
    const vmid = await createVm(WIZARD_LAYOUT)
    const config = `/nodes/${NODE}/qemu/${vmid}/config`

    expect((await pve.refused('PUT', config, { memory: 9216 })).message).toMatch(
      /sparc64: sun4u takes at most (3072|8192) MB of memory, not 9216/,
    )
    expect((await pve.refused('PUT', config, { cores: 2 })).message).toContain('sparc64: only one CPU is supported')
    expect((await pve.refused('PUT', config, { scsi1: 'local:0.0625,format=raw' })).message).toContain(
      "sparc64: scsi1 can't be used",
    )
    // a second disk on the IDE, and 3072 MB, are fine
    await pve.put(config, { ide1: 'local:0.0625,format=raw', memory: 3072 })
    const cmd = await showcmd(vmid)
    expect(cmd).toContain("-device 'ide-hd,bus=ide.0,unit=1,drive=drive-ide1,id=ide1,")
    expect(cmd).toContain('-m 3072')
  })

  test('an existing VM from the old wizard (SCSI) stays readable, but neither starts nor changes until fixed', async () => {
    const vmid = 964
    await writeConfFile(vmid, [
      'arch: sparc64',
      'boot: order=scsi0;scsi2;net0',
      'memory: 512',
      'name: sparc64-old',
      'net0: sunhme=BC:24:11:B2:46:64,bridge=vmbr0',
      'ostype: other',
      'scsi2: none,media=cdrom',
    ])
    const message = "sparc64: scsi2 can't be used, disks and CD-ROMs go on the built-in IDE (ide0 to ide3)"

    await pve.get(`/nodes/${NODE}/qemu/${vmid}/config`)
    const show = await pveExec(['qm', 'showcmd', String(vmid)])
    expect(show.code).not.toBe(0)
    expect(show.output).toContain(message)
    const start = await pveExec(['qm', 'start', String(vmid)])
    expect(start.code).not.toBe(0)
    expect(start.output).toContain(message)
    expect((await pve.refused('PUT', `/nodes/${NODE}/qemu/${vmid}/config`, { name: 'renamed' })).message).toContain(
      message,
    )

    // moving the CD-ROM to ide2 is accepted, and then it builds
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, {
      boot: 'order=ide2;net0',
      delete: 'scsi2',
      ide2: 'none,media=cdrom',
    })
    expect(await showcmd(vmid)).toContain("-device 'ide-cd,bus=ide.1,unit=0,id=ide2,")
  })
})

/** A sun4v-ldom VM at the profile's limits: 4 CPUs, 4096 MB, a virtual disk and DVD, a vnet NIC. */
const LDOM_LAYOUT = {
  arch: 'sparc64',
  cores: 4,
  machine: 'sun4v-ldom',
  memory: 4096,
  name: 'sparc64-ldom',
  net0: 'vnet,bridge=vmbr0',
  ostype: 'solaris',
  scsi0: 'local:0.0625,format=raw',
  scsi1: `${ISO},media=cdrom`,
  serial0: 'socket',
}

test.describe('sparc64 sun4v-ldom (a logical domain), created through the API', () => {
  test.beforeEach(async () => {
    test.skip(!(await qemuServerHasSun4vLdom()), 'the installed qemu-server has no sun4v-ldom profile yet')
  })

  test('4 CPUs and 4 GB: virtual disks, a virtual network device, the console, and QEMU takes it', SMOKE, async () => {
    const vmid = await createVm(LDOM_LAYOUT)

    const cmd = await showcmd(vmid)
    expect(cmd).toContain("-machine 'accel=tcg,type=sun4v-ldom+pve0'")
    expect(cmd).toContain('-bios openbios-sun4v')
    expect(cmd).toContain("-smp '4,sockets=1,cores=4,maxcpus=4'")
    expect(cmd).toContain('-m 4096')
    expect(cmd).toContain('-nographic')
    expect(cmd).toContain('-serial chardev:serial0')
    // scsiN is the guest's disk N (cfg-handle), the CD-ROM a virtual disk with cdrom=on
    expect(cmd).toMatch(/-device 'sun4v-vdisk,cfg-handle=0,drive=drive-scsi0,id=scsi0,write-cache=on'/)
    expect(cmd).toMatch(/-device 'sun4v-vdisk,cfg-handle=1,cdrom=on,drive=drive-scsi1,id=scsi1'/)
    expect(cmd).toMatch(/-device 'sun4v-vnet,mac=[\dA-F:]+,netdev=net0,id=net0'/)
    // no PCI, no display, no boot letter (the firmware boots `disk`; `boot cdrom` at its prompt)
    for (const absent of ['lsi', 'scsi-hd', 'scsi-cd', 'bus=pciB', 'virtio-balloon', '-vga', 'order=', '-cpu'])
      expect(cmd).not.toContain(absent)

    if (await qemuHasSun4vLdom()) {
      const qemu = await qemuAccepts(vmid)
      expect(qemu.code, qemu.output).toBe(0)
    }
  })

  test('refused: a display, IDE, sound, sun4u NIC models, too many CPUs or too much memory', async () => {
    const vmid = await createVm(LDOM_LAYOUT)
    const config = `/nodes/${NODE}/qemu/${vmid}/config`
    for (const [params, message] of [
      [
        { vga: 'std' },
        "sparc64: sun4v-ldom has no display, its console is the hypervisor console on serial0: vga must be one of serial0, none, not 'std'",
      ],
      [
        { ide0: 'local:0.0625,format=raw' },
        "sparc64: ide0 can't be used, sun4v-ldom's disks and CD-ROMs are virtual disks on scsi0 to scsi15",
      ],
      [{ audio0: 'device=AC97,driver=none' }, 'sparc64: audio0 is not supported, sun4v-ldom has no sound device'],
      [
        { net1: 'sunhme,bridge=vmbr0' },
        "sparc64: network device model 'sunhme' is not supported on sun4v-ldom, use one of: vnet",
      ],
      [{ cores: 16 }, 'sparc64: sun4v-ldom takes at most 4 CPUs (sockets x cores), not 16'],
      [{ memory: 6144 }, 'sparc64: sun4v-ldom takes at most 4096 MB of memory, not 6144'],
    ] as const)
      expect((await pve.refused('PUT', config, params)).message).toContain(message)
  })

  test('vnet is refused on sun4u and x86_64', async () => {
    const sun4u = Number(await pve.get<string>('/cluster/nextid'))
    expect(
      (
        await pve.refused('POST', `/nodes/${NODE}/qemu`, {
          arch: 'sparc64',
          memory: 512,
          net0: 'vnet,bridge=vmbr0',
          vmid: sun4u,
        })
      ).message,
    ).toContain("sparc64: network device model 'vnet' is not supported, use one of:")
    const x86 = Number(await pve.get<string>('/cluster/nextid'))
    expect(
      (await pve.refused('POST', `/nodes/${NODE}/qemu`, { memory: 512, net0: 'vnet,bridge=vmbr0', vmid: x86 })).message,
    ).toContain("net0: the network device model 'vnet' is only supported on sparc64 with machine sun4v-ldom")
  })

  // what QEMU fails on or ignores there (submodules/SPARC.md, "sun4v-ldom in the web UI")
  test('refused: no PCI, USB or ISA devices, NUMA, hotplug, balloon, RTC, ACPI off, cloud-init or a bad MTU', SMOKE, async () => {
    test.skip(!(await qemuServerRefusesLdomExtras()), 'the installed qemu-server takes them (QEMU then fails)')
    const vmid = await createVm(LDOM_LAYOUT)
    const config = `/nodes/${NODE}/qemu/${vmid}/config`
    const noBus = 'sun4v-ldom has only its virtual disks, virtual network devices and console (no PCI, USB or ISA bus)'
    const clock = "sun4v-ldom's time of day is the host's clock (UTC)"
    for (const [params, message] of [
      [{ usb0: 'spice' }, `sparc64: usb0 can't be used, ${noBus}`],
      [{ rng0: 'source=/dev/urandom' }, `sparc64: rng0 can't be used, ${noBus}`],
      [{ watchdog: 'model=i6300esb' }, `sparc64: watchdog can't be used, ${noBus}`],
      [{ numa: 1 }, "sparc64: numa can't be set, sun4v-ldom has no NUMA"],
      [
        { hotplug: 'disk,network,cpu' },
        "sparc64: cpu hotplug is not supported, sun4v-ldom starts with all its CPUs and memory; remove it from 'hotplug'",
      ],
      [{ balloon: 1024 }, "sparc64: 'balloon' can't be set, sun4v-ldom has no balloon device (0 or unset)"],
      [{ localtime: 1 }, `sparc64: 'localtime' is not supported, ${clock}`],
      [{ startdate: '2000-01-01' }, `sparc64: 'startdate' is not supported, ${clock}`],
      [{ acpi: 0 }, "sparc64: 'acpi' can't be turned off, sun4v-ldom has no ACPI to turn off (leave it unset)"],
      [{ scsi2: 'local:cloudinit' }, 'sparc64: scsi2: a cloud-init drive is not supported on sun4v-ldom'],
      [
        { net0: 'vnet,bridge=vmbr0,mtu=1400' },
        'sparc64: net0: the virtual network device takes an MTU of 1500 to 9000 (or 1, the default), not 1400',
      ],
    ] as const)
      expect((await pve.refused('PUT', config, params)).message).toContain(message)

    // what works is still taken: no balloon, a vnet MTU QEMU takes, the default ACPI
    await pve.put(config, { acpi: 1, balloon: 0, net0: 'vnet,bridge=vmbr0,mtu=9000' })
    expect(await showcmd(vmid)).toMatch(/-device 'sun4v-vnet,mac=[\dA-F:]+,netdev=net0,id=net0,mtu=9000'/)
  })

  test("the machine family stays: sun4u and sun4v-ldom don't change into each other", async () => {
    test.skip(!(await qemuServerRefusesLdomExtras()), 'the installed qemu-server lets the machine change')
    const ldom = await createVm(LDOM_LAYOUT)
    for (const params of [{ machine: 'sun4u' }, { delete: 'machine' }])
      expect((await pve.refused('PUT', `/nodes/${NODE}/qemu/${ldom}/config`, params)).message).toContain(
        "sparc64: the machine can't be changed from sun4v-ldom to sun4u: their disks, NICs, displays, firmware and CPUs differ; create a new VM with machine sun4u instead",
      )
    const sun4u = await createVm({ arch: 'sparc64', memory: 512, name: 'sparc64-sun4u' })
    expect((await pve.refused('PUT', `/nodes/${NODE}/qemu/${sun4u}/config`, { machine: 'sun4v-ldom' })).message).toContain(
      "sparc64: the machine can't be changed from sun4u to sun4v-ldom",
    )
  })

  test('no saved state: a snapshot with RAM is refused (also hibernation and live migration)', async () => {
    test.skip(!(await qemuServerRefusesLdomExtras()), 'the installed qemu-server tries to save it')
    const vmid = await createVm(LDOM_LAYOUT)
    expect(
      (await pve.refused('POST', `/nodes/${NODE}/qemu/${vmid}/snapshot`, { snapname: 'ram', vmstate: 1 })).message,
    ).toContain('Cannot live-migrate, snapshot (with RAM), or hibernate a VM with: machine sun4v-ldom')
  })
})

/** An Ultra 2 as the create wizard submits it: the disk at SCSI ID 0, the CD-ROM at ID 6. */
const ULTRA2_LAYOUT = {
  arch: 'sparc64',
  machine: 'ultra2',
  memory: 1024,
  name: 'sparc64-ultra2',
  net0: 'sunhme,bridge=vmbr0',
  ostype: 'solaris',
  scsi0: 'local:0.0625,format=raw',
  scsi6: `${ISO},media=cdrom`,
}

test.describe('sparc64 ultra2 (the Sun Ultra 2), created through the API', () => {
  test.beforeEach(async () => {
    test.skip(!(await qemuServerHasUltra2()), 'the installed qemu-server has no ultra2 profile yet')
  })

  test("the board's own SCSI, NIC, sound and cg6, and OpenBoot's boot-device", SMOKE, async () => {
    const vmid = await createVm({ ...ULTRA2_LAYOUT, audio0: 'device=cs4231,driver=none' })

    const cmd = await showcmd(vmid)
    expect(cmd).toContain("-machine 'accel=tcg,type=ultra2+pve0'")
    expect(cmd).toContain('-bios ultra2-obp-3.25.bin')
    expect(cmd).toContain("-smp '1,sockets=1,cores=1,maxcpus=1'")
    expect(cmd).toContain('-m 1024')
    expect(cmd).toContain('-vga cg6')
    expect(cmd).toContain("-machine 'audiodev=none-backend0'")
    expect(cmd).toMatch(/-prom-env 'boot-device=(cdrom disk|disk cdrom)'/)
    expect(cmd).toContain("-device 'scsi-hd,channel=0,scsi-id=0,lun=0,drive=drive-scsi0,id=scsi0,")
    expect(cmd).toContain("-device 'scsi-cd,channel=0,scsi-id=6,lun=0,drive=drive-scsi6,id=scsi6,")
    expect(cmd).toMatch(/-net 'nic,model=sunhme,macaddr=[\dA-F:]+,netdev=net0'/)
    // no PCI, and nothing that needs it
    for (const absent of ['lsi', 'bus=pciB', 'virtio-balloon', 'bootindex', 'usb', '-cpu']) expect(cmd).not.toContain(absent)

    // the CD ejected: the empty drive is left out (OpenBoot 3.25 would wait for minutes for a CD)
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { scsi6: 'none,media=cdrom' })
    const ejected = await showcmd(vmid)
    expect(ejected).toContain("-prom-env 'boot-device=disk'")
    expect(ejected).not.toContain('scsi-cd')
  })

  test('two CPUs, as cores or as sockets', async () => {
    const vmid = await createVm({ ...ULTRA2_LAYOUT, cores: 2 })
    expect(await showcmd(vmid)).toContain("-smp '2,sockets=1,cores=2,maxcpus=2'")
    await pve.put(`/nodes/${NODE}/qemu/${vmid}/config`, { cores: 1, sockets: 2 })
    expect(await showcmd(vmid)).toContain("-smp '2,sockets=2,cores=1,maxcpus=2'")
  })

  test("refused: more CPUs, other memory sizes, displays, NICs, buses and firmware", async () => {
    const vmid = await createVm(ULTRA2_LAYOUT)
    const config = `/nodes/${NODE}/qemu/${vmid}/config`
    const noBus = 'ultra2 has no PCI, USB or ISA bus'
    for (const [params, message] of [
      [{ cores: 3 }, 'sparc64: ultra2 takes at most 2 CPUs (sockets x cores), not 3'],
      [{ cores: 2, sockets: 2 }, 'sparc64: ultra2 takes at most 2 CPUs (sockets x cores), not 4'],
      [{ memory: 768 }, 'sparc64: ultra2 takes 512, 1024, 1536, 2048 MB of memory, not 768'],
      [{ vga: 'ffb' }, "sparc64: display (vga) 'ffb' is not supported on ultra2, use one of: cg6, serial0, none"],
      [{ net1: 'sunhme,bridge=vmbr0' }, 'sparc64: ultra2 takes one network device (the built-in sunhme), not 2 (net0, net1)'],
      [
        { net0: 'virtio,bridge=vmbr0' },
        "sparc64: network device model 'virtio' is not supported on ultra2, use sunhme (built in)",
      ],
      [{ ide0: 'local:0.0625,format=raw' }, "sparc64: ide0 can't be used, ultra2 takes disks and CD-ROMs only on its built-in SCSI"],
      [{ virtio0: 'local:0.0625,format=raw' }, "sparc64: virtio0 can't be used, ultra2 takes disks"],
      [{ scsi7: 'local:0.0625,format=raw' }, "sparc64: scsi7 can't be used, SCSI ID 7 is the controller of ultra2 itself"],
      [
        { bios: 'openbios-sparc64' },
        "sparc64: ultra2 takes the firmware (bios) ultra2-obp-3.25.bin, Sun's OpenBoot 3.25, not 'openbios-sparc64'",
      ],
      [{ usb0: 'spice' }, `sparc64: usb0 can't be used, ${noBus}`],
      [{ machine: 'sun4u' }, "sparc64: the machine can't be changed from ultra2 to sun4u"],
    ] as const)
      expect((await pve.refused('PUT', config, params)).message).toContain(message)
  })

  test("without Sun's PROM on the node the VM doesn't start, and says why", async () => {
    const prom = '/usr/share/kvm/ultra2-obp-3.25.bin'
    const vmid = await createVm(ULTRA2_LAYOUT)
    // pve-qemu-kvm has the PROM: it is away for this one start
    expect((await pveExec(['sh', '-c', `[ ! -e ${prom} ] || mv ${prom} ${prom}.e2e`])).code).toBe(0)
    try {
      const { code, output } = await pveExec(['qm', 'start', String(vmid)])
      expect(code).not.toBe(0)
      expect(output).toContain(`the boot PROM of the Ultra 2, ${prom}, is not on this node`)
      expect(output).toContain('wsh-sun-proms install')
    } finally {
      await pveExec(['sh', '-c', `[ ! -e ${prom}.e2e ] || mv ${prom}.e2e ${prom}`])
    }
  })
})

test.describe('web UI', () => {
  /** Whether the installed pve-manager hides EFI Disk and TPM State on sparc. */
  let uiHidesFwDisks = false
  /** The sparc64 displays the installed pve-manager offers (ATI Rage Pro and Creator3D since it has them). */
  let displays: string[] = []

  test.beforeAll(async () => {
    uiHidesFwDisks = await pveManagerHidesSparcFwDisks()
    displays = [
      'Default (Standard VGA)',
      ...((await pveManagerHasSparc64Ati()) ? ['ATI Rage Pro'] : []),
      ...((await pveManagerHasSparc64Ffb()) ? ['Creator3D (FFB)'] : []),
      'Serial terminal 0',
      'none',
    ]
  })

  test.beforeEach(async ({ page }) => {
    await login(page)
  })

  test('create wizard: IDE disk and CD-ROM, sunhme, one CPU, 512 MB', SMOKE, async ({ page }) => {
    const vmid = Number(await pve.get<string>('/cluster/nextid'))
    const wizard = await openWizard(page, 'sparc64-ui')

    // General: the architecture (an advanced option).
    await pickCombo(page, wizard, 'vCPU Architecture', 'SPARC (64-bit)')
    await next(wizard)

    // OS: the install CD, Other.
    // (the second, disabled ISO selector is the Windows VirtIO drivers CD)
    await wizard.getByRole('combobox', { disabled: false, name: 'ISO image:' }).click()
    await page.getByRole('gridcell', { exact: true, name: ISO_NAME }).click() // a grid picker
    await pickCombo(page, wizard, 'Type', 'Other')
    await next(wizard)

    // System: the displays of the profile, VGA the default.
    expect(await comboOptions(page, wizard, 'Graphic card')).toEqual(displays)
    // no TPM on sun4u (and no OVMF among the firmware, so no EFI disk either)
    if (uiHidesFwDisks) await expect(wizard.getByLabel(fieldLabel('Add TPM'))).toBeHidden()
    // 'sparc64 (sun)' is sun4u by name (it used to submit machine=sun, which the API refuses); no
    // guest agent on SPARC
    const hidesLdomExtras = await pveManagerHidesLdomExtras()
    if (hidesLdomExtras) {
      await pickCombo(page, wizard, 'Machine', 'sparc64 (sun)')
      await expect(wizard.getByLabel(fieldLabel('Qemu Agent'))).toBeHidden()
    }
    await next(wizard)

    // Disks: the first disk on the IDE's primary master.
    await expect(wizard.getByText('ide0', { exact: true })).toBeVisible()
    await next(wizard)

    // CPU: one, nothing to choose.
    await expect(wizard.getByLabel(fieldLabel('Sockets'))).toBeDisabled()
    await expect(wizard.getByLabel(fieldLabel('Cores'))).toBeDisabled()
    await next(wizard)

    // Memory: 512 MB, at most 8192 (3072 with an older published pve-manager).
    const memory = wizard.getByLabel(fieldLabel('Memory (MiB)'))
    await expect(memory).toHaveValue('512')
    await memory.fill('9216')
    await expect(wizard.getByRole('button', { name: 'Next' })).toBeDisabled()
    await memory.fill('512')
    await next(wizard)

    // Network: sunhme, and only the models NetBSD drives.
    await expect(wizard.getByLabel(fieldLabel('Model'))).toHaveValue(/Sun Happy Meal/)
    expect((await comboOptions(page, wizard, 'Model')).toSorted()).toEqual(
      [
        'Intel E1000',
        'Realtek RTL8139',
        'RTL8029 NE2000 PCI',
        'Sun Happy Meal (sparc64 only)',
        'VirtIO (paravirtualized)',
      ].toSorted(),
    )
    await next(wizard)

    await wizard.getByRole('button', { name: 'Finish' }).click()
    await expect.poll(async () => (await pveExec(['test', '-e', `/etc/pve/qemu-server/${vmid}.conf`])).code).toBe(0)
    await expect.poll(async () => (await vmConfFile(vmid)).includes('lock: create'), { timeout: 30_000 }).toBe(false)

    const conf = await vmConfFile(vmid)
    expect(conf).toMatch(/^arch: sparc64$/m)
    if (hidesLdomExtras) expect(conf).toMatch(/^machine: sun4u$/m)
    expect(conf).toMatch(/^ide0: local:\d+\/vm-\d+-disk-0/m)
    expect(conf).toContain(`ide2: ${ISO},media=cdrom`)
    expect(conf).toMatch(/^boot: order=ide2;ide0;net0$/m)
    expect(conf).toMatch(/^net0: sunhme=/m)
    for (const key of ['cpu', 'sockets', 'cores', 'vmgenid', 'scsi\\d+', 'scsihw'])
      expect(conf).not.toMatch(new RegExp(`^${key}:`, 'm'))

    const cmd = await showcmd(vmid)
    expect(bootArg(cmd)).toMatch(/^order=d,/)
    expect(cmd).not.toContain('bootindex')
    const qemu = await qemuAccepts(vmid)
    expect(qemu.code, qemu.output).toBe(0)
  })

  test("Hardware: the editors offer only the profile's choices", SMOKE, async ({ page }) => {
    const vmid = await createVm({
      ...WIZARD_LAYOUT,
      net1: 'sunhme,bridge=vmbr0',
      net2: 'sunhme,bridge=vmbr0',
      net3: 'sunhme,bridge=vmbr0',
    })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = (title: string) => page.locator('.x-window').filter({ hasText: `Edit: ${title}` })

    await page.getByText(/^Display$/).dblclick()
    expect(await comboOptions(page, editor('Display'), 'Graphic card')).toEqual(displays)
    await closeWindow(editor('Display'))

    await page.getByText(/^Processors$/).dblclick()
    await expect(editor('Processors').getByLabel(fieldLabel('Sockets'))).toBeDisabled()
    await expect(editor('Processors').getByLabel(fieldLabel('Cores'))).toBeDisabled()
    await closeWindow(editor('Processors'))

    await page.getByText(/^Memory$/).dblclick()
    await editor('Memory').getByLabel(fieldLabel('Memory (MiB)')).fill('9216')
    await expect(editor('Memory').getByRole('button', { name: 'OK' })).toBeDisabled()
    await closeWindow(editor('Memory'))

    // four NICs fill PCI bus B
    const menu = await openAddMenu(page)
    await expect(menu.getByRole('menuitem', { name: 'Network Device' })).toBeDisabled()
    // no UEFI firmware or TPM on sun4u
    if (uiHidesFwDisks) {
      await expect(menu.getByRole('menuitem', { name: 'EFI Disk' })).toHaveCount(0)
      await expect(menu.getByRole('menuitem', { name: 'TPM State' })).toHaveCount(0)
    }
    // sound: only the Ultra 5/10's CS4231, and no SPICE (no SPICE display on sun4u)
    if (await pveManagerHasSparc64Audio()) {
      await menu.getByRole('menuitem', { name: 'Audio Device' }).click()
      const audio = page.locator('.x-window').filter({ has: page.getByText('Backend Driver:', { exact: true }) })
      expect(await comboOptions(page, audio, 'Audio Device')).toEqual(['CS4231 (Ultra 5/10, built in)'])
      expect(await comboOptions(page, audio, 'Backend Driver')).not.toContain('SPICE')
      await closeWindow(audio)
    }
  })
})

test.describe("web UI: Sun's OpenBoot 3.31", () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!(await pveManagerHasSparc64OpenBoot()), 'the installed pve-manager has no OpenBoot yet')
    test.skip(!(await qemuServerHasSparc64OpenBoot()), 'the installed qemu-server has no OpenBoot on sparc64 yet')
    await login(page)
  })

  test('create wizard: OpenBoot as the BIOS, memory in 256 MB sides up to 1024', async ({ page }) => {
    const vmid = Number(await pve.get<string>('/cluster/nextid'))
    const wizard = await openWizard(page, 'sparc64-obp-ui')

    await pickCombo(page, wizard, 'vCPU Architecture', 'SPARC (64-bit)')
    await next(wizard)
    await wizard.getByRole('combobox', { disabled: false, name: 'ISO image:' }).click()
    await page.getByRole('gridcell', { exact: true, name: ISO_NAME }).click()
    await pickCombo(page, wizard, 'Type', 'Other')
    await next(wizard)

    // System: OpenBIOS (the default) or OpenBoot, nothing else
    expect(await comboOptions(page, wizard, 'BIOS')).toEqual([
      'Default (OpenBIOS)',
      'OpenBIOS',
      'Ultra 5/10 OpenBoot 3.31',
    ])
    await pickCombo(page, wizard, 'BIOS', 'Ultra 5/10 OpenBoot 3.31')
    await next(wizard)
    await next(wizard) // Disks
    await next(wizard) // CPU

    // Memory: 512 MB stays, sizes OpenBoot doesn't take are refused
    const memory = wizard.getByLabel(fieldLabel('Memory (MiB)'))
    await expect(memory).toHaveValue('512')
    for (const refused of ['640', '2048']) {
      await memory.fill(refused)
      await expect(wizard.getByRole('button', { name: 'Next' })).toBeDisabled()
    }
    await memory.fill('1024')
    await expect(wizard.getByRole('button', { name: 'Next' })).toBeEnabled()
    await next(wizard)
    await next(wizard) // Network

    await wizard.getByRole('button', { name: 'Finish' }).click()
    await expect.poll(async () => (await pveExec(['test', '-e', `/etc/pve/qemu-server/${vmid}.conf`])).code).toBe(0)
    await expect.poll(async () => (await vmConfFile(vmid)).includes('lock: create'), { timeout: 30_000 }).toBe(false)

    const conf = await vmConfFile(vmid)
    expect(conf).toMatch(/^bios: ultra5-obp-3\.31\.bin$/m)
    expect(conf).toMatch(/^memory: 1024$/m)
    expect(await showcmd(vmid)).toContain("-prom-env 'boot-device=cdrom disk0'")
  })

  test('Hardware → Memory of an OpenBoot VM: only 256, 512, 768 or 1024 MB', async ({ page }) => {
    const vmid = await createVm({ ...WIZARD_LAYOUT, bios: 'ultra5-obp-3.31.bin', memory: 512 })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = page.locator('.x-window').filter({ hasText: 'Edit: Memory' })

    await page.getByText(/^Memory$/).dblclick()
    const memory = editor.getByLabel(fieldLabel('Memory (MiB)'))
    for (const refused of ['640', '2048']) {
      await memory.fill(refused)
      await expect(editor.getByRole('button', { name: 'OK' })).toBeDisabled()
    }
    await memory.fill('768')
    await editor.getByRole('button', { name: 'OK' }).click()
    await expect(editor).toBeHidden()
    expect(await vmConfFile(vmid)).toMatch(/^memory: 768$/m)
  })
})

test.describe('web UI: the ATI Rage Pro', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!(await pveManagerHasSparc64Ati()), 'the installed pve-manager has no ATI Rage Pro yet')
    test.skip(!(await qemuServerHasSparc64Ati()), 'the installed qemu-server has no vga ati on sparc64 yet')
    await login(page)
  })

  test('Hardware → Display: ATI Rage Pro on sparc64 writes vga: ati, with the Sun keyboard', async ({ page }) => {
    const vmid = await createVm(WIZARD_LAYOUT)
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = page.locator('.x-window').filter({ hasText: 'Edit: Display' })

    await page.getByText(/^Display$/).dblclick()
    await pickCombo(page, editor, 'Graphic card', 'ATI Rage Pro')
    await editor.getByRole('button', { name: 'OK' }).click()
    await expect(editor).toBeHidden()

    expect(await vmConfFile(vmid)).toMatch(/^vga: ati,mesa=0$/m)
    expect(await showcmd(vmid)).toContain("-machine 'accel=tcg,type=sun4u+pve0,sun-keyboard=on'")
  })

  test('Hardware → Display: the Rage Pro takes 4, 6 or 8 MiB; 8 writes vga: ati,memory=8', async ({ page }) => {
    test.skip(!(await pveManagerHasAtiMemory()), 'the installed pve-manager has no Rage Pro memory sizes yet')
    test.skip(!(await qemuServerHasSparc64AtiMemory()), 'the installed qemu-server has no Rage Pro video memory yet')
    const vmid = await createVm({ ...WIZARD_LAYOUT, serial0: 'socket', vga: 'ati' })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = page.locator('.x-window').filter({ hasText: 'Edit: Display' })

    await page.getByText(/^Display$/).dblclick()
    const memory = editor.getByLabel(fieldLabel('Memory (MiB)'))
    await expect(memory).toBeEnabled()
    await expect(editor.getByText('With 8 MiB Solaris offers 24 bits at 1280x1024')).toBeVisible()
    for (const refused of ['12', '16']) {
      await memory.fill(refused)
      await expect(editor.getByRole('button', { name: 'OK' })).toBeDisabled()
    }
    await memory.fill('8')
    await editor.getByRole('button', { name: 'OK' }).click()
    await expect(editor).toBeHidden()

    expect(await vmConfFile(vmid)).toMatch(/^vga: ati,(.+,)?memory=8(,|$)/m)
    expect(await showcmd(vmid)).toContain('ati-rage-pro.vram-mb=8')
  })

  test('Hardware → Display: no ATI Rage Pro on x86_64', async ({ page }) => {
    const vmid = await createVm({ memory: 512, name: 'x86-display' })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload()
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = page.locator('.x-window').filter({ hasText: 'Edit: Display' })

    await page.getByText(/^Display$/).dblclick()
    const options = await comboOptions(page, editor, 'Graphic card')
    expect(options).toContain('Cirrus VGA')
    for (const sparc of ['ATI Rage Pro', 'CG3 framebuffer', 'TCX framebuffer']) expect(options).not.toContain(sparc)
    await closeWindow(editor)
  })
})

test.describe("web UI: the Creator3D's video modes", () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!(await pveManagerHasFfbRes()), 'the installed pve-manager has no Creator3D video modes yet')
    test.skip(!(await qemuServerHasSparc64FfbRes()), 'the installed qemu-server has no Creator3D video modes yet')
    await login(page)
  })

  test("Hardware → Display: the Creator3D's real modes; 1920x1200x75 writes res=1920x1200x75", async ({ page }) => {
    const vmid = await createVm({ ...WIZARD_LAYOUT, serial0: 'socket', vga: 'ffb' })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = page.locator('.x-window').filter({ hasText: 'Edit: Display' })

    await page.getByText(/^Display$/).dblclick()
    const options = await comboOptions(page, editor, 'Resolution')
    expect(options).toContain('1280x1024, 76 Hz')
    expect(options).toContain('1920x1200, 75 Hz (single buffered, no Z)')
    expect(options).not.toContain('2048x1536')
    await pickCombo(page, editor, 'Resolution', '1920x1200, 75 Hz (single buffered, no Z)')
    await editor.getByRole('button', { name: 'OK' }).click()
    await expect(editor).toBeHidden()

    expect(await vmConfFile(vmid)).toMatch(/^vga: ffb,(.+,)?res=1920x1200x75(,|$)/m)
    expect(await showcmd(vmid)).toContain('sun-ffb.refresh=75')
  })
})

test.describe('web UI: sun4v-ldom', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!(await qemuServerHasSun4vLdom()), 'the installed qemu-server has no sun4v-ldom profile yet')
    test.skip(!(await pveManagerHasSun4vLdom()), 'the installed pve-manager has no sun4v-ldom yet')
    await login(page)
  })

  test(
    'create wizard: virtual disk and DVD on scsi0/scsi1, vnet, the console, 2 CPUs, 2048 MB',
    SMOKE,
    async ({ page }) => {
      const vmid = Number(await pve.get<string>('/cluster/nextid'))
      const wizard = await openWizard(page, 'sparc64-ldom-ui')

      await pickCombo(page, wizard, 'vCPU Architecture', 'SPARC (64-bit)')
      await next(wizard)
      await wizard.getByRole('combobox', { disabled: false, name: 'ISO image:' }).click()
      await page.getByRole('gridcell', { exact: true, name: ISO_NAME }).click()
      await pickCombo(page, wizard, 'Type', 'Solaris Kernel')
      await next(wizard)

      // System: the machine, then only its firmware and the hypervisor console (or none); no agent, no
      // SCSI controller
      expect(await comboOptions(page, wizard, 'Machine')).toContain('sun4v-ldom (logical domain)')
      await pickCombo(page, wizard, 'Machine', 'sun4v-ldom (logical domain)')
      expect(await comboOptions(page, wizard, 'Graphic card')).toEqual(['Serial terminal 0', 'none'])
      await expect(wizard.getByLabel(fieldLabel('Graphic card'))).toHaveValue('Serial terminal 0')
      expect(await comboOptions(page, wizard, 'BIOS')).toEqual(['Default (OpenBIOS (sun4v))'])
      await expect(wizard.getByLabel(fieldLabel('Qemu Agent'))).toBeHidden()
      await expect(wizard.locator('input[name=scsihw]')).toBeHidden()
      await next(wizard)

      // Disks: a virtual disk, scsi0 (the DVD is scsi1), on SCSI only
      await expect(wizard.getByText('scsi0', { exact: true })).toBeVisible()
      await wizard.locator('input[name=controller]').click()
      await expect(page.locator('.x-boundlist:visible li')).toHaveText(['SCSI'])
      await page.keyboard.press('Escape')
      await next(wizard)

      // CPU: two to start with (one spins a host core), at most four
      const cores = wizard.getByLabel(fieldLabel('Cores'))
      await expect(cores).toHaveValue('2')
      await cores.fill('5')
      await expect(wizard.getByRole('button', { name: 'Next' })).toBeDisabled()
      await cores.fill('2')
      await next(wizard)

      // Memory: 2048 MB, at most 4096
      const memory = wizard.getByLabel(fieldLabel('Memory (MiB)'))
      await expect(memory).toHaveValue('2048')
      await memory.fill('6144')
      await expect(wizard.getByRole('button', { name: 'Next' })).toBeDisabled()
      await memory.fill('2048')
      await next(wizard)

      // Network: the virtual network device only
      expect(await comboOptions(page, wizard, 'Model')).toEqual(['Virtual network device (sun4v-ldom only)'])
      await next(wizard)

      await wizard.getByRole('button', { name: 'Finish' }).click()
      await expect.poll(async () => (await pveExec(['test', '-e', `/etc/pve/qemu-server/${vmid}.conf`])).code).toBe(0)
      await expect.poll(async () => (await vmConfFile(vmid)).includes('lock: create'), { timeout: 30_000 }).toBe(false)

      const conf = await vmConfFile(vmid)
      expect(conf).toMatch(/^machine: sun4v-ldom$/m)
      expect(conf).toMatch(/^scsi0: local:\d+\/vm-\d+-disk-0/m)
      expect(conf).toContain(`scsi1: ${ISO},media=cdrom`)
      expect(conf).toMatch(/^net0: vnet=/m)
      expect(conf).toMatch(/^vga: serial0$/m)
      expect(conf).toMatch(/^serial0: socket$/m)
      expect(conf).toMatch(/^cores: 2$/m)
      expect(conf).toMatch(/^memory: 2048$/m)
      for (const key of ['ide\\d+', 'cpu', 'scsihw', 'agent', 'bios', 'audio0'])
        expect(conf).not.toMatch(new RegExp(`^${key}:`, 'm'))

      const cmd = await showcmd(vmid)
      expect(cmd).toContain('-bios openbios-sun4v')
      expect(cmd).toMatch(/-device 'sun4v-vdisk,cfg-handle=0,drive=drive-scsi0,id=scsi0/)
      expect(cmd).toMatch(/-device 'sun4v-vdisk,cfg-handle=1,cdrom=on,drive=drive-scsi1,id=scsi1'/)
      expect(cmd).toMatch(/-device 'sun4v-vnet,mac=[\dA-F:]+,netdev=net0,id=net0'/)
      if (await qemuHasSun4vLdom()) {
        const qemu = await qemuAccepts(vmid)
        expect(qemu.code, qemu.output).toBe(0)
      }
    },
  )

  test("Hardware: the editors offer only sun4v-ldom's choices", async ({ page }) => {
    const vmid = await createVm({ ...LDOM_LAYOUT, cores: 2, memory: 2048 })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = (title: string) => page.locator('.x-window').filter({ hasText: title })

    await expect(page.getByText('none (virtual disks)', { exact: true })).toBeVisible() // SCSI Controller
    await expect(page.getByText('Default (OpenBIOS (sun4v))', { exact: true })).toBeVisible() // BIOS

    // a disk and a CD-ROM: the next virtual disk, scsi2, on SCSI only (scsi0 to scsi15)
    for (const item of ['Hard Disk', 'CD/DVD Drive']) {
      await addHardware(page, item)
      const add = editor(`Add: ${item}`)
      await add.locator('input[name=controller]').click()
      await expect(page.locator('.x-boundlist:visible li')).toHaveText(['SCSI'])
      await page.keyboard.press('Escape')
      const slot = add.locator('input[name=deviceid]')
      await expect(slot).toHaveValue('2')
      await slot.fill('15')
      await expect(slot).toHaveAttribute('aria-invalid', 'false')
      await slot.fill('16')
      await expect(slot).toHaveAttribute('aria-invalid', 'true')
      await closeWindow(add)
    }

    await addHardware(page, 'Network Device')
    const net = editor('Add: Network Device')
    expect(await comboOptions(page, net, 'Model')).toEqual(['Virtual network device (sun4v-ldom only)'])
    await expect(net.getByLabel(fieldLabel('Model'))).toHaveValue('Virtual network device (sun4v-ldom only)')
    await closeWindow(net)

    // no sound and no floppy; one console (serial0, already there)
    const menu = await openAddMenu(page)
    await expect(menu.getByRole('menuitem', { name: 'Audio Device' })).toHaveCount(0)
    await expect(menu.getByRole('menuitem', { name: 'Floppy Drive' })).toHaveCount(0)
    await expect(menu.getByRole('menuitem', { name: 'Serial Port' })).toBeDisabled()
    await closeAddMenu(page)

    await page.getByText(/^Display$/).dblclick()
    expect(await comboOptions(page, editor('Edit: Display'), 'Graphic card')).toEqual(['Serial terminal 0', 'none'])
    await closeWindow(editor('Edit: Display'))

    await page.getByText(/^Processors$/).dblclick()
    const cores = editor('Edit: Processors').getByLabel(fieldLabel('Cores'))
    await expect(cores).toBeEnabled()
    await cores.fill('4')
    await expect(editor('Edit: Processors').getByRole('button', { name: 'OK' })).toBeEnabled()
    await cores.fill('5')
    await expect(editor('Edit: Processors').getByRole('button', { name: 'OK' })).toBeDisabled()
    await closeWindow(editor('Edit: Processors'))

    await page.getByText(/^Memory$/).dblclick()
    await editor('Edit: Memory').getByLabel(fieldLabel('Memory (MiB)')).fill('6144')
    await expect(editor('Edit: Memory').getByRole('button', { name: 'OK' })).toBeDisabled()
    await closeWindow(editor('Edit: Memory'))

    await page.getByText(/^Machine$/).dblclick()
    await expect(editor('Edit: Machine').getByLabel(fieldLabel('Machine'))).toHaveValue('sun4v-ldom (logical domain)')
    await closeWindow(editor('Edit: Machine'))

    // Options: no guest agent (its row is hidden since the UI hides what sun4v-ldom lacks)
    await page.locator('.x-panel').getByText('Options', { exact: true }).first().click()
    if (await pveManagerHidesLdomExtras()) {
      await expect(page.getByText('Protection', { exact: true })).toBeVisible()
      await expect(page.getByText('QEMU Guest Agent', { exact: true })).toHaveCount(0)
    } else {
      await page.getByText('QEMU Guest Agent', { exact: true }).click()
      await expect(page.getByRole('button', { exact: true, name: 'Edit' })).toBeDisabled()
    }
  })

  test('Hardware and Options leave out what sun4v-ldom lacks', async ({ page }) => {
    test.skip(!(await pveManagerHidesLdomExtras()), 'the installed pve-manager offers them')
    const vmid = await createVm({ ...LDOM_LAYOUT, cores: 2, memory: 2048 })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = (title: string) => page.locator('.x-window').filter({ hasText: title })

    // Add: no USB, PCI, VirtIO RNG, Virtiofs or cloud-init (no PCI, USB or ISA bus); disks and NICs stay
    const menu = await openAddMenu(page)
    for (const item of ['USB Device', 'PCI Device', 'VirtIO RNG', 'Virtiofs', 'CloudInit Drive'])
      await expect(menu.getByRole('menuitem', { name: new RegExp(`^${item}`) })).toHaveCount(0)
    for (const item of ['Hard Disk', 'CD/DVD Drive', 'Network Device'])
      await expect(menu.getByRole('menuitem', { name: new RegExp(`^${item}`) })).toBeVisible()
    await closeAddMenu(page)

    // the disk: no discard, IO thread or SSD emulation (they don't reach a virtual disk)
    await page.getByText('Hard Disk (scsi0)', { exact: true }).dblclick()
    const disk = editor('Edit: Hard Disk')
    await disk.getByLabel('Advanced').check()
    await expect(disk.getByLabel(fieldLabel('Cache'))).toBeVisible()
    for (const label of ['Discard', 'IO thread', 'SSD emulation'])
      await expect(disk.getByLabel(fieldLabel(label))).toBeHidden()
    await closeWindow(disk)

    // the NIC: the MTU reaches vnet (1500 to 9000), multiqueue doesn't
    await page.getByText('Network Device (net0)', { exact: true }).dblclick()
    const net = editor('Edit: Network Device')
    await net.getByLabel('Advanced').check()
    const mtu = net.getByLabel(fieldLabel('MTU'))
    await expect(mtu).toBeEnabled()
    await mtu.fill('1400')
    await expect(mtu).toHaveAttribute('aria-invalid', 'true')
    await mtu.fill('9000')
    await expect(mtu).toHaveAttribute('aria-invalid', 'false')
    await expect(net.getByLabel(fieldLabel('Multiqueue'))).toBeHidden()
    await closeWindow(net)

    // memory without ballooning, processors without NUMA
    await page.getByText(/^Memory$/).dblclick()
    await editor('Edit: Memory').getByLabel('Advanced').check()
    await expect(editor('Edit: Memory').getByLabel(fieldLabel('Memory (MiB)'))).toBeVisible()
    for (const label of ['Minimum memory (MiB)', 'Ballooning Device', 'Shares'])
      await expect(editor('Edit: Memory').getByLabel(fieldLabel(label))).toBeHidden()
    await closeWindow(editor('Edit: Memory'))
    await page.getByText(/^Processors$/).dblclick()
    await editor('Edit: Processors').getByLabel('Advanced').check()
    await expect(editor('Edit: Processors').getByLabel(fieldLabel('Cores'))).toBeVisible()
    await expect(editor('Edit: Processors').getByLabel(fieldLabel('Enable NUMA'))).toBeHidden()
    await closeWindow(editor('Edit: Processors'))

    // the machine family stays (qemu-server refuses sun4u for it)
    await page.getByText(/^Machine$/).dblclick()
    expect(await comboOptions(page, editor('Edit: Machine'), 'Machine')).toEqual(['sun4v-ldom (logical domain)'])
    await closeWindow(editor('Edit: Machine'))

    // Options: only what applies to a logical domain
    await page.locator('.x-panel').getByText('Options', { exact: true }).first().click()
    const optionRow = (name: string) =>
      page.locator('.x-grid-cell-inner').filter({ hasText: new RegExp(`^${escapeRegExp(name)}$`) })
    for (const row of ['Name', 'Start at boot', 'OS Type', 'Freeze CPU at startup', 'Protection'])
      await expect(optionRow(row)).toBeVisible()
    for (const row of [
      'Boot Order',
      'Use tablet for pointer',
      'Hotplug',
      'ACPI support',
      'KVM hardware virtualization',
      'Use local time for RTC',
      'RTC start date',
      'SMBIOS settings (type1)',
      'QEMU Guest Agent',
      'Spice Enhancements',
      'VM State storage',
      'AMD SEV',
      'Intel TDX',
    ])
      await expect(optionRow(row)).toHaveCount(0)
  })
})

test.describe('web UI: the Sun Ultra 2', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!(await qemuServerHasUltra2()), 'the installed qemu-server has no ultra2 profile yet')
    test.skip(!(await pveManagerHasUltra2()), 'the installed pve-manager has no Ultra 2 yet')
    await login(page)
  })

  test('create wizard: disk on scsi0, CD-ROM on scsi6, sunhme, cg6, one CPU, 1024 MB', SMOKE, async ({ page }) => {
    const vmid = Number(await pve.get<string>('/cluster/nextid'))
    const wizard = await openWizard(page, 'sparc64-ultra2-ui')

    await pickCombo(page, wizard, 'vCPU Architecture', 'SPARC (64-bit)')
    await next(wizard)
    await wizard.getByRole('combobox', { disabled: false, name: 'ISO image:' }).click()
    await page.getByRole('gridcell', { exact: true, name: ISO_NAME }).click()
    await pickCombo(page, wizard, 'Type', 'Solaris Kernel')
    await next(wizard)

    // System: the machine, then only its firmware and displays; no agent, no SCSI controller to pick
    await pickCombo(page, wizard, 'Machine', 'Sun Ultra 2')
    expect(await comboOptions(page, wizard, 'Graphic card')).toEqual([
      'Default (CG6 (GX/TurboGX))',
      'Serial terminal 0',
      'none',
    ])
    expect(await comboOptions(page, wizard, 'BIOS')).toEqual(['Default (Ultra 2 OpenBoot 3.25)', 'Ultra 2 OpenBoot 3.25'])
    await expect(wizard.getByLabel(fieldLabel('Qemu Agent'))).toBeHidden()
    await expect(wizard.locator('input[name=scsihw]')).toBeHidden()
    await next(wizard)

    // Disks: scsi0, on SCSI only
    await expect(wizard.getByText('scsi0', { exact: true })).toBeVisible()
    await wizard.locator('input[name=controller]').click()
    await expect(page.locator('.x-boundlist:visible li')).toHaveText(['SCSI'])
    await page.keyboard.press('Escape')
    await next(wizard)

    // CPU: one, or two at most
    const cores = wizard.getByLabel(fieldLabel('Cores'))
    await expect(cores).toHaveValue('1')
    await cores.fill('3')
    await expect(wizard.getByRole('button', { name: 'Next' })).toBeDisabled()
    await cores.fill('2')
    await expect(wizard.getByRole('button', { name: 'Next' })).toBeEnabled()
    await cores.fill('1')
    await next(wizard)

    // Memory: 1024 MB, only the four sizes
    const memory = wizard.getByLabel(fieldLabel('Memory (MiB)'))
    await expect(memory).toHaveValue('1024')
    await memory.fill('768')
    await expect(wizard.getByRole('button', { name: 'Next' })).toBeDisabled()
    await memory.fill('1024')
    await next(wizard)

    // Network: the board's
    expect(await comboOptions(page, wizard, 'Model')).toEqual(['Sun Happy Meal (sparc64 only)'])
    await next(wizard)

    await wizard.getByRole('button', { name: 'Finish' }).click()
    await expect.poll(async () => (await pveExec(['test', '-e', `/etc/pve/qemu-server/${vmid}.conf`])).code).toBe(0)
    await expect.poll(async () => (await vmConfFile(vmid)).includes('lock: create'), { timeout: 30_000 }).toBe(false)

    const conf = await vmConfFile(vmid)
    expect(conf).toMatch(/^machine: ultra2$/m)
    expect(conf).toMatch(/^scsi0: local:\d+\/vm-\d+-disk-0/m)
    expect(conf).toContain(`scsi6: ${ISO},media=cdrom`)
    expect(conf).toMatch(/^net0: sunhme=/m)
    expect(conf).toMatch(/^memory: 1024$/m)
    for (const key of ['ide\\d+', 'cpu', 'scsihw', 'agent', 'balloon'])
      expect(conf).not.toMatch(new RegExp(`^${key}:`, 'm'))
  })

  test("Hardware: the editors and the Add menu offer only the Ultra 2's choices", async ({ page }) => {
    // IDs 0 to 6 taken: the next disk goes to 8, 7 is the controller's
    const disks = Object.fromEntries([1, 2, 3, 4, 5].map((n) => [`scsi${n}`, 'none,media=cdrom']))
    const vmid = await createVm({ ...ULTRA2_LAYOUT, ...disks })
    await page.goto(`/#v1:0:=qemu%2F${vmid}:4:=hardware`)
    await page.reload() // the resource tree learns about VMs created after login only on a reload
    await page.locator('.x-panel').getByText('Hardware', { exact: true }).first().click()
    const editor = (title: string) => page.locator('.x-window').filter({ hasText: title })

    await expect(page.getByText('Default (Ultra 2 OpenBoot 3.25)', { exact: true })).toBeVisible()
    await expect(page.getByText('Default (FAS366)', { exact: true })).toBeVisible()

    await addHardware(page, 'Hard Disk')
    const add = editor('Add: Hard Disk')
    const slot = add.locator('input[name=deviceid]')
    await expect(slot).toHaveValue('8')
    for (const [id, invalid] of [
      ['7', 'true'],
      ['15', 'false'],
      ['16', 'true'],
    ] as const) {
      await slot.fill(id)
      await expect(slot).toHaveAttribute('aria-invalid', invalid)
    }
    await closeWindow(add)

    const menu = await openAddMenu(page)
    for (const item of ['USB Device', 'PCI Device', 'VirtIO RNG', 'Virtiofs', 'CloudInit Drive'])
      await expect(menu.getByRole('menuitem', { name: new RegExp(`^${item}`) })).toHaveCount(0)
    await expect(menu.getByRole('menuitem', { name: 'Network Device' })).toBeDisabled() // it has one
    for (const item of ['Audio Device', 'Floppy Drive'])
      await expect(menu.getByRole('menuitem', { name: item })).toBeVisible()
    await closeAddMenu(page)

    await page.getByText(/^Machine$/).dblclick()
    expect(await comboOptions(page, editor('Edit: Machine'), 'Machine')).toEqual(['Sun Ultra 2'])
    await closeWindow(editor('Edit: Machine'))
  })
})

async function login(page: Page) {
  await page.goto('/')
  await page.locator('input[name=username]').fill('root')
  await page.locator('input[name=password]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Login' }).click()
  // Every login on a node without a subscription.
  await page.getByRole('button', { name: 'OK' }).click()
}

async function openWizard(page: Page, name: string) {
  await page.getByRole('button', { name: 'Create VM' }).click()
  const wizard = page.locator('.x-window').filter({ hasText: 'Create: Virtual Machine' })
  await wizard.getByLabel('Name').fill(name)
  await wizard.getByLabel('Advanced').check()
  return wizard
}

async function next(wizard: ReturnType<Page['locator']>) {
  await wizard.getByRole('button', { name: 'Next' }).click()
}

/** Opens the combo labelled `label` in `win` and picks the entry showing `option`. */
async function pickCombo(page: Page, win: ReturnType<Page['locator']>, label: string, option: string) {
  await win.getByLabel(fieldLabel(label)).click()
  await page.locator('.x-boundlist:visible li').filter({ hasText: option }).first().click()
}

/** The entries the combo labelled `label` offers. */
async function comboOptions(page: Page, win: ReturnType<Page['locator']>, label: string): Promise<string[]> {
  await win.getByLabel(fieldLabel(label)).click()
  const items = page.locator('.x-boundlist:visible li')
  await expect(items.first()).toBeVisible()
  const texts = await items.allInnerTexts()
  await page.keyboard.press('Escape')
  return texts.map((t) => t.trim())
}

/** An ExtJS field label: the text, then a colon. */
function fieldLabel(label: string): RegExp {
  return new RegExp(`^${label.replace(/[()]/g, '[$&]')}:?$`)
}

async function closeWindow(win: ReturnType<Page['locator']>) {
  await win.locator('.x-tool-close').click()
  await expect(win).toBeHidden()
}
