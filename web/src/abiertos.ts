import { type Salud, antiguedad } from './salud'
import { datos, euros, fecha, h, num, pct, sectorCorto } from './util'

export interface Concurso {
  id: string; expediente: string | null; titulo: string; organo: string | null; enlace: string | null
  sector: string | null; nuts: string | null; tramite: string | null; importe: number | null; fin: string; p: number
  motivos: [string, number][]; organo_n: number | null; organo_poca: number | null; sector_n: number | null; sector_poca: number | null
  principal: number | null; empresas: number | null; plazo: number | null; n_lotes: number; lotes: [string, string | null, number | null, number][]
}
interface Abiertos { metodo: 'p_modelo' | 'p_base' | null; version: string | null; concursos: Concurso[] }
export interface Codigos { sectores: Record<string, string>; territorios: Record<string, string>; campos: Record<string, Record<string, string>> }

const PAGINA = 20
const DIAS_AVISO = 3
const DIAS_RETIRADA = 14
const IMPORTES: [string, string, number, number][] = [
  ['', 'Cualquier importe', 0, Infinity], ['1', 'Hasta 60.000 €', 0, 6e4], ['2', 'De 60.000 a 250.000 €', 6e4, 25e4],
  ['3', 'De 250.000 € a 1 M€', 25e4, 1e6], ['4', 'Más de 1 M€', 1e6, Infinity],
]

/** Cada motivo, con el dato que lo sostiene. El signo dice hacia dónde empuja. */
export function motivo(c: Concurso, [clave, v]: [string, number], cod: Codigos): string {
  const veces = (poca: number | null, n: number | null) => `${pct((poca ?? 0) / (n || 1))} de ${num(Math.round(n ?? 0))} expedientes`
  const lugar = cod.territorios[c.nuts?.slice(0, 4) ?? '']
  switch (clave) {
    case 'organo': return c.organo_n && c.organo_n >= 1 ? `Este órgano ha tenido poca competencia en el ${veces(c.organo_poca, c.organo_n)}` : 'Este órgano no tiene historial'
    case 'organo_sector': return v > 0 ? 'Este órgano suele recibir pocas ofertas en este sector' : 'Este órgano suele recibir varias ofertas en este sector'
    case 'sector': return c.sector_n && c.sector_n >= 1 ? `En contratos del mismo tipo hubo poca competencia en el ${veces(c.sector_poca, c.sector_n)}` : 'Hay poco historial de contratos de este tipo'
    case 'reparto': return c.principal && c.empresas ? `Una misma empresa ha ganado el ${pct(c.principal)} de lo que este órgano ha adjudicado en el sector` : 'No se sabe quién suele ganar aquí'
    case 'importe': return `El importe, ${euros(c.importe)}`
    case 'plazo': return c.plazo !== null ? `El plazo para presentar ofertas, ${num(c.plazo)} días` : 'El plazo para presentar ofertas'
    case 'lotes': return c.n_lotes ? `Se divide en ${num(c.n_lotes)} lotes` : 'No se divide en lotes'
    case 'tramite': return `El trámite: ${(cod.campos.procedimiento?.[c.tramite ?? ''] ?? 'otro').toLowerCase()}`
    case 'requisitos': return 'Los requisitos y criterios de adjudicación'
    case 'lugar': return lugar ? `El lugar: ${lugar}` : 'El lugar de ejecución'
    default: return clave
  }
}

function plazo(fin: string): string {
  const horas = (new Date(fin).getTime() - Date.now()) / 36e5
  if (horas < 24) return 'Cierra hoy o mañana'
  const d = Math.floor(horas / 24)
  return `Cierra en ${d} ${d === 1 ? 'día' : 'días'}`
}

