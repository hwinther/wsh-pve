import { type APIRequestContext, type BrowserContext, expect, type Locator, type Page, test } from '@playwright/test'

import { NODE, PASSWORD, pveManagerHasWshThemes } from './_pve'

// The WSH colour themes (pve-manager www/themes): coloured icons as entries in the user menu's
// Color Theme, on top of the stock light or dark look. Without a theme cookie the UI must be stock.
// pveproxy loads /pwt/themes/theme-<PVEThemeCookie>.css, also on the login page.

const THEMES = {
  'wsh-auto': 'WSH (auto)',
  'wsh-dark': 'WSH Dark',
  'wsh-light': 'WSH (light)',
} as const
type WshTheme = keyof typeof THEMES
// the order of the Color Theme list
const LIST = ['Default (auto)', 'Light theme', 'Proxmox Dark', 'WSH (auto)', 'WSH (light)', 'WSH Dark']
const THEME_FILES = [...Object.keys(THEMES).map((t) => `theme-${t}.css`), 'wsh-icons.css', 'wsh-icons-dark.css']

// wsh-icons.css (light) and wsh-icons-dark.css: the colour of the Datacenter (.fa-server) and of
// "Bulk Actions" (.fa-ellipsis-v), the one that was unreadable on dark.
const SERVER_LIGHT = 'rgb(53, 100, 218)'
const SERVER_DARK = 'rgb(91, 132, 240)'
const ELLIPSIS_DARK = 'rgb(200, 200, 200)'
const SHIELD = 'rgb(94, 209, 43)'
const POWER_OFF = 'rgb(237, 9, 9)'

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
 * The computed colour. ExtJS draws the tree again while the workspace loads, and an element replaced
 * meanwhile has no style (''), so it waits for one.
 */
async function color(locator: Locator, pseudo?: string): Promise<string> {
  let value = ''
  await expect
    .poll(async () => (value = await locator.evaluate((el, p) => getComputedStyle(el, p).color, pseudo ?? null)))
    .not.toBe('')
  return value
}

async function bodyBackground(page: Page): Promise<string> {
  return page.evaluate(() => getComputedStyle(document.body).backgroundColor)
}

const datacenterIcon = (page: Page) => page.locator('.x-tree-icon.fa-server').first()

/** The background of the workspace with a stock theme cookie (crisp or proxmox-dark). */
async function stockBackground(page: Page, baseURL: string | undefined, theme: string): Promise<string> {
  await setTheme(page.context(), baseURL, theme)
  await page.goto('/')
  await page.locator('input[name=username]').waitFor()
  return bodyBackground(page)
}

async function themeFile(request: APIRequestContext, file: string) {
  const res = await request.get(`/pwt/themes/${file}`)
  return { body: await res.text(), status: res.status(), type: res.headers()['content-type'] ?? '' }
}

test.describe('WSH themes', () => {
  test.beforeEach(async () => {
    // also the stock test: up to 9.3.1+wsh2 the icons were in ext6-pve.css, for everyone
    // eslint-disable-next-line playwright/no-skipped-test -- until the published pve-manager has the themes
    test.skip(!(await pveManagerHasWshThemes()), 'the installed pve-manager has no WSH themes yet')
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
    await page.goto(`/#v1:0:=node%2F${NODE}:4:::::::`)
    const shutdown = page.locator('.x-btn-icon-el.fa-power-off').first()
    await expect(shutdown).toBeVisible()
    expect(await color(shutdown)).not.toBe(POWER_OFF)
    expect(await color(datacenterIcon(page))).not.toBe(SERVER_LIGHT)
  })

  test('the theme files are served as CSS', async ({ request }) => {
    for (const file of THEME_FILES) {
      const got = await themeFile(request, file)
      expect(got.status, file).toBe(200)
      expect(got.type, file).toContain('text/css')
    }
    expect((await themeFile(request, 'wsh-icons.css')).body).toContain('regs01')
    expect((await themeFile(request, 'theme-wsh-dark.css')).body).toContain('@import url("theme-proxmox-dark.css")')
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

    await setTheme(page.context(), baseURL, undefined)
    await page.goto('/')
    await page.locator('input[name=username]').waitFor()
    const stock = await color(glyph)

    await setTheme(page.context(), baseURL, 'wsh-light')
    await page.goto('/')
    await page.locator('input[name=username]').waitFor()
    await expect(page.locator('link[href*="/pwt/themes/theme-wsh-light.css"]')).toHaveCount(1)
    expect(await color(glyph)).toBe(SERVER_LIGHT)
    expect(stock).not.toBe(SERVER_LIGHT)
  })
})
