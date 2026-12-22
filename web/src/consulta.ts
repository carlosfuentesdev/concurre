import type { AsyncDuckDBConnection } from '@duckdb/duckdb-wasm'
import { h, num } from './util'

const EJEMPLOS: [string, string][] = [
  ['Órganos con más lotes de un solo licitador', "select organo, count(*) as lotes,\n  round(100 * avg((ofertas = 1)::int)) as pct_un_licitador\nfrom lotes\nwhere desenlace = 'adjudicado'\ngroup by organo\nhaving count(*) >= 50\norder by pct_un_licitador desc\nlimit 20"],
  ['Rebaja según el número de ofertas', "select least(ofertas, 10) as ofertas, count(*) as lotes,\n  round(100 * median(1 - importe / presupuesto), 1) as rebaja_pct\nfrom lotes\nwhere desenlace = 'adjudicado' and presupuesto > 1\n  and importe between 1 and presupuesto and ofertas > 0\ngroup by all\norder by ofertas"],
  ['Lotes de software por comunidad', "select comunidad, count(*) as lotes,\n  round(avg(ofertas), 1) as ofertas_media\nfrom lotes\nwhere cpv like '72%' or cpv like '48%'\ngroup by comunidad\norder by lotes desc"],
]
const MAX = 200

let conexion: Promise<AsyncDuckDBConnection> | undefined
/** DuckDB dentro del navegador. Todo sale de esta misma web: ni servidor ni CDN de terceros. */
function conectar(): Promise<AsyncDuckDBConnection> {
  conexion ??= (async () => {
    const [duckdb, wasm, trabajador] = await Promise.all([
      import('@duckdb/duckdb-wasm'), import('@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url'), import('@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url'),
    ])
    const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), new Worker(trabajador.default))
    await db.instantiate(new URL(wasm.default, location.href).href)
    const r = await fetch('./datos/concurre.duckdb')
    if (!r.ok) throw new Error(`No se ha podido descargar la base (${r.status})`)
    await db.registerFileBuffer('concurre.duckdb', new Uint8Array(await r.arrayBuffer()))
    const c = await db.connect()
    await c.query("attach 'concurre.duckdb' as concurre (read_only)")
    await c.query('use concurre')
    return c
  })()
  conexion.catch(() => { conexion = undefined })
  return conexion
}

const celda = (v: unknown): string => v === null || v === undefined ? '–' : v instanceof Date ? v.toISOString().slice(0, 10) : typeof v === 'bigint' ? num(Number(v)) : typeof v === 'number' ? v.toLocaleString('es-ES') : String(v)

export function consulta(): HTMLElement {
  const area = h('textarea', { id: 'sql', rows: 9, spellcheck: 'false', autocapitalize: 'off' }) as HTMLTextAreaElement
  area.value = EJEMPLOS[0]![1]
  const estado = h('p', { class: 'nota', role: 'status' })
  const salida = h('div')
  const boton = h('button', { type: 'button', class: 'boton' }, 'Ejecutar') as HTMLButtonElement
  boton.addEventListener('click', async () => {
    boton.disabled = true
    estado.textContent = conexion ? 'Consultando…' : 'Cargando la base de datos en tu navegador…'
    try {
      const c = await conectar()
      const t0 = performance.now()
      // Fechas y decimales, como texto: el navegador no tiene un tipo propio para ellos.
      const t = await c.query(`select columns(*)::varchar from (${area.value.trim().replace(/;+$/, '')}) limit ${MAX + 1}`)
      const cols = t.schema.fields.map((x) => x.name)
      const filas = t.toArray().slice(0, MAX) as Record<string, unknown>[]
      estado.textContent = `${num(filas.length)} filas${t.numRows > MAX ? ` (solo las primeras ${MAX})` : ''} en ${Math.round(performance.now() - t0)} ms, sin salir de tu navegador`
      salida.replaceChildren(h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': 'Resultado' }, h('table', {}, h('thead', {}, h('tr', {}, ...cols.map((x) => h('th', { scope: 'col' }, x)))), h('tbody', {}, ...filas.map((f) => h('tr', {}, ...cols.map((x) => h('td', {}, celda(f[x])))))))))
    } catch (e) {
      estado.textContent = e instanceof Error ? e.message : String(e)
      salida.replaceChildren()
    }
    boton.disabled = false
  })
  return h('section', {}, h('h2', {}, 'Pregunta tú'),
    h('p', {}, 'Un año de lotes adjudicados y desiertos, para consultar con SQL. La primera vez descarga unos 10 MB y todo se ejecuta en tu navegador.'),
    h('div', { class: 'ejemplos' }, ...EJEMPLOS.map(([t, q]) => h('button', { type: 'button', class: 'ejemplo', onclick: () => { area.value = q; area.focus() } }, t))),
    h('label', { for: 'sql' }, 'Consulta sobre la tabla ', h('code', {}, 'lotes')), area, h('div', {}, boton), estado, salida,
    h('p', { class: 'nota' }, 'Columnas: expediente, organo, comunidad, sector, cpv, procedimiento, publicado, adjudicado, desenlace, ofertas, presupuesto, importe, empresa. También puedes ', h('a', { href: './datos/concurre.duckdb', download: true }, 'descargar la base'), ' y abrirla con DuckDB.'))
}