function ficha(c: Concurso, cod: Codigos): HTMLElement {
  const lugar = cod.territorios[c.nuts?.slice(0, 5) ?? ''] ?? cod.territorios[c.nuts?.slice(0, 4) ?? '']
  return h('li', { class: 'concurso' },
    h('div', { class: 'prob' }, h('strong', {}, pct(c.p)), h('i', { 'aria-hidden': 'true' }, h('b', { style: `width:${c.p * 100}%` })), h('span', {}, 'de poca competencia')),
    h('div', { class: 'cuerpo' },
      h('h2', {}, c.enlace ? h('a', { href: c.enlace, rel: 'noopener' }, c.titulo) : c.titulo),
      h('p', { class: 'nota' }, [c.organo, lugar].filter(Boolean).join(' · ')),
      h('p', { class: 'datos' }, h('strong', {}, euros(c.importe)), h('span', { title: fecha(c.fin, { dateStyle: 'full', timeStyle: 'short' }) }, `${plazo(c.fin)} (${fecha(c.fin, { day: 'numeric', month: 'short' })})`), c.sector && cod.sectores[c.sector] && h('span', {}, sectorCorto(cod.sectores[c.sector]!))),
      c.motivos.length > 0 && h('ul', { class: 'motivos' }, ...c.motivos.map((m) => h('li', { class: m[1] > 0 ? 'sube' : 'baja' }, h('span', { class: 'signo' }, m[1] > 0 ? 'A favor' : 'En contra'), motivo(c, m, cod)))),
      c.motivos.length === 0 && c.organo_n !== null && c.organo_n >= 1 && h('p', { class: 'nota' }, `${motivo(c, ['organo', 1], cod)}.`),
      c.lotes.length > 1 && h('details', {}, h('summary', {}, `Ver ${c.n_lotes > c.lotes.length ? `${c.lotes.length} de los ${num(c.n_lotes)}` : `los ${c.lotes.length}`} lotes`),
        h('ul', { class: 'lotes' }, ...c.lotes.map(([n, nombre, imp, p]) => h('li', {}, h('strong', {}, pct(p)), h('span', {}, `Lote ${n}${nombre ? `: ${nombre}` : ''}`), h('span', { class: 'nota' }, imp && imp > 1 ? euros(imp) : ''))))),
      h('p', {}, h('a', { href: `#/historia?id=${encodeURIComponent(c.id)}` }, 'Ver cómo ha cambiado')),
    ))
}

