import { useEffect, useState } from 'react'
import { TIPOS, get, post } from '../api.js'
import { Aviso, Cargando } from '../comunes.jsx'

function ubicacion() {
  return new Promise(res => {
    if (!navigator.geolocation) return res(null)
    navigator.geolocation.getCurrentPosition(p => res({ lat: p.coords.latitude, lon: p.coords.longitude, precision_m: p.coords.accuracy }),
      () => res(null), { enableHighAccuracy: true, timeout: 6000, maximumAge: 60000 })
  })
}

export default function Checar({ centro, ventana, firma }) {
  const [yo, setYo] = useState(undefined)
  const [f, setF] = useState({ numero: '', pin: '' })
  const [tipo, setTipo] = useState(null)
  const [error, setError] = useState('')
  const [listo, setListo] = useState(null)
  const [enviando, setEnviando] = useState(false)
  const [pos, setPos] = useState(null)

  const carga = () => get('/api/t/yo').then(d => { setYo(d); setTipo(d.siguiente) }).catch(() => setYo(null))
  useEffect(() => { carga(); ubicacion().then(setPos) }, [])

  async function vincula(e) {
    e.preventDefault(); setError(''); setEnviando(true)
    try { await post('/api/t/vincular', { centro_id: centro, numero: f.numero, pin: f.pin, nombre_dispositivo: navigator.userAgent.slice(0, 80) }); await carga() }
    catch (x) { setError(x.message) }
    setEnviando(false)
  }

  async function registra(e) {
    e.preventDefault(); setError(''); setEnviando(true)
    try {
      setListo(await post('/api/t/checar', { tipo, pin: f.pin, centro_id: centro, ventana: Number(ventana), firma, ...(pos || {}) }))
    } catch (x) { setError(x.message) }
    setEnviando(false)
  }

  if (yo === undefined) return <div className="movil"><Cargando /></div>
  return (
    <div className="movil">
      <header className="movil-cabeza"><img src="/icono.svg" alt="" width="32" height="32" /><b>{yo?.empresa || 'Jornada 40'}</b></header>
      {listo ? (
        <div className="resultado ok grande">
          <span className="icono-grande">✓</span>
          <h1>{listo.nombre_tipo} registrada</h1>
          <p className="hora-grande">{listo.hora}</p>
          <p>{listo.empleado} · folio {listo.folio}</p>
          <p className="nota">Comprobante: {listo.huella}</p>
          <a className="btn sec" href="#/mi">Ver mis registros</a>
        </div>
      ) : !yo ? (
        <form className="tarjeta forma" onSubmit={vincula}>
          <h1>Vincula tu celular</h1>
          <p>Solo la primera vez. Después solo escaneas el código y pones tu PIN.</p>
          <label className="campo"><span className="etiqueta">Número de empleado</span><input inputMode="numeric" required value={f.numero} onChange={e => setF({ ...f, numero: e.target.value })} /></label>
          <label className="campo"><span className="etiqueta">PIN</span><input type="password" inputMode="numeric" autoComplete="off" required minLength={4} maxLength={8} value={f.pin} onChange={e => setF({ ...f, pin: e.target.value.replace(/\D/g, '') })} /></label>
          <Aviso tipo="error">{error}</Aviso>
          <button className="btn grande" disabled={enviando}>Vincular</button>
          <p className="nota">Tu celular queda ligado a tu número; nadie más puede registrar por ti desde él.</p>
        </form>
      ) : (
        <form className="tarjeta forma" onSubmit={registra}>
          <h1>Hola, {yo.empleado.nombre.split(' ')[0]}</h1>
          <p className="sub">{yo.ultimo ? `Último registro: ${TIPOS[yo.ultimo.tipo].texto.toLowerCase()} a las ${yo.ultimo.hora}` : 'Hoy no tienes registros'}</p>
          <div className="opciones-tipo movil-tipos" role="radiogroup" aria-label="¿Qué registras?">
            {Object.entries(TIPOS).map(([k, v]) => (
              <button type="button" key={k} role="radio" aria-checked={tipo === k} className={`tipo ${tipo === k ? 'sugerido' : ''}`} onClick={() => setTipo(k)}>{v.texto}</button>))}
          </div>
          <label className="campo"><span className="etiqueta">Tu PIN</span>
            <input type="password" inputMode="numeric" autoComplete="off" required minLength={4} maxLength={8} value={f.pin} autoFocus onChange={e => setF({ ...f, pin: e.target.value.replace(/\D/g, '') })} /></label>
          <Aviso tipo="error">{error}</Aviso>
          <button className="btn grande" disabled={enviando || !tipo}>{enviando ? 'Registrando…' : `Registrar ${TIPOS[tipo]?.texto.toLowerCase() || ''}`}</button>
          <p className="nota">{pos ? 'Se guarda tu ubicación solo en este momento para confirmar que estás en el centro de trabajo.' : 'Sin ubicación: el registro se guarda igual.'}</p>
          <a className="enlace" href="#/mi">Mis registros, aclaraciones y PIN</a>
        </form>
      )}
    </div>
  )
}
