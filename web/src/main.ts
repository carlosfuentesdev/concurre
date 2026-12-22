import '@fontsource-variable/archivo/wdth.css'
import './estilo.css'
import { abiertos } from './abiertos'
import { acierta } from './acierta'
import { historia } from './historia'
import { mercado } from './mercado'
import { salud } from './salud'
import { datos, fecha, h } from './util'

interface Vista { ruta: string; titulo: string; pinta: (consulta: URLSearchParams) => Promise<Node[]> }
const VISTAS: Vista[] = [
  { ruta: '', titulo: 'Concursos abiertos', pinta: abiertos },
  { ruta: 'acierta', titulo: '¿Acierta?', pinta: acierta },
  { ruta: 'mercado', titulo: 'El mercado', pinta: mercado },
  { ruta: 'historia', titulo: 'Historia', pinta: historia },
  { ruta: 'salud', titulo: 'Salud del dato', pinta: salud },
]

const main = document.querySelector<HTMLElement>('#contenido')!
const nav = document.querySelector('#nav')!
let turno = 0

async function navegar(inicial = false): Promise<void> {
  const [ruta, consulta] = location.hash.replace(/^#\/?/, '').split('?')
  if (location.hash === '#contenido') return
  const vista = VISTAS.find((v) => v.ruta === (ruta ?? '')) ?? VISTAS[0]!
  const mio = ++turno
  nav.replaceChildren(...VISTAS.map((v) => h('li', {}, h('a', { href: `#/${v.ruta}`, 'aria-current': v === vista ? 'page' : null }, v.titulo))))
  document.title = `${vista.titulo} · Concurre`
  try {
    const nodos = await vista.pinta(new URLSearchParams(consulta))
    if (mio !== turno) return
    main.replaceChildren(...nodos)
  } catch {
    if (mio !== turno) return
    main.replaceChildren(h('h1', {}, 'No se han podido cargar los datos'), h('p', {}, 'Comprueba la conexión y vuelve a intentarlo.'), h('button', { type: 'button', onclick: () => void navegar() }, 'Reintentar'))
  }
  if (!inicial) { scrollTo(0, 0); main.focus({ preventScroll: true }) }
}
addEventListener('hashchange', () => void navegar())
void navegar(true)
void datos<{ generado: string }>('indice').then((i) => { document.querySelector('#fecha')!.textContent = `Actualizado el ${fecha(i.generado)}.` }, () => {})
