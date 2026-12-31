import { useCallback, useEffect, useRef, useState } from 'react'
import { TIPOS, get, post } from '../api.js'
import { Teclado } from '../comunes.jsx'

const COLA = 'j40-cola-sin-conexion'
const leeCola = () => { try { return JSON.parse(localStorage.getItem(COLA) || '[]') } catch { return [] } }
const guardaCola = c => { try { localStorage.setItem(COLA, JSON.stringify(c)) } catch { /* sin almacenamiento */ } }

function isoLocal(d = new Date()) {
  const off = -d.getTimezoneOffset()
  const s = off >= 0 ? '+' : '-'
  const p = n => String(Math.floor(Math.abs(n))).padStart(2, '0')
  return new Date(d.getTime() + off * 60000).toISOString().slice(0, 19) + `${s}${p(off / 60)}:${p(off % 60)}`
}

function Reloj() {
  const [t, setT] = useState(new Date())
  useEffect(() => { const i = setInterval(() => setT(new Date()), 1000); return () => clearInterval(i) }, [])
  return (
    <div className="reloj">
      <span className="hora">{t.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' })}</span>
      <span className="fecha">{t.toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long' })}</span>
    </div>
  )
}

export default function Kiosco({ token }) {
  const [info, setInfo] = useState(null)
  const [error, setError] = useState('')
  const [enLinea, setEnLinea] = useState(true)
  const [paso, setPaso] = useState(null)        // null | numero | pin | tipo | listo
  const [numero, setNumero] = useState('')
  const [pin, setPin] = useState('')
  const [quien, setQuien] = useState(null)
  const [resultado, setResultado] = useState(null)
  const [cola, setCola] = useState(leeCola)
  const [rechazados, setRechazados] = useState([])
  const reinicio = useRef(null)

  const actualiza = useCallback(async () => {
    try { setInfo(await get(`/api/kiosco/${token}`)); setEnLinea(true); setError('') }
    catch (e) { if (e.estado === 0) setEnLinea(false); else setError(e.message) }
  }, [token])

  useEffect(() => { actualiza(); const i = setInterval(actualiza, 5000); return () => clearInterval(i) }, [actualiza])

  // envía lo que se guardó sin conexión en cuanto vuelve la red
  useEffect(() => {
    if (!enLinea || !cola.length) return
    let vivo = true
    ;(async () => {
      const pendientes = [...cola]
      const malos = []
      for (const r of pendientes) {
        try { await post(`/api/kiosco/${token}/checar`, r) }
        catch (e) { if (e.estado === 0) return; malos.push(`Núm. ${r.numero} (${TIPOS[r.tipo].corto} ${r.ocurrido.slice(11, 16)}): ${e.message}`) }
        if (!vivo) return
        const resto = leeCola().filter(x => x.local_id !== r.local_id)
        guardaCola(resto); setCola(resto)
      }
      if (malos.length) setRechazados(x => [...x, ...malos])
    })()
    return () => { vivo = false }
  }, [enLinea, cola.length, token]) // eslint-disable-line

  const termina = useCallback((ms = 5000) => {
    clearTimeout(reinicio.current)
    reinicio.current = setTimeout(() => { setPaso(null); setNumero(''); setPin(''); setQuien(null); setResultado(null) }, ms)
  }, [])
  useEffect(() => { if (paso && paso !== 'listo') termina(45000) }, [paso, termina])

  async function identifica() {
    try {
      setQuien(await post(`/api/kiosco/${token}/identificar`, { numero, pin }))
      setPaso('tipo')
    } catch (e) {
      if (e.estado === 0) { setEnLinea(false); setQuien({ sinConexion: true }); setPaso('tipo'); return }
      setResultado({ error: e.message }); setPaso('listo'); termina(4000)
    }
  }

  async function registra(tipo) {
    if (quien?.sinConexion) {
      const r = { numero, pin, tipo, ocurrido: isoLocal(), local_id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}` }
      const c = [...leeCola(), r]
      guardaCola(c); setCola(c)
      setResultado({ ok: true, sinConexion: true, tipo, hora: r.ocurrido.slice(11, 16) })
    } else {
      try { setResultado(await post(`/api/kiosco/${token}/checar`, { numero, pin, tipo })) }
      catch (e) { setResultado({ error: e.message }) }
    }
    setPaso('listo'); termina(resultado?.error ? 4000 : 5000)
  }

  if (error) return <div className="kiosco"><div className="kiosco-error"><h1>Pantalla no válida</h1><p>{error}</p></div></div>
  return (
    <div className="kiosco">
      <header className="kiosco-cabeza">
        <div><img src="/icono.svg" alt="" width="40" height="40" /><div><b>{info?.empresa || 'Jornada 40'}</b><span>{info?.centro}</span></div></div>
        <span className={`conexion ${enLinea ? 'si' : 'no'}`}>{enLinea ? 'En línea' : 'Sin conexión: los registros se guardan aquí'}</span>
      </header>
      <main className="kiosco-cuerpo">
        <section className="kiosco-qr">
          <Reloj />
          {enLinea && info ? (
            <>
              <img key={info.ventana} src={`/api/kiosco/${token}/qr.svg?v=${info.ventana}`} alt="Código QR para registrar tu entrada o salida con tu celular" width="320" height="320" />
              <div className="cuenta"><i style={{ animationDuration: `${info.segundos}s` }} key={info.ventana} /></div>
              <p>Escanéalo con la cámara de tu celular</p>
            </>
          ) : <div className="qr-apagado"><p>Sin internet no se puede usar el celular.<br />Registra con tu número aquí abajo.</p></div>}
          <button className="btn-kiosco" onClick={() => { setPaso('numero'); setResultado(null) }}>Registrar con mi número y PIN</button>
          {cola.length > 0 && <p className="pendientes">{cola.length} registro{cola.length > 1 ? 's' : ''} guardado{cola.length > 1 ? 's' : ''} sin conexión, por enviar</p>}
          {rechazados.length > 0 && <div className="rechazados"><b>Registros guardados sin conexión que el sistema rechazó:</b><ul>{rechazados.map((r, i) => <li key={i}>{r}</li>)}</ul>
            <button className="enlace claro" onClick={() => setRechazados([])}>Entendido</button></div>}
        </section>
      </main>
      {paso && (
        <div className="kiosco-modal" role="dialog" aria-modal="true">
          <div className="kiosco-caja">
            {paso === 'numero' && <><h2>Tu número de empleado</h2><div className="display">{numero || '—'}</div>
              <Teclado valor={numero} cambia={setNumero} largo={10} alListo={numero ? () => setPaso('pin') : null} /></>}
            {paso === 'pin' && <><h2>Tu PIN</h2><div className="display">{'•'.repeat(pin.length) || '—'}</div>
              <Teclado valor={pin} cambia={setPin} alListo={pin.length >= 4 ? identifica : null} /></>}
            {paso === 'tipo' && <>
              <h2>{quien?.nombre ? `Hola, ${quien.nombre.split(' ')[0]}` : 'Sin conexión'}</h2>
              <p className="ayuda">{quien?.nombre ? (quien.ultimo ? `Tu último registro: ${TIPOS[quien.ultimo.tipo].texto.toLowerCase()} a las ${quien.ultimo.hora}` : 'Hoy no tienes registros') : 'Elige qué quieres registrar; se enviará cuando vuelva la conexión.'}</p>
              <div className="opciones-tipo">{Object.entries(TIPOS).map(([k, v]) => (
                <button key={k} className={`tipo ${quien?.siguiente === k ? 'sugerido' : ''}`} onClick={() => registra(k)}>{v.texto}</button>))}</div></>}
            {paso === 'listo' && resultado && (resultado.error
              ? <div className="resultado mal"><span className="icono-grande">!</span><h2>{resultado.error}</h2></div>
              : <div className="resultado ok"><span className="icono-grande">✓</span><h2>{TIPOS[resultado.tipo]?.texto} {resultado.hora}</h2>
                  <p>{resultado.sinConexion ? 'Guardado en esta pantalla. Se enviará al sistema al volver la conexión.' : `${resultado.empleado} · folio ${resultado.folio}`}</p></div>)}
            {paso !== 'listo' && <button className="enlace claro" onClick={() => { setPaso(null); setNumero(''); setPin('') }}>Cancelar</button>}
          </div>
        </div>
      )}
    </div>
  )
}
