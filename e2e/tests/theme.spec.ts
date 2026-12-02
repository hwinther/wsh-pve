import {
  type APIRequestContext,
  type BrowserContext,
  expect,
  type Locator,
  type Page,
  request as playwrightRequest,
  test,
} from '@playwright/test'

import { NODE, PASSWORD, type Pve, pveApi, pveManagerHasWshThemes } from './_pve'

// The WSH colour themes (pve-manager www/themes): entries in the user menu's Color Theme with
// coloured icons, a teal accent, a top bar with a "WSH" mark, clearer guest status, a login page,
// architecture badges in the resource tree, the console pages and (WSH Compact) denser rows, on top
// of the stock light or dark look. Without a theme cookie the UI must be stock.
// pveproxy loads /pwt/themes/theme-<PVEThemeCookie>.css, also on the login page.

const THEMES = {
  'wsh-auto': 'WSH (auto)',
  'wsh-compact': 'WSH Compact',
  'wsh-dark': 'WSH Dark',
  'wsh-light': 'WSH (light)',
} as const
type WshTheme = keyof typeof THEMES
// the order of the Color Theme list
const LIST = ['Default (auto)', 'Light theme', 'Proxmox Dark', 'WSH (auto)', 'WSH (light)', 'WSH Dark', 'WSH Compact']
const CSS_FILES = [
  ...Object.keys(THEMES).map((t) => `theme-${t}.css`),
  ...['accent', 'accent-dark', 'palette', 'palette-dark', 'icons', 'icons-dark', 'topbar', 'status', 'login']
    .concat(['arch', 'dense', 'console-novnc', 'console-xterm'])
    .map((f) => `wsh-${f}.css`),
]

// wsh-icons.css (light) and wsh-icons-dark.css: the colour of the Datacenter (.fa-server) and of
// "Bulk Actions" (.fa-ellipsis-v), the one that was unreadable on dark.
const SERVER_LIGHT = 'rgb(53, 100, 218)'
const SERVER_DARK = 'rgb(91, 132, 240)'
const ELLIPSIS_DARK = 'rgb(200, 200, 200)'
const SHIELD = 'rgb(94, 209, 43)'
const POWER_OFF = 'rgb(237, 9, 9)'
// wsh-accent.css: the selected row of the node menu (stock #c2ddf2) and a strong button (stock
// #3892d4, white text 3.37:1; teal 5.06:1)
const ACCENT_SELECTED = 'rgb(183, 226, 223)'
const ACCENT_STRONG = 'rgb(11, 124, 116)'
// wsh-palette.css: status dots
const DOT_RUNNING = 'rgb(21, 128, 61)'
const DOT_STOPPED = 'rgb(138, 138, 138)'

// guests for the status and architecture tests
const RUNNING = { name: 'theme-running', vmid: 9600 }
const X86 = { name: 'theme-x86', vmid: 9601 }
const ARM = { arch: 'aarch64', name: 'theme-arm', vmid: 9602 }
const GUESTS = [RUNNING, X86, ARM]

async function setTheme(context: BrowserContext, baseURL: string | undefined, theme: string | undefined) {
  await context.clearCookies({ name: 'PVEThemeCookie' })
  if (theme) await context.addCookies([{ name: 'PVEThemeCookie', url: baseURL ?? '', value: theme }])
}

async function login(page: Page) {
  await page.goto('/')
  await page.locator('input[name=username]').fill('root')
  await page.locator('input[name=password]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Login' }).click()
  // Every login on a node without a subscription.
  await page.getByRole('button', { name: 'OK' }).click()
}

/**
 * A computed style. ExtJS draws the tree again while the workspace loads, and an element replaced
 * meanwhile has no style (''), so it waits for one.
 */
async function style(locator: Locator, prop: string, pseudo?: string): Promise<string> {
  let value = ''
  await expect
    .poll(
      async () =>
        (value = await locator.evaluate((el, [p, ps]) => getComputedStyle(el, ps).getPropertyValue(p), [
          prop,
          pseudo ?? null,
        ] as const)),
    )
    .not.toBe('')
  return value
}

