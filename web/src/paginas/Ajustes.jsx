import { useState } from 'react'
import { get, patch, post } from '../api.js'
import { Aviso, Campo, Cargando, Chip, Modal, usaDatos } from '../comunes.jsx'

const DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']

function DatosEmpresa({ eid, alGuardar, admin }) {
  const [e, error] = usaDatos(() => get(`/api/e/${eid}`), [eid])
  const [f, setF] = useState(null)
  const [msj, setMsj] = useState({})
  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!e) return <Cargando />
  const v = f || e
  const c = (k, x) => setF({ ...v, [k]: x })
  async function guarda(ev) {
    ev.preventDefault()
    try {
      await patch(`/api/e/${eid}`, { nombre: v.nombre, rfc: v.rfc, registro_patronal: v.registro_patronal, domicilio: v.domicilio,
        trabajadores_declarados: Number(v.trabajadores_declarados) || 0, inicio_semana: Number(v.inicio_semana), zona: v.zona })
      setMsj({ ok: 'Datos guardados.' }); alGuardar()
    } catch (x) { setMsj({ error: x.message }) }
  }
  return (
    <form className="tarjeta forma" onSubmit={guarda}>
      <h2>Datos de la empleadora</h2>
      <p className="nota">Aparecen en cada registro y en los archivos para la autoridad (Disposición Cuarta, fr. II).</p>
      <div className="rejilla2">
        <Campo etiqueta="Nombre o razón social" ancho={2}><input required value={v.nombre} onChange={x => c('nombre', x.target.value)} disabled={!admin} /></Campo>
        <Campo etiqueta="RFC"><input value={v.rfc} maxLength={13} onChange={x => c('rfc', x.target.value.toUpperCase())} disabled={!admin} /></Campo>
        <Campo etiqueta="Registro patronal IMSS"><input value={v.registro_patronal} maxLength={20} onChange={x => c('registro_patronal', x.target.value.toUpperCase())} disabled={!admin} /></Campo>
        <Campo etiqueta="Domicilio" ancho={2}><input value={v.domicilio} onChange={x => c('domicilio', x.target.value)} disabled={!admin} /></Campo>
        <Campo etiqueta="Número de trabajadores" ayuda="Incluye a los exentos; define tu fecha de obligación."><input type="number" min="0" value={v.trabajadores_declarados} onChange={x => c('trabajadores_declarados', x.target.value)} disabled={!admin} /></Campo>
        <Campo etiqueta="La semana empieza en"><select value={v.inicio_semana} onChange={x => c('inicio_semana', x.target.value)} disabled={!admin}>{DIAS.map((d, i) => <option key={i} value={i}>{d}</option>)}</select></Campo>
      </div>
      <Aviso tipo="ok">{msj.ok}</Aviso><Aviso tipo="error">{msj.error}</Aviso>
      {admin && <div className="botones"><button className="btn">Guardar</button></div>}
    </form>
  )
}

function Usuarios({ admin, yoId }) {
  const [lista, error, recarga] = usaDatos(() => get('/api/usuarios'), [])
  const [nuevo, setNuevo] = useState(false)
  const [f, setF] = useState({ nombre: '', correo: '', contrasena: '', rol: 'supervisor' })
  const [err, setErr] = useState('')
  async function crea(e) {
    e.preventDefault()
    try { await post('/api/usuarios', f); setNuevo(false); setF({ nombre: '', correo: '', contrasena: '', rol: 'supervisor' }); recarga() } catch (x) { setErr(x.message) }
  }
  async function desactiva(u) {
    if (!window.confirm(`¿Quitar el acceso a ${u.nombre}?`)) return
    await post(`/api/usuarios/${u.id}/desactivar`); recarga()
  }
  return (
    <div className="tarjeta">
      <div className="titulo-pagina"><h2>Usuarios del panel</h2>{admin && <button className="btn sec chico" onClick={() => setNuevo(true)}>Agregar usuario</button>}</div>
      {error && <Aviso tipo="error">{error}</Aviso>}
      {!lista ? <Cargando /> : (
        <table className="tabla compacta"><tbody>{lista.map(u => (
          <tr key={u.id} className={u.activo ? '' : 'tenue'}><td><b>{u.nombre}</b><small className="bloque">{u.correo}</small></td>
            <td><Chip clase={u.rol === 'admin' ? 'info' : 'gris'}>{u.rol === 'admin' ? 'Administración' : 'Supervisión'}</Chip></td>
            <td>{admin && u.activo && u.id !== yoId ? <button className="enlace" onClick={() => desactiva(u)}>Quitar acceso</button> : !u.activo ? 'Sin acceso' : ''}</td></tr>))}</tbody></table>
      )}
      <p className="nota">Supervisión puede ver, corregir con motivo y responder aclaraciones; Administración además cambia datos, centros y usuarios.</p>
      {nuevo && (
        <Modal titulo="Agregar usuario" alCerrar={() => setNuevo(false)}>
          <form className="forma" onSubmit={crea}>
            <Campo etiqueta="Nombre"><input required value={f.nombre} onChange={e => setF({ ...f, nombre: e.target.value })} /></Campo>
            <Campo etiqueta="Correo"><input type="email" required value={f.correo} onChange={e => setF({ ...f, correo: e.target.value })} /></Campo>
            <Campo etiqueta="Contraseña inicial" ayuda="Mínimo 10 caracteres."><input type="password" minLength={10} required value={f.contrasena} onChange={e => setF({ ...f, contrasena: e.target.value })} /></Campo>
            <Campo etiqueta="Rol"><select value={f.rol} onChange={e => setF({ ...f, rol: e.target.value })}><option value="supervisor">Supervisión</option><option value="admin">Administración</option></select></Campo>
            <Aviso tipo="error">{err}</Aviso>
            <div className="botones"><button className="btn">Agregar</button></div>
          </form>
        </Modal>
      )}
    </div>
  )
}

