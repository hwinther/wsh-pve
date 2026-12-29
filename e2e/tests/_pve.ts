import { type APIRequestContext, expect, type Locator, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import http from 'node:http'

// Helpers for the PVE node under test: its API (with a root@pam ticket) and commands run inside the
// container (qm showcmd, reading /etc/pve), through the Docker Engine API so the tests need no docker
// CLI. DOCKER_HOST=tcp://host:port or the default /var/run/docker.sock.

export const NODE = process.env.PVE_NODE ?? 'pve'

/**
 * Puts a test in the smoke set: `test(title, SMOKE, fn)`, or `cond ? SMOKE : {}` for some cases of a
 * test made in a loop. `--grep @smoke` runs the smoke set (e2e/README.md, "Smoke and regression").
 */
export const SMOKE = { tag: '@smoke' }
export const CONTAINER = process.env.PVE_CONTAINER ?? 'wsh-pve-e2e'
export const PASSWORD = process.env.PVE_ROOT_PASSWORD ?? 'e2e-password'

export interface Pve {
  get: <T>(path: string) => Promise<T>
  post: <T>(path: string, form: Record<string, number | string>) => Promise<T>
  /** A synchronous PUT (a config update applied to a running VM right away). */
  put: <T>(path: string, form: Record<string, number | string>) => Promise<T>
  delete: (path: string) => Promise<void>
  /** A call expected to fail: its status and the error text (status line and body). */
  refused: (
    method: 'DELETE' | 'GET' | 'POST' | 'PUT',
    path: string,
    form?: Record<string, number | string>,
  ) => Promise<Refusal>
}

export interface Refusal {
  status: number
  message: string
}

/** An API client authenticated as root@pam, or another user (ticket cookie + CSRF header). */
export async function pveApi(
  request: APIRequestContext,
  { password = PASSWORD, username = 'root@pam' }: { password?: string; username?: string } = {},
): Promise<Pve> {
  const login = await request.post('/api2/json/access/ticket', {
    form: { password, username },
  })
  expect(login.ok(), await login.text()).toBe(true)
  const { data } = (await login.json()) as { data: { CSRFPreventionToken: string; ticket: string } }
  const headers = { Cookie: `PVEAuthCookie=${data.ticket}`, CSRFPreventionToken: data.CSRFPreventionToken }

  const unwrap = async <T>(res: Awaited<ReturnType<APIRequestContext['get']>>): Promise<T> => {
    expect(res.ok(), `${res.url()}: ${res.status()} ${await res.text()}`).toBe(true)
    return ((await res.json()) as { data: T }).data
  }
  return {
    delete: async (path) => {
      await unwrap(await request.delete(`/api2/json${path}`, { headers }))
    },
    get: async (path) => unwrap(await request.get(`/api2/json${path}`, { headers })),
    post: async (path, form) => unwrap(await request.post(`/api2/json${path}`, { form, headers })),
    put: async (path, form) => unwrap(await request.put(`/api2/json${path}`, { form, headers })),
    refused: async (method, path, form) => {
      const res = await request.fetch(`/api2/json${path}`, { form, headers, method })
      const body = await res.text()
      expect(res.ok(), `${method} ${path} succeeded: ${body}`).toBe(false)
      return { message: `${res.statusText()} ${body}`, status: res.status() }
    },
  }
}

const CHECK_QEMU_EXTRAS = readFileSync(new URL('../../scripts/check-qemu-extras.sh', import.meta.url), 'utf8')

/**
 * scripts/check-qemu-extras.sh for one optional extra of the installed pve-qemu-kvm (3dfx, openbios,
 * openbios-sparc64, openbios-m64, sun-proms): exit code 0 when it's there, 1 when it isn't.
 */
export async function checkQemuExtra(
  name: string,
  env: Record<string, string> = {},
): Promise<{ code: number; output: string }> {
  const vars = Object.entries(env).map(([k, v]) => `${k}=${v}`)
  return pveExec(['env', ...vars, 'bash', '-c', CHECK_QEMU_EXTRAS, 'check-qemu-extras', '--root', '/', '--only', name])
}

/** Runs a command in the PVE container and returns its combined output and exit code. */
export async function pveExec(cmd: string[]): Promise<{ code: number; output: string }> {
  const created = (await docker('POST', `/containers/${CONTAINER}/exec`, {
    AttachStderr: true,
    AttachStdout: true,
    Cmd: cmd,
    Tty: true, // one raw stream, no multiplexing headers
  })) as { Id: string }
  const output = (await docker('POST', `/exec/${created.Id}/start`, { Detach: false, Tty: true }, true)) as string
  const { ExitCode } = (await docker('GET', `/exec/${created.Id}/json`)) as { ExitCode: number }
  return { code: ExitCode, output }
}

/**
 * The last lines of the log of a compose service's container (by the compose service label), for a
 * test to attach when a helper service misbehaves. '' when there is no such container.
 */
export async function serviceLogs(service: string, tail = 200): Promise<string> {
  const filters = encodeURIComponent(JSON.stringify({ label: [`com.docker.compose.service=${service}`] }))
  const [found] = (await docker('GET', `/containers/json?filters=${filters}`)) as { Id: string }[]
  if (!found) return ''
  const path = `/containers/${found.Id}/logs?stdout=1&stderr=1&tail=${tail}`
  const raw = (await docker('GET', path, undefined, 'buffer')) as Buffer
  // without a TTY the log is frames: an 8-byte header (stream, 0, 0, 0, size as uint32 BE), then the text
  const lines: string[] = []
  for (let at = 0; at + 8 <= raw.length;) {
    const size = raw.readUInt32BE(at + 4)
    lines.push(raw.subarray(at + 8, at + 8 + size).toString('utf8'))
    at += 8 + size
  }
  return lines.join('')
}

/**
 * Whether the installed qemu-server gives the 3dfx binary OPENGLIDE_DIR, a directory of the VM's for
 * OpenGLide's files. TODO: remove with its test.fail() once a qemu-server with it is published.
 */
export async function hasQemu3dfxDir(): Promise<boolean> {
  const probe = await pveExec([
    'perl',
    '-MPVE::QemuServer::Helpers',
    '-e',
    `print defined(&PVE::QemuServer::Helpers::prepare_qemu_3dfx_env) ? 'dir=yes' : 'dir=no';`,
  ])
  expect(probe.output, probe.output).toMatch(/^dir=(yes|no)$/m)
  return probe.output.includes('dir=yes')
}

/** Whether the file in the container contains the text (a probe of an installed package). */
async function installedHas(file: string, text: string): Promise<boolean> {
  return (await pveExec(['grep', '-qF', '--', text, file])).code === 0
}

/**
 * Whether a line of the file in the container matches the extended regular expression: for a probe of a
 * list that later packages may add to, which its whole text would miss.
 */
async function installedMatches(file: string, regex: string): Promise<boolean> {
  return (await pveExec(['grep', '-qE', '--', regex, file])).code === 0
}

/**
 * Whether the installed qemu-server refuses efidisk0 and tpmstate0 on sparc32 (up to 9.2.20+wsh3 it
 * took a tpmstate0, and the VM then failed to start: qemu-system-sparc has no tpm-tis).
 * TODO: remove with its test.fail() once a qemu-server with it is published.
 */
export async function qemuServerRefusesSparcFwDisks(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', 'sun4m has no UEFI firmware and no TPM')
}

/**
 * Whether the installed qemu-server prints nothing but the command in `qm showcmd` for a VM with a
 * vga `server` (up to 9.2.20+wsh3 it printed "-- Using <display> display ..." first).
 * TODO: remove with its test.fail() once a qemu-server with it is published.
 */
export async function qemuServerShowcmdClean(): Promise<boolean> {
  return !(await installedHas('/usr/share/perl5/PVE/QemuServer.pm', '-- Using $displayType display'))
}

/**
 * Whether the installed pve-manager hides EFI Disk and TPM State on sparc (Hardware → Add and the
 * create wizard's Add TPM). TODO: remove with its test.fail() once a pve-manager with it is published.
 */
export async function pveManagerHidesSparcFwDisks(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', 'efidisk_menuitem.setHidden(isSparc)')
}

/**
 * Whether the installed qemu-server offers the ATI Rage Pro on sparc64 (`vga: ati`, with
 * `sun-keyboard=on` on the machine). TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerHasSparc64Ati(): Promise<boolean> {
  return installedMatches('/usr/share/perl5/PVE/QemuServer/Machine.pm', String.raw`vga => \[qw\(([^)]* )?ati[ )]`)
}

/**
 * Whether the installed qemu-server offers Sun's OpenBoot 3.31 on sparc64 (bios: ultra5-obp-3.31.bin).
 * TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerHasSparc64OpenBoot(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', "'ultra5-obp-3.31.bin' => {")
}

/**
 * Whether the installed pve-manager offers Sun's OpenBoot 3.31 as a sparc64 firmware.
 * TODO: remove with the skips once a pve-manager with it is published.
 */
export async function pveManagerHasSparc64OpenBoot(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "'ultra5-obp-3.31.bin': 'Ultra 5/10 OpenBoot 3.31'")
}

