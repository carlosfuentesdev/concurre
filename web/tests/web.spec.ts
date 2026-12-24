import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const VISTAS = ['', 'acierta', 'mercado', 'historia', 'salud']
const HOY = new Date('2026-12-01T09:00:00Z')

// La muestra es de noviembre: la página retira la lista si los datos son viejos.
// La base en el navegador necesita un reloj que avance.
test.beforeEach(async ({ page }, info) => { if (!info.title.includes('SQL')) await page.clock.setFixedTime(HOY) })

async function abrir(page: Page, vista: string) {
  await page.goto(`/#/${vista}`)
  await expect(page.locator('h1')).toBeVisible()
}

for (const vista of VISTAS) {
  test(`${vista || 'abiertos'}: se ve entera, sin errores y accesible`, async ({ page }, info) => {
    const errores: string[] = []
    page.on('pageerror', (e) => errores.push(e.message))
    page.on('console', (m) => m.type() === 'error' && errores.push(m.text()))
    await abrir(page, vista)
    const [ancho, ventana] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth])
    expect(ancho).toBeLessThanOrEqual(ventana)
    await page.screenshot({ path: `capturas/${info.project.name}-${vista || 'abiertos'}.png`, fullPage: true })
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([])
    expect(errores).toEqual([])
  })
}

test('un enlace que no es web no se puede pulsar, y los scripts ajenos no se ejecutan', async ({ page }) => {
  await page.route('**/datos/abiertos.json', async (r) => {
    const cuerpo = await (await r.fetch()).text()
    await r.fulfill({ contentType: 'application/json', body: cuerpo.replace(/"enlace":\s*"[^"]*"/g, '"enlace":"javascript:document.title=1"') })
  })
  await abrir(page, '')
  await expect(page.locator('.concurso h2 a').first()).toBeAttached()
  expect(await page.locator('.concurso h2 a[href]').count()).toBe(0)
  const bloqueado = await page.evaluate(() => new Promise<string>((si) => {
    document.addEventListener('securitypolicyviolation', (e) => si(e.effectiveDirective))
    const s = document.createElement('script')
    s.textContent = 'document.title = "inyectado"'
    document.body.append(s)
  }))
  expect(bloqueado).toBe('script-src-elem')
})

test('la tabla del mercado se ordena con el teclado', async ({ page }) => {
  await abrir(page, 'mercado')
  await page.getByRole('button', { name: 'Lotes', exact: true }).focus()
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

test('la lista va de mayor a menor probabilidad y se filtra; el filtro queda en la dirección', async ({ page }) => {
  await abrir(page, '')
  const ps = (await page.locator('.prob strong').allTextContents()).map((t) => parseInt(t))
  expect(ps.length).toBe(20)
  expect(ps).toEqual([...ps].sort((a, b) => b - a))
  const sector = page.getByLabel('Sector')
  const valor = await sector.locator('option').nth(1).getAttribute('value')
  await sector.selectOption(valor!)
  await expect(page).toHaveURL(new RegExp(`sector=${valor}`))
  const n = parseInt((await page.getByRole('status').textContent())!)
  expect(n).toBeGreaterThan(0)
  await page.reload()
  await expect(page.getByRole('status')).toContainText(`${n} concurso`)
  await page.getByLabel('Buscar').fill('zzzz')
  await expect(page.getByRole('status')).toContainText('Ningún concurso cumple')
})

test('con los datos caducados no se enseña ninguna lista', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-20T09:00:00Z'))
  await abrir(page, '')
  await expect(page.getByText('podría estar caducada')).toBeVisible()
  await expect(page.locator('.concurso')).toHaveCount(0)
})

test('si la fuente se para unos días, avisa y retira lo que ya ha cerrado', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-07T09:00:00Z'))
  await abrir(page, '')
  await expect(page.locator('.aviso')).toContainText('Faltan los concursos más recientes')
  await expect(page.locator('.concurso').first()).toBeVisible()
})

test('de un concurso se llega a su historia', async ({ page }) => {
  await abrir(page, '')
  await page.getByRole('link', { name: 'Ver cómo ha cambiado' }).first().click()
  await expect(page.locator('.linea-tiempo li').first()).toContainText('Primera versión conocida')
})

test('un expediente que no está lo explica', async ({ page }) => {
  await abrir(page, 'historia?id=no-existe')
  await expect(page.getByRole('heading', { name: 'No hay historia de este expediente' })).toBeVisible()
})

test('la consulta SQL se ejecuta en el navegador sin salir de la web', async ({ page }, info) => {
  test.skip(info.project.name === 'oscuro', 'no depende del color')
  test.setTimeout(90_000)
  const fuera: string[] = []
  page.on('request', (r) => { if (!r.url().startsWith('http://localhost') && !r.url().startsWith('blob:')) fuera.push(r.url()) })
  await abrir(page, 'mercado')
  await page.locator('#sql').fill("select desenlace, count(*) as lotes, min(adjudicado) as primero from lotes group by all order by 1;")
  await page.getByRole('button', { name: 'Ejecutar' }).click()
  await expect(page.locator('section [role=status]')).toContainText('filas', { timeout: 60_000 })
  const r = page.getByRole('region', { name: 'Resultado' })
  await expect(r).toContainText('adjudicado')
  await expect(r).toContainText('2026-')
  await page.locator('#sql').fill('select nada from lotes')
  await page.getByRole('button', { name: 'Ejecutar' }).click()
  await expect(page.locator('section [role=status]')).toContainText('nada')
  expect(fuera).toEqual([])
})