const color = (locator: Locator, pseudo?: string) => style(locator, 'color', pseudo)

async function bodyBackground(page: Page): Promise<string> {
  return page.evaluate(() => getComputedStyle(document.body).backgroundColor)
}

const datacenterIcon = (page: Page) => page.locator('.x-tree-icon.fa-server').first()
// "<vmid> (<name>)", or "<name> (<vmid>)" when the tree isn't sorted by VMID
const treeRow = (page: Page, guest: { name: string; vmid: number }) =>
  page
    .locator('.x-tree-view .x-grid-item', {
      hasText: new RegExp(`${guest.vmid} \\(${guest.name}\\)|${guest.name} \\(${guest.vmid}\\)`),
    })
    .first()
const versionMark = (page: Page) => page.locator('#versioninfo-innerCt')
const selectedMenuRow = (page: Page) => page.locator('.x-treelist-item-selected > .x-treelist-row').first()
const createVmButton = (page: Page) => page.locator('.x-btn', { hasText: 'Create VM' }).first()

/** The background of the workspace with a stock theme cookie (crisp or proxmox-dark). */
async function stockBackground(page: Page, baseURL: string | undefined, theme: string): Promise<string> {
  await setTheme(page.context(), baseURL, theme)
  await page.goto('/')
  await page.locator('input[name=username]').waitFor()
  return bodyBackground(page)
}

/** The node's page; it also expands the node in the resource tree, which shows its guests. */
async function openNode(page: Page) {
  await page.goto(`/#v1:0:=node%2F${NODE}:4:::::::`)
  await expect(page.locator('.x-tree-view .x-grid-item', { hasText: /^\s*Datacenter/ })).toBeVisible()
}

/** Waits until a guest's task (create, destroy) let go of it. */
async function settled(pve: Pve, vmid: number, gone = false) {
  await expect
    .poll(async () => {
      const vms = await pve.get<{ lock?: string; vmid: number }[]>(`/nodes/${NODE}/qemu`)
      const vm = vms.find((v) => v.vmid === vmid)
      return gone ? !vm : !!vm && !vm.lock
    })
    .toBe(true)
}

/** Stops and removes the test guests that exist. */
async function removeGuests(pve: Pve) {
  const vms = await pve.get<{ status: string; vmid: number }[]>(`/nodes/${NODE}/qemu`)
  for (const guest of GUESTS) {
    const vm = vms.find((v) => v.vmid === guest.vmid)
    if (!vm) continue
    const path = `/nodes/${NODE}/qemu/${guest.vmid}`
    if ((await pve.get<{ status: string }>(`${path}/status/current`)).status !== 'stopped') {
      await pve.post(`${path}/status/stop`, {})
      await expect
        .poll(async () => (await pve.get<{ status: string }>(`${path}/status/current`)).status)
        .toBe('stopped')
    }
    await pve.delete(`${path}?purge=1`)
    await settled(pve, guest.vmid, true)
  }
}

async function themeFile(request: APIRequestContext, file: string) {
  const res = await request.get(`/pwt/themes/${file}`)
  return { body: await res.text(), status: res.status(), type: res.headers()['content-type'] ?? '' }
}

