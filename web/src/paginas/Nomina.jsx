import { useState } from 'react'
import { get } from '../api.js'
import { Aviso, Cargando, Chip, Descarga, usaDatos } from '../comunes.jsx'

const TIPO = {
  de_menos: ['mal', 'Pagó de menos'], sin_nomina: ['mal', 'Sin recibo'], de_mas: ['aviso', 'Pagó de más'],
  sin_persona: ['info', 'Sin persona'], cuadra: ['ok', 'Cuadra'],
}
const pesos = n => n == null ? '—' : '$' + Number(n).toLocaleString('es-MX', { maximumFractionDigits: 0 })
const h = n => `${Number(n).toLocaleString('es-MX', { maximumFractionDigits: 1 })} h`

async function sube(ruta, campo, archivos) {
  const f = new FormData()
  for (const a of archivos) f.append(campo, a)
  const r = await fetch(ruta, { method: 'POST', body: f, credentials: 'same-origin', headers: { 'X-Jornada': '1' } })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'No se pudo subir el archivo.')
  return j
}

function Checador({ eid, alTerminar }) {
  const [archivo, setArchivo] = useState(null)
  const [vista, setVista] = useState(null)
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)
  async function manda(confirmar) {
    setOcupado(true); setError('')
    try {
      const r = await sube(`/api/e/${eid}/checador${confirmar ? '?confirmar=true' : ''}`, 'archivo', [archivo])
      setVista(r)
      if (confirmar) alTerminar()
    } catch (e) { setError(e.message) } finally { setOcupado(false) }
  }
  return (
    <div className="tarjeta">
      <h2>Marcajes de tu checador actual</h2>
      <p className="nota">¿Ya tienen checador de huella, rostro o tarjeta? No hace falta cambiarlo. Exporta el reporte de registros (ZKTeco <code>attlog.dat</code>, Hikvision, Anviz, CSV o Excel) y súbelo: cada marcaje entra al libro inalterable con la huella del archivo original, que queda guardado como evidencia. Se relaciona a cada persona por su número de empleado.</p>
      <input type="file" accept=".dat,.txt,.csv,.xlsx" onChange={e => { setArchivo(e.target.files[0]); setVista(null) }} />
      <div className="botones"><button className="btn sec" disabled={!archivo || ocupado} onClick={() => manda(false)}>Revisar archivo</button></div>
      <Aviso tipo="error">{error}</Aviso>
      {vista && (
        <div className={`aviso ${vista.confirmado ? 'aviso-ok' : 'aviso-info'}`}>
          {vista.confirmado ? <b>Listo: {vista.nuevos} marcajes agregados al libro.</b> : <b>Vista previa: todavía no se guarda nada.</b>}
          <p>{vista.marcas_leidas} marcajes leídos del {vista.desde} al {vista.hasta} · {vista.personas} personas · {vista.nuevos} nuevos{vista.ya_estaban ? ` · ${vista.ya_estaban} ya estaban` : ''}{vista.futuras ? ` · ${vista.futuras} con fecha futura (se ignoran)` : ''}.</p>
          {vista.total_desconocidos > 0 && <p>Sin relacionar ({vista.total_desconocidos}): {vista.desconocidos.map(d => `núm. ${d.id}${d.nombre ? ` ${d.nombre}` : ''}`).join(', ')}. Da de alta a esas personas con ese número o corrígelo en el checador.</p>}
          {!vista.confirmado && vista.muestra.length > 0 && (
            <table className="tabla compacta"><tbody>{vista.muestra.map((m, i) => <tr key={i}><td>{m.empleado}</td><td>{m.tipo.replace('_', ' ')}</td><td>{m.momento.replace('T', ' ').slice(0, 16)}</td></tr>)}</tbody></table>)}
          {!vista.confirmado && vista.nuevos > 0 && <button className="btn" disabled={ocupado} onClick={() => manda(true)}>Agregar {vista.nuevos} marcajes al libro</button>}
        </div>)}
    </div>
  )
}

