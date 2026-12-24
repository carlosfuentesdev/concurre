export type Hijo = Node | string | null | undefined | false
type Attrs = Record<string, string | number | boolean | null | undefined | ((e: Event) => void)>

/** Crea un elemento. El texto siempre entra como texto, nunca como HTML: los títulos vienen de fuera. */
export function h(nombre: string, attrs: Attrs = {}, ...hijos: Hijo[]): HTMLElement {
  return montar(document.createElement(nombre), attrs, hijos)
}
export function s(nombre: string, attrs: Attrs = {}, ...hijos: Hijo[]): SVGElement {
  return montar(document.createElementNS('http://www.w3.org/2000/svg', nombre), attrs, hijos)
}
const enlaceWeb = (v: string) => /^(https?:\/\/|\.\/|#)/i.test(v)
function montar<T extends Element>(e: T, attrs: Attrs, hijos: Hijo[]): T {
  for (const [k, v] of Object.entries(attrs)) {
    if (typeof v === 'function') e.addEventListener(k.replace(/^on/, ''), v)
    else if (v === true) e.setAttribute(k, '')
    // Los enlaces a los concursos vienen de la fuente: uno que no sea web (javascript:…) no se pone.
    else if (k === 'href' && !enlaceWeb(String(v))) continue
    else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, String(v))
  }
  e.append(...hijos.filter((x): x is Node | string => x !== null && x !== undefined && x !== false))
  return e
}

const entero = new Intl.NumberFormat('es-ES', { useGrouping: 'always' } as Intl.NumberFormatOptions)
export const num = (n: number | null | undefined) => (n === null || n === undefined ? '–' : entero.format(n))
export const decimal = (n: number | null | undefined, d = 1) =>
  n === null || n === undefined ? '–' : n.toLocaleString('es-ES', { minimumFractionDigits: d, maximumFractionDigits: d })
export const pct = (n: number | null | undefined, d = 0) => (n === null || n === undefined ? '–' : `${decimal(n * 100, d)} %`)
export function euros(n: number | null | undefined): string {
  if (n === null || n === undefined) return 'Sin importe'
  if (n >= 1e6) return `${decimal(n / 1e6, n < 1e7 ? 1 : 0)} M€`
  return `${entero.format(Math.round(n))} €`
}
export const fecha = (iso: string | null | undefined, opciones: Intl.DateTimeFormatOptions = { dateStyle: 'long' }) =>
  iso ? new Date(iso.length === 10 ? `${iso}T12:00:00Z` : iso).toLocaleString('es-ES', { timeZone: 'Europe/Madrid', ...opciones }) : '–'
export const mes = (m: string) => fecha(`${m}-15`, { month: 'short', year: 'numeric' })

/** «Servicios a empresas: legislación, mercadotecnia…» → «Servicios a empresas». */
export function sectorCorto(nombre: string): string {
  const corto = nombre.split(/[:;(]/)[0]!.trim()
  return corto.length <= 62 ? corto : `${corto.slice(0, corto.lastIndexOf(' ', 58)).replace(/(,|\s+(y|e|de))+$/, '')}…`
}

const cache = new Map<string, Promise<unknown>>()
export function datos<T>(nombre: string): Promise<T> {
  let p = cache.get(nombre)
  if (!p) {
    p = fetch(`./datos/${nombre}.json`).then((r) => {
      if (!r.ok) throw new Error(`${nombre}: ${r.status}`)
      return r.json()
    })
    p.catch(() => cache.delete(nombre))
    cache.set(nombre, p)
  }
  return p as Promise<T>
}