/**
 * Whether the installed qemu-server has the sparc64 logical domain profile (machine: sun4v-ldom).
 * TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerHasSun4vLdom(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', "machine => 'sun4v-ldom'")
}

/** Whether the installed pve-qemu-kvm has the sun4v-ldom machine's firmware (openbios-sun4v, wsh/0325). */
export async function qemuHasSun4vLdom(): Promise<boolean> {
  return (await pveExec(['test', '-s', '/usr/share/kvm/openbios-sun4v'])).code === 0
}

/** Whether the installed pve-qemu-kvm has Sun's OpenBoot 3.31 image (from submodules/sparc). */
export async function qemuHasOpenBootImage(): Promise<boolean> {
  return (await pveExec(['test', '-s', '/usr/share/kvm/ultra5-obp-3.31.bin'])).code === 0
}

/**
 * Whether the installed pve-manager offers the ATI Rage Pro in the sparc64 display lists.
 * TODO: remove with the branches once a pve-manager with it is published.
 */
export async function pveManagerHasSparc64Ati(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "ati: 'ATI Rage Pro'")
}

/**
 * Whether the installed qemu-server gives the ATI Rage Pro the video memory of `vga: ati,memory=` (4, 6 or
 * 8 MiB, `-global ati-rage-pro.vram-mb`). TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerHasSparc64AtiMemory(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', "'ati-memory' =>")
}

/**
 * Whether the installed pve-manager's Display dialog takes only 4, 6 or 8 MiB for the ATI Rage Pro.
 * TODO: remove with the skip once a pve-manager with it is published.
 */
