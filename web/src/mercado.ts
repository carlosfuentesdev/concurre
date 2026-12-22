import { barra, cifras, lineas, tablaOrdenable, type Columna } from './graficos'
import { consulta } from './consulta'
import { datos, decimal, fecha, h, mes, num, pct, sectorCorto } from './util'

interface Medidas { lotes: number; un_licitador: number | null; desierto: number; ofertas_mediana: number | null; ofertas_media: number | null; rebaja_mediana: number | null; dias_mediana: number | null }
interface Grupo extends Medidas { codigo: string; nombre: string }
export interface Mercado { desde: string | null; leido_desde?: string; hasta: string | null; total: Medidas | null; sectores: Grupo[]; territorios: Grupo[]; meses: (Medidas & { mes: string })[] }

export async function mercado(): Promise<Node[]> {
  const m = await datos<Mercado>('mercado')
  if (!m.total || !m.desde) return [h('h1', {}, 'El mercado'), h('p', { class: 'aviso' }, 'Todavía no hay datos suficientes.')]
  const t = m.total
  const ultimo = new Date(new Date(`${m.hasta}T12:00:00Z`).getTime() - 864e5).toISOString().slice(0, 10)
  let grupo: 'sectores' | 'territorios' = 'sectores'
  const caja = h('div')
  const boton = (g: typeof grupo, texto: string) => h('button', { type: 'button', 'aria-pressed': String(g === grupo), onclick: (e) => {
    grupo = g
    const b = e.currentTarget as HTMLElement
    b.parentElement!.querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', String(x === b)))
    pinta()
  } }, texto)
  const pinta = () => {
    const filas = m[grupo]
    const max = Math.max(...filas.map((f) => f.un_licitador ?? 0))
    const cols: Columna<Grupo>[] = [
      { clave: 'nombre', titulo: grupo === 'sectores' ? 'Sector' : 'Comunidad', valor: (f) => f.nombre, pinta: (f) => h('span', { title: f.nombre }, sectorCorto(f.nombre)) },
      { clave: 'un', titulo: 'Con un solo licitador', valor: (f) => f.un_licitador, pinta: (f) => barra(f.un_licitador, max, pct(f.un_licitador)) },
      { clave: 'desierto', titulo: 'Desiertos', valor: (f) => f.desierto, pinta: (f) => pct(f.desierto), num: true, clase: 'ocultable' },
      { clave: 'media', titulo: 'Ofertas de media', valor: (f) => f.ofertas_media, pinta: (f) => decimal(f.ofertas_media), num: true, clase: 'ocultable' },
      { clave: 'rebaja', titulo: 'Rebaja típica', valor: (f) => f.rebaja_mediana, pinta: (f) => pct(f.rebaja_mediana), num: true, clase: 'ocultable' },
      { clave: 'lotes', titulo: 'Lotes', valor: (f) => f.lotes, pinta: (f) => num(f.lotes), num: true },
    ]
    caja.replaceChildren(tablaOrdenable(`Lotes adjudicados o desiertos por ${grupo === 'sectores' ? 'sector' : 'comunidad autónoma'}`, filas, cols, 'un'))
  }
  pinta()
  return [
    h('div', { class: 'intro' }, h('h1', {}, 'Dónde hay poca competencia'),
      h('p', {}, `Lotes adjudicados o desiertos del ${fecha(m.desde)} al ${fecha(ultimo)}, en suministros, servicios y obras. No entran los contratos menores, los negociados sin publicidad ni los derivados de un acuerdo marco.`)),
    m.leido_desde && m.leido_desde > m.desde && h('p', { class: 'aviso' }, `Carga parcial: solo se han leído los expedientes con novedades desde el ${fecha(m.leido_desde)}. Las cifras cambiarán al cargar el histórico.`),
    cifras(['Con un solo licitador', pct(t.un_licitador, 1), 'de los lotes adjudicados'], ['Desiertos', pct(t.desierto, 1), 'nadie presentó una oferta válida'],
      ['Ofertas de media', decimal(t.ofertas_media), `la mediana es ${decimal(t.ofertas_mediana, 0)}`], ['De la publicación a la adjudicación', `${decimal(t.dias_mediana, 0)} días`, 'la mitad tarda más']),
    h('section', {}, h('h2', {}, 'Por sector y territorio'), h('div', { class: 'selector', role: 'group', 'aria-label': 'Agrupar por' }, boton('sectores', 'Sectores'), boton('territorios', 'Comunidades')), caja,
      h('p', { class: 'nota' }, 'La rebaja típica es la mediana de lo que baja el importe adjudicado respecto al presupuesto, en lotes con un solo adjudicatario. Pocas ofertas no significa un concurso fácil: puede haber un proveedor habitual o un pliego muy concreto.')),
    m.meses.length > 2 && h('section', {}, h('h2', {}, 'Mes a mes'), lineas({
      titulo: 'Proporción de lotes por mes de adjudicación', columnaX: 'Mes', x: m.meses.map((x) => mes(x.mes)), formato: (v) => pct(v),
      series: [{ nombre: 'Con un solo licitador', color: 'var(--serie-1)', valores: m.meses.map((x) => x.un_licitador) }, { nombre: 'Desiertos', color: 'var(--serie-2)', valores: m.meses.map((x) => x.desierto) }] })),
    consulta(),
  ].filter((x): x is HTMLElement => !!x)
}