test.describe('WSH themes', () => {
  let api: APIRequestContext
  let pve: Pve

  test.beforeAll(async () => {
    // also the stock test: up to 9.3.1+wsh2 the icons were in ext6-pve.css, for everyone
    if (!(await pveManagerHasWshThemes())) return
    api = await playwrightRequest.newContext({
      baseURL: process.env.PVE_URL ?? 'https://localhost:8006',
      ignoreHTTPSErrors: true,
    })
    pve = await pveApi(api)
    // a worker restarted after a failed test runs this again
    await removeGuests(pve)
    for (const guest of GUESTS) {
      await pve.post(`/nodes/${NODE}/qemu`, { memory: 128, ...guest })
      await settled(pve, guest.vmid)
    }
    await pve.post(`/nodes/${NODE}/qemu/${RUNNING.vmid}/status/start`, {})
  })

  test.beforeEach(async () => {
    // eslint-disable-next-line playwright/no-skipped-test -- until the published pve-manager has the themes
    test.skip(!pve, 'the installed pve-manager has no WSH themes yet')
  })

  test.afterAll(async () => {
    if (!pve) return
    await removeGuests(pve)
    await api.dispose()
  })

  test('without a theme cookie the page and its CSS are stock', async ({ page, request }) => {
    const css = await (await request.get('/pve2/css/ext6-pve.css')).text()
    expect(css).toContain('.pmx-column-wrapped')
    expect(css).not.toMatch(/regs01|Alternate theme|wsh/i)

    // stock "Default (auto)": only the stock dark theme, for a browser that prefers dark
    const index = await (await request.get('/')).text()
    expect(index).toContain('media="(prefers-color-scheme: dark)" href="/pwt/themes/theme-proxmox-dark.css')
    expect(index).not.toMatch(/theme-wsh|wsh-icons/)

    await login(page)
    await expect(page.locator('link[href*="theme-wsh"]')).toHaveCount(0)
    expect(await style(versionMark(page), 'content', '::after')).toBe('none')
    expect(await style(createVmButton(page), 'background-color')).not.toBe(ACCENT_STRONG)
    await openNode(page)
    // the badge element is there, but empty and without a box
    const badge = treeRow(page, ARM).locator('.wsh-arch-badge')
    await expect(badge).toHaveAttribute('data-arch', 'aarch64')
    expect(await style(badge, 'content', '::after')).toBe('none')
    await expect.poll(() => badge.evaluate((el) => el.getBoundingClientRect().width)).toBe(0)

    const shutdown = page.locator('.x-btn-icon-el.fa-power-off').first()
    await expect(shutdown).toBeVisible()
    expect(await color(shutdown)).not.toBe(POWER_OFF)
    expect(await color(datacenterIcon(page))).not.toBe(SERVER_LIGHT)
    expect(await style(selectedMenuRow(page), 'background-color')).not.toBe(ACCENT_SELECTED)
  })

  test('the theme files are served', async ({ request }) => {
    for (const file of CSS_FILES) {
      const got = await themeFile(request, file)
      expect(got.status, file).toBe(200)
      expect(got.type, file).toContain('text/css')
    }
    const js = await themeFile(request, 'wsh-console-xterm.js')
    expect(js.status).toBe(200)
    expect(js.type).toContain('javascript')
    expect((await themeFile(request, 'wsh-icons.css')).body).toContain('regs01')
    expect((await themeFile(request, 'wsh-accent.css')).body).toContain('GENERATED by scripts/wsh-theme-accent.py')
    expect((await themeFile(request, 'theme-wsh-dark.css')).body).toContain('@import url("theme-proxmox-dark.css")')
    expect((await themeFile(request, 'theme-wsh-compact.css')).body).toContain('@import url("wsh-dense.css")')
  })

  test('Color Theme lists the WSH themes and applies one', async ({ baseURL, page }) => {
    await setTheme(page.context(), baseURL, undefined)
    await login(page)

    const openWindow = async () => {
      await page.locator('.x-btn', { hasText: 'root@pam' }).click()
      await page.getByRole('menuitem', { name: 'Color Theme' }).click()
      const win = page
        .locator('.x-window')
        .filter({ has: page.locator('.x-window-header', { hasText: 'Color Theme' }) })
      await expect(win).toBeVisible()
      return win
    }

    let win = await openWindow()
    await win.locator('.x-form-trigger').click()
    const items = page.locator('.x-boundlist:visible li')
    await expect(items).toHaveText(LIST)
    await items.filter({ hasText: THEMES['wsh-dark'] }).click()
    await Promise.all([page.waitForEvent('load'), win.getByRole('button', { name: 'Apply' }).click()])

    const cookie = (await page.context().cookies()).find((c) => c.name === 'PVEThemeCookie')
    expect(cookie?.value).toBe('wsh-dark')
    await expect(page.locator('link[href*="/pwt/themes/theme-wsh-dark.css"]')).toHaveCount(1)
    expect(await color(datacenterIcon(page))).toBe(SERVER_DARK)

    // the saved value is shown again (theme_map has the WSH entries before the window reads it)
    win = await openWindow()
    await expect(win.locator('input[name]').first()).toHaveValue(THEMES['wsh-dark'])
  })

  for (const theme of ['wsh-light', 'wsh-dark'] as WshTheme[]) {
    test(`${THEMES[theme]}: coloured icons on the ${theme === 'wsh-dark' ? 'dark' : 'light'} look`, async ({
      baseURL,
      page,
    }) => {
      const stock = await stockBackground(page, baseURL, theme === 'wsh-dark' ? 'proxmox-dark' : 'crisp')
      await setTheme(page.context(), baseURL, theme)
      await login(page)
      await expect(page.locator(`link[href*="/pwt/themes/theme-${theme}.css"]`)).toHaveCount(1)
      expect(await bodyBackground(page)).toBe(stock)
      expect(await color(datacenterIcon(page))).toBe(theme === 'wsh-dark' ? SERVER_DARK : SERVER_LIGHT)

      await page.goto(`/#v1:0:=node%2F${NODE}:4:::::::`)
      await expect(page.locator('.x-btn-icon-el.fa-power-off').first()).toBeVisible()
      expect(await color(page.locator('.x-btn-icon-el.fa-power-off').first())).toBe(POWER_OFF)
    })
  }

  test('WSH Dark: the glyphs that were unreadable or grey on dark', async ({ baseURL, page }) => {
    await setTheme(page.context(), baseURL, 'wsh-dark')
    await login(page)
    await page.goto(`/#v1:0:=node%2F${NODE}:4:::::::`)
    // "Bulk Actions" was near invisible
    const ellipsis = page
      .locator('.x-btn', { hasText: 'Bulk Actions' })
      .filter({ visible: true })
      .locator('.fa-ellipsis-v')
    await expect(ellipsis).toBeVisible()
    expect(await color(ellipsis)).toBe(ELLIPSIS_DARK)
    // Firewall's shield stayed grey: the dark theme greys its ::before
    const shield = page.locator('.x-treelist-item-icon.fa-shield').first()
    expect(await color(shield, '::before')).toBe(SHIELD)
  })

  test('the accent, the top bar and the status colours', async ({ baseURL, page }) => {
    await setTheme(page.context(), baseURL, 'wsh-light')
    await login(page)
    expect(await style(versionMark(page), 'content', '::after')).toBe('"WSH"')
    expect(await style(createVmButton(page), 'background-color')).toBe(ACCENT_STRONG)
    await openNode(page)
    expect(await style(selectedMenuRow(page), 'background-color')).toBe(ACCENT_SELECTED)

    // the running guest gets a green dot, the stopped ones a grey dot and a dimmed name
    const running = treeRow(page, RUNNING).locator('.x-tree-icon')
    await expect(running).toHaveClass(/\brunning\b/, { timeout: 30_000 })
    expect(await color(running, '::after')).toBe(DOT_RUNNING)
    expect(await style(running, 'content', '::after')).toBe('"\uf111"')
    const stopped = treeRow(page, X86).locator('.x-tree-icon')
    await expect(stopped).toHaveClass(/\bstopped\b/, { timeout: 30_000 })
    expect(await color(stopped, '::after')).toBe(DOT_STOPPED)
    expect(await color(treeRow(page, X86).locator('.x-tree-node-text'))).toBe('rgb(115, 115, 115)')
  })

  test('architecture badge on a guest that is not x86', async ({ baseURL, page }) => {
    await setTheme(page.context(), baseURL, 'wsh-auto')
    await login(page)
    await openNode(page)
    const badge = treeRow(page, ARM).locator('.wsh-arch-badge')
    await expect(badge).toHaveAttribute('data-arch', 'aarch64')
    expect(await style(badge, 'content', '::after')).toBe('"aarch64"')
    await expect.poll(() => badge.evaluate((el) => el.getBoundingClientRect().width)).toBeGreaterThan(20)
    await expect(treeRow(page, X86).locator('.wsh-arch-badge')).toHaveCount(0)
    await expect(treeRow(page, RUNNING).locator('.wsh-arch-badge')).toHaveCount(0)
  })

  test('WSH Compact: denser rows than WSH (auto)', async ({ baseURL, page }) => {
    const rowHeight = async () => {
      await openNode(page)
      const row = treeRow(page, X86)
      await expect(row).toBeVisible()
      return row.evaluate((el) => el.getBoundingClientRect().height)
    }
    await setTheme(page.context(), baseURL, 'wsh-auto')
    await login(page)
    const normal = await rowHeight()
    // still logged in: the page loads without the login window
    await setTheme(page.context(), baseURL, 'wsh-compact')
    await page.goto('/')
    const compact = await rowHeight()
    expect(compact).toBeLessThan(normal - 2)
    await expect(page.locator('link[href*="/pwt/themes/theme-wsh-compact.css"]')).toHaveCount(1)
  })

  test('WSH (auto) follows the colour scheme', async ({ baseURL, page }) => {
    await page.emulateMedia({ colorScheme: 'light' })
    const light = await stockBackground(page, baseURL, 'crisp')
    const dark = await stockBackground(page, baseURL, 'proxmox-dark')
    expect(light).not.toBe(dark)

    await setTheme(page.context(), baseURL, 'wsh-auto')
    await login(page)
    expect(await bodyBackground(page)).toBe(light)
    expect(await color(datacenterIcon(page))).toBe(SERVER_LIGHT)

    await page.emulateMedia({ colorScheme: 'dark' })
    await expect.poll(() => bodyBackground(page)).toBe(dark)
    expect(await color(datacenterIcon(page))).toBe(SERVER_DARK)

    await page.emulateMedia({ colorScheme: 'light' })
    await expect.poll(() => bodyBackground(page)).toBe(light)
  })

  test('the login page has the theme too', async ({ baseURL, page }) => {
    // the resource tree behind the login window already shows the Datacenter
    const glyph = datacenterIcon(page)
    const mask = page.locator('body > .x-mask').first()

    await setTheme(page.context(), baseURL, undefined)
    await page.goto('/')
    await page.locator('input[name=username]').waitFor()
    const stock = await color(glyph)
    expect(await style(mask, 'background-image')).toBe('none')

    await setTheme(page.context(), baseURL, 'wsh-light')
    await page.goto('/')
    await page.locator('input[name=username]').waitFor()
    await expect(page.locator('link[href*="/pwt/themes/theme-wsh-light.css"]')).toHaveCount(1)
    expect(await color(glyph)).toBe(SERVER_LIGHT)
    expect(stock).not.toBe(SERVER_LIGHT)
    expect(await style(mask, 'background-image')).toContain('linear-gradient')
  })

  test('the console pages get the console files with a WSH theme only', async ({ request }) => {
    const page = async (query: string, theme?: string) =>
      (await request.get(`/?${query}`, { headers: theme ? { Cookie: `PVEThemeCookie=${theme}` } : {} })).text()
    const novnc = `console=kvm&novnc=1&vmid=${X86.vmid}&node=${NODE}`
    const xterm = `console=shell&xtermjs=1&node=${NODE}`

    expect(await page(novnc)).not.toContain('wsh-console')
    expect(await page(novnc, 'proxmox-dark')).not.toContain('wsh-console')
    expect(await page(novnc, 'wsh-auto')).toMatch(
      /<link rel="stylesheet" href="\/pwt\/themes\/wsh-console-novnc\.css\?ver=[^"]+" \/>\s*<\/head>/,
    )
    expect(await page(xterm)).not.toContain('wsh-console')
    const themed = await page(xterm, 'wsh-dark')
    expect(themed).toContain('/pwt/themes/wsh-console-xterm.css')
    // after util.js (getTerminalSettings), before main.js (which calls it)
    const at = (s: string) => themed.indexOf(s)
    expect(at('/pwt/themes/wsh-console-xterm.js')).toBeGreaterThan(at('/xtermjs/util.js'))
    expect(at('/pwt/themes/wsh-console-xterm.js')).toBeLessThan(at('/xtermjs/main.js'))
  })
})