export async function pveManagerHasAtiMemory(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "name: 'atiMemoryHint'")
}

/**
 * Whether the installed pve-manager offers the Creator3D (FFB) in the sparc64 display lists.
 * TODO: remove with the branches once a pve-manager with it is published.
 */
export async function pveManagerHasSparc64Ffb(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "ffb: 'Creator3D (FFB)'")
}

/**
 * Whether the installed qemu-server takes the Creator3D's video mode (`vga: ffb,res=`, the real card's
 * modes, `-global sun-ffb.width/height/refresh`). TODO: remove with the skips once a qemu-server with it
 * is published.
 */
export async function qemuServerHasSparc64FfbRes(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', "'ffb-modes' =>")
}

/**
 * Whether the installed pve-qemu-kvm's Creator3D has the real card's video modes (pve-qemu wsh/0351: the
 * sun-ffb property refresh). TODO: remove with the skip once a pve-qemu-kvm with it is published.
 */
export async function qemuHasFfbModes(): Promise<boolean> {
  return installedHas('/usr/bin/qemu-system-sparc64', 'on a Creator3D; it has')
}

/**
 * Whether the installed pve-manager's Display dialog offers the Creator3D's video modes.
 * TODO: remove with the skip once a pve-manager with it is published.
 */
export async function pveManagerHasFfbRes(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "isFfb: (get) => get('type') === 'ffb'")
}

