import { useState } from 'react'
import { INCIDENCIAS, TIPOS, fechaCorta, get, horas, hoyISO, pesos, post, sumaDias } from '../api.js'
import { Aviso, Campo, Cargando, Chip, Descarga, Modal, usaDatos } from '../comunes.jsx'

const ORIGEN = { celular: 'Celular', kiosco: 'Pantalla', alternativo: 'Sin conexión', correccion: 'Corrección', web: 'Panel', sistema: 'Sistema' }
const ACTOS = { ...Object.fromEntries(Object.entries(TIPOS).map(([k, v]) => [k, v.texto])), anulacion: 'Anulación', incidencia: 'Incidencia',
  aclaracion: 'Aclaración pedida', respuesta_aclaracion: 'Respuesta a aclaración', acepta_convenio: 'Aceptó el convenio',
  capacitacion: 'Confirmó capacitación', alta_empleado: 'Alta', cambio_empleado: 'Cambio de datos', baja_empleado: 'Baja',
  vincula_celular: 'Vinculó su celular', libera_celular: 'Celular liberado' }

function Correccion({ eid, emp, alCerrar, alGuardar, inicial }) {
  const [f, setF] = useState({ tipo: 'salida', fecha: hoyISO(), hora: '18:00', motivo: '', ...inicial })
  const [error, setError] = useState('')
  async function guarda(e) {
    e.preventDefault()
    try {
      await post(`/api/e/${eid}/empleados/${emp.id}/correcciones`, { tipo: f.tipo, ocurrido: `${f.fecha}T${f.hora}:00`, motivo: f.motivo })
      alGuardar('Se agregó el registro. El original no se modifica: la corrección queda con su motivo.')
    } catch (err) { setError(err.message) }
  }
  return (
    <Modal titulo="Agregar un registro que faltó" alCerrar={alCerrar}>
      <form onSubmit={guarda} className="forma">
        <div className="rejilla3">
          <Campo etiqueta="Tipo"><select value={f.tipo} onChange={e => setF({ ...f, tipo: e.target.value })}>{Object.entries(TIPOS).map(([k, v]) => <option key={k} value={k}>{v.texto}</option>)}</select></Campo>
          <Campo etiqueta="Fecha"><input type="date" required value={f.fecha} max={hoyISO()} onChange={e => setF({ ...f, fecha: e.target.value })} /></Campo>
          <Campo etiqueta="Hora"><input type="time" required value={f.hora} onChange={e => setF({ ...f, hora: e.target.value })} /></Campo>
        </div>
        <Campo etiqueta="Motivo" ayuda="Queda guardado junto con tu nombre y la fecha de la corrección."><textarea required minLength={5} rows={3} value={f.motivo} onChange={e => setF({ ...f, motivo: e.target.value })} /></Campo>
        <Aviso tipo="error">{error}</Aviso>
        <div className="botones"><button className="btn">Agregar registro</button><button type="button" className="btn sec" onClick={alCerrar}>Cancelar</button></div>
      </form>
    </Modal>
  )
}

