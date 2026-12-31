import { useEffect, useState } from 'react'

export function Aviso({ tipo = 'info', children }) {
  if (!children) return null
  return <div className={`aviso aviso-${tipo}`} role={tipo === 'error' ? 'alert' : 'status'}>{children}</div>
}

export function Cargando({ texto = 'Cargando…' }) {
  return <p className="cargando" role="status"><span className="giro" aria-hidden="true" />{texto}</p>
}

export function Chip({ clase = 'gris', children }) {
  return <span className={`chip chip-${clase}`}>{children}</span>
}

export function Modal({ titulo, alCerrar, children, ancho }) {
  useEffect(() => {
    const k = e => { if (e.key === 'Escape') alCerrar() }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [alCerrar])
  return (
    <div className="fondo-modal" onMouseDown={e => { if (e.target === e.currentTarget) alCerrar() }}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={titulo} style={ancho ? { maxWidth: ancho } : null}>
        <div className="modal-cabeza"><h2>{titulo}</h2><button className="btn-icono" onClick={alCerrar} aria-label="Cerrar">×</button></div>
        {children}
      </div>
    </div>
  )
}

export function usaDatos(cargar, deps) {
  const [datos, setDatos] = useState(null)
  const [error, setError] = useState('')
  const [n, setN] = useState(0)
  useEffect(() => {
    let vivo = true
    setError('')
    cargar().then(d => { if (vivo) setDatos(d) }).catch(e => { if (vivo) setError(e.message) })
    return () => { vivo = false }
  }, [...deps, n]) // eslint-disable-line
  return [datos, error, () => setN(x => x + 1), setDatos]
}

export function Campo({ etiqueta, ayuda, children, ancho }) {
  return (
    <label className="campo" style={ancho ? { gridColumn: `span ${ancho}` } : null}>
      <span className="etiqueta">{etiqueta}</span>
      {children}
      {ayuda && <small>{ayuda}</small>}
    </label>
  )
}

export function Teclado({ valor, cambia, largo = 8, alListo }) {
  const tecla = t => {
    if (t === '⌫') cambia(valor.slice(0, -1))
    else if (t === 'OK') alListo?.()
    else if (valor.length < largo) cambia(valor + t)
  }
  return (
    <div className="teclado">
      {['1', '2', '3', '4', '5', '6', '7', '8', '9', '⌫', '0', 'OK'].map(t => (
        <button key={t} type="button" className={t === 'OK' ? 'tecla ok' : 'tecla'} onClick={() => tecla(t)}
                aria-label={t === '⌫' ? 'Borrar' : t === 'OK' ? 'Aceptar' : t} disabled={t === 'OK' && !alListo}>{t}</button>
      ))}
    </div>
  )
}

export function Descarga({ href, children, clase = 'btn sec' }) {
  return <a className={clase} href={href} download>{children}</a>
}
