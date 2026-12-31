import { useEffect, useState } from 'react'
import { TIPOS, fechaCorta, get, horas, hoyISO, post, sumaDias } from '../api.js'
import { Aviso, Cargando, Chip } from '../comunes.jsx'

function Registros() {
  const [d, setD] = useState(null)
  const [aclarar, setAclarar] = useState(null)
  const [msj, setMsj] = useState('')
  const [err, setErr] = useState('')
  const carga = () => get('/api/t/registros').then(setD).catch(e => setErr(e.message))
  useEffect(() => { carga() }, [])
  async function envia(e) {
    e.preventDefault()
    try { await post('/api/t/aclaraciones', aclarar); setAclarar(null); setMsj('Tu aclaración se envió. Te responderán por aquí.'); carga() } catch (x) { setErr(x.message) }
  }
  if (!d) return err ? <Aviso tipo="error">{err}</Aviso> : <Cargando />
  const s = d.semanas[0]
  return (
    <>
      <Aviso tipo="ok">{msj}</Aviso>
      {s && <div className="tarjeta mini-semana"><span>Esta semana</span><b>{horas(s.total)}</b><small>de {s.limite} h ordinarias{s.extra ? ` · ${horas(s.extra)} extra` : ''}</small></div>}
      <ul className="dias-movil">
        {d.dias.length === 0 && <li className="vacio">Sin registros en las últimas dos semanas.</li>}
        {d.dias.map(x => (
          <li key={x.fecha}>
            <div><b>{fechaCorta(x.fecha)}</b><span>{x.marcajes.map(m => `${TIPOS[m.tipo].corto} ${m.hora}`).join(' · ') || x.incidencias.map(i => i.texto).join(', ')}</span>
              {x.pendiente && <Chip clase="mal">{x.pendiente}</Chip>}{x.en_curso && <Chip clase="ok">En curso</Chip>}</div>
            <div className="der"><b>{horas(x.trabajadas)}</b>
              {x.fecha >= d.limite_aclaracion && <button className="enlace" onClick={() => setAclarar({ fecha: x.fecha, mensaje: '' })}>Aclarar</button>}</div>
          </li>))}
      </ul>
      <button className="btn sec" onClick={() => setAclarar({ fecha: hoyISO(), mensaje: '' })}>Pedir una aclaración</button>
      {aclarar && (
        <form className="tarjeta forma" onSubmit={envia}>
          <h2>Pedir aclaración</h2>
          <p className="nota">Puedes pedirla dentro de los 15 días siguientes al registro.</p>
          <label className="campo"><span className="etiqueta">Día</span><input type="date" min={d.limite_aclaracion} max={hoyISO()} required value={aclarar.fecha} onChange={e => setAclarar({ ...aclarar, fecha: e.target.value })} /></label>
          <label className="campo"><span className="etiqueta">¿Qué pasó?</span><textarea rows={3} required minLength={5} value={aclarar.mensaje} onChange={e => setAclarar({ ...aclarar, mensaje: e.target.value })} placeholder="Ej.: Salí a las 18:00 pero no se registró." /></label>
          <Aviso tipo="error">{err}</Aviso>
          <div className="botones"><button className="btn">Enviar</button><button type="button" className="btn sec" onClick={() => setAclarar(null)}>Cancelar</button></div>
        </form>
      )}
      {d.aclaraciones.length > 0 && <div className="tarjeta"><h2>Mis aclaraciones</h2><ul className="lista">{d.aclaraciones.map(a => (
        <li key={a.id}><b>{fechaCorta(a.fecha)}</b> {a.mensaje} <Chip clase={a.estado === 'abierta' ? 'aviso' : 'ok'}>{a.estado === 'abierta' ? 'En revisión' : a.estado}</Chip>
          {a.respuesta && <small className="bloque">Respuesta: {a.respuesta}</small>}</li>))}</ul></div>}
      <a className="btn sec" href={`/api/t/registros.pdf?desde=${sumaDias(hoyISO(), -30)}&hasta=${hoyISO()}`} download>Descargar mis registros (PDF)</a>
    </>
  )
}

function ConPin({ titulo, texto, boton, ruta, alListo, children }) {
  const [pin, setPin] = useState('')
  const [err, setErr] = useState('')
  async function envia(e) {
    e.preventDefault()
    try { await post(ruta, { pin }); alListo() } catch (x) { setErr(x.message) }
  }
  return (
    <form className="tarjeta forma" onSubmit={envia}>
      <h2>{titulo}</h2>
      {texto && <p>{texto}</p>}
      {children}
      <label className="campo"><span className="etiqueta">Confirma con tu PIN</span><input type="password" inputMode="numeric" required minLength={4} maxLength={8} value={pin} onChange={e => setPin(e.target.value.replace(/\D/g, ''))} /></label>
      <Aviso tipo="error">{err}</Aviso>
      <button className="btn">{boton}</button>
    </form>
  )
}

