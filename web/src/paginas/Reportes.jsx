import { useState } from 'react'
import { fechaCorta, get, horas, hoyISO, pesos, sumaDias } from '../api.js'
import { Aviso, Cargando, Descarga, usaDatos } from '../comunes.jsx'

function lunes(iso, primer = 0) {
  const d = new Date(iso + 'T12:00')
  const dia = (d.getDay() + 6) % 7
  return sumaDias(iso, -((dia - primer + 7) % 7))
}

export default function Reportes({ eid, empresa }) {
  const hoy = hoyISO()
  const ini = lunes(hoy, empresa.inicio_semana)
  const PRESETS = {
    semana: ['Esta semana', ini, hoy],
    pasada: ['Semana pasada', sumaDias(ini, -7), sumaDias(ini, -1)],
    quincena: ['Últimos 15 días', sumaDias(hoy, -14), hoy],
    mes: ['Este mes', hoy.slice(0, 8) + '01', hoy],
  }
  const [p, setP] = useState({ desde: ini, hasta: hoy })
  const [r, error] = usaDatos(() => get(`/api/e/${eid}/reporte?desde=${p.desde}&hasta=${p.hasta}`), [eid, p.desde, p.hasta])
  const [ver, setVer] = useState(null)
  const [verificando, setVerificando] = useState(false)
  const q = `desde=${p.desde}&hasta=${p.hasta}`

  async function verifica() {
    setVerificando(true)
    try { setVer(await get(`/api/e/${eid}/integridad`)) } catch (e) { setVer({ integra: false, problema: e.message }) }
    setVerificando(false)
  }

  const tot = r?.filas.reduce((a, f) => ({ total: a.total + f.total, dobles: a.dobles + f.dobles, triples: a.triples + f.triples, pago: a.pago + f.pago_extra }), { total: 0, dobles: 0, triples: 0, pago: 0 })
  return (
    <section>
      <div className="titulo-pagina"><div><h1>Reportes</h1><p className="sub">Horas por persona, horas extra y los archivos que pide la autoridad.</p></div></div>
      <div className="tarjeta filtros-periodo">
        <div className="pestanas">{Object.entries(PRESETS).map(([k, [t, d, h]]) => (
          <button key={k} className={p.desde === d && p.hasta === h ? 'activa' : ''} onClick={() => setP({ desde: d, hasta: h })}>{t}</button>))}</div>
        <label>Del <input type="date" value={p.desde} max={p.hasta} onChange={e => setP({ ...p, desde: e.target.value })} /></label>
        <label>al <input type="date" value={p.hasta} min={p.desde} max={hoy} onChange={e => setP({ ...p, hasta: e.target.value })} /></label>
      </div>
      <div className="tarjeta exportar">
        <div>
          <h2>Archivos para la autoridad laboral</h2>
          <p className="nota">Del {fechaCorta(p.desde)} al {fechaCorta(p.hasta)}. Incluyen razón social, RFC, registro patronal, nombre, CURP y puesto de cada persona, y cada día con su hora de inicio y fin, horas ordinarias, extra, descansos e incidencias (Disposiciones Cuarta y Séptima).</p>
        </div>
        <div className="botones">
          <Descarga clase="btn" href={`/api/e/${eid}/exportar/zip?${q}`}>Paquete completo (ZIP)</Descarga>
          <Descarga href={`/api/e/${eid}/exportar/pdf?${q}`}>PDF</Descarga>
          <Descarga href={`/api/e/${eid}/exportar/csv?${q}`}>CSV (Excel y nómina)</Descarga>
          <Descarga href={`/api/e/${eid}/exportar/json?${q}`}>JSON</Descarga>
          <button className="btn sec" onClick={verifica} disabled={verificando}>{verificando ? 'Verificando…' : 'Verificar integridad'}</button>
        </div>
        {ver && <Aviso tipo={ver.integra ? 'ok' : 'error'}>{ver.integra
          ? `Cadena íntegra: ${ver.total} actos revisados, ninguno alterado. Huella final ${ver.ultima_huella.slice(0, 16)}…`
          : `Problema de integridad: ${ver.problema}`}</Aviso>}
      </div>
      {error && <Aviso tipo="error">{error}</Aviso>}
      {!r ? <Cargando /> : (
        <>
          <div className="kpis">
            <div className="kpi"><span className="n">{horas(tot.total)}</span><span>horas trabajadas</span></div>
            <div className="kpi"><span className="n">{horas(tot.dobles)}</span><span>extra al doble</span></div>
            <div className={`kpi ${tot.triples ? 'kpi-mal' : ''}`}><span className="n">{horas(tot.triples)}</span><span>extra al triple</span></div>
            <div className="kpi"><span className="n">{pesos(tot.pago)}</span><span>pago extra estimado</span><small>solo de quien tiene salario capturado</small></div>
          </div>
          <div className="tarjeta sin-relleno">
            <table className="tabla">
              <thead><tr><th>Persona</th><th className="num">Días</th><th className="num">Trabajadas</th><th className="num">Ordinarias</th><th className="num">Extra doble</th><th className="num">Extra triple</th><th>Pendientes y alertas</th></tr></thead>
              <tbody>
                {r.filas.length === 0 && <tr><td colSpan="7" className="vacio">No hay personas que registren jornada.</td></tr>}
                {r.filas.map(f => (
                  <tr key={f.id}>
                    <td><a className="persona" href={`#/tarjeta?id=${f.id}&hasta=${p.hasta}`}><b>{f.nombre}</b><small>{f.numero} · {f.puesto}</small></a></td>
                    <td className="num">{f.dias}</td><td className="num">{horas(f.total)}</td><td className="num">{horas(f.ordinarias)}</td>
                    <td className="num">{horas(f.dobles)}</td><td className={`num ${f.triples ? 'rojo' : ''}`}>{horas(f.triples)}</td>
                    <td><small>{[f.incompletos ? `${f.incompletos} días incompletos` : '', f.incidencias ? `${f.incidencias} incidencias` : '', ...f.alertas.filter(a => !a.includes('falta registrar'))].filter(Boolean).join(' · ') || '—'}</small></td>
                  </tr>))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
