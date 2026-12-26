import { expect, type Locator, type Page, test } from '@playwright/test'

import {
  NODE,
  PASSWORD,
  pickComboEntry,
  type Pve,
  pveApi,
  pveExec,
  pveManagerHasHookscriptEditor,
  SMOKE,
  vmConfFile,
  writeConfFile,
} from './_pve'

// The Hookscript row of the VM and container Options (pve-manager): set, change and remove a guest's
// hookscript, a script that is gone, no storage for snippets, and who may change it (root@pam alone,
// which is the API's rule: qemu-server and pve-container refuse everyone else).

const VMID = 210
const CTID = 211
// no "ok" in the name: the user menu's button would match the dialogs' OK
const USER = 'e2e-snippet@pve'
const USER_PASSWORD = 'e2e-snippet-password'
const SNIPPETS = '/var/lib/vz/snippets'
const HOOK_A = 'local:snippets/e2e-hook-a.sh'
const HOOK_B = 'local:snippets/e2e-hook-b.sh'
const PLAIN = 'local:snippets/e2e-not-executable.sh'
let pve: Pve

test.beforeEach(async ({ request }) => {
  test.skip(!(await pveManagerHasHookscriptEditor()), 'the installed pve-manager has no Hookscript editor yet')
  await run(`mkdir -p ${SNIPPETS} && cd ${SNIPPETS} &&
    for f in e2e-hook-a.sh e2e-hook-b.sh e2e-not-executable.sh; do printf '#!/bin/sh\\nexit 0\\n' > $f; done &&
    chmod 755 e2e-hook-a.sh e2e-hook-b.sh && chmod 644 e2e-not-executable.sh`)
  pve = await pveApi(request)
  await pve.post(`/nodes/${NODE}/qemu`, { memory: 256, name: 'ui-snippet', vmid: VMID })
  await expect.poll(async () => (await vmConfFile(VMID)).includes('lock: create')).toBe(false)
})

test.afterEach(async () => {
  if (!(await pveManagerHasHookscriptEditor())) return
  await run(`pvesm set local --content images,iso,vztmpl,backup,snippets,rootdir`)
  await pve.delete(`/nodes/${NODE}/qemu/${VMID}?purge=1&destroy-unreferenced-disks=1`)
  await run(`rm -f /etc/pve/lxc/${CTID}.conf ${SNIPPETS}/e2e-*.sh`)
  const users = await pve.get<{ userid: string }[]>('/access/users')
  if (users.some(({ userid }) => userid === USER)) await pve.delete(`/access/users/${USER}`)
})

/** Runs a shell script in the container and expects it to succeed. */
async function run(script: string): Promise<string> {
  const { code, output } = await pveExec(['sh', '-c', script])
  expect(code, output).toBe(0)
  return output
}

async function login(page: Page, user?: { name: string; password: string }) {
  await page.goto('/')
  await page.locator('input[name=username]').fill(user?.name ?? 'root')
  await page.locator('input[name=password]').fill(user?.password ?? PASSWORD)
  if (user) {
    await page.getByLabel('Realm').click()
    await page.locator('.x-boundlist:visible li', { hasText: 'Proxmox VE authentication server' }).click()
  }
  await page.getByRole('button', { name: 'Login' }).click()
  // Every login on a node without a subscription.
  await page.getByRole('button', { name: 'OK' }).click()
}

async function openOptions(page: Page, guest: string) {
  await page.goto(`/#v1:0:=${encodeURIComponent(guest)}:4:=options`)
  await page.locator('.x-panel').getByText('Options', { exact: true }).first().click()
  await expect(hookscriptRow(page)).toBeVisible()
}

/** The grid row (name and value) of the Hookscript option. */
function hookscriptRow(page: Page): Locator {
  return page.locator('.x-grid-item').filter({ has: page.getByText('Hookscript', { exact: true }) })
}

