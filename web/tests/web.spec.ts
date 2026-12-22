import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const VISTAS = ['mercado', 'salud']

async function abrir(page: Page, vista: string) {
  await page.goto(`/#/${vista}`)
  await expect(page.locator('h1')).toBeVisible()
}

for (const vista of VISTAS) {
  test(`${vista}: se ve entera, sin errores y accesible`, async ({ page }, info) => {
    const errores: string[] = []
    page.on('pageerror', (e) => errores.push(e.message))
    page.on('console', (m) => m.type() === 'error' && errores.push(m.text()))
    await abrir(page, vista)
    const [ancho, ventana] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth])
    expect(ancho).toBeLessThanOrEqual(ventana)
    await page.screenshot({ path: `capturas/${info.project.name}-${vista}.png`, fullPage: true })
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([])
    expect(errores).toEqual([])
  })
}

test('la tabla del mercado se ordena con el teclado', async ({ page }) => {
  await abrir(page, 'mercado')
  await page.getByRole('button', { name: 'Lotes' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('th[aria-sort="descending"]')).toContainText('Lotes')
  const n = (await page.locator('tbody tr td:last-child').allTextContents()).slice(0, 5).map((t) => Number(t.replace(/\D/g, '')))
  expect(n).toEqual([...n].sort((a, b) => b - a))
})

test('si los datos no llegan, lo dice y deja reintentar', async ({ page }) => {
  await page.route('**/datos/mercado.json', (r) => r.abort())
  await page.goto('/#/mercado')
  await expect(page.getByRole('heading', { name: 'No se han podido cargar los datos' })).toBeVisible()
  await page.unroute('**/datos/mercado.json')
  await page.getByRole('button', { name: 'Reintentar' }).click()
  await expect(page.getByRole('heading', { name: 'Dónde hay poca competencia' })).toBeVisible()
})
