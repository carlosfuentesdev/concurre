import { cifras } from './graficos'
import { datos, fecha, h, num, pct } from './util'

export interface Salud {
  fuentes: { fuente: string; versiones: number; expedientes: number; primer_dato: string; ultimo_dato: string; cuarentena: number }[]
  avisos: Record<'lotes' | 'recuento_dudoso' | 'sin_ofertas' | 'ofertas_inverosimiles' | 'importe_simbolico' | 'sobre_presupuesto' | 'fechas_imposibles', number>
  historia: { versiones: number; expedientes: number; maximo: number; retrocesos: number; retirados: number }
  ted: { lotes: number; coinciden: number | null; desde: string | null; hasta: string | null }
  pruebas: { total: number; pasan: number } | null
  ejecuciones?: { momento: string; clase: 'programada' | 'manual'; nuevas: number; cuarentena: number }[]
}
const NOMBRES: Record<string, string> = { perfiles: 'Perfiles del contratante', agregadas: 'Plataformas autonómicas' }
const DIAS_PARADA = 3

export const antiguedad = (iso: string) => Math.floor((Date.now() - new Date(iso).getTime()) / 864e5)

export async function salud(): Promise<Node[]> {
  const d = await datos<Salud>('salud')
  const v = d.fuentes.reduce((a, f) => a + f.versiones, 0)
  const q = d.fuentes.reduce((a, f) => a + f.cuarentena, 0)
  const aviso = (t: string, n: number, que: string) => h('tr', {}, h('th', { scope: 'row' }, t), h('td', { class: 'num' }, num(n)), h('td', {}, que))
  return [
    h('div', { class: 'intro' }, h('h1', {}, '¿Se puede confiar en estos datos?'), h('p', {}, 'Lo que ha leído el proceso, lo que ha apartado y lo que no cuadra en el origen. Nada se corrige en silencio.')),
    cifras(['Versiones leídas', num(v), `de ${num(d.historia.expedientes)} expedientes`], ['En cuarentena', num(q), 'incumplen el contrato de entrada'],
      ...(d.pruebas ? [['Pruebas de datos', `${d.pruebas.pasan} de ${d.pruebas.total}`, 'si una falla, no se publica'] as [string, string, string]] : []),
      ...(d.ted.lotes ? [['Coincide con el diario europeo', pct((d.ted.coinciden ?? 0) / d.ted.lotes, 1), `en ${num(d.ted.lotes)} lotes comparados`] as [string, string, string]] : [])),
    h('section', {}, h('h2', {}, 'Fuentes'), h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': 'Fuentes' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Fuente'), h('th', { scope: 'col' }, 'Último dato'), h('th', { scope: 'col', class: 'num' }, 'Versiones'), h('th', { scope: 'col', class: 'num' }, 'Expedientes'))),
      h('tbody', {}, ...d.fuentes.map((f) => { const dias = antiguedad(f.ultimo_dato); return h('tr', {}, h('th', { scope: 'row' }, NOMBRES[f.fuente] ?? f.fuente), h('td', {}, fecha(f.ultimo_dato, { dateStyle: 'medium', timeStyle: 'short' }), dias >= DIAS_PARADA && h('div', { class: 'nota' }, `⚠ Sin novedades desde hace ${dias} días`)), h('td', { class: 'num' }, num(f.versiones)), h('td', { class: 'num' }, num(f.expedientes))) }))))),
    ejecuciones(d.ejecuciones ?? []),
    h('section', {}, h('h2', {}, 'Lo que no cuadra en el origen'), h('p', {}, 'Son registros reales de la Plataforma. Se marcan y se cuentan; el modelo aprende sin los que afectan al número de ofertas.'),
      h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': 'Avisos' }, h('table', {}, h('caption', {}, `Sobre ${num(d.avisos.lotes)} lotes con resultado`), h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Aviso'), h('th', { scope: 'col', class: 'num' }, 'Lotes'), h('th', { scope: 'col' }, 'Qué significa'))),
        h('tbody', {}, aviso('Recuento dudoso', d.avisos.recuento_dudoso, 'El órgano pone siempre tantas ofertas como ganadores: no se usa'), aviso('Importe simbólico', d.avisos.importe_simbolico, 'Adjudicado por 1 euro o menos: suele ser un precio unitario o un relleno'), aviso('Por encima del presupuesto', d.avisos.sobre_presupuesto, 'El importe adjudicado supera el de licitación'),
          aviso('Fechas imposibles', d.avisos.fechas_imposibles, 'Consta adjudicado antes de publicarse'), aviso('Adjudicado sin ofertas', d.avisos.sin_ofertas, 'Hay adjudicatario, pero constan cero ofertas'), aviso('Ofertas inverosímiles', d.avisos.ofertas_inverosimiles, 'Más de 500 ofertas en un lote'))))),
    h('section', {}, h('h2', {}, 'Los expedientes cambian'), h('p', {}, `Hay ${num(d.historia.versiones)} versiones con cambios reales de ${num(d.historia.expedientes)} expedientes; el que más, ${d.historia.maximo}. En ${num(d.historia.retrocesos)} ocasiones un expediente volvió a un estado anterior y ${num(d.historia.retirados)} se han retirado de la Plataforma. Se guarda la historia completa para poder saber qué se veía cada día.`)),
  ].filter((x): x is HTMLElement => !!x)
}

/** Días seguidos, hasta hoy, con una pasada programada que terminó bien. */
export function racha(momentos: string[]): number {
  const dias = [...new Set(momentos.map((m) => m.slice(0, 10)))].sort().reverse()
  let n = 0
  for (const d of dias) {
    if (n && (Date.parse(dias[n - 1]!) - Date.parse(d)) !== 864e5) break
    n++
  }
  return n
}

function ejecuciones(xs: NonNullable<Salud['ejecuciones']>): HTMLElement | null {
  if (!xs.length) return null
  const n = racha(xs.filter((x) => x.clase === 'programada').map((x) => x.momento))
  return h('section', {}, h('h2', {}, 'Últimas ejecuciones'), h('p', {}, n ? `${num(n)} ${n === 1 ? 'pasada programada' : 'pasadas diarias seguidas'} sin intervención. Si una falla, la web se queda con los datos anteriores y se abre una incidencia.` : 'Todavía no se ha completado ninguna pasada programada.'),
    h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': 'Ejecuciones' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Cuándo'), h('th', { scope: 'col' }, 'Cómo'), h('th', { scope: 'col', class: 'num' }, 'Versiones nuevas'))),
      h('tbody', {}, ...xs.slice(-10).reverse().map((x) => h('tr', {}, h('th', { scope: 'row' }, fecha(x.momento, { dateStyle: 'medium', timeStyle: 'short' })), h('td', {}, x.clase === 'programada' ? 'Programada' : 'A mano'), h('td', { class: 'num' }, num(x.nuevas))))))))
}