export async function abiertos(consulta: URLSearchParams): Promise<Node[]> {
  const [a, cod, sal] = await Promise.all([datos<Abiertos>('abiertos'), datos<Codigos>('codigos'), datos<Salud>('salud')])
  const titulo = h('h1', {}, 'Qué concursos merece la pena preparar')
  const viejas = sal.fuentes.filter((f) => antiguedad(f.ultimo_dato) >= DIAS_AVISO)
  const edad = Math.min(...sal.fuentes.map((f) => antiguedad(f.ultimo_dato)))
  const vivos = a.concursos.filter((c) => new Date(c.fin).getTime() > Date.now())
  if (!a.metodo || edad >= DIAS_RETIRADA || vivos.length === 0) {
    return [h('div', { class: 'intro' }, titulo, h('p', {}, a.metodo ? `La Plataforma de Contratación lleva ${edad} días sin publicar novedades, así que no se enseña una lista que podría estar caducada.` : 'La lista aparecerá cuando termine la primera carga completa.')),
      h('p', {}, 'Mientras tanto puedes ver ', h('a', { href: '#/mercado' }, 'dónde suele haber poca competencia'), ' y ', h('a', { href: '#/acierta' }, 'cuánto acierta la predicción'), '.')]
  }
  const media = vivos.reduce((s, c) => s + c.p, 0) / vivos.length
  const f = { q: consulta.get('q') ?? '', sector: consulta.get('sector') ?? '', lugar: consulta.get('lugar') ?? '', importe: consulta.get('importe') ?? '', dias: consulta.get('dias') ?? '' }
  let hasta = PAGINA
  const lista = h('ol', { class: 'concursos' })
  const cuenta = h('p', { class: 'cuenta', role: 'status' })
  const mas = h('button', { type: 'button', class: 'boton', onclick: () => { const antes = hasta; hasta += PAGINA; pinta(); lista.children[antes]?.querySelector('a')?.focus() } }, 'Ver más concursos')
  const llano = (t: string) => t.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
  const textos = new Map(vivos.map((c) => [c, llano([c.titulo, c.organo, c.expediente].join(' '))]))
  const pinta = () => {
    const palabras = llano(f.q).split(/\s+/).filter(Boolean)
    const imp = IMPORTES.find((x) => x[0] === f.importe) ?? IMPORTES[0]!
    const limite = Date.now() + Number(f.dias || 0) * 864e5
    const sel = vivos.filter((c) => (!f.sector || c.sector === f.sector) && (!f.lugar || !!c.nuts?.startsWith(f.lugar)) && (!f.importe || (c.importe !== null && c.importe > imp[2] && c.importe <= imp[3])) && new Date(c.fin).getTime() > limite && palabras.every((p) => textos.get(c)!.includes(p)))
    cuenta.textContent = sel.length ? `${num(sel.length)} ${sel.length === 1 ? 'concurso' : 'concursos'}, de mayor a menor probabilidad` : 'Ningún concurso cumple estos filtros. Prueba a quitar alguno.'
    lista.replaceChildren(...sel.slice(0, hasta).map((c) => ficha(c, cod)))
    mas.hidden = sel.length <= hasta
  }
  const cambia = (k: keyof typeof f) => (e: Event) => {
    f[k] = (e.target as HTMLInputElement).value
    hasta = PAGINA
    const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v))
    history.replaceState(null, '', `#/${p.size ? `?${p}` : ''}`)
    pinta()
  }
  const opciones = (xs: [string, string][], actual: string) => xs.map(([v, t]) => h('option', { value: v, selected: v === actual }, t))
  const usados = (g: (c: Concurso) => string | undefined, nombres: Record<string, string>) => [...new Set(vivos.map(g))].filter((x): x is string => !!x && x in nombres).map((x): [string, string] => [x, sectorCorto(nombres[x]!)]).sort((x, y) => x[1].localeCompare(y[1], 'es'))
  const campo = (t: string, e: HTMLElement) => h('label', {}, h('span', {}, t), e)
  const provincias = usados((c) => c.nuts?.slice(0, 5), cod.territorios).filter(([v]) => v.length === 5)
  pinta()
  return [
    h('div', { class: 'intro' }, titulo, h('p', {}, `Los concursos de suministros, servicios y obras que hoy admiten ofertas, ordenados por la probabilidad de que nadie se presente o solo lo haga una empresa. La media de la lista es del ${pct(media)}.`)),
    viejas.length > 0 && h('p', { class: 'aviso' }, `La Plataforma no publica novedades de ${viejas.length === sal.fuentes.length ? 'ninguna fuente' : viejas[0]!.fuente === 'perfiles' ? 'los perfiles del contratante' : 'las plataformas autonómicas'} desde el ${fecha(viejas[0]!.ultimo_dato, { day: 'numeric', month: 'long' })}. Faltan los concursos más recientes.`),
    h('form', { class: 'filtros', role: 'search', onsubmit: (e) => e.preventDefault() },
      campo('Buscar', h('input', { type: 'search', value: f.q, placeholder: 'limpieza, software, Soria…', oninput: cambia('q') })),
      campo('Sector', h('select', { onchange: cambia('sector') }, ...opciones([['', 'Todos los sectores'], ...usados((c) => c.sector ?? undefined, cod.sectores)], f.sector))),
      campo('Lugar', h('select', { onchange: cambia('lugar') }, h('option', { value: '' }, 'Toda España'),
        h('optgroup', { label: 'Comunidades' }, ...opciones(usados((c) => c.nuts?.slice(0, 4), cod.territorios).filter(([v]) => v.length === 4), f.lugar)),
        h('optgroup', { label: 'Provincias' }, ...opciones(provincias, f.lugar)))),
      campo('Importe sin IVA', h('select', { onchange: cambia('importe') }, ...opciones(IMPORTES.map((x) => [x[0], x[1]]), f.importe))),
      campo('Tiempo para prepararlo', h('select', { onchange: cambia('dias') }, ...opciones([['', 'Cualquiera'], ['7', 'Al menos 7 días'], ['15', 'Al menos 15 días'], ['30', 'Al menos 30 días']], f.dias)))),
    cuenta, lista, mas,
    h('p', { class: 'nota' }, a.metodo === 'p_modelo' ? `Probabilidades del modelo ${a.version}. ` : 'Probabilidades calculadas con el historial del órgano y del sector, sin el modelo. ', h('a', { href: '#/acierta' }, 'Ver cuánto acierta'), '. Que haya poca competencia no dice nada de si el concurso te conviene ni de si es irregular.'),
  ].filter((x): x is HTMLElement => !!x)
}