function NuevaEmpresa({ alCrear }) {
  const [abierta, setAbierta] = useState(false)
  const [f, setF] = useState({ nombre: '', rfc: '', registro_patronal: '', trabajadores_declarados: '' })
  const [err, setErr] = useState('')
  async function crea(e) {
    e.preventDefault()
    try { const r = await post('/api/empresas', { ...f, trabajadores_declarados: Number(f.trabajadores_declarados) || 0 }); setAbierta(false); alCrear(r.id) } catch (x) { setErr(x.message) }
  }
  return (
    <div className="tarjeta">
      <h2>Más empresas</h2>
      <p className="nota">Para despachos contables o grupos con varias razones sociales: cada empresa lleva su propio registro, centros y personas.</p>
      <button className="btn sec" onClick={() => setAbierta(true)}>Agregar empresa</button>
      {abierta && (
        <Modal titulo="Nueva empresa" alCerrar={() => setAbierta(false)}>
          <form className="forma" onSubmit={crea}>
            <Campo etiqueta="Razón social"><input required value={f.nombre} onChange={e => setF({ ...f, nombre: e.target.value })} /></Campo>
            <div className="rejilla2">
              <Campo etiqueta="RFC"><input value={f.rfc} maxLength={13} onChange={e => setF({ ...f, rfc: e.target.value.toUpperCase() })} /></Campo>
              <Campo etiqueta="Registro patronal"><input value={f.registro_patronal} onChange={e => setF({ ...f, registro_patronal: e.target.value.toUpperCase() })} /></Campo>
              <Campo etiqueta="Número de trabajadores"><input type="number" min="0" value={f.trabajadores_declarados} onChange={e => setF({ ...f, trabajadores_declarados: e.target.value })} /></Campo>
            </div>
            <Aviso tipo="error">{err}</Aviso>
            <div className="botones"><button className="btn">Crear empresa</button></div>
          </form>
        </Modal>
      )}
    </div>
  )
}

export default function Ajustes({ eid, yo, recargarYo, cambiaEmpresa }) {
  const admin = yo.usuario.rol === 'admin'
  return (
    <section>
      <div className="titulo-pagina"><div><h1>Ajustes</h1><p className="sub">{yo.cuenta.nombre} · versión {yo.version}</p></div></div>
      <DatosEmpresa eid={eid} admin={admin} alGuardar={recargarYo} />
      <Usuarios admin={admin} yoId={yo.usuario.id} />
      {admin && <NuevaEmpresa alCrear={async id => { await recargarYo(); cambiaEmpresa(id) }} />}
      {admin && yo.modo !== 'nube' && (
        <div className="tarjeta">
          <h2>Respaldo</h2>
          <p className="nota">Descarga una copia completa de la base de datos. Guárdala fuera de esta computadora (una USB o tu nube) al menos una vez por semana: la ley pide conservar los registros un año.</p>
          <a className="btn sec" href="/api/respaldo" download>Descargar respaldo</a>
        </div>
      )}
    </section>
  )
}
