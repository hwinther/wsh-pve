import { expect, type Page, test } from '@playwright/test'

import {
  NODE,
  PASSWORD,
  type Pve,
  pveApi,
  pveExec,
  pveManagerHasStreamingPanel,
  qemuHasDbusRefresh,
  vmConfFile,
  wshStreamingInstalled,
} from './_pve'

// The node's Streaming panel (pve-manager) and its read-only API (the optional package
// wsh-streaming). Containers can't run in this PVE container (LXC is masked), so the streaming
// container is only a configuration: that is all the API looks at. VMs are started under TCG without
// a guest, as in dbus-display.spec.ts. The panel's masks (package missing or too old) and its
// escaping are tested with answers made here, so they need no package.

const CTID = 9500
const CT_UID = 300000
const USER = 'e2e-streaming@pve'
const USER_PASSWORD = 'e2e-streaming-password'
const API = `/nodes/${NODE}/wsh-streaming`

interface Check {
  fix: string
  id: string
  ok: number
}
interface Issue {
  level: string
  text: string
}
interface Status {
  'api-version': number
  checks: Check[]
  containers: { checks: Check[]; ctid: number; hostname: string; issues: Issue[]; running: number; uid?: number }[]
  'hidden-containers': number
  supported: number
  'wolf-config': string
}
interface Row {
  audio?: string
  display: string
  issues: Issue[]
  name: string
  running: number
  socket: number
  'uid-ok'?: number
  uids: number[]
  vmid: number
}

let pve: Pve

test.beforeEach(async ({ request }) => {
  pve = await pveApi(request)
  test.skip(!(await pveManagerHasStreamingPanel()), 'the installed pve-manager has no Streaming panel yet')
})

async function login(page: Page) {
  await page.goto('/')
  await page.locator('input[name=username]').fill('root')
  await page.locator('input[name=password]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Login' }).click()
  // Every login on a node without a subscription.
  await page.getByRole('button', { name: 'OK' }).click()
}

async function openPanel(page: Page) {
  await login(page)
  await page.goto(`/#v1:0:=node%2F${NODE}:4:=wsh-streaming`)
  await page.locator('.x-panel').getByText('Streaming', { exact: true }).first().click()
}

const texts = (issues: Issue[]) => issues.map((i) => `${i.level}: ${i.text}`).join('\n')

test.describe('the panel with answers made here', () => {
  /** Answers the panel's calls; a function's result is the response's body. */
  async function answer(page: Page, status: unknown, vms: unknown = { data: [], success: 1 }) {
    await page.route(/\/api2\/extjs\/nodes\/[^/]+\/wsh-streaming\/status/, (route) => route.fulfill({ json: status }))
    await page.route(/\/api2\/extjs\/nodes\/[^/]+\/wsh-streaming\/vms/, (route) => route.fulfill({ json: vms }))
  }
  const status = {
    'api-version': 1,
    checks: [],
    containers: [],
    'hidden-containers': 0,
    supported: 1,
    'wolf-config': 'manual',
  }

  test('says how to install a missing wsh-streaming', async ({ page }) => {
    // what pveproxy answers for a path without a method
    const message = `Method 'GET ${API}/status' not implemented`
    await answer(page, { data: null, message, status: 501, success: 0 })
    await openPanel(page)
    await expect(page.getByText(`wsh-streaming is not installed on node ${NODE}.`)).toBeVisible()
    await expect(page.getByText('apt install wsh-streaming')).toBeVisible()
    // nothing to install it with yet
    await expect(page.getByRole('button', { name: /install/i })).toHaveCount(0)
  })

  test('says when wsh-streaming is too old', async ({ page }) => {
    await answer(page, { data: { ...status, 'api-version': 0 }, success: 1 })
    await openPanel(page)
    await expect(page.getByText(`wsh-streaming on node ${NODE} is too old for this panel.`)).toBeVisible()
  })

  test('shows another error as it is', async ({ page }) => {
    await answer(page, { data: null, message: 'Permission check failed', status: 403, success: 0 })
    await openPanel(page)
    await expect(page.getByText('Permission check failed (403)')).toBeVisible()
    await expect(page.getByText('is not installed')).toHaveCount(0)
  })

  test('escapes what comes from configurations', async ({ page }) => {
    const html = (id: string) => `<img src=x class="e2e-injected" alt="${id}">`
    await answer(
      page,
      {
        data: {
          ...status,
          checks: [{ fix: html('fix'), id: 'x', ok: 0, text: html('check') }],
          containers: [
            {
              checks: [{ fix: html('ct-fix'), id: 'y', ok: 0, text: html('ct-check') }],
              ctid: CTID,
              hostname: html('hostname'),
              issues: [{ level: 'warning', text: html('ct-issue') }],
              running: 0,
              uid: CT_UID,
              unprivileged: 1,
            },
          ],
        },
        success: 1,
      },
      {
        data: [
          {
            audio: html('audio'),
            display: html('display'),
            gl: 0,
            issues: [{ level: 'error', text: html('issue') }],
            name: html('name'),
            running: 0,
            socket: 0,
            uids: [],
            vmid: 101,
          },
        ],
        success: 1,
      },
    )
    await openPanel(page)
    const ids = ['check', 'fix', 'ct-check', 'ct-fix', 'hostname', 'ct-issue', 'name', 'display', 'audio', 'issue']
    for (const id of ids) {
      await expect(page.getByText(`alt="${id}"`).first()).toBeAttached()
    }
    await expect(page.locator('img.e2e-injected')).toHaveCount(0)
  })
})

