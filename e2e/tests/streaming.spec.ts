import { expect, type Page, test } from '@playwright/test'

import {
  NODE,
  PASSWORD,
  type Pve,
  pveApi,
  pveExec,
  pveManagerHasStreamingPanel,
  pveManagerManagesWolf,
  qemuHasDbusRefresh,
  SMOKE,
  vmConfFile,
  wshStreamingInstalled,
  wshStreamingManagesWolf,
} from './_pve'

// The node's Streaming panel (pve-manager) and its read-only API (the optional package
// wsh-streaming). Containers can't run in this PVE container (LXC is masked), so the streaming
// container is only a configuration: that is all the API looks at. VMs are started under TCG without
// a guest, as in dbus-display.spec.ts. The panel's masks (package missing or too old) and its
// escaping are tested with answers made here, so they need no package.

const CTID = 9500
const CT_UID = 300000
const OTHER_CTID = 9501 // with PVE's default mapping
const USER = 'e2e-streaming@pve'
const USER_PASSWORD = 'e2e-streaming-password'
const API = `/nodes/${NODE}/wsh-streaming`

interface Check {
  fix: string
  id: string
  ok: number
  text: string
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

interface Column {
  sort: (direction: string) => void
  sortable: boolean
  text: string
}
interface Panel {
  body: { dom: HTMLElement }
  query: (selector: string) => { getColumns: () => Column[] }[]
}
interface PanelWindow {
  Ext: { ComponentQuery: { query: (selector: string) => Panel[] } }
}

/** The box of the panel without its toolbar: what a mask has to cover. */
async function bodyBox(page: Page) {
  return page.evaluate(() => {
    const [panel] = (globalThis as unknown as PanelWindow).Ext.ComponentQuery.query('pveNodeStreaming')
    if (!panel) throw new Error('no Streaming panel')
    const { height, width, x, y } = panel.body.dom.getBoundingClientRect()
    return { height, width, x, y }
  })
}

/** The points all over the panel's body where something other than a mask would get a click. */
async function unmasked(page: Page): Promise<string[]> {
  return page.evaluate(
    ({ height, width, x, y }) => {
      const found: string[] = []
      for (let i = 0; i <= 10; i++) {
        for (let j = 0; j <= 10; j++) {
          const px = x + 2 + ((width - 4) * i) / 10
          const py = y + 2 + ((height - 4) * j) / 10
          const el = document.elementFromPoint(px, py)
          if (!el?.closest('.x-mask')) found.push(`${px},${py}: ${el?.className ?? 'nothing'}`)
        }
      }
      return found
    },
    await bodyBox(page),
  )
}

/** Whether anything on the page scrolls within half a second of the action. */
async function scrollWhile(page: Page, action: () => Promise<void>): Promise<boolean> {
  const result = page.evaluate(
    () =>
      new Promise<boolean>((resolve) => {
        const scrolled = () => resolve(true)
        document.addEventListener('scroll', scrolled, { capture: true, once: true })
        setTimeout(() => {
          document.removeEventListener('scroll', scrolled, { capture: true })
          resolve(false)
        }, 500)
      }),
  )
  await action()
  return result
}

/**
 * The panel's elements that cut off their content, or that can be scrolled sideways, with each
 * column sorted both ways (the arrow takes space in its header).
 */
async function cutOff(page: Page): Promise<string[]> {
  return page.evaluate(async () => {
    const [panel] = (globalThis as unknown as PanelWindow).Ext.ComponentQuery.query('pveNodeStreaming')
    if (!panel) throw new Error('no Streaming panel')
    const selector = '.x-grid-cell-inner, .x-column-header-text, .x-column-header-text-inner, .x-grid-view, .x-scroller'
    const find = (sorted: string) =>
      [...panel.body.dom.querySelectorAll<HTMLElement>(selector)]
        .filter((el) => el.offsetParent && el.scrollWidth > el.clientWidth && getComputedStyle(el).display !== 'inline')
        .map(
          (el) => `${sorted}: ${el.className}: ${el.scrollWidth} > ${el.clientWidth}: ${el.textContent.slice(0, 80)}`,
        )
    const found = find('as loaded')
    const columns = panel.query('grid').flatMap((grid) => grid.getColumns().filter(({ sortable }) => sortable))
    if (columns.length !== 12) throw new Error(`${columns.length} sortable columns`)
    for (const column of columns) {
      for (const direction of ['ASC', 'DESC']) {
        column.sort(direction)
        await new Promise((resolve) => setTimeout(resolve, 100))
        found.push(...find(`${column.text} ${direction}`))
      }
    }
    return found
  })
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

  // what pveproxy answers for a path without a method
  const missing = { data: null, message: `Method 'GET ${API}/status' not implemented`, status: 501, success: 0 }
  const tooOld = { data: { ...status, 'api-version': 0 }, success: 1 }
  const denied = { data: null, message: 'Permission check failed', status: 403, success: 0 }

  const container = (ctid: number) => ({
    checks: ['subuid', 'subgid'].map((id) => ({ fix: `Add to /etc/${id}`, id, ok: 0, text: `/etc/${id} is wrong` })),
    ctid,
    hostname: `wolf-${ctid}`,
    issues: [{ level: 'warning', text: 'Its root is root on the node' }],
    running: 0,
    uid: CT_UID,
    unprivileged: 1,
  })
  const vm = (vmid: number, params: Partial<Row & { gl: number }> = {}) => ({
    display: 'dbus',
    gl: 0,
    issues: [],
    name: `vm-${vmid}`,
    running: 0,
    socket: 0,
    uids: [],
    vmid,
    ...params,
  })

  test('says how to install a missing wsh-streaming', async ({ page }) => {
    await answer(page, missing)
    await openPanel(page)
    await expect(page.getByText(`wsh-streaming is not installed on node ${NODE}.`)).toBeVisible()
    await expect(page.getByText('apt install wsh-streaming')).toBeVisible()
    // nothing to install it with yet
    await expect(page.getByRole('button', { name: /install/i })).toHaveCount(0)
  })

  test('says when wsh-streaming is too old', async ({ page }) => {
    await answer(page, tooOld)
    await openPanel(page)
    await expect(page.getByText(`wsh-streaming on node ${NODE} is too old for this panel.`)).toBeVisible()
  })

  test('shows another error as it is', async ({ page }) => {
    await answer(page, denied)
    await openPanel(page)
    await expect(page.getByText('Permission check failed (403)')).toBeVisible()
    await expect(page.getByText('is not installed')).toHaveCount(0)
  })

  const masks = [
    { body: missing, name: 'missing package', text: 'wsh-streaming is not installed on node' },
    { body: tooOld, name: 'too old package', text: 'is too old for this panel' },
    { body: denied, name: 'other error', text: 'Permission check failed (403)' },
  ]
  for (const { body, name, text } of masks) {
    test(`the mask covers a scrolled panel: ${name}`, async ({ page }) => {
      const containers = Array.from({ length: 12 }, (_, i) => container(CTID + i))
      const good = { data: { ...status, containers }, success: 1 }
      const vms = { data: Array.from({ length: 12 }, (_, i) => vm(101 + i)), success: 1 }
      await answer(page, good, vms)
      await openPanel(page)

      const last = page.locator('.x-grid-cell').filter({ hasText: 'vm-112' }).first()
      const reload = page.getByRole('button', { name: 'Reload' })
      const area = await bodyBox(page)
      await expect(last).toBeAttached()
      await expect(last).not.toBeInViewport()
      await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2)
      await page.mouse.wheel(0, 10_000)
      await expect(last).toBeInViewport()

      await answer(page, body, vms)
      await reload.click()
      const message = page.locator('.x-mask-msg-text:visible').filter({ hasText: text })
      await expect(message).toBeInViewport({ ratio: 1 })
      // no loading spinner
      await expect(message).toHaveCSS('background-image', 'none')
      expect(await unmasked(page)).toEqual([])

      // what is under the mask can't be scrolled
      const before = await last.boundingBox()
      await page.mouse.move(area.x + area.width / 4, area.y + area.height / 4)
      const scrolled = await scrollWhile(page, () => page.mouse.wheel(0, -10_000))
      expect(scrolled).toBe(false)
      expect(await last.boundingBox()).toEqual(before)

      // and the toolbar can still be used
      await answer(page, good, vms)
      await reload.click()
      await expect(message).toHaveCount(0)
      await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2)
      await page.mouse.wheel(0, -10_000)
      await expect(last).not.toBeInViewport()
    })
  }

  test('the loading mask covers the panel, and only the newest reload changes it', async ({ page }) => {
    await answer(page, missing)
    // each status call waits for its answer
    const calls: ((body: unknown) => Promise<void>)[] = []
    await page.route(/\/api2\/extjs\/nodes\/[^/]+\/wsh-streaming\/status/, (route) => {
      calls.push((json) => route.fulfill({ json }))
    })
    const reload = page.getByRole('button', { name: 'Reload' })
    /** Clicks Reload and returns what answers its call. */
    const startReload = async () => {
      const { length } = calls
      await reload.click()
      await expect.poll(() => calls.length).toBe(length + 1)
      return (json: unknown) => calls[length]?.(json)
    }
    const good = (ctid: number) => ({ data: { ...status, containers: [container(ctid)] }, success: 1 })
    const covered = () => unmasked(page).then((points) => points.length === 0)
    const error = page.locator('.x-mask-msg-text:visible').filter({ hasText: 'Permission check failed' })

    await openPanel(page)
    await expect.poll(() => calls.length).toBe(1)
    await expect.poll(covered).toBe(true)

    // an out of date answer changes nothing, and the mask stays until the newest one comes
    const second = await startReload()
    await calls[0]?.(good(CTID))
    await expect(page.getByText(`wolf-${CTID}`)).toHaveCount(0)
    expect(await covered()).toBe(true)
    await second(good(CTID + 1))
    await expect(page.getByText(`wolf-${CTID + 1}`)).toBeVisible()
    await expect.poll(covered).toBe(false)

    // after a failure only the error is left, also when an older reload ends later
    const third = await startReload()
    const fourth = await startReload()
    await fourth(denied)
    await expect(error).toBeVisible()
    await third(good(CTID + 2))
    await expect(page.locator('.x-mask:visible')).toHaveCount(1)
    await expect(error).toBeVisible()
    expect(await covered()).toBe(true)
    await expect(page.getByText(`wolf-${CTID + 2}`)).toHaveCount(0)

    // the error stays while the next reload loads, and nothing is left when that succeeds
    const fifth = await startReload()
    await expect(error).toBeVisible()
    await fifth(good(CTID + 3))
    await expect(page.getByText(`wolf-${CTID + 3}`)).toBeVisible()
    await expect(page.locator('.x-mask:visible')).toHaveCount(0)
    expect(await covered()).toBe(false)
  })

  for (const all of [false, true]) {
    test(`says why the table of VMs is empty, "Show all VMs" ${all ? 'on' : 'off'}`, async ({ page }) => {
      const check = { fix: 'Install it', id: 'qemu-server', ok: 0, text: 'qemu-server is too old' }
      const supported = { data: status, success: 1 }
      const unsupported = { data: { ...status, checks: [check], supported: 0 }, success: 1 }
      const none = page.getByText('No VM with the D-Bus display to show on this node')
      const unchecked = page.getByText('Cannot check the VMs, see the failed check under Status')
      const row = page.locator('.x-grid-cell:visible').filter({ hasText: 'vm-101' })
      const reload = page.getByRole('button', { name: 'Reload' })

      await answer(page, unsupported)
      await openPanel(page)
      await expect(page.getByText(check.text)).toBeVisible()
      await page.getByLabel('Show all VMs').setChecked(all)
      await reload.click()
      await expect(unchecked).toBeVisible()
      await expect(none).toHaveCount(0)

      // the table stays empty, only its text changes
      await answer(page, supported)
      const vmsCall = page.waitForRequest(/\/wsh-streaming\/vms/)
      await reload.click()
      expect(new URL((await vmsCall).url()).searchParams.get('all')).toBe(all ? '1' : '0')
      await expect(none).toBeVisible()
      await expect(unchecked).toHaveCount(0)

      await answer(page, unsupported)
      await reload.click()
      await expect(unchecked).toBeVisible()
      await expect(none).toHaveCount(0)

      // and the same when there were VMs in between
      await answer(page, supported, { data: [vm(101)], success: 1 })
      await reload.click()
      await expect(row).toBeVisible()
      await expect(unchecked).toHaveCount(0)

      await answer(page, unsupported)
      await reload.click()
      await expect(unchecked).toBeVisible()
      await expect(row).toHaveCount(0)
      await expect(none).toHaveCount(0)
    })
  }

  test('the tables fit at 1400x900 and lose no text', async ({ page }) => {
    await page.setViewportSize({ height: 900, width: 1400 })
    const uids = Array.from({ length: 12 }, (_, i) => 100000 * (i + 1)).join(';')
    const command = `qm set 999999999 --dbus-display-uids '${uids}'`
    const issue = `The VM's bus refuses 2 streaming containers\nFor container ${CTID}:\n${command}`
    const long = 'a'.repeat(60)
    // enough for a vertical scrollbar, which makes the tables narrower
    const others = Array.from({ length: 12 }, (_, i) => container(CTID + 1 + i))
    await answer(
      page,
      { data: { ...status, containers: [{ ...container(CTID), hostname: long }, ...others] }, success: 1 },
      {
        data: [
          vm(999999999, {
            audio: 'spice',
            gl: 1,
            issues: [{ level: 'error', text: issue }],
            name: long,
            'uid-ok': 0,
          }),
        ],
        success: 1,
      },
    )
    await openPanel(page)

    const cell = page.locator('.x-grid-cell:visible').filter({ hasText: 'refuses 2 streaming' })
    await expect(cell).toBeVisible()
    expect(await cell.evaluate((el) => el.getBoundingClientRect().width)).toBeGreaterThanOrEqual(270)
    // the lines of a text stay lines
    expect((await cell.innerText()).split('\n')).toEqual(expect.arrayContaining([`For container ${CTID}:`, command]))
    expect(await cutOff(page)).toEqual([])

    // in a narrower window the tables scroll, and Issues keeps its width
    await page.setViewportSize({ height: 900, width: 1000 })
    await expect.poll(() => cell.evaluate((el) => el.getBoundingClientRect().width)).toBe(270)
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

  test.describe('managing Wolf', () => {
    test.beforeEach(async () => {
      test.skip(!(await pveManagerManagesWolf()), "the installed pve-manager's panel doesn't manage Wolf yet")
    })

    const running = { ...container(CTID), running: 1 }
    // PATH under the container, with or without ExtJS's query string
    const wolf = (ctid: number, path: string) =>
      new RegExp(`/api2/extjs/nodes/[^/]+/wsh-streaming/containers/${ctid}/${path}(\\?|$)`)
    const upid = (type: string) => `UPID:${NODE}:0000ABCD:0001ABCD:675B0000:${type}:${CTID}:root@pam:`
    const cell = (page: Page, text: string) => page.locator('.x-grid-cell:visible').filter({ hasText: text })
    // a toolbar button's name starts with its icon's character
    const button = (page: Page, name: string) => page.getByRole('button', { name: new RegExp(`(^|\\s)${name}$`) })

    /** The panel as root@pam sees it ('can-manage'), with Wolf's state in the running container. */
    async function managed(
      page: Page,
      wolfState: unknown = {
        data: { 'api-version': 1, checks: [], issues: [], running: true, vmids: [101] },
        success: 1,
      },
    ) {
      await answer(
        page,
        { data: { ...status, 'can-manage': 1, containers: [running, container(CTID + 1)] }, success: 1 },
        { data: [vm(101), vm(102), vm(103, { display: 'vnc' })], success: 1 },
      )
      await page.route(wolf(CTID, 'wolf'), (route) =>
        route.request().method() === 'GET' ? route.fulfill({ json: wolfState }) : route.fallback(),
      )
      // a finished task, for the task's window
      await page.route(/\/nodes\/[^/]+\/tasks\/[^/]+\/status/, (route) =>
        route.fulfill({ json: { data: { exitstatus: 'OK', status: 'stopped', upid: 'x' }, success: 1 } }),
      )
      await page.route(/\/nodes\/[^/]+\/tasks\/[^/]+\/log/, (route) =>
        route.fulfill({ json: { data: [{ n: 1, t: 'restarted wsh-wolf.service' }], success: 1, total: 1 } }),
      )
      await openPanel(page)
    }

    /** The POST, PUT or DELETE the panel sends to PATH: its method and form, answered with a task. */
    async function taskCall(page: Page, path: RegExp, type: string) {
      const calls: { form: string; method: string }[] = []
      await page.route(path, (route) => {
        if (route.request().method() === 'GET') return route.fallback()
        calls.push({ form: route.request().postData() ?? '', method: route.request().method() })
        return route.fulfill({ json: { data: upid(type), success: 1 } })
      })
      return calls
    }

    test('a user who may not manage Wolf gets no Wolf buttons or column, and no call', async ({ page }) => {
      let asked = 0
      await page.route(/\/wsh-streaming\/containers\//, (route) => {
        asked++
        return route.abort()
      })
      await answer(page, { data: { ...status, containers: [running] }, success: 1 })
      await openPanel(page)
      await expect(cell(page, `wolf-${CTID}`).first()).toBeVisible()
      for (const name of ['Start Wolf', 'Stop Wolf', 'Restart Wolf', 'Add VM', 'Remove VM']) {
        await expect(button(page, name)).toBeHidden()
      }
      await expect(page.locator('.x-column-header:visible').filter({ hasText: /^Wolf$/ })).toHaveCount(0)
      await expect(page.getByText('Manual setup (not managed by the node)')).toBeVisible()
      expect(asked).toBe(0)
    })

    test("root sees Wolf's state and restarts it after a confirmation, with the task's log", async ({ page }) => {
      const calls = await taskCall(page, wolf(CTID, 'wolf'), 'wshwolfrestart')
      await managed(page)
      await expect(page.getByText('With wsh-wolf in each container (below)')).toBeVisible()
      await expect(cell(page, 'Wolf runs').first()).toBeVisible()
      await expect(cell(page, 'VMs: 101').first()).toBeVisible()
      await expect(cell(page, 'Container not running').first()).toBeVisible()

      // nothing selected: nothing to do
      await expect(button(page, 'Restart Wolf')).toBeDisabled()
      await cell(page, `wolf-${CTID + 1}`)
        .first()
        .click()
      await expect(button(page, 'Restart Wolf')).toBeDisabled() // not running
      await cell(page, `wolf-${CTID}`).first().click()
      await button(page, 'Restart Wolf').click()
      await expect(page.getByText(`Restart Wolf in CT ${CTID}? Open streams end.`)).toBeVisible()
      await button(page, 'No').click()
      expect(calls).toEqual([])

      await button(page, 'Restart Wolf').click()
      await button(page, 'Yes').click()
      await expect.poll(() => calls).toEqual([{ form: 'action=restart', method: 'POST' }])
      await expect(page.getByText('restarted wsh-wolf.service')).toBeVisible()
      await test.info().attach('streaming-wolf-task', { body: await page.screenshot(), contentType: 'image/png' })
    })

    test('root stops and starts Wolf; stop asks first', async ({ page }) => {
      const calls = await taskCall(page, wolf(CTID, 'wolf'), 'wshwolfstop')
      await managed(page)
      await cell(page, `wolf-${CTID}`).first().click()
      await button(page, 'Stop Wolf').click()
      await expect(page.getByText(`Stop Wolf in CT ${CTID}? Open streams end.`)).toBeVisible()
      await button(page, 'Yes').click()
      await expect.poll(() => calls.length).toBe(1)
      await page.locator('.x-window:visible .x-tool-close').last().click()
      await expect(cell(page, 'Wolf runs').first()).toBeVisible() // reloaded
      await cell(page, `wolf-${CTID}`).first().click()
      await button(page, 'Start Wolf').click() // no question
      await expect.poll(() => calls.map(({ form }) => form)).toEqual(['action=stop', 'action=start'])
    })

    test('root adds a VM with the D-Bus display that Wolf has not got, and removes one it has', async ({ page }) => {
      const added = await taskCall(page, wolf(CTID, 'vms'), 'wshwolfaddvm')
      const removed = await taskCall(page, wolf(CTID, 'vms/101'), 'wshwolfrmvm')
      await managed(page)
      await cell(page, `wolf-${CTID}`).first().click()

      await button(page, 'Add VM').click()
      const dialog = page.locator('.x-window:visible').filter({ hasText: `Add a VM to Wolf in CT ${CTID}` })
      await expect(dialog.getByText('open streams end')).toBeVisible()
      await expect(dialog.getByRole('button', { name: 'Add' })).toBeDisabled()
      await dialog.locator('.x-form-trigger').click()
      const choices = page.locator('.x-boundlist-item:visible')
      // 101 is Wolf's already, 103 has no D-Bus display
      await expect(choices).toHaveText(['102 (vm-102)'])
      await choices.first().click()
      await dialog.getByRole('button', { name: 'Add' }).click()
      await expect.poll(() => added).toEqual([{ form: 'vmid=102', method: 'POST' }])
      await page.locator('.x-window:visible .x-tool-close').last().click()

      await cell(page, `wolf-${CTID}`).first().click()
      await button(page, 'Remove VM').click()
      const remove = page.locator('.x-window:visible').filter({ hasText: `Remove a VM from Wolf in CT ${CTID}` })
      await remove.locator('.x-form-trigger').click()
      await expect(choices).toHaveText(['101'])
      await choices.first().click()
      await remove.getByRole('button', { name: 'Remove' }).click()
      await expect.poll(() => removed.map(({ method }) => method)).toEqual(['DELETE'])
    })

    test("Wolf's errors are shown, and VMs are then neither added nor removed", async ({ page }) => {
      await managed(page, { data: null, message: "wsh-wolf isn't installed in CT 9500", status: 500, success: 0 })
      await expect(cell(page, "wsh-wolf isn't installed in CT 9500").first()).toBeVisible()
      await cell(page, `wolf-${CTID}`).first().click()
      await expect(button(page, 'Restart Wolf')).toBeEnabled()
      await expect(button(page, 'Add VM')).toBeDisabled()
      await expect(button(page, 'Remove VM')).toBeDisabled()
    })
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
    await pveExec(['rm', '-f', `/etc/pve/lxc/${CTID}.conf`, `/etc/pve/lxc/${OTHER_CTID}.conf`])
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
    expect(subuid?.text).toBe("/etc/subuid doesn't let root map all of the container's ids")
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

  test('suggests one command for each container, to run only one of', async ({ page }) => {
    const { code, output } = await pveExec([
      'sh',
      '-c',
      'printf "%s\\n" "$@" > /etc/pve/lxc/$0.conf',
      String(OTHER_CTID),
      'arch: amd64',
      'hostname: wolf-other',
      'memory: 512',
      'ostype: debian',
      'unprivileged: 1',
      'lxc.mount.entry: /run/wsh-dbus-display srv/wsh-dbus-display none bind,create=dir 0 0',
    ])
    expect(code, output).toBe(0)
    const vmid = await createVm({ 'dbus-display-uids': '500000', name: 'streaming-two', vga: 'std,display=dbus' })

    const text = texts((await row(vmid)).issues)
    expect(text).toContain('refuses 2 streaming containers')
    expect(text).toContain('choose one')
    const command = new RegExp(`^qm set ${vmid} --dbus-display-uids '([0-9;]+)'$`, 'gm')
    expect([...text.matchAll(command)].map(([, uids]) => uids)).toEqual(['100000;500000', `${CT_UID};500000`])

    await openPanel(page)
    const cell = page.locator('.x-grid-cell:visible').filter({ hasText: 'refuses 2 streaming containers' })
    await expect(cell).toBeVisible()
    expect((await cell.innerText()).split('\n')).toContain(`qm set ${vmid} --dbus-display-uids '${CT_UID};500000'`)

    // one of them is enough: the other container is only noted, without a command
    const set = await pveExec(['qm', 'set', String(vmid), '--dbus-display-uids', `${CT_UID};500000`])
    expect(set.code, set.output).toBe(0)
    const after = await row(vmid)
    expect(after['uid-ok']).toBe(1)
    expect(texts(after.issues)).toMatch(new RegExp(`^info: .*refuses container ${OTHER_CTID} .* one is enough`, 'm'))
    expect(texts(after.issues)).not.toContain('qm set')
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

  test('only root@pam may manage Wolf, and only in a running streaming container', async ({ request }) => {
    test.skip(!(await wshStreamingManagesWolf()), "the installed wsh-streaming doesn't manage Wolf yet")
    const vmid = await createVm({ name: 'streaming-wolf', vga: 'std,display=dbus' })
    const plain = await createVm({ name: 'streaming-wolf-plain', vga: 'std' })
    // even with every privilege on everything
    await pve.post('/access/users', { password: USER_PASSWORD, userid: USER })
    await pve.put('/access/acl', { path: '/', roles: 'Administrator', users: USER })
    const user = await pveApi(request, { password: USER_PASSWORD, username: USER })
    const calls: ['DELETE' | 'GET' | 'POST', string, Record<string, number | string>?][] = [
      ['GET', `${API}/containers/${CTID}/wolf`],
      ['POST', `${API}/containers/${CTID}/wolf`, { action: 'restart' }],
      ['POST', `${API}/containers/${CTID}/vms`, { vmid }],
      ['DELETE', `${API}/containers/${CTID}/vms/${vmid}`],
    ]
    for (const [method, path, form] of calls) {
      const { message, status } = await user.refused(method, path, form)
      expect(status, `${method} ${path}`).toBe(403)
      expect(message).toContain('only root@pam may manage Wolf')
    }
    expect((await user.get<Status & { 'can-manage': number }>(`${API}/status`))['can-manage']).toBe(0)
    expect((await pve.get<Status & { 'can-manage': number }>(`${API}/status`))['can-manage']).toBe(1)

    // the container is only a configuration here: never running
    for (const [method, path, form] of calls) {
      const { message } = await pve.refused(method, path, form)
      expect(message, `${method} ${path}`).toContain(`CT ${CTID} is not running`)
    }
    const refusals: [number, number, string][] = [
      [CTID, 999_999_99, "doesn't exist on this node"],
      [CTID, plain, 'has no D-Bus display'],
      [OTHER_CTID, vmid, 'is not a streaming container on this node'],
    ]
    for (const [ctid, id, text] of refusals) {
      const { message, status } = await pve.refused('POST', `${API}/containers/${ctid}/vms`, { vmid: id })
      expect(status, text).toBe(400)
      expect(message).toContain(text)
    }
  })

  test('the panel shows root the Wolf buttons, for a stopped container disabled', async ({ page }) => {
    test.skip(
      !(await pveManagerManagesWolf()) || !(await wshStreamingManagesWolf()),
      "the installed pve-manager's panel or wsh-streaming doesn't manage Wolf yet",
    )
    await openPanel(page)
    const cell = (text: string) =>
      page.locator('.x-grid-cell:visible:not(.x-grid-cell-treecolumn)').filter({ hasText: text })
    await expect(cell('Container not running').first()).toBeVisible()
    await cell('wolf').first().click()
    for (const name of ['Start Wolf', 'Stop Wolf', 'Restart Wolf', 'Add VM', 'Remove VM']) {
      await expect(page.getByRole('button', { name: new RegExp(`(^|\\s)${name}$`) })).toBeDisabled()
    }
  })

  test('the panel shows the container and the VMs', SMOKE, async ({ page }) => {
    await createVm({ name: 'streaming-ui', vga: 'std,display=dbus' })
    await createVm({ name: 'streaming-ui-plain', vga: 'std' })
    await openPanel(page)

    // the resource tree has the VMs' names, too
    const cell = (text: string) =>
      page.locator('.x-grid-cell:visible:not(.x-grid-cell-treecolumn)').filter({ hasText: text })
    // root may manage Wolf, with a panel and a wsh-streaming that can
    const manages = (await pveManagerManagesWolf()) && (await wshStreamingManagesWolf())
    await expect(
      page.getByText(manages ? 'With wsh-wolf in each container (below)' : 'Manual setup (not managed by the node)'),
    ).toBeVisible()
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