/**
 * Whether the installed pve-manager's audio editor offers sun4u's CS4231 (before, it offered the x86
 * cards and SPICE there, which qemu-server refuses).
 * TODO: remove with the branch once a pve-manager with it is published.
 */
export async function pveManagerHasSparc64Audio(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', 'CS4231 (Ultra 5/10, built in)')
}

/**
 * Whether the installed pve-manager offers sparc64's sun4v-ldom machine (its own buses, NIC model, displays
 * and limits in the wizard and the Hardware editors). TODO: remove with the skip once a pve-manager with it
 * is published.
 */
export async function pveManagerHasSun4vLdom(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "ldomCategory: 'sparc64:sun4v-ldom'")
}

/**
 * Whether the installed qemu-server has the Sun Ultra 2 profile (sparc64, machine: ultra2).
 * TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerHasUltra2(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', "machine => 'ultra2'")
}

/** Whether the installed pve-manager offers it. TODO: remove with the skip once a pve-manager with it is published. */
export async function pveManagerHasUltra2(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "ultra2Category: 'sparc64:ultra2'")
}

/**
 * Whether the installed qemu-server refuses what sun4v-ldom lacks beyond its first profile (USB, PCI, RNG,
 * NUMA, hotplug, balloon, -rtc, ACPI off, cloud-init, a vnet MTU QEMU refuses, saved state, a change of
 * machine family). TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerRefusesLdomExtras(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/Machine.pm', "'vnet-mtu' =>")
}

/**
 * Whether the installed pve-manager hides what sun4v-ldom lacks (Hardware → Add, Options rows, the disk,
 * NIC, memory and processor editors' fields, the machine family) and maps the wizard's 'sparc64 (sun)' to
 * sun4u. TODO: remove with the skips once a pve-manager with it is published.
 */
export async function pveManagerHidesLdomExtras(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', 'ldomHiddenHardware')
}

/**
 * Whether the installed qemu-server has the GL display of a 3dfx VM (`vga: ...,mesa-display=...`).
 * TODO: remove with the skips once a qemu-server with it is published.
 */
export async function qemuServerHasMesaDisplay(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer.pm', "'mesa-display' => {")
}

/**
 * Whether the installed qemu-server passes accel=kvm to the 3dfx binary when the VM's kvm option is on
 * (before, QEMU chose TCG for it: the binary's name doesn't end in "kvm").
 * TODO: remove with the skip once a qemu-server with it is published.
 */
export async function qemuServerNames3dfxAccel(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer.pm', "push @$machineFlags, 'accel=kvm';")
}

/**
 * Whether the installed pve-manager has the "3DFX/Mesa display" field in the Display dialog.
 * TODO: remove with the skips once a pve-manager with it is published.
 */
export async function pveManagerHasMesaDisplay(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "name: 'mesa-display'")
}

/**
 * Whether the installed 3dfx binary hands Glide frames to a GL display as a dmabuf and starts
 * egl-headless without a render node (Mesa's surfaceless platform): pve-qemu-kvm with stage 2 of the
 * 3dfx ROADMAP entry. TODO: remove with the skips once a pve-qemu-kvm with it is published.
 */
export async function qemu3dfxHasGlDisplay(): Promise<boolean> {
  return installedHas('/usr/bin/qemu-system-x86_64-3dfx', "using Mesa's surfaceless EGL platform")
}