function NuevaIncidencia({ eid, emp, alCerrar, alGuardar }) {
  const [f, setF] = useState({ clase: 'vacaciones', desde: hoyISO(), hasta: hoyISO(), nota: '' })
  const [error, setError] = useState('')
  async function guarda(e) {
    e.preventDefault()
    try { await post(`/api/e/${eid}/empleados/${emp.id}/incidencias`, f); alGuardar('Incidencia registrada.') } catch (err) { setError(err.message) }
  }
  return (
    <Modal titulo="Registrar incidencia" alCerrar={alCerrar}>
      <form onSubmit={guarda} className="forma">
        <Campo etiqueta="Tipo"><select value={f.clase} onChange={e => setF({ ...f, clase: e.target.value })}>{Object.entries(INCIDENCIAS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Campo>
        <div className="rejilla2">
          <Campo etiqueta="Desde"><input type="date" required value={f.desde} onChange={e => setF({ ...f, desde: e.target.value, hasta: e.target.value > f.hasta ? e.target.value : f.hasta })} /></Campo>
          <Campo etiqueta="Hasta"><input type="date" required value={f.hasta} min={f.desde} onChange={e => setF({ ...f, hasta: e.target.value })} /></Campo>
        </div>
        <Campo etiqueta="Nota (opcional)"><input value={f.nota} onChange={e => setF({ ...f, nota: e.target.value })} /></Campo>
        <Aviso tipo="error">{error}</Aviso>
        <div className="botones"><button className="btn">Guardar</button><button type="button" className="btn sec" onClick={alCerrar}>Cancelar</button></div>
      </form>
    </Modal>
  )
}

function Anular({ eid, acto, alCerrar, alGuardar }) {
  const [motivo, setMotivo] = useState('')
  const [error, setError] = useState('')
  async function guarda(e) {
    e.preventDefault()
    try { await post(`/api/e/${eid}/registros/${acto.id}/anular`, { motivo }); alGuardar('Registro anulado. Sigue visible en el historial con la anulación.') } catch (err) { setError(err.message) }
  }
  return (
    <Modal titulo={`Anular: ${ACTOS[acto.tipo] || acto.tipo} del ${fechaCorta(acto.ocurrido)}`} alCerrar={alCerrar}>
      <form onSubmit={guarda} className="forma">
        <p>Anular no borra el registro: se agrega un acto nuevo que lo deja sin efecto, con tu nombre y el motivo.</p>
        <Campo etiqueta="Motivo"><textarea required minLength={5} rows={3} value={motivo} onChange={e => setMotivo(e.target.value)} /></Campo>
        <Aviso tipo="error">{error}</Aviso>
        <div className="botones"><button className="btn peligro">Anular registro</button><button type="button" className="btn sec" onClick={alCerrar}>Cancelar</button></div>
      </form>
    </Modal>
  )
}

export default function Tarjeta({ eid, params }) {
  const [hasta, setHasta] = useState(params.hasta || hoyISO())
  const desde = sumaDias(hasta, -13)
  const [t, error, recarga] = usaDatos(() => get(`/api/e/${eid}/empleados/${params.id}/tarjeta?desde=${desde}&hasta=${hasta}`), [eid, params.id, hasta])
  const [modal, setModal] = useState(null)
  const [msj, setMsj] = useState('')
  const [verLibro, setVerLibro] = useState(false)
  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!t) return <Cargando />
  const e = t.empleado
  const listo = m => { setModal(null); setMsj(m); recarga() }
  const marcajes = t.actos.filter(a => TIPOS[a.tipo] || a.tipo === 'incidencia')
  return (
    <section>
      <a href="#/personas" className="enlace">← Personas</a>
      <div className="titulo-pagina">
        <div><h1>{e.nombre}</h1><p className="sub">Núm. {e.numero} · {e.puesto || 'Sin puesto'} · CURP {e.curp || 'pendiente'}</p></div>
        <div className="botones">
          <button className="btn sec" onClick={() => setModal({ tipo: 'correccion' })}>Agregar registro</button>
          <button className="btn sec" onClick={() => setModal({ tipo: 'incidencia' })}>Incidencia</button>
          <Descarga href={`/api/e/${eid}/exportar/pdf?desde=${desde}&hasta=${hasta}&empleado=${e.id}`}>PDF</Descarga>
        </div>
      </div>
      <Aviso tipo="ok">{msj}</Aviso>
      <div className="periodo">
        <button className="btn sec chico" onClick={() => setHasta(sumaDias(hasta, -14))} aria-label="Dos semanas antes">‹</button>
        <span>{fechaCorta(desde)} – {fechaCorta(hasta)}</span>
        <button className="btn sec chico" onClick={() => setHasta(sumaDias(hasta, 14))} disabled={hasta >= hoyISO()} aria-label="Dos semanas después">›</button>
      </div>
      <div className="semanas">
        {t.semanas.map(s => (
          <div key={s.inicio} className={`tarjeta semana ${s.alertas.some(a => a.startsWith('Rebasa')) ? 'semana-mal' : ''}`}>
            <h3>Semana del {fechaCorta(s.inicio)}</h3>
            <div className="mini">
              <span><b>{horas(s.total)}</b>trabajadas</span><span><b>{horas(s.ordinarias)}</b>ordinarias (límite {s.limite} h)</span>
              <span><b>{horas(s.dobles)}</b>extra al doble</span><span><b className={s.triples ? 'rojo' : ''}>{horas(s.triples)}</b>extra al triple</span>
              {s.pago_extra_estimado != null && <span><b>{pesos(s.pago_extra_estimado)}</b>pago extra estimado</span>}
            </div>
            {s.alertas.length > 0 && <ul className="lista-alertas">{s.alertas.map((a, i) => <li key={i}>{a}</li>)}</ul>}
          </div>
        ))}
      </div>
      <div className="tarjeta sin-relleno">
        <table className="tabla">
          <thead><tr><th>Día</th><th>Registros</th><th className="num">Descanso</th><th className="num">Trabajadas</th><th>Notas</th></tr></thead>
          <tbody>
            {t.dias.length === 0 && <tr><td colSpan="5" className="vacio">Sin registros en este periodo.</td></tr>}
            {[...t.dias].reverse().map(d => (
              <tr key={d.fecha}>
                <td><b>{fechaCorta(d.fecha)}</b></td>
                <td><div className="marcajes">{d.marcajes.map(m => (
                  <span key={m.id} className={`marcaje m-${m.tipo}`} title={`${TIPOS[m.tipo].texto} · ${ORIGEN[m.origen] || m.origen}${m.motivo ? ' · ' + m.motivo : ''}`}>
                    {m.hora} <small>{TIPOS[m.tipo].corto}</small>{m.origen !== 'celular' && m.origen !== 'kiosco' && <i>{ORIGEN[m.origen]}</i>}
                  </span>))}
                  {d.incidencias.map(i => <Chip key={i.id} clase="info">{i.texto}</Chip>)}
                </div></td>
                <td className="num">{d.descanso ? horas(d.descanso) : '—'}</td>
                <td className="num"><b>{horas(d.trabajadas)}</b>{d.extra_dia > 0 && <small className="bloque rojo">+{horas(d.extra_dia)} extra</small>}</td>
                <td>{d.en_curso && <Chip clase="ok">En curso</Chip>}{d.pendiente && <Chip clase="mal">{d.pendiente}</Chip>} {d.fuera_de_zona && <Chip clase="aviso">Fuera de la zona</Chip>}
                  {d.pendiente && <button className="enlace" onClick={() => setModal({ tipo: 'correccion', inicial: { fecha: d.fecha, tipo: 'salida' } })}>Agregar</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {t.aclaraciones.length > 0 && (
        <div className="tarjeta">
          <h2>Aclaraciones de {e.nombre.split(' ')[0]}</h2>
          <ul className="lista">{t.aclaraciones.map(a => <li key={a.id}><b>{fechaCorta(a.fecha)}:</b> {a.mensaje} <Chip clase={a.estado === 'abierta' ? 'aviso' : 'ok'}>{a.estado}</Chip>{a.respuesta && <small className="bloque">Respuesta: {a.respuesta}</small>}</li>)}</ul>
        </div>
      )}
      <div className="tarjeta">
        <div className="titulo-pagina"><h2>Historial inalterable</h2><button className="btn sec chico" onClick={() => setVerLibro(!verLibro)}>{verLibro ? 'Ocultar' : 'Ver todo'}</button></div>
        <p className="nota">Cada acto guarda la huella del anterior. Las correcciones y anulaciones se agregan; nada se borra.</p>
        {verLibro && (
          <table className="tabla compacta">
            <thead><tr><th>Folio</th><th>Acto</th><th>Fecha y hora</th><th>Origen</th><th>Detalle</th><th>Huella</th><th></th></tr></thead>
            <tbody>{[...t.actos].reverse().map(a => (
              <tr key={a.id} className={a.anulado_por ? 'tachado' : ''}>
                <td className="mono">{a.seq}</td><td>{ACTOS[a.tipo] || a.tipo}</td>
                <td>{a.ocurrido.replace('T', ' ').slice(0, 16)}</td><td>{ORIGEN[a.origen] || a.origen}</td>
                <td><small>{a.datos.motivo || a.datos.respuesta || a.datos.mensaje || (a.datos.clase && INCIDENCIAS[a.datos.clase]) || (a.datos.anula_seq && `Anula el folio ${a.datos.anula_seq}`) || a.datos.centro || ''}
                  {a.anulado_por && ` · anulado por el folio ${a.anulado_por}`}</small></td>
                <td className="mono"><small>{a.hash.slice(0, 10)}</small></td>
                <td>{(TIPOS[a.tipo] || a.tipo === 'incidencia') && !a.anulado_por && <button className="enlace" onClick={() => setModal({ tipo: 'anular', acto: a })}>Anular</button>}</td>
              </tr>))}</tbody>
          </table>
        )}
        {!verLibro && <p className="nota">{marcajes.length} registros en el periodo.</p>}
      </div>
      {modal?.tipo === 'correccion' && <Correccion eid={eid} emp={e} inicial={modal.inicial} alCerrar={() => setModal(null)} alGuardar={listo} />}
      {modal?.tipo === 'incidencia' && <NuevaIncidencia eid={eid} emp={e} alCerrar={() => setModal(null)} alGuardar={listo} />}
      {modal?.tipo === 'anular' && <Anular eid={eid} acto={modal.acto} alCerrar={() => setModal(null)} alGuardar={listo} />}
    </section>
  )
}
