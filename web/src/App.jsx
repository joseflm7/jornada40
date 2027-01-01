import { useCallback, useEffect, useState } from 'react'
import { del, get } from './api.js'
import { Cargando } from './comunes.jsx'
import Acceso from './paginas/Acceso.jsx'
import Hoy from './paginas/Hoy.jsx'
import Personas from './paginas/Personas.jsx'
import Tarjeta from './paginas/Tarjeta.jsx'
import Aclaraciones from './paginas/Aclaraciones.jsx'
import Reportes from './paginas/Reportes.jsx'
import Cumplimiento from './paginas/Cumplimiento.jsx'
import Riesgo from './paginas/Riesgo.jsx'
import Nomina from './paginas/Nomina.jsx'
import Centros from './paginas/Centros.jsx'
import Ajustes from './paginas/Ajustes.jsx'
import Kiosco from './paginas/Kiosco.jsx'
import Checar from './paginas/Checar.jsx'
import MiJornada from './paginas/MiJornada.jsx'

const PAGINAS = [
  { ruta: 'hoy', texto: 'Hoy', C: Hoy, icono: 'M12 7v5l3 2M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18' },
  { ruta: 'personas', texto: 'Personas', C: Personas, icono: 'M16 19v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1M9.5 10a3 3 0 1 0 0-6a3 3 0 0 0 0 6M21 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8' },
  { ruta: 'aclaraciones', texto: 'Aclaraciones', C: Aclaraciones, icono: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12', globo: true },
  { ruta: 'reportes', texto: 'Reportes', C: Reportes, icono: 'M4 20V10M10 20V4M16 20v-7M22 20H2' },
  { ruta: 'riesgo', texto: 'Riesgo de multa', C: Riesgo, icono: 'M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0' },
  { ruta: 'nomina', texto: 'Nómina y checadores', C: Nomina, icono: 'M4 4h16v16H4zM4 9h16M9 9v11' },
  { ruta: 'cumplimiento', texto: 'Cumplimiento', C: Cumplimiento, icono: 'M12 3l7 3v5c0 4.5-3 8.3-7 10c-4-1.7-7-5.5-7-10V6zM9 12l2 2l4-4' },
  { ruta: 'centros', texto: 'Pantallas y centros', C: Centros, icono: 'M3 5h18v11H3zM8 20h8M12 16v4' },
  { ruta: 'ajustes', texto: 'Ajustes', C: Ajustes, icono: 'M12 15a3 3 0 1 0 0-6a3 3 0 0 0 0 6M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2V21a2 2 0 1 1-4 0v-.1A1.7 1.7 0 0 0 7 19.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.7 1.7 0 0 0 3 13.6H3a2 2 0 1 1 0-4h.1A1.7 1.7 0 0 0 4.7 7l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.7 1.7 0 0 0 10.4 3V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0 1.5 2.9H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1' },
]

function ruta() {
  const [r, q = ''] = window.location.hash.replace(/^#\/?/, '').split('?')
  const partes = r.split('/')
  return { partes, pagina: partes[0] || 'hoy', params: Object.fromEntries(new URLSearchParams(q)) }
}

export function ir(pagina, params) {
  window.location.hash = '/' + pagina + (params ? '?' + new URLSearchParams(params) : '')
}

export function Icono({ d, tam = 20 }) {
  return <svg width={tam} height={tam} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
}

function Panel({ yo, recargar }) {
  const [loc, setLoc] = useState(ruta)
  const [menu, setMenu] = useState(false)
  const [eid, setEid] = useState(() => {
    let g = ''
    try { g = localStorage.getItem('j40-empresa') || '' } catch { /* sin almacenamiento */ }
    return yo.empresas.some(e => e.id === g) ? g : yo.empresas[0]?.id
  })
  useEffect(() => {
    const f = () => { setLoc(ruta()); setMenu(false); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  const cambiaEmpresa = id => { setEid(id); try { localStorage.setItem('j40-empresa', id) } catch { /* nada */ } }
  const empresa = yo.empresas.find(e => e.id === eid)
  const pag = loc.pagina === 'tarjeta' ? { C: Tarjeta, ruta: 'personas' } : PAGINAS.find(p => p.ruta === loc.pagina) || PAGINAS[0]
  const C = pag.C
  const salir = async () => { await del('/api/sesion'); recargar() }
  return (
    <div className="marco">
      <header className="barra-movil">
        <button className="btn sec chico" onClick={() => setMenu(!menu)} aria-expanded={menu}>Menú</button>
        <span className="marca-chica"><img src="/icono.svg" alt="" width="24" height="24" />Jornada 40</span>
      </header>
      <nav className={`lateral ${menu ? 'abierto' : ''}`} aria-label="Secciones">
        <div className="marca"><img src="/icono.svg" alt="" width="36" height="36" />
          <div><strong>Jornada 40</strong><small>Registro de jornada laboral</small></div></div>
        {yo.empresas.length > 1 || yo.cuenta.tipo === 'despacho' ? (
          <label className="selector-empresa"><span>Empresa</span>
            <select value={eid} onChange={e => cambiaEmpresa(e.target.value)}>
              {yo.empresas.map(e => <option key={e.id} value={e.id}>{e.nombre}</option>)}
            </select></label>
        ) : <p className="empresa-unica">{empresa?.nombre}</p>}
        {PAGINAS.map(p => (
          <a key={p.ruta} href={`#/${p.ruta}`} className={p.ruta === pag.ruta ? 'activo' : ''} aria-current={p.ruta === pag.ruta ? 'page' : undefined}>
            <Icono d={p.icono} />{p.texto}
            {p.globo && empresa?.aclaraciones_abiertas > 0 && <span className="globo">{empresa.aclaraciones_abiertas}</span>}
          </a>
        ))}
        <div className="pie-lateral">
          <span>{yo.usuario.nombre} · {yo.usuario.rol === 'admin' ? 'Administración' : 'Supervisión'}</span>
          <button className="enlace claro" onClick={salir}>Cerrar sesión</button>
        </div>
      </nav>
      <main className="contenido">
        {empresa ? <C key={eid + loc.pagina + JSON.stringify(loc.params)} eid={eid} empresa={empresa} yo={yo}
                      params={loc.params} recargarYo={recargar} cambiaEmpresa={cambiaEmpresa} /> : <Cargando />}
      </main>
    </div>
  )
}

export default function App() {
  const [loc, setLoc] = useState(ruta)
  const [estado, setEstado] = useState(null)
  const [yo, setYo] = useState(undefined)

  const recargar = useCallback(async () => {
    const e = await get('/api/estado')
    setEstado(e)
    try { setYo(await get('/api/yo')) } catch { setYo(null) }
  }, [])

  useEffect(() => {
    const f = () => setLoc(ruta())
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])

  const publica = ['kiosco', 'checar', 'mi'].includes(loc.pagina)
  useEffect(() => { if (!publica) recargar().catch(() => setEstado({ error: true })) }, [publica, recargar])

  if (loc.pagina === 'kiosco') return <Kiosco token={loc.partes[1]} />
  if (loc.pagina === 'checar') return <Checar centro={loc.partes[1]} ventana={loc.partes[2]} firma={loc.partes[3]} />
  if (loc.pagina === 'mi') return <MiJornada />
  if (estado?.error) return <div className="centrado"><p>No se pudo conectar con el sistema. Revisa que el programa esté abierto.</p></div>
  if (!estado || yo === undefined) return <div className="centrado"><Cargando /></div>
  if (!yo) return <Acceso estado={estado} alEntrar={recargar} />
  return <Panel yo={yo} recargar={recargar} />
}