/**
 * Whether the installed qemu-server has the D-Bus display (vga: display=dbus, mesa-display=dbus,
 * audio0 driver dbus, the wsh-dbus-display@ unit). TODO: remove with the skips once published.
 */
export async function qemuServerHasDbusDisplay(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/DBusDisplay.pm', 'wsh-dbus-display')
}

/**
 * Whether the installed qemu-server has the VM option dbus-display-uids (more uids on a VM's
 * D-Bus display bus, for an unprivileged container). TODO: remove with the skip once published.
 */
export async function qemuServerHasDbusDisplayUids(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/QemuServer/DBusDisplay.pm', 'dbus-display-uids')
}

/**
 * Whether the installed pve-manager has the "D-Bus display" field in the Display dialog.
 * TODO: remove with the skips once a pve-manager with it is published.
 */
export async function pveManagerHasDbusDisplay(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "name: 'dbus-refresh'")
}

/**
 * Whether the installed QEMU takes -display dbus,refresh-ms= and VNC next to dbus,gl=on (pve-qemu
 * wsh/0130-0131). TODO: remove with the skips once a pve-qemu-kvm with them is published.
 */
export async function qemuHasDbusRefresh(): Promise<boolean> {
  return installedHas('/usr/bin/qemu-system-x86_64', 'refresh-ms must be at most')
}

/**
 * Whether the installed pve-manager has the node's Streaming panel (and mounts the API of
 * wsh-streaming). TODO: remove with the skip once a pve-manager with it is published.
 */
export async function pveManagerHasStreamingPanel(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', 'pveNodeStreaming')
}

/**
 * Whether the installed pve-manager ships the WSH colour themes (in proxmox-widget-toolkit's themes
 * directory) and offers them in Color Theme. TODO: remove with the skips once it is published.
 */
