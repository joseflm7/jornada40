import { useState } from 'react'
import { fechaCorta, get, post } from '../api.js'
import { Aviso, Campo, Cargando, Chip, Modal, usaDatos } from '../comunes.jsx'

function dias(iso) { return Math.floor((Date.now() - new Date(iso).getTime()) / 86400000) }

export default function Aclaraciones({ eid, recargarYo }) {
  const [estado, setEstado] = useState('abierta')
  const [lista, error, recarga] = usaDatos(() => get(`/api/e/${eid}/aclaraciones?estado=${estado}`), [eid, estado])
  const [resp, setResp] = useState(null)
  const [texto, setTexto] = useState('')
  const [err, setErr] = useState('')
  async function responde(e, decision) {
    e.preventDefault()
    try {
      await post(`/api/e/${eid}/aclaraciones/${resp.id}/resolver`, { estado: decision, respuesta: texto })
      setResp(null); setTexto(''); recarga(); recargarYo()
    } catch (x) { setErr(x.message) }
  }
  return (
    <section>
      <div className="titulo-pagina"><div><h1>Aclaraciones</h1>
        <p className="sub">Las personas pueden pedir corregir un registro dentro de los 15 días siguientes (Disposición Sexta). Respóndelas pronto.</p></div></div>
      <div className="pestanas" role="tablist">
        {[['abierta', 'Por responder'], ['resuelta', 'Resueltas'], ['rechazada', 'Rechazadas'], ['todas', 'Todas']].map(([k, v]) => (
          <button key={k} role="tab" aria-selected={estado === k} className={estado === k ? 'activa' : ''} onClick={() => setEstado(k)}>{v}</button>))}
      </div>
      {error && <Aviso tipo="error">{error}</Aviso>}
      {!lista ? <Cargando /> : lista.length === 0 ? <div className="tarjeta vacio-grande"><p>No hay aclaraciones aquí.</p></div> : (
        <div className="lista-tarjetas">{lista.map(a => (
          <article key={a.id} className="tarjeta aclaracion">
            <div className="titulo-pagina">
              <div><h3>{a.nombre} <small>· núm. {a.numero}</small></h3><p className="sub">Sobre el {fechaCorta(a.fecha)} · pedida hace {dias(a.creada)} días</p></div>
              <Chip clase={a.estado === 'abierta' ? (dias(a.creada) > 10 ? 'mal' : 'aviso') : a.estado === 'resuelta' ? 'ok' : 'gris'}>{a.estado === 'abierta' ? 'Por responder' : a.estado}</Chip>
            </div>
            <p className="cita">“{a.mensaje}”</p>
            {a.respuesta && <p><b>Respuesta de {a.resuelta_por}:</b> {a.respuesta}</p>}
            {a.estado === 'abierta' && <div className="botones">
              <a className="btn sec" href={`#/tarjeta?id=${a.empleado_id}&hasta=${a.fecha}`}>Ver sus registros</a>
              <button className="btn" onClick={() => { setResp(a); setErr('') }}>Responder</button></div>}
          </article>))}
        </div>
      )}
      {resp && (
        <Modal titulo={`Responder a ${resp.nombre}`} alCerrar={() => setResp(null)}>
          <form className="forma" onSubmit={e => responde(e, 'resuelta')}>
            <p className="cita">“{resp.mensaje}”</p>
            <p className="nota">Si hay que corregir, primero agrega el registro en su tarjeta y luego responde aquí. La respuesta queda en el historial.</p>
            <Campo etiqueta="Respuesta"><textarea rows={3} required minLength={3} value={texto} onChange={e => setTexto(e.target.value)} /></Campo>
            <Aviso tipo="error">{err}</Aviso>
            <div className="botones"><button className="btn">Marcar como resuelta</button>
              <button type="button" className="btn sec" onClick={e => texto.length >= 3 ? responde(e, 'rechazada') : setErr('Escribe el motivo del rechazo.')}>Rechazar</button></div>
          </form>
        </Modal>
      )}
    </section>
  )
}