function Convenio({ alListo }) {
  const [c, setC] = useState(null)
  useEffect(() => { get('/api/t/convenio').then(setC) }, [])
  if (!c) return <Cargando />
  return (
    <ConPin titulo="Convenio del registro de jornada" boton="Acepto el convenio" ruta="/api/t/convenio/aceptar" alListo={alListo}>
      <ol className="clausulas">{c.clausulas.map((x, i) => <li key={i}><b>{x.titulo}.</b> {x.texto}</li>)}</ol>
    </ConPin>
  )
}

function Teletrabajo({ siguiente }) {
  const [tipo, setTipo] = useState(siguiente)
  const [pin, setPin] = useState('')
  const [r, setR] = useState(null)
  const [err, setErr] = useState('')
  async function envia(e) {
    e.preventDefault()
    try { setR(await post('/api/t/checar', { tipo, pin, teletrabajo: true })); setErr('') } catch (x) { setErr(x.message) }
  }
  if (r) return <div className="resultado ok"><span className="icono-grande">✓</span><h2>{r.nombre_tipo} {r.hora}</h2><p>Teletrabajo · folio {r.folio}</p></div>
  return (
    <form className="tarjeta forma" onSubmit={envia}>
      <h2>Registrar en teletrabajo</h2>
      <p className="nota">Úsalo solo en tus días de trabajo a distancia. Queda en el mismo expediente que tus días presenciales.</p>
      <div className="opciones-tipo movil-tipos">{Object.entries(TIPOS).map(([k, v]) => <button type="button" key={k} className={`tipo ${tipo === k ? 'sugerido' : ''}`} onClick={() => setTipo(k)}>{v.texto}</button>)}</div>
      <label className="campo"><span className="etiqueta">PIN</span><input type="password" inputMode="numeric" required minLength={4} maxLength={8} value={pin} onChange={e => setPin(e.target.value.replace(/\D/g, ''))} /></label>
      <Aviso tipo="error">{err}</Aviso>
      <button className="btn">Registrar</button>
    </form>
  )
}

function CambioPin() {
  const [f, setF] = useState({ actual: '', nuevo: '' })
  const [m, setM] = useState({})
  async function envia(e) {
    e.preventDefault()
    try { await post('/api/t/pin', f); setM({ ok: 'PIN cambiado.' }); setF({ actual: '', nuevo: '' }) } catch (x) { setM({ error: x.message }) }
  }
  return (
    <form className="tarjeta forma" onSubmit={envia}>
      <h2>Cambiar mi PIN</h2>
      <label className="campo"><span className="etiqueta">PIN actual</span><input type="password" inputMode="numeric" required value={f.actual} onChange={e => setF({ ...f, actual: e.target.value.replace(/\D/g, '') })} /></label>
      <label className="campo"><span className="etiqueta">PIN nuevo (4 a 8 números)</span><input type="password" inputMode="numeric" required minLength={4} maxLength={8} value={f.nuevo} onChange={e => setF({ ...f, nuevo: e.target.value.replace(/\D/g, '') })} /></label>
      <Aviso tipo="ok">{m.ok}</Aviso><Aviso tipo="error">{m.error}</Aviso>
      <button className="btn">Cambiar PIN</button>
    </form>
  )
}

export default function MiJornada() {
  const [yo, setYo] = useState(undefined)
  const [pest, setPest] = useState('registros')
  const carga = () => get('/api/t/yo').then(setYo).catch(() => setYo(null))
  useEffect(() => { carga() }, [])
  if (yo === undefined) return <div className="movil"><Cargando /></div>
  if (!yo) return (
    <div className="movil"><div className="tarjeta"><h1>Vincula tu celular</h1>
      <p>Escanea el código QR de la pantalla de tu centro de trabajo con la cámara de tu celular y sigue los pasos.</p></div></div>
  )
  const pestanas = [['registros', 'Mis registros'], ...(yo.puede_teletrabajo ? [['teletrabajo', 'Teletrabajo']] : []), ['ajustes', 'PIN y documentos']]
  return (
    <div className="movil">
      <header className="movil-cabeza"><img src="/icono.svg" alt="" width="32" height="32" /><div><b>{yo.empleado.nombre}</b><small>{yo.empresa} · núm. {yo.empleado.numero}</small></div></header>
      {!yo.convenio_aceptado && <Convenio alListo={carga} />}
      {yo.convenio_aceptado && !yo.capacitacion && (
        <ConPin titulo="Confirma tu capacitación" boton="Confirmo" ruta="/api/t/capacitacion" alListo={carga}
                texto="Confirmo que me explicaron cómo registrar mi entrada y salida, cómo registrar incidencias y cómo consultar mis registros." />
      )}
      <div className="pestanas movil-pest" role="tablist">{pestanas.map(([k, v]) => <button key={k} role="tab" aria-selected={pest === k} className={pest === k ? 'activa' : ''} onClick={() => setPest(k)}>{v}</button>)}</div>
      {pest === 'registros' && <Registros />}
      {pest === 'teletrabajo' && <Teletrabajo siguiente={yo.siguiente} />}
      {pest === 'ajustes' && <>
        <CambioPin />
        <div className="tarjeta"><h2>Convenio</h2><p>{yo.convenio_aceptado ? `Lo aceptaste el ${fechaCorta(yo.convenio_aceptado)}.` : 'Pendiente de aceptar.'}</p></div>
      </>}
    </div>
  )
}
