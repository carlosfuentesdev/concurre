import { barra, cifras, lineas } from './graficos'
import { datos, decimal, fecha, h, mes, num, pct } from './util'

interface Medida { auc: number; precision_media: number; brier: number; acierto_10: number; acierto_20: number; calibracion?: { previsto: number; real: number; lotes: number }[] }
interface Evaluacion {
  fecha: string
  total: { lotes: number; expedientes: number; organos: number; tasa: number; modelo: Medida; base: Medida; mejora_ic95: { acierto_10: [number, number]; auc: [number, number] }; supera_linea_base: boolean }
  meses: { mes: string; lotes: number; publicados: number; tasa: number; modelo: Medida; base: Medida }[]
}
interface Acierta { evaluacion: Evaluacion | null; ciegas: { predicciones: number; resueltas: number; desde?: string | null; tasa?: number; modelo?: Medida; base?: Medida } | null }

export async function acierta(): Promise<Node[]> {
  const { evaluacion: e, ciegas: c } = await datos<Acierta>('acierta')
  const cab = h('h1', {}, '¿Acierta?')
  if (!e) return [h('div', { class: 'intro' }, cab, h('p', {}, 'La evaluación se publica cuando termina la carga de todos los años. Aún no hay cifras que enseñar.'))]
  const t = e.total
  const [lo, hi] = t.mejora_ic95.acierto_10
  const puntos = (v: number) => `${v > 0 ? '+' : ''}${decimal(v * 100)}`
  const [primero, ultimo] = [e.meses[0]!, e.meses.at(-1)!]
  const filas: [string, string, string, string][] = [
    ['Acierto en el 10 % de arriba', pct(t.modelo.acierto_10, 1), pct(t.base.acierto_10, 1), 'De los que pone primero, cuántos tuvieron poca competencia'],
    ['AUC', decimal(t.modelo.auc, 3), decimal(t.base.auc, 3), 'Con qué frecuencia ordena bien una pareja: 0,5 es azar y 1 es perfecto'],
    ['Precisión media', decimal(t.modelo.precision_media, 3), decimal(t.base.precision_media, 3), 'Resume el acierto en toda la lista; más es mejor'],
    ['Brier', decimal(t.modelo.brier, 3), decimal(t.base.brier, 3), 'Error de las probabilidades; menos es mejor'],
  ]
  return [
    h('div', { class: 'intro' }, cab, h('p', {}, `Entre los concursos que el modelo pone en el 10 % de arriba, el ${pct(t.modelo.acierto_10)} acabó con poca competencia. Eligiendo al azar habría sido el ${pct(t.tasa)}.`)),
    !t.supera_linea_base && h('p', { class: 'aviso' }, 'El modelo no supera con claridad a la línea base, así que la lista de concursos usa la línea base. Se publica igual porque el resultado es este.'),
    cifras(['Modelo', pct(t.modelo.acierto_10, 1), 'acierto en el 10 % de arriba'], ['Línea base', pct(t.base.acierto_10, 1), 'historial del órgano y del sector'], ['Al azar', pct(t.tasa, 1), 'proporción de poca competencia'],
      ['Mejora sobre la línea base', `${puntos(t.modelo.acierto_10 - t.base.acierto_10)} puntos`, `entre ${puntos(lo)} y ${puntos(hi)} con un 95 % de confianza`]),
    h('section', {}, h('h2', {}, 'Mes a mes, sin ver el futuro'),
      h('p', {}, `Para puntuar los concursos de cada mes, el modelo se entrena solo con lo que se sabía el día 1. Así ${e.meses.length} veces, de ${mes(primero.mes)} a ${mes(ultimo.mes)}: ${num(t.lotes)} lotes de ${num(t.organos)} órganos.`),
      lineas({ titulo: 'Poca competencia entre los del 10 % de arriba', columnaX: 'Mes de publicación', x: e.meses.map((m) => mes(m.mes)), formato: (v) => pct(v), series: [
        { nombre: 'Modelo', color: 'var(--serie-1)', valores: e.meses.map((m) => m.modelo.acierto_10) },
        { nombre: 'Línea base', color: 'var(--serie-2)', valores: e.meses.map((m) => m.base.acierto_10) },
        { nombre: 'Al azar', color: 'var(--gris)', valores: e.meses.map((m) => m.tasa), discontinua: true }] })),
    h('section', {}, h('h2', {}, 'Todas las medidas'), h('div', { class: 'tabla', tabindex: 0, role: 'region', 'aria-label': 'Medidas' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Medida'), h('th', { scope: 'col', class: 'num' }, 'Modelo'), h('th', { scope: 'col', class: 'num' }, 'Línea base'), h('th', { scope: 'col', class: 'ocultable' }, 'Qué significa'))),
      h('tbody', {}, ...filas.map((f) => h('tr', {}, h('th', { scope: 'row' }, f[0]), h('td', { class: 'num' }, f[1]), h('td', { class: 'num' }, f[2]), h('td', { class: 'ocultable nota' }, f[3]))))))),
    h('section', {}, h('h2', {}, 'Cuando dice 70 %, ¿pasa el 70 %?'), h('p', {}, 'Los lotes, en diez grupos del mismo tamaño según la probabilidad que les dio el modelo.'),
      h('div', { class: 'tabla calibracion', tabindex: 0, role: 'region', 'aria-label': 'Calibración' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { scope: 'col', class: 'num' }, 'Previsto'), h('th', { scope: 'col' }, 'Lo que pasó'))),
        h('tbody', {}, ...(t.modelo.calibracion ?? []).map((x) => h('tr', {}, h('th', { scope: 'row', class: 'num' }, pct(x.previsto)), h('td', {}, barra(x.real, 1, pct(x.real))))))))),
    h('section', {}, h('h2', {}, 'Registro a ciegas'),
      c && c.predicciones > 0
        ? h('p', {}, `Desde el ${fecha(c.desde)}, la primera predicción de cada lote se guarda y no se vuelve a tocar. Van ${num(c.predicciones)}, y ${num(c.resueltas)} ya tienen desenlace. `, c.modelo && c.base ? `En esas, el 10 % de arriba del modelo acertó el ${pct(c.modelo.acierto_10)} y el de la línea base, el ${pct(c.base.acierto_10)}. Los primeros en resolverse son los trámites rápidos, así que todavía no representan al conjunto.` : 'Hacen falta al menos 200 resueltos para dar una cifra; los concursos tardan meses en resolverse.')
        : h('p', {}, 'La primera predicción de cada lote se guardará aquí y no se volverá a tocar.')),
    h('section', {}, h('h2', {}, 'Lo que no sabe'), h('ul', { class: 'texto' },
      h('li', {}, 'No lee los pliegos: no sabe si piden un certificado que solo tiene una empresa.'),
      h('li', {}, 'Predice cuántos se presentan, no quién gana ni a qué precio.'),
      h('li', {}, 'Con un órgano nuevo solo cuenta con el historial del sector.'),
      h('li', {}, `En los meses más recientes de la prueba falta por resolver una parte de los lotes; en ${mes(ultimo.mes)} se evaluaron ${num(ultimo.lotes)} de ${num(ultimo.publicados)} publicados.`))),
  ].filter((x): x is HTMLElement => !!x)
}