async function openEditor(page: Page): Promise<Locator> {
  // the window sets its fields once it has the config: a choice made before that would be lost
  const loaded = page.waitForResponse((r) => r.request().method() === 'GET' && /\/config(\?|$)/.test(r.url()))
  await hookscriptRow(page).dblclick()
  const win = page.locator('.x-window').filter({ hasText: 'Edit: Hookscript' })
  await expect(win).toBeVisible()
  await loaded
  return win
}

const useScript = (win: Locator) => win.getByLabel('Use a snippet as the hookscript')
const noScript = (win: Locator) => win.getByLabel('Do not use a hookscript')
const storage = (win: Locator) => win.getByLabel('Storage:', { exact: true })
const script = (win: Locator) => win.getByLabel('Script:', { exact: true })
const ok = (win: Locator) => win.getByRole('button', { name: 'OK' })

async function save(win: Locator) {
  await ok(win).click()
  await expect(win).toBeHidden()
}

test('VM: set, change and remove the hookscript', SMOKE, async ({ page }) => {
  await login(page)
  await openOptions(page, `qemu/${VMID}`)
  await expect(hookscriptRow(page)).toContainText('none')

  let win = await openEditor(page)
  await expect(noScript(win)).toBeChecked()
  await expect(storage(win)).toBeDisabled()
  await expect(ok(win)).toBeDisabled()
  await useScript(win).check()
  // both are required
  await expect(ok(win)).toBeDisabled()
  await pickComboEntry(page, storage(win), 'local')
  await expect(ok(win)).toBeDisabled()
  await pickComboEntry(page, script(win), 'e2e-hook-a.sh')
  await save(win)
  expect(await vmConfFile(VMID)).toMatch(new RegExp(`^hookscript: ${HOOK_A}$`, 'm'))
  await expect(hookscriptRow(page)).toContainText(HOOK_A)

  win = await openEditor(page)
  await expect(useScript(win)).toBeChecked()
  await expect(storage(win)).toHaveValue('local')
  await expect(script(win)).toHaveValue('e2e-hook-a.sh')
  await expect(ok(win)).toBeDisabled()
  await pickComboEntry(page, script(win), 'e2e-hook-b.sh')
  await save(win)
  expect(await vmConfFile(VMID)).toMatch(new RegExp(`^hookscript: ${HOOK_B}$`, 'm'))

  win = await openEditor(page)
  await noScript(win).check()
  await expect(script(win)).toBeDisabled()
  await save(win)
  expect(await vmConfFile(VMID)).not.toContain('hookscript:')
  await expect(hookscriptRow(page)).toContainText('none')
})

test('VM: a script that is not executable is refused, and the editor stays open', async ({ page }) => {
  await login(page)
  await openOptions(page, `qemu/${VMID}`)
  const win = await openEditor(page)
  await useScript(win).check()
  await pickComboEntry(page, storage(win), 'local')
  await pickComboEntry(page, script(win), 'e2e-not-executable.sh')
  await ok(win).click()
  const error = page.locator('.x-message-box').filter({ hasText: `script '${PLAIN}' is not executable` })
  await expect(error).toBeVisible()
  await error.getByRole('button', { name: 'OK' }).click()
  await expect(win).toBeVisible()
  expect(await vmConfFile(VMID)).not.toContain('hookscript:')
})

for (const { hint, name, volid } of [
  {
    hint: "Snippet 'local:snippets/e2e-gone.sh' does not exist.",
    name: 'script',
    volid: 'local:snippets/e2e-gone.sh',
  },
  {
    hint: "Storage 'e2e-gone' is not on this node or holds no snippets.",
    name: 'storage',
    volid: 'e2e-gone:snippets/hook.sh',
  },
]) {
  test(`VM: a hookscript whose ${name} is gone is shown and can be removed`, async ({ page }) => {
    await writeConfFile(VMID, ['memory: 256', 'name: ui-snippet', `hookscript: ${volid}`])
    await login(page)
    await openOptions(page, `qemu/${VMID}`)
    await expect(hookscriptRow(page)).toContainText(volid)

    const win = await openEditor(page)
    await expect(useScript(win)).toBeChecked()
    await expect(win.getByText(hint)).toBeVisible()
    await expect(ok(win)).toBeDisabled()
    await noScript(win).check()
    await expect(win.getByText(hint)).toBeHidden()
    await save(win)
    expect(await vmConfFile(VMID)).not.toContain('hookscript:')
  })
}

