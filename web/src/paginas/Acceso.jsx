import { useState } from 'react'
import { post } from '../api.js'
import { Aviso, Campo } from '../comunes.jsx'

export default function Acceso({ estado, alEntrar }) {
  const [modo, setModo] = useState(estado.configurado ? 'entrar' : 'registro')
  const [f, setF] = useState({ correo: '', contrasena: '', nombre: '', cuenta: '', tipo: 'empresa',
    empresa: { nombre: '', rfc: '', registro_patronal: '', domicilio: '', trabajadores_declarados: '' } })
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)
  const cambia = (k, v) => setF(x => ({ ...x, [k]: v }))
  const cambiaE = (k, v) => setF(x => ({ ...x, empresa: { ...x.empresa, [k]: v } }))

  async function envia(e) {
    e.preventDefault()
    setError(''); setEnviando(true)
    try {
      if (modo === 'entrar') await post('/api/sesion', { correo: f.correo, contrasena: f.contrasena })
      else await post('/api/registro', { ...f, cuenta: f.cuenta || f.empresa.nombre,
        empresa: { ...f.empresa, trabajadores_declarados: Number(f.empresa.trabajadores_declarados) || 0 } })
      await alEntrar()
    } catch (err) { setError(err.message) }
    setEnviando(false)
  }

  return (
    <div className="acceso">
      <section className="acceso-lado">
        <img src="/icono.svg" alt="" width="56" height="56" />
        <h1>Jornada 40</h1>
        <p>El registro electrónico de la jornada laboral, hecho a la medida de la reforma de las 40 horas y de las reglas de la STPS.</p>
        <ul>
          <li>Tus trabajadores registran con su celular o en una pantalla, sin huella ni reconocimiento facial.</li>
          <li>Ningún registro se borra: cada corrección queda con su motivo y autor.</li>
          <li>Horas extra al doble y al triple calculadas con los límites de cada año.</li>
          <li>Reportes en JSON, CSV y PDF listos para la autoridad.</li>
        </ul>
      </section>
      <section className="acceso-forma">
        <form onSubmit={envia} className="tarjeta forma">
          {modo === 'entrar' ? (
            <>
              <h2>Entrar</h2>
              <Campo etiqueta="Correo"><input type="email" autoComplete="username" required value={f.correo} onChange={e => cambia('correo', e.target.value)} /></Campo>
              <Campo etiqueta="Contraseña"><input type="password" autoComplete="current-password" required value={f.contrasena} onChange={e => cambia('contrasena', e.target.value)} /></Campo>
            </>
          ) : (
            <>
              <h2>{estado.configurado ? 'Crear una cuenta' : 'Configura tu sistema'}</h2>
              <fieldset className="opciones">
                <legend>¿Quién lo va a usar?</legend>
                <label className={f.tipo === 'empresa' ? 'sel' : ''}><input type="radio" name="tipo" checked={f.tipo === 'empresa'} onChange={() => cambia('tipo', 'empresa')} />
                  <strong>Mi empresa</strong><small>Un patrón con uno o varios centros de trabajo</small></label>
                <label className={f.tipo === 'despacho' ? 'sel' : ''}><input type="radio" name="tipo" checked={f.tipo === 'despacho'} onChange={() => cambia('tipo', 'despacho')} />
                  <strong>Despacho contable</strong><small>Llevo el registro de varias empresas clientes</small></label>
              </fieldset>
              {f.tipo === 'despacho' && <Campo etiqueta="Nombre del despacho"><input required value={f.cuenta} onChange={e => cambia('cuenta', e.target.value)} /></Campo>}
              <div className="rejilla2">
                <Campo etiqueta={f.tipo === 'despacho' ? 'Primera empresa cliente (razón social)' : 'Razón social de la empresa'} ancho={2}>
                  <input required value={f.empresa.nombre} onChange={e => cambiaE('nombre', e.target.value)} /></Campo>
                <Campo etiqueta="RFC"><input value={f.empresa.rfc} onChange={e => cambiaE('rfc', e.target.value.toUpperCase())} maxLength={13} /></Campo>
                <Campo etiqueta="Registro patronal IMSS"><input value={f.empresa.registro_patronal} onChange={e => cambiaE('registro_patronal', e.target.value.toUpperCase())} maxLength={20} /></Campo>
                <Campo etiqueta="Número de trabajadores" ayuda="Define desde cuándo es obligatorio el registro."><input type="number" min="0" value={f.empresa.trabajadores_declarados} onChange={e => cambiaE('trabajadores_declarados', e.target.value)} /></Campo>
              </div>
              <hr />
              <Campo etiqueta="Tu nombre"><input required autoComplete="name" value={f.nombre} onChange={e => cambia('nombre', e.target.value)} /></Campo>
              <Campo etiqueta="Correo"><input type="email" required autoComplete="email" value={f.correo} onChange={e => cambia('correo', e.target.value)} /></Campo>
              <Campo etiqueta="Contraseña" ayuda="Mínimo 10 caracteres."><input type="password" minLength={10} required autoComplete="new-password" value={f.contrasena} onChange={e => cambia('contrasena', e.target.value)} /></Campo>
            </>
          )}
          <Aviso tipo="error">{error}</Aviso>
          <button className="btn grande" disabled={enviando}>{enviando ? 'Un momento…' : modo === 'entrar' ? 'Entrar' : 'Crear y entrar'}</button>
          {estado.registro_abierto && estado.configurado && (
            <button type="button" className="enlace" onClick={() => setModo(modo === 'entrar' ? 'registro' : 'entrar')}>
              {modo === 'entrar' ? 'Crear una cuenta nueva' : 'Ya tengo cuenta'}</button>
          )}
        </form>
      </section>
    </div>
  )
}