export default function Nomina({ eid }) {
  const [filtro, setFiltro] = useState('problemas')
  const [subida, setSubida] = useState(null)
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [c, errorC, recarga] = usaDatos(() => get(`/api/e/${eid}/nomina/cruce`), [eid])
  async function subeNomina(archivos) {
    if (!archivos.length) return
    setOcupado(true); setError(''); setSubida(null)
    try { setSubida(await sube(`/api/e/${eid}/nomina`, 'archivos', archivos)); recarga() } catch (e) { setError(e.message) } finally { setOcupado(false) }
  }
  const filas = c ? c.filas.filter(f => filtro === 'todo' || f.tipo !== 'cuadra') : []
  const r = c?.resumen
  return (
    <section>
      <div className="titulo-pagina"><div><h1>Nómina y checadores</h1>
        <p className="sub">Cruza las horas extra que pagas con las que registras, y usa el checador que ya tienes.</p></div></div>
      <div className="tarjeta">
        <h2>Nómina timbrada</h2>
        <p className="nota">Sube los XML de tus recibos de nómina (CFDI con complemento de Nómina 1.2), sueltos o en un ZIP como los da tu sistema de nómina o el SAT. Se compara cada recibo con las horas extra registradas en su periodo: lo que no cuadra es lo primero que revisaría una inspección.</p>
        <input type="file" multiple accept=".xml,.zip" disabled={ocupado} onChange={e => subeNomina([...e.target.files])} />
        {ocupado && <Cargando texto="Leyendo recibos…" />}
        <Aviso tipo="error">{error}</Aviso>
        {subida && <Aviso tipo={subida.total_errores ? 'aviso' : 'ok'}>
          {subida.nuevos} recibos nuevos{subida.repetidos ? `, ${subida.repetidos} ya estaban` : ''}{subida.sin_persona ? `, ${subida.sin_persona} sin persona relacionada` : ''}.
          {subida.total_errores > 0 && <> {subida.total_errores} archivos no se pudieron leer: {subida.errores.slice(0, 3).map(e => `${e.archivo} (${e.error})`).join('; ')}.</>}
        </Aviso>}
      </div>
      {errorC ? <Aviso tipo="error">{errorC}</Aviso> : !c ? <Cargando /> : c.sin_nomina_importada ? (
        <div className="tarjeta"><p className="nota">Todavía no hay recibos de los últimos 90 días. Cuando los subas, aquí verás qué cuadra y qué no.</p></div>
      ) : (<>
        <div className="kpis">
          <div className={`kpi ${r.de_menos + r.sin_nomina ? 'kpi-mal' : ''}`}><span className="n">{pesos(r.monto_de_menos)}</span><span>pagado de menos</span><small>{h(r.horas_de_menos)} en {r.de_menos} recibos{r.sin_nomina ? ` · ${h(r.horas_sin_nomina)} más sin recibo` : ''}</small></div>
          <div className={`kpi ${r.de_mas ? 'kpi-aviso' : ''}`}><span className="n">{r.de_mas}</span><span>recibos con extra sin registro</span><small>pagos sin soporte</small></div>
          <div className="kpi"><span className="n">{r.cuadran}</span><span>recibos que cuadran</span><small>de {r.cfdi}</small></div>
          <div className="kpi"><span className="n">{r.sin_persona}</span><span>recibos sin persona</span><small>CURP o número que no está en el registro</small></div>
        </div>
        <div className="tarjeta sin-relleno">
          <div className="barra-tabla">
            <div className="pestanas" role="group" aria-label="Mostrar">
              <button className={filtro === 'problemas' ? 'activa' : ''} onClick={() => setFiltro('problemas')}>Solo diferencias</button>
              <button className={filtro === 'todo' ? 'activa' : ''} onClick={() => setFiltro('todo')}>Todo</button>
            </div>
            <Descarga href={`/api/e/${eid}/nomina/cruce.csv?desde=${c.desde}&hasta=${c.hasta}`}>Descargar Excel (CSV)</Descarga>
          </div>
          <table className="tabla compacta tabla-cruce">
            <thead><tr><th>Resultado</th><th>Persona</th><th>Periodo</th><th className="num">Pagadas (doble / triple)</th><th className="num">Registradas (doble / triple)</th><th className="num">Monto</th><th>Qué significa</th></tr></thead>
            <tbody>
              {filas.length === 0 && <tr><td colSpan="7" className="vacio">Todo cuadra.</td></tr>}
              {filas.map((f, i) => (
                <tr key={i}>
                  <td><Chip clase={TIPO[f.tipo][0]}>{TIPO[f.tipo][1]}</Chip></td>
                  <td>{f.empleado || f.nombre}<small className="bloque">{f.num_empleado ? `núm. ${f.num_empleado}` : ''}</small></td>
                  <td className="sin-corte">{f.inicio} a {f.fin}</td>
                  <td className="num">{f.tipo === 'sin_nomina' ? '—' : `${f.dobles} / ${f.triples}`}</td>
                  <td className="num">{f.tipo === 'sin_persona' ? '—' : `${f.reg_dobles} / ${f.reg_triples}`}</td>
                  <td className="num">{pesos(f.monto)}</td>
                  <td className="nota">{f.texto}</td>
                </tr>))}
            </tbody>
          </table>
        </div>
      </>)}
      <Checador eid={eid} alTerminar={recarga} />
    </section>
  )
}