test('VM: a pending change is shown and edited', async ({ page }) => {
  await writeConfFile(VMID, [
    'memory: 256',
    'name: ui-snippet',
    `hookscript: ${HOOK_A}`,
    '',
    '[PENDING]',
    `hookscript: ${HOOK_B}`,
  ])
  await login(page)
  await openOptions(page, `qemu/${VMID}`)
  await expect(hookscriptRow(page)).toContainText(HOOK_A)
  await expect(hookscriptRow(page)).toContainText(HOOK_B)
  const win = await openEditor(page)
  await expect(script(win)).toHaveValue('e2e-hook-b.sh')
})

test('VM: no storage for snippets', async ({ page }) => {
  await run('pvesm set local --content images,iso,vztmpl,backup,rootdir')
  await login(page)
  await openOptions(page, `qemu/${VMID}`)
  const win = await openEditor(page)
  const hint = win.getByText('No storage of this node holds snippets.')
  await expect(hint).toBeHidden()
  await useScript(win).check()
  await expect(hint).toBeVisible()
  await expect(ok(win)).toBeDisabled()
})

test('only root@pam may change it: no editor for others, as in the API', async ({ page, request }) => {
  await pve.put(`/nodes/${NODE}/qemu/${VMID}/config`, { hookscript: HOOK_A })
  // even with every privilege on everything
  await pve.post('/access/users', { password: USER_PASSWORD, userid: USER })
  await pve.put('/access/acl', { path: '/', roles: 'Administrator', users: USER })
  const user = await pveApi(request, { password: USER_PASSWORD, username: USER })
  const changes: Record<string, string>[] = [{ hookscript: HOOK_B }, { delete: 'hookscript' }]
  for (const form of changes) {
    const { message } = await user.refused('PUT', `/nodes/${NODE}/qemu/${VMID}/config`, form)
    expect(message).toContain("only root can set 'hookscript' config")
  }

  await login(page, { name: USER.replace(/@.*/, ''), password: USER_PASSWORD })
  await openOptions(page, `qemu/${VMID}`)
  const edit = page.getByRole('button', { exact: true, name: 'Edit' })
  // another row's editor is there, so the disabled button below is about the hookscript
  await page.getByText('Protection', { exact: true }).click()
  await expect(edit).toBeEnabled()
  await expect(hookscriptRow(page)).toContainText(HOOK_A)
  await hookscriptRow(page).click()
  await expect(edit).toBeDisabled()
  await page.getByText(HOOK_A).hover()
  await expect(page.getByText('Only root@pam can change the hookscript.')).toBeVisible()
  await hookscriptRow(page).dblclick()
  await expect(page.locator('.x-window').filter({ hasText: 'Edit: Hookscript' })).toHaveCount(0)
})

test('container: set and remove the hookscript', async ({ page }) => {
  // never started, so its root file system needn't exist
  await run(`printf 'arch: amd64\\nhostname: ui-snippet-ct\\nmemory: 128\\nostype: debian\\nrootfs: local:${CTID}/vm-${CTID}-disk-0.raw,size=1G\\n' \
    > /etc/pve/lxc/${CTID}.conf`)
  const conf = () => run(`cat /etc/pve/lxc/${CTID}.conf`)
  await login(page)
  await openOptions(page, `lxc/${CTID}`)

  let win = await openEditor(page)
  await useScript(win).check()
  await pickComboEntry(page, storage(win), 'local')
  await pickComboEntry(page, script(win), 'e2e-hook-a.sh')
  await save(win)
  expect(await conf()).toMatch(new RegExp(`^hookscript: ${HOOK_A}`, 'm'))

  win = await openEditor(page)
  await expect(script(win)).toHaveValue('e2e-hook-a.sh')
  await noScript(win).check()
  await save(win)
  expect(await conf()).not.toContain('hookscript:')
})
