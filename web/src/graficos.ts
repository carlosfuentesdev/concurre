import { h, s } from './util'

export interface Serie { nombre: string; color: string; valores: (number | null)[]; discontinua?: boolean }

/** Líneas con cursor, globo y tabla equivalente. Una sola escala vertical. */
export function lineas(o: {
  titulo: string; x: string[]; series: Serie[]; formato: (n: number) => string; desdeCero?: boolean; columnaX: string
}): HTMLElement {
  const [W, H, izq, der, arr, aba] = [720, 300, 46, 16, 12, 30]
  const vals = o.series.flatMap((k) => k.valores).filter((v): v is number => v !== null)
  const max = Math.max(...vals)
  const min = o.desdeCero === false ? Math.min(...vals) : 0
  const paso = escalon((max - min) / 4)
  const [abajo, arriba] = [Math.floor(min / paso) * paso, Math.ceil(max / paso) * paso]
  const n = o.x.length
  const px = (i: number) => izq + (n === 1 ? 0.5 : i / (n - 1)) * (W - izq - der)
  const py = (v: number) => arr + (1 - (v - abajo) / (arriba - abajo)) * (H - arr - aba)
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${o.titulo}. Los valores están en la tabla.` })
  for (let v = abajo; v <= arriba + paso / 2; v += paso) {
    svg.append(s('line', { class: 'rejilla', x1: izq, x2: W - der, y1: py(v), y2: py(v) }), s('text', { x: izq - 8, y: py(v) + 4, 'text-anchor': 'end' }, o.formato(v)))
  }
  const cada = Math.max(1, Math.ceil(n / 7))
  o.x.forEach((t, i) => {
    if (i % cada === 0) svg.append(s('text', { x: px(i), y: H - 8, 'text-anchor': i === 0 ? 'start' : 'middle' }, t))
  })
  for (const k of o.series) {
    let d = ''
    k.valores.forEach((v, i) => { if (v !== null) d += `${d && k.valores[i - 1] !== null ? 'L' : 'M'}${px(i).toFixed(1)},${py(v).toFixed(1)}` })
    svg.append(s('path', { d, fill: 'none', stroke: k.color, 'stroke-width': 2, 'stroke-dasharray': k.discontinua ? '5 5' : null, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }))
    const ult = k.valores.findLastIndex((v) => v !== null)
    if (ult >= 0) svg.append(s('circle', { cx: px(ult), cy: py(k.valores[ult]!), r: 4, fill: k.color, stroke: 'var(--fondo)', 'stroke-width': 2 }))
  }
  const cursor = s('line', { y1: arr, y2: H - aba, stroke: 'var(--gris)', 'stroke-width': 1, visibility: 'hidden' })
  svg.append(cursor)
  const globo = h('div', { class: 'globo', hidden: true })
  const caja = h('div', { class: 'grafico' }, svg, globo)
  caja.addEventListener('pointermove', (e) => {
    const r = svg.getBoundingClientRect()
    const i = Math.min(n - 1, Math.max(0, Math.round((((e.clientX - r.left) / r.width) * W - izq) / (W - izq - der) * (n - 1))))
    cursor.setAttribute('x1', String(px(i))); cursor.setAttribute('x2', String(px(i))); cursor.setAttribute('visibility', 'visible')
    globo.replaceChildren(h('strong', {}, o.x[i]!), ...o.series.map((k) => h('div', {}, clave(k.color), `${k.nombre}: ${k.valores[i] === null ? '–' : o.formato(k.valores[i]!)}`)))
    globo.hidden = false
    const x = (px(i) / W) * r.width
    globo.style.left = `${x > r.width / 2 ? x - globo.offsetWidth - 12 : x + 12}px`
    globo.style.top = '8px'
  })
  caja.addEventListener('pointerleave', () => { globo.hidden = true; cursor.setAttribute('visibility', 'hidden') })
  return h('figure', { style: 'margin:0;display:grid;gap:.75rem' },
    o.series.length > 1 && h('ul', { class: 'leyenda' }, ...o.series.map((k) => h('li', {}, clave(k.color), k.nombre))),
    caja,
    h('details', {}, h('summary', {}, 'Ver los datos en una tabla'),
      h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': o.titulo }, h('table', {}, h('caption', {}, o.titulo),
        h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, o.columnaX), ...o.series.map((k) => h('th', { scope: 'col', class: 'num' }, k.nombre)))),
        h('tbody', {}, ...o.x.map((t, i) => h('tr', {}, h('th', { scope: 'row' }, t), ...o.series.map((k) => h('td', { class: 'num' }, k.valores[i] === null ? '–' : o.formato(k.valores[i]!))))))))))
}
const clave = (color: string) => h('i', { style: `background:${color}` })

function escalon(bruto: number): number {
  const p = 10 ** Math.floor(Math.log10(bruto || 1))
  return ([1, 2, 2.5, 5, 10].find((m) => m * p >= bruto) ?? 10) * p
}

export interface Columna<T> { clave: string; titulo: string; valor: (f: T) => number | string | null; pinta: (f: T) => Node | string; num?: boolean; clase?: string }

/** Tabla que se ordena pulsando la cabecera. */
export function tablaOrdenable<T>(titulo: string, filas: T[], cols: Columna<T>[], inicial: string): HTMLElement {
  let orden = { clave: inicial, baja: true }
  const cuerpo = h('tbody')
  const cab = h('tr')
  const pinta = () => {
    const c = cols.find((x) => x.clave === orden.clave)!
    const ord = [...filas].sort((a, b) => {
      const [x, y] = [c.valor(a), c.valor(b)]
      if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
      const d = typeof x === 'string' ? x.localeCompare(String(y), 'es') : x - Number(y)
      return orden.baja ? -d : d
    })
    cuerpo.replaceChildren(...ord.map((f) => h('tr', {}, ...cols.map((k, i) => h(i ? 'td' : 'th', { scope: i ? null : 'row', class: [k.num && 'num', k.clase].filter(Boolean).join(' ') || null }, k.pinta(f))))))
    cab.replaceChildren(...cols.map((k) => h('th', { scope: 'col', class: [k.num && 'num', k.clase].filter(Boolean).join(' ') || null, 'aria-sort': k.clave === orden.clave ? (orden.baja ? 'descending' : 'ascending') : null },
      h('button', { type: 'button', 'data-col': k.clave, onclick: () => { orden = { clave: k.clave, baja: orden.clave === k.clave ? !orden.baja : typeof k.valor(filas[0]!) !== 'string' }; pinta(); cab.querySelector<HTMLElement>(`[data-col="${k.clave}"]`)?.focus() } }, k.titulo))))
  }
  pinta()
  return h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': titulo }, h('table', {}, h('caption', {}, titulo), h('thead', {}, cab), cuerpo))
}

export function barra(v: number | null, max: number, texto: string): HTMLElement {
  return h('div', { class: 'barra' }, h('i', { style: `width:${v === null ? 0 : (v / max) * 100}%` }), h('span', {}, texto))
}
export function cifras(...xs: [string, string, string?][]): HTMLElement {
  return h('dl', { class: 'cifras' }, ...xs.map(([t, v, p]) => h('div', {}, h('dt', {}, t), h('dd', {}, v, p && h('div', { class: 'pie-cifra' }, p)))))
}