export async function pveManagerHasWshThemes(): Promise<boolean> {
  return (
    (await pveExec(['test', '-e', '/usr/share/javascript/proxmox-widget-toolkit/themes/theme-wsh-auto.css'])).code ===
      0 && (await installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', "'wsh-auto': 'WSH (auto)'"))
  )
}

/**
 * Whether the installed pve-manager's Streaming panel can manage Wolf in a container (phase 4).
 * TODO: remove with the skips once a pve-manager with it is published.
 */
export async function pveManagerManagesWolf(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', 'wsh-streaming/containers/')
}

/**
 * Whether the installed wsh-streaming has the calls that manage Wolf in a container (phase 4).
 * TODO: remove with the skips once a wsh-streaming with them is published.
 */
export async function wshStreamingManagesWolf(): Promise<boolean> {
  return installedHas('/usr/share/perl5/PVE/API2/WshStreaming.pm', 'may_manage_wolf')
}

/**
 * Whether the installed pve-manager has the Hookscript editor in the VM and container Options.
 * TODO: remove with the skip once a pve-manager with it is published.
 */
export async function pveManagerHasHookscriptEditor(): Promise<boolean> {
  return installedHas('/usr/share/pve-manager/js/pvemanagerlib.js', 'pveHookscriptEdit')
}

/** Whether the optional package wsh-streaming is installed. */
export async function wshStreamingInstalled(): Promise<boolean> {
  return (await pveExec(['test', '-e', '/usr/share/perl5/PVE/API2/WshStreaming.pm'])).code === 0
}

/** The VM's config file as pmxcfs stores it. */
export async function vmConfFile(vmid: number): Promise<string> {
  const { code, output } = await pveExec(['cat', `/etc/pve/qemu-server/${vmid}.conf`])
  expect(code, output).toBe(0)
  return output
}

/**
 * Writes a VM config file directly, bypassing the API's schema check: how a config that the API would
 * refuse (or one copied from another node) reaches qemu-server.
 */
export async function writeConfFile(vmid: number, lines: string[]): Promise<void> {
  const { code, output } = await pveExec([
    'sh',
    '-c',
    'printf "%s\\n" "$@" > /etc/pve/qemu-server/$0.conf',
    String(vmid),
    ...lines,
  ])
  expect(code, output).toBe(0)
}

/** `qm showcmd <vmid>` as one argument per line, plus anything qm printed before it. */
export async function showcmd(vmid: number): Promise<string> {
  const { code, output } = await pveExec(['qm', 'showcmd', String(vmid), '--pretty'])
  expect(code, output).toBe(0)
  return output
}

/**
 * Starts the VM's QEMU command frozen (-S) with no display, monitor or network peer, then kills it:
 * QEMU validates every machine, device and bus argument at startup, so a command a real start would
 * reject fails here too, without running a guest. The QMP/VNC sockets and the tap netdev need a live
 * node, so the sockets are dropped and the tap becomes a hubport.
 *
 * `keepDisplay` keeps the command's own `-display` (the SDL display of a VM with a `server`) instead of
 * `-display none`, with SDL's dummy video driver: QEMU then sets up the SDL display without an X server,
 * so this checks that the binary has it and takes the options, not that the display works.
 *
 * A D-Bus display (`-display dbus,addr=...`) is kept with `p2p=yes` in place of the VM's bus, which
 * doesn't exist here: QEMU then waits for a client instead of connecting, and `-audiodev dbus` (which
 * QEMU refuses without the D-Bus display) and `refresh-ms` are checked too.
 */
export async function qemuAccepts(
  vmid: number,
  { keepDisplay = false }: { keepDisplay?: boolean } = {},
): Promise<{ code: number; output: string }> {
  const display = keepDisplay ? 'SDL_VIDEODRIVER=dummy' : ''
  const noDisplay = keepDisplay ? '' : '-display none'
  const script = `
set -e
# The patches print notes ("-- Using ...", "... ignoring: ...") before the command; it's the last line.
cmd=$(qm showcmd ${vmid} | tail -n 1)
eval "set -- $cmd"
bin=$1; shift
args=""
dbus=""
while [ $# -gt 0 ]; do
  case "$1" in
    # A serial port's socket chardev is kept: the device or -serial that uses it needs it.
    -chardev) case "$2" in *id=serial*) ;; *) shift 2; continue ;; esac ;;
    -mon|-pidfile|-vnc) shift 2; continue ;;
    -object) case "$2" in monitor-qmp*) shift 2; continue ;; esac ;;
    # A tap needs the host bridge; a hubport with the same id keeps the NIC's netdev= valid.
    -netdev) case "$2" in *type=tap*)
        id=$(printf %s "$2" | sed -n 's/.*[,]id=\\([^,]*\\).*/\\1/p')
        args="$args -netdev 'hubport,id=$id,hubid=0'"; shift 2; continue ;; esac ;;
    -net) case "$2" in *type=tap*) shift 2; continue ;; esac ;;
    -daemonize) shift; continue ;;
    -display) case "$2" in dbus*)
        dbus=1
        args="$args -display '$(printf %s "$2" | sed 's/addr=[^,]*/p2p=yes/')'"; shift 2; continue ;; esac ;;
  esac
  args="$args '$(printf %s "$1" | sed "s/'/'\\\\''/g")'"
  shift
done
eval "set -- $args"
nodisplay="${noDisplay}"
[ -n "$dbus" ] && nodisplay=""
rm -f /tmp/e2e-${vmid}.pid
set +e
${display} timeout 20 "$bin" "$@" -S $nodisplay -monitor none -serial none -daemonize -pidfile /tmp/e2e-${vmid}.pid
rc=$?
[ -f /tmp/e2e-${vmid}.pid ] && kill "$(cat /tmp/e2e-${vmid}.pid)"
exit $rc
`
  return pveExec(['sh', '-c', script])
}

function docker(method: string, path: string, body?: unknown, raw: boolean | 'buffer' = false): Promise<unknown> {
  const host = process.env.DOCKER_HOST
  const target = host?.startsWith('tcp://')
    ? (() => {
        const url = new URL(host.replace('tcp://', 'http://'))
        return { host: url.hostname, port: Number(url.port) }
      })()
    : { socketPath: host?.replace('unix://', '') ?? '/var/run/docker.sock' }
  const payload = body === undefined ? undefined : JSON.stringify(body)
  return new Promise((resolve, reject) => {
    const req = http.request(
      { ...target, headers: payload ? { 'Content-Type': 'application/json' } : {}, method, path: `/v1.43${path}` },
      (res) => {
        const chunks: Buffer[] = []
        res.on('data', (c: Buffer) => chunks.push(c))
        res.on('end', () => {
          const data = Buffer.concat(chunks)
          const text = data.toString('utf8')
          if ((res.statusCode ?? 500) >= 400) {
            reject(new Error(`docker ${method} ${path}: ${res.statusCode} ${text}`))
          } else if (raw === 'buffer') {
            resolve(data)
          } else {
            resolve(raw || !text ? text : JSON.parse(text))
          }
        })
      },
    )
    req.on('error', reject)
    if (payload) req.write(payload)
    req.end()
  })
}

// The web UI's Hardware view. ExtJS moves the focus a moment after a window opens or closes (back to
// the Add button, or to a window's media search field), and a click that lands before that can be
// undone: the Add button toggles its menu, and a picker closes when its field loses the focus. These
// helpers check that each step took and do it again if not.

/** The Hardware view's Add menu, while it is shown. */
export function addMenu(page: Page): Locator {
  return page.locator('.x-menu:visible').filter({ has: page.getByRole('menuitem', { name: /^Hard Disk/ }) })
}

/** Opens the Hardware view's Add menu and returns it once it shows. */
export async function openAddMenu(page: Page): Promise<Locator> {
  const menu = addMenu(page)
  await expect(async () => {
    if (!(await menu.isVisible())) await page.getByRole('button', { name: 'Add' }).click({ timeout: 2_000 })
    await expect(menu).toBeVisible({ timeout: 2_000 })
  }).toPass({ timeout: 20_000 })
  return menu
}

/** Closes the Add menu. A menu opened by a click has no focus, so Escape doesn't reach it: click Add again. */
export async function closeAddMenu(page: Page): Promise<void> {
  const menu = addMenu(page)
  await expect(async () => {
    if (await menu.isVisible()) await page.getByRole('button', { name: 'Add' }).click({ timeout: 2_000 })
    await expect(menu).toBeHidden({ timeout: 2_000 })
  }).toPass({ timeout: 20_000 })
}

/** Add -> `item`. An item's accessible name ends with its Font Awesome glyph: match the start. */
export async function addHardware(page: Page, item: string): Promise<void> {
  const entry = addMenu(page).getByRole('menuitem', { name: new RegExp(`^${escapeRegExp(item)}`) })
  await expect(async () => {
    await openAddMenu(page)
    await entry.click({ timeout: 2_000 })
  }).toPass({ timeout: 30_000 })
}

/**
 * Opens the combo `field` and picks the first entry whose text starts with `option`. Plain combos
 * open a boundlist, the storage/file selectors a grid picker; either can close again before the
 * click (its store still loading, or the window focusing its search field), so open it again.
 */
export async function pickComboEntry(page: Page, field: Locator, option: string): Promise<void> {
  const entry = page
    .locator('.x-boundlist:visible li, .x-layer.x-grid:visible .x-grid-cell-inner')
    .filter({ hasText: new RegExp(`^${escapeRegExp(option)}`) })
    .first()
  await expect(async () => {
    if (!(await entry.isVisible())) await field.click({ timeout: 2_000 })
    await entry.click({ timeout: 2_000 })
  }).toPass({ timeout: 30_000 })
}

export function escapeRegExp(text: string): string {
  return text.replaceAll(/[.*+?^${}()|[\]\\]/g, String.raw`\$&`)
}
