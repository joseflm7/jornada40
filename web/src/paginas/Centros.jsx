import { useState } from 'react'
import { get, patch, post } from '../api.js'
import { Aviso, Campo, Cargando, Modal, usaDatos } from '../comunes.jsx'

function FormaCentro({ eid, centro, alCerrar, alGuardar }) {
  const [f, setF] = useState(centro ? { ...centro, lat: centro.lat ?? '', lon: centro.lon ?? '' } : { nombre: '', direccion: '', lat: '', lon: '', radio_m: 150 })
  const [error, setError] = useState('')
  const ubicame = () => navigator.geolocation?.getCurrentPosition(
    p => setF(x => ({ ...x, lat: p.coords.latitude.toFixed(6), lon: p.coords.longitude.toFixed(6) })),
    () => setError('No se pudo obtener la ubicación. Escríbela a mano o inténtalo desde el celular en el lugar.'))
  async function guarda(e) {
    e.preventDefault()
    const d = { nombre: f.nombre, direccion: f.direccion, radio_m: Number(f.radio_m) || 150, activo: centro ? !!centro.activo : true,
      lat: f.lat === '' ? null : Number(f.lat), lon: f.lon === '' ? null : Number(f.lon) }
    try { centro ? await patch(`/api/e/${eid}/centros/${centro.id}`, d) : await post(`/api/e/${eid}/centros`, d); alGuardar() } catch (err) { setError(err.message) }
  }
  return (
    <Modal titulo={centro ? `Editar ${centro.nombre}` : 'Nuevo centro de trabajo'} alCerrar={alCerrar}>
      <form className="forma" onSubmit={guarda}>
        <Campo etiqueta="Nombre"><input required value={f.nombre} onChange={e => setF({ ...f, nombre: e.target.value })} placeholder="Sucursal Centro" /></Campo>
        <Campo etiqueta="Dirección"><input value={f.direccion} onChange={e => setF({ ...f, direccion: e.target.value })} /></Campo>
        <fieldset className="grupo"><legend>Zona permitida (opcional)</legend>
          <p className="nota">Si la capturas, el sistema marca los registros hechos desde el celular lejos del centro. No los bloquea: solo los señala para revisión.</p>
          <div className="rejilla3">
            <Campo etiqueta="Latitud"><input inputMode="decimal" value={f.lat} onChange={e => setF({ ...f, lat: e.target.value })} /></Campo>
            <Campo etiqueta="Longitud"><input inputMode="decimal" value={f.lon} onChange={e => setF({ ...f, lon: e.target.value })} /></Campo>
            <Campo etiqueta="Radio (metros)"><input type="number" min="30" max="5000" value={f.radio_m} onChange={e => setF({ ...f, radio_m: e.target.value })} /></Campo>
          </div>
          <button type="button" className="btn sec chico" onClick={ubicame}>Usar mi ubicación actual</button>
        </fieldset>
        <Aviso tipo="error">{error}</Aviso>
        <div className="botones"><button className="btn">Guardar</button><button type="button" className="btn sec" onClick={alCerrar}>Cancelar</button></div>
      </form>
    </Modal>
  )
}

export default function Centros({ eid, yo }) {
  const [e, error, recarga] = usaDatos(() => get(`/api/e/${eid}`), [eid])
  const [forma, setForma] = useState(null)
  const [msj, setMsj] = useState('')
  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!e) return <Cargando />
  const base = window.location.origin
  const admin = yo.usuario.rol === 'admin'
  async function nuevoEnlace(c) {
    if (!window.confirm('La pantalla que use el enlace actual dejará de funcionar. ¿Generar uno nuevo?')) return
    await post(`/api/e/${eid}/centros/${c.id}/nuevo-enlace`); setMsj('Enlace nuevo generado. Ábrelo en la pantalla del centro.'); recarga()
  }
  const copia = t => navigator.clipboard?.writeText(t).then(() => setMsj('Enlace copiado.'))
  return (
    <section>
      <div className="titulo-pagina">
        <div><h1>Pantallas y centros de trabajo</h1><p className="sub">Cada centro tiene una pantalla que muestra un código QR que cambia cada 30 segundos.</p></div>
        {admin && <button className="btn" onClick={() => setForma({})}>Nuevo centro</button>}
      </div>
      <Aviso tipo="ok">{msj}</Aviso>
      <div className="tarjeta pasos">
        <h2>Cómo registran tus trabajadores</h2>
        <ol>
          <li><b>Abre la pantalla</b> del centro en una tableta, computadora o celular viejo pegado en la entrada. Déjala siempre encendida.</li>
          <li><b>Con su celular:</b> escanean el código con la cámara, la primera vez vinculan su celular con su número y PIN, y después solo confirman con su PIN. Como el código cambia cada 30 segundos, no se puede registrar desde la casa con una foto vieja.</li>
          <li><b>Sin celular:</b> tocan “Registrar con mi número” en la misma pantalla y teclean su número y PIN.</li>
          <li><b>Sin internet:</b> la pantalla guarda los registros con su hora real y los envía al volver la conexión (registro alternativo).</li>
        </ol>
      </div>
      <div className="lista-tarjetas">{e.centros.map(c => {
        const url = `${base}/#/kiosco/${c.kiosco_token}`
        return (
          <article key={c.id} className={`tarjeta centro ${c.activo ? '' : 'tenue'}`}>
            <div className="titulo-pagina"><div><h3>{c.nombre}</h3><p className="sub">{c.direccion || 'Sin dirección'}{c.lat != null && ` · zona de ${c.radio_m} m`}</p></div>
              {admin && <button className="btn sec chico" onClick={() => setForma(c)}>Editar</button>}</div>
            <label className="campo"><span className="etiqueta">Enlace de la pantalla (no lo compartas)</span>
              <div className="copiar"><input readOnly value={url} onFocus={ev => ev.target.select()} /><button className="btn sec chico" onClick={() => copia(url)}>Copiar</button></div></label>
            <div className="botones"><a className="btn" href={url} target="_blank" rel="noreferrer">Abrir pantalla</a>
              {admin && <button className="btn sec" onClick={() => nuevoEnlace(c)}>Generar enlace nuevo</button>}</div>
          </article>)
      })}</div>
      <div className="tarjeta">
        <h2>Portal de cada persona</h2>
        <p>Desde su celular vinculado, cada persona consulta sus registros, pide aclaraciones, acepta el convenio y cambia su PIN en <b>{base}/#/mi</b>. Ahí mismo registra sus días de teletrabajo si su modalidad lo permite.</p>
        {yo && window.location.hostname.match(/^(127\.|localhost)/) && <Aviso tipo="aviso">Estás usando la dirección de esta computadora. Para que los celulares la abran, usa la dirección de red que muestra la ventana de Jornada 40 (por ejemplo http://192.168.1.20:8840).</Aviso>}
      </div>
      {forma && <FormaCentro eid={eid} centro={forma.id ? forma : null} alCerrar={() => setForma(null)} alGuardar={() => { setForma(null); recarga() }} />}
    </section>
  )
}
