import { useEffect } from 'react'
import { ESTADOS, fechaLarga, get, horas } from '../api.js'
import { Aviso, Cargando, Chip, usaDatos } from '../comunes.jsx'

export default function Hoy({ eid, empresa }) {
  const [d, error, recarga] = usaDatos(() => get(`/api/e/${eid}/hoy`), [eid])
  useEffect(() => { const t = setInterval(recarga, 60000); return () => clearInterval(t) }, []) // eslint-disable-line
  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!d) return <Cargando />
  const obligados = d.empleados.filter(e => !e.exencion)
  return (
    <section>
      <div className="titulo-pagina">
        <div><h1>Hoy</h1><p className="sub">{fechaLarga(d.fecha)} · {empresa.nombre}</p></div>
        <a className="btn sec" href="#/personas">Agregar personas</a>
      </div>
      <div className="kpis">
        <div className="kpi"><span className="n">{d.cuenta.trabajando}</span><span>trabajando</span></div>
        <div className="kpi"><span className="n">{d.cuenta.descanso}</span><span>en descanso</span></div>
        <div className="kpi"><span className="n">{d.cuenta.sin_llegar + d.cuenta.fuera}</span><span>sin registro activo</span></div>
        <div className={`kpi ${d.cuenta.sin_salida ? 'kpi-mal' : ''}`}><span className="n">{d.cuenta.sin_salida}</span><span>con salida pendiente</span></div>
        <a className={`kpi ${d.aclaraciones ? 'kpi-aviso' : ''}`} href="#/aclaraciones"><span className="n">{d.aclaraciones}</span><span>aclaraciones por responder</span></a>
      </div>
      <p className="nota">Límite de esta semana: <b>{d.limite_semana} h</b> de jornada ordinaria; las primeras <b>{d.tope_doble} h</b> extra se pagan al doble.</p>

      {d.alertas.length > 0 && (
        <div className="tarjeta alertas">
          <h2>Alertas de la semana</h2>
          <ul>{d.alertas.slice(0, 12).map((a, i) => (
            <li key={i}><a href={`#/tarjeta?id=${a.empleado_id}`}>{a.nombre}</a>: {a.texto}</li>
          ))}</ul>
          {d.alertas.length > 12 && <p className="nota">Y {d.alertas.length - 12} más en Reportes.</p>}
        </div>
      )}

      {obligados.length === 0 ? (
        <div className="tarjeta vacio-grande">
          <h2>Empieza dando de alta a tu personal</h2>
          <p>Captura nombre, CURP, puesto y un PIN para cada persona. Después abre la pantalla del centro de trabajo en una tableta o computadora para que registren su entrada.</p>
          <a className="btn" href="#/personas">Dar de alta personas</a>
        </div>
      ) : (
        <div className="tarjeta sin-relleno">
          <table className="tabla">
            <thead><tr><th>Persona</th><th>Estado</th><th>Entrada</th><th className="num">Hoy</th><th>Semana</th><th className="num">Extra</th></tr></thead>
            <tbody>
              {obligados.map(e => {
                const s = e.semana
                const pct = s ? Math.min(100, (s.total / s.limite) * 100) : 0
                const est = ESTADOS[e.estado] || ESTADOS.sin_llegar
                return (
                  <tr key={e.id}>
                    <td><a href={`#/tarjeta?id=${e.id}`} className="persona"><b>{e.nombre}</b><small>{e.numero} · {e.puesto || 'Sin puesto'}</small></a></td>
                    <td><Chip clase={est.clase}>{est.texto}</Chip></td>
                    <td>{e.hoy?.entrada || '—'}{e.hoy?.teletrabajo && <small className="bloque">teletrabajo</small>}</td>
                    <td className="num">{horas(e.hoy?.trabajadas)}</td>
                    <td><div className="barra" title={`${horas(s?.total)} de ${s?.limite || 0} h`}><i style={{ width: pct + '%' }} className={s && s.total > s.limite ? 'excede' : ''} /></div>
                      <small>{horas(s?.total)} de {s?.limite ?? '—'} h</small></td>
                    <td className="num">{s?.extra ? <b className={s.triples ? 'rojo' : ''}>{horas(s.extra)}</b> : '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
