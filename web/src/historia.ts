import type { Codigos } from './abiertos'
import { datos, euros, fecha, h, num } from './util'

type Version = [string, string | null, string | null, string | null, number | null, number | null]
interface Expediente { expediente: string | null; titulo: string | null; organo: string | null; enlace: string | null; retirado: string | null; versiones: Version[] }
interface Destacada { id: string; titulo: string | null; organo: string | null; versiones: number }

const TROZOS = 64
export const trozo = (id: string) => [...id].reduce((a, c) => a + (c.charCodeAt(0) & 255), 0) % TROZOS
const momento: Intl.DateTimeFormatOptions = { dateStyle: 'medium', timeStyle: 'short' }

/** Qué cambió de una versión a la siguiente, en palabras. */
export function cambios(antes: Version | undefined, v: Version, estados: Record<string, string>): string[] {
  const estado = (e: string | null) => { const t = estados[e ?? ''] ?? e ?? 'sin estado'; return t.charAt(0) + t.slice(1).toLowerCase() }
  if (!antes) return [`Primera versión conocida: ${estado(v[2])}`, ...(v[3] ? [`Plazo de ofertas hasta el ${fecha(v[3], momento)}`] : []), ...(v[4] ? [`Presupuesto de ${euros(v[4])}`] : [])]
  const out: string[] = []
  if (antes[2] !== v[2]) out.push(`Pasa de «${estado(antes[2])}» a «${estado(v[2])}»`)
  if (antes[3] !== v[3] && v[3]) out.push(antes[3] ? `El plazo ${v[3] > antes[3] ? 'se amplía' : 'se adelanta'} del ${fecha(antes[3], momento)} al ${fecha(v[3], momento)}` : `Se fija el plazo: ${fecha(v[3], momento)}`)
  if (antes[4] !== v[4] && v[4] !== null) out.push(antes[4] === null ? `Se indica el presupuesto: ${euros(v[4])}` : `El presupuesto cambia de ${euros(antes[4])} a ${euros(v[4])}`)
  if (antes[5] !== v[5]) out.push(`Los lotes pasan de ${num(antes[5])} a ${num(v[5])}`)
  return out.length ? out : ['Se corrige otro dato del anuncio']
}

export async function historia(consulta: URLSearchParams): Promise<Node[]> {
  const id = consulta.get('id')
  if (!id) {
    const d = await datos<Destacada[]>('destacadas')
    return [h('div', { class: 'intro' }, h('h1', {}, 'Los concursos cambian mientras corren'), h('p', {}, 'Plazos que se amplían, presupuestos que se corrigen, anuncios que vuelven atrás. Aquí se guarda cada versión. Estos son los que más han cambiado.')),
      h('ol', { class: 'destacadas' }, ...d.map((x) => h('li', {}, h('a', { href: `#/historia?id=${encodeURIComponent(x.id)}` }, x.titulo ?? 'Sin título'), h('p', { class: 'nota' }, `${x.organo ?? 'Órgano sin nombre'} · ${num(x.versiones)} versiones`))))]
  }
  const [t, cod] = await Promise.all([datos<Record<string, Expediente>>(`historias/${trozo(id)}`).catch(() => ({}) as Record<string, Expediente>), datos<Codigos>('codigos')])
  const e = t[id]
  const volver = h('p', {}, h('a', { href: '#/historia' }, 'Ver otros expedientes'))
  if (!e) return [h('div', { class: 'intro' }, h('h1', {}, 'No hay historia de este expediente'), h('p', {}, 'La web guarda la de los concursos abiertos y la de los que más han cambiado en el último año.')), volver]
  const estados = cod.campos.estado ?? {}
  return [
    h('div', { class: 'intro' }, h('h1', { class: 'largo' }, e.titulo ?? 'Sin título'), h('p', {}, [e.organo, e.expediente && `Expediente ${e.expediente}`].filter(Boolean).join(' · ')), e.enlace && h('p', {}, h('a', { href: e.enlace, rel: 'noopener' }, 'Abrir en la Plataforma de Contratación'))),
    e.retirado && h('p', { class: 'aviso' }, `La Plataforma lo retiró el ${fecha(e.retirado)}.`),
    h('h2', {}, e.versiones.length === 1 ? 'Una sola versión' : `${num(e.versiones.length)} versiones`),
    h('ol', { class: 'linea-tiempo' }, ...e.versiones.map((v, i) => h('li', {}, h('time', { datetime: v[0] }, fecha(v[0], momento)), h('ul', {}, ...cambios(e.versiones[i - 1], v, estados).map((x) => h('li', {}, x)))))),
    volver,
  ].filter((x): x is HTMLElement => !!x)
}