test('without wsh-streaming the API path does not exist and the node works', async () => {
  test.skip(await wshStreamingInstalled(), 'wsh-streaming is installed')
  await expect(pve.get(`${API}/status`)).rejects.toThrow(/501/)
  const index = await pve.get<{ name: string }[]>(`/nodes/${NODE}`)
  expect(index.map(({ name }) => name)).toContain('qemu')
  expect(index.map(({ name }) => name)).not.toContain('wsh-streaming')
})

test.describe('with wsh-streaming', () => {
  test.beforeEach(async () => {
    test.skip(!(await wshStreamingInstalled()), 'wsh-streaming is not installed')
    const { code, output } = await pveExec([
      'sh',
      '-c',
      'printf "%s\\n" "$@" > /etc/pve/lxc/$0.conf',
      String(CTID),
      'arch: amd64',
      'hostname: wolf',
      'memory: 512',
      'ostype: debian',
      'unprivileged: 1',
      `lxc.idmap: u 0 ${CT_UID} 65536`,
      `lxc.idmap: g 0 ${CT_UID} 65536`,
      'lxc.mount.entry: /run/wsh-dbus-display srv/wsh-dbus-display none bind,create=dir 0 0',
    ])
    expect(code, output).toBe(0)
  })

  test.afterEach(async () => {
    if (!(await wshStreamingInstalled())) return
    const vms = await pve.get<{ status: string; vmid: number }[]>(`/nodes/${NODE}/qemu`)
    for (const { status, vmid } of vms) {
      if (status === 'running') await pveExec(['qm', 'stop', String(vmid), '--skiplock', '1'])
      await pve.delete(`/nodes/${NODE}/qemu/${vmid}?purge=1&destroy-unreferenced-disks=1`)
    }
    await pveExec(['rm', '-f', `/etc/pve/lxc/${CTID}.conf`])
    const users = await pve.get<{ userid: string }[]>('/access/users')
    // goes with its ACL entries
    if (users.some(({ userid }) => userid === USER)) await pve.delete(`/access/users/${USER}`)
  })

  async function createVm(params: Record<string, number | string>): Promise<number> {
    const vmid = Number(await pve.get<string>('/cluster/nextid'))
    await pve.post(`/nodes/${NODE}/qemu`, { memory: 256, vmid, ...params })
    await expect.poll(async () => (await vmConfFile(vmid)).includes('lock: create')).toBe(false)
    return vmid
  }

  const row = async (vmid: number) => {
    const rows = await pve.get<Row[]>(`${API}/vms`)
    const found = rows.find((r) => r.vmid === vmid)
    expect(found, JSON.stringify(rows)).toBeDefined()
    return found as Row
  }

  test('status finds the container and its uid', async () => {
    const index = await pve.get<{ name: string }[]>(`/nodes/${NODE}`)
    expect(index.map(({ name }) => name)).toContain('wsh-streaming')
    expect(await pve.get(API)).toEqual([{ name: 'status' }, { name: 'vms' }])

    const status = await pve.get<Status>(`${API}/status`)
    expect(status).toMatchObject({
      'api-version': 1,
      'hidden-containers': 0,
      supported: 1,
      'wolf-config': 'manual',
    })
    expect(status.checks.find(({ id }) => id === 'qemu-server')?.ok).toBe(1)
    expect(status.containers).toHaveLength(1)
    expect(status.containers[0]).toMatchObject({ ctid: CTID, hostname: 'wolf', running: 0, uid: CT_UID })
    // the container's node has none of the recipe's changes
    const subuid = status.containers[0]?.checks.find(({ id }) => id === 'subuid')
    expect(subuid?.ok).toBe(0)
    expect(subuid?.fix).toContain(`root:${CT_UID}:65536`)

    const cli = await pveExec(['wsh-streaming', 'status'])
    expect(cli.code, cli.output).toBe(0)
    expect(cli.output).toContain(`container ${CTID} (wolf): stopped, unprivileged, root is uid ${CT_UID}`)
  })

  test('lists the VMs with the D-Bus display and what is wrong', async () => {
    const good = await createVm({
      audio0: 'device=AC97,driver=dbus',
      'dbus-display-uids': String(CT_UID),
      name: 'streaming-good',
      vga: 'std,display=dbus',
    })
    const noUid = await createVm({ 'dbus-display-uids': '500000', name: 'streaming-uid', vga: 'std,display=dbus' })
    const plain = await createVm({ name: 'streaming-plain', vga: 'std' })

    expect(await row(good)).toMatchObject({
      audio: 'dbus',
      display: 'dbus',
      issues: [],
      running: 0,
      socket: 0,
      'uid-ok': 1,
      uids: [CT_UID],
    })
    const refused = await row(noUid)
    expect(refused['uid-ok']).toBe(0)
    expect(texts(refused.issues)).toContain(`qm set ${noUid} --dbus-display-uids '${CT_UID};500000'`)
    expect(texts(refused.issues)).toContain('info: No audio device')

    const ids = async (query = '') => (await pve.get<Row[]>(`${API}/vms${query}`)).map(({ vmid }) => vmid)
    expect(await ids()).not.toContain(plain)
    expect(await ids('?all=1')).toContain(plain)

    const cli = await pveExec(['wsh-streaming', 'vms', '--output-format', 'json'])
    expect(cli.code, cli.output).toBe(0)
    expect(cli.output).toContain('streaming-uid')
  })

  test("a running VM's bus keeps the uids from its start", async () => {
    test.skip(!(await qemuHasDbusRefresh()), 'the installed pve-qemu-kvm has no refresh-ms yet')
    const vmid = await createVm({ name: 'streaming-run', vga: 'std,display=dbus' })
    const qm = async (...args: string[]) => {
      const { code, output } = await pveExec(['qm', ...args])
      expect(code, output).toBe(0)
    }

    await qm('start', String(vmid))
    let r = await row(vmid)
    expect(r).toMatchObject({ running: 1, socket: 1, 'uid-ok': 0 })
    expect(texts(r.issues)).toContain(`refuses container ${CTID}`)

    await qm('set', String(vmid), '--dbus-display-uids', String(CT_UID))
    r = await row(vmid)
    expect(r['uid-ok']).toBe(0)
    expect(texts(r.issues)).toContain('Stop and start the VM')
    expect(texts(r.issues)).not.toContain('qm set')

    await qm('stop', String(vmid))
    await qm('start', String(vmid))
    r = await row(vmid)
    expect(r).toMatchObject({ running: 1, socket: 1, 'uid-ok': 1 })
    expect(texts(r.issues)).not.toContain('refuses')
  })

  test('shows only what the user may see', async ({ request }) => {
    const vmid = await createVm({ name: 'streaming-acl', vga: 'std,display=dbus' })
    await createVm({ name: 'streaming-hidden', vga: 'std,display=dbus' })
    await pve.post('/access/users', { password: USER_PASSWORD, userid: USER })
    const user = await pveApi(request, { password: USER_PASSWORD, username: USER })
    const allow = (path: string) => pve.put('/access/acl', { path, roles: 'PVEAuditor', users: USER })

    // PVEAuditor has Sys.Audit and VM.Audit; on /vms alone the node's calls are refused
    await allow(`/vms/${vmid}`)
    for (const path of ['', '/status', '/vms']) {
      await expect(user.get(`${API}${path}`)).rejects.toThrow(/403/)
    }

    await allow(`/nodes/${NODE}`)
    const status = await user.get<Status>(`${API}/status`)
    expect(status.containers).toEqual([])
    expect(status['hidden-containers']).toBe(1)
    let rows = await user.get<Row[]>(`${API}/vms?all=1`)
    expect(rows.map(({ name }) => name)).toEqual(['streaming-acl'])
    // refused, but the container is neither named nor its uid given
    expect(rows[0]?.['uid-ok']).toBe(0)
    expect(texts(rows[0]?.issues ?? [])).toContain('a streaming container you may not see')
    expect(texts(rows[0]?.issues ?? [])).not.toMatch(new RegExp(`${CTID}|${CT_UID}`))

    await allow(`/vms/${CTID}`)
    expect((await user.get<Status>(`${API}/status`)).containers.map(({ ctid }) => ctid)).toEqual([CTID])
    rows = await user.get<Row[]>(`${API}/vms`)
    expect(texts(rows[0]?.issues ?? [])).toContain(`container ${CTID}`)
  })

  test('the panel shows the container and the VMs', async ({ page }) => {
    await createVm({ name: 'streaming-ui', vga: 'std,display=dbus' })
    await createVm({ name: 'streaming-ui-plain', vga: 'std' })
    await openPanel(page)

    const cell = (text: string) => page.locator('.x-grid-cell:visible').filter({ hasText: text })
    await expect(page.getByText('Manual setup (not managed by the node)')).toBeVisible()
    await expect(cell('wolf').first()).toBeVisible()
    await expect(cell(String(CT_UID)).first()).toBeVisible()
    await expect(cell('streaming-ui').first()).toBeVisible()
    await expect(cell(`refuses container ${CTID}`).first()).toBeVisible()
    await expect(cell('streaming-ui-plain')).toHaveCount(0)

    await page.getByLabel('Show all VMs').check()
    await expect(cell('streaming-ui-plain').first()).toBeVisible()
    await test.info().attach('streaming-panel', { body: await page.screenshot(), contentType: 'image/png' })
  })
})
