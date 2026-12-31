import { useState } from 'react'
import { ESTADOS, get, patch, post } from '../api.js'
import { Aviso, Campo, Cargando, Chip, Modal, usaDatos } from '../comunes.jsx'

const EXENCIONES = {
  '': 'No exento: registra su jornada',
  XV: 'Personal de confianza o mando (fr. XV)',
  XIV: 'Vendedor o promotor fuera del local (fr. XIV)',
  'VII-IX': 'Trabajo a domicilio, del hogar o industria familiar',
  'II-VI': 'Transporte, buques, aviación, ferrocarril o maniobras',
  OTRA: 'Otro trabajo especial del Título Sexto',
}
const VACIO = { numero: '', nombre: '', curp: '', puesto: '', centro_id: '', modalidad: 'presencial', jornada_tipo: 'diurna',
  exencion: '', menor: false, salario_diario: '', pin: '' }

function Forma({ eid, centros, persona, alGuardar, alCerrar }) {
  const [f, setF] = useState(persona ? { ...VACIO, ...persona, centro_id: persona.centro_id || '', salario_diario: persona.salario_diario ?? '', pin: '' } : { ...VACIO, centro_id: centros[0]?.id || '' })
  const [error, setError] = useState('')
  const c = (k, v) => setF(x => ({ ...x, [k]: v }))
  async function guarda(e) {
    e.preventDefault()
    setError('')
    const datos = { ...f, centro_id: f.centro_id || null, salario_diario: f.salario_diario === '' ? null : Number(f.salario_diario), pin: f.pin || null }
    for (const k of ['id', 'empresa_id', 'alta', 'baja', 'creado', 'tiene_pin', 'celular', 'convenio', 'capacitacion', 'estado', 'siguiente', 'ultimo', 'horario']) delete datos[k]
    try {
      if (persona) await patch(`/api/e/${eid}/empleados/${persona.id}`, datos)
      else await post(`/api/e/${eid}/empleados`, datos)
      alGuardar()
    } catch (err) { setError(err.message) }
  }
  return (
    <Modal titulo={persona ? `Editar a ${persona.nombre}` : 'Nueva persona'} alCerrar={alCerrar} ancho="720px">
      <form onSubmit={guarda} className="forma">
        <div className="rejilla3">
          <Campo etiqueta="Número de empleado"><input required value={f.numero} onChange={e => c('numero', e.target.value)} maxLength={20} /></Campo>
          <Campo etiqueta="Nombre completo" ancho={2}><input required value={f.nombre} onChange={e => c('nombre', e.target.value)} /></Campo>
          <Campo etiqueta="CURP" ancho={2} ayuda="18 caracteres. La pide la Disposición Cuarta."><input value={f.curp} maxLength={18} onChange={e => c('curp', e.target.value.toUpperCase())} /></Campo>
          <Campo etiqueta="Puesto o categoría"><input value={f.puesto} onChange={e => c('puesto', e.target.value)} /></Campo>
          <Campo etiqueta="Centro de trabajo">
            <select value={f.centro_id} onChange={e => c('centro_id', e.target.value)}>{centros.map(x => <option key={x.id} value={x.id}>{x.nombre}</option>)}</select></Campo>
          <Campo etiqueta="Modalidad">
            <select value={f.modalidad} onChange={e => c('modalidad', e.target.value)}>
              <option value="presencial">Presencial</option><option value="hibrido">Híbrida (algunos días en casa)</option><option value="teletrabajo">Teletrabajo</option></select></Campo>
          <Campo etiqueta="Tipo de jornada">
            <select value={f.jornada_tipo} onChange={e => c('jornada_tipo', e.target.value)}>
              <option value="diurna">Diurna (8 h)</option><option value="nocturna">Nocturna (7 h)</option><option value="mixta">Mixta (7.5 h)</option></select></Campo>
          <Campo etiqueta="¿Está exento del registro?" ancho={2} ayuda="Las excepciones solo quitan el registro electrónico; los límites de jornada siguen aplicando.">
            <select value={f.exencion} onChange={e => c('exencion', e.target.value)}>{Object.entries(EXENCIONES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Campo>
          <Campo etiqueta="Salario diario (opcional)" ayuda="Para estimar el pago de horas extra."><input type="number" min="0" step="0.01" value={f.salario_diario} onChange={e => c('salario_diario', e.target.value)} /></Campo>
          <Campo etiqueta={persona?.tiene_pin ? 'PIN nuevo (opcional)' : 'PIN para registrar'} ayuda="De 4 a 8 números. Entrégaselo en persona; puede cambiarlo desde su celular.">
            <input inputMode="numeric" pattern="\d{4,8}" value={f.pin} onChange={e => c('pin', e.target.value.replace(/\D/g, ''))} maxLength={8} required={!persona?.tiene_pin} /></Campo>
        </div>
        <label className="check"><input type="checkbox" checked={f.menor} onChange={e => c('menor', e.target.checked)} /> Es menor de 18 años (la ley le prohíbe hacer horas extra)</label>
        <Aviso tipo="error">{error}</Aviso>
        <div className="botones"><button className="btn">{persona ? 'Guardar cambios' : 'Dar de alta'}</button><button type="button" className="btn sec" onClick={alCerrar}>Cancelar</button></div>
      </form>
    </Modal>
  )
}

export default function Personas({ eid, params }) {
  const [todos, setTodos] = useState(false)
  const [lista, error, recarga] = usaDatos(() => get(`/api/e/${eid}/empleados?todos=${todos}`), [eid, todos])
  const [emp, , ] = usaDatos(() => get(`/api/e/${eid}`), [eid])
  const [editando, setEditando] = useState(params.nuevo ? {} : null)
  const [buscar, setBuscar] = useState('')
  const [msj, setMsj] = useState('')
  const [baja, setBaja] = useState(null)

  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!lista || !emp) return <Cargando />
  const q = buscar.trim().toLowerCase()
  const filtrada = lista.filter(e => !q || `${e.nombre} ${e.numero} ${e.puesto} ${e.curp}`.toLowerCase().includes(q))

  async function libera(e) {
    if (!window.confirm(`¿Liberar el celular de ${e.nombre}? Tendrá que vincular su celular de nuevo.`)) return
    await post(`/api/e/${eid}/empleados/${e.id}/liberar-celular`); setMsj(`Se liberó el celular de ${e.nombre}.`); recarga()
  }
  async function daDeBaja(e) {
    e.preventDefault()
    const fd = new FormData(e.target)
    try {
      await post(`/api/e/${eid}/empleados/${baja.id}/baja`, { fecha: fd.get('fecha'), motivo: fd.get('motivo') })
      setMsj(`${baja.nombre} quedó dado de baja. Sus registros se conservan un año más, como pide la ley.`); setBaja(null); recarga()
    } catch (err) { setMsj(err.message) }
  }

  return (
    <section>
      <div className="titulo-pagina">
        <div><h1>Personas</h1><p className="sub">{lista.filter(e => !e.baja).length} activas · {lista.filter(e => e.exencion && !e.baja).length} exentas del registro</p></div>
        <button className="btn" onClick={() => setEditando({})}>Nueva persona</button>
      </div>
      <div className="filtros">
        <input type="search" placeholder="Buscar por nombre, número, puesto o CURP" value={buscar} onChange={e => setBuscar(e.target.value)} aria-label="Buscar" />
        <label className="check"><input type="checkbox" checked={todos} onChange={e => setTodos(e.target.checked)} /> Mostrar dadas de baja</label>
      </div>
      <Aviso tipo="ok">{msj}</Aviso>
      {lista.length === 0 ? (
        <div className="tarjeta vacio-grande"><h2>Aún no hay personas</h2><p>Da de alta a cada persona con su CURP, puesto y PIN.</p>
          <button className="btn" onClick={() => setEditando({})}>Dar de alta la primera</button></div>
      ) : (
        <div className="tarjeta sin-relleno">
          <table className="tabla">
            <thead><tr><th>Persona</th><th>CURP</th><th>Modalidad</th><th>Registro</th><th>Convenio</th><th>Capacitación</th><th></th></tr></thead>
            <tbody>{filtrada.map(e => (
              <tr key={e.id} className={e.baja ? 'tenue' : ''}>
                <td><a className="persona" href={`#/tarjeta?id=${e.id}`}><b>{e.nombre}</b><small>{e.numero} · {e.puesto || 'Sin puesto'}{e.baja ? ` · baja ${e.baja}` : ''}</small></a></td>
                <td className="mono">{e.curp || <Chip clase="mal">Falta</Chip>}</td>
                <td>{{ presencial: 'Presencial', hibrido: 'Híbrida', teletrabajo: 'Teletrabajo' }[e.modalidad]}</td>
                <td>{e.exencion ? <Chip>Exento</Chip> : <Chip clase={(ESTADOS[e.estado] || {}).clase}>{(ESTADOS[e.estado] || {}).texto}</Chip>}
                  <small className="bloque">{e.tiene_pin ? 'PIN listo' : 'Sin PIN'} · {e.celular ? 'celular vinculado' : 'sin celular'}</small></td>
                <td>{e.convenio ? <Chip clase="ok">Aceptado</Chip> : <Chip clase="aviso">Pendiente</Chip>}</td>
                <td>{e.capacitacion ? <Chip clase="ok">Confirmada</Chip> : <Chip clase="aviso">Pendiente</Chip>}</td>
                <td className="acciones">
                  <button className="btn sec chico" onClick={() => setEditando(e)}>Editar</button>
                  {e.celular && !e.baja && <button className="btn sec chico" onClick={() => libera(e)}>Liberar celular</button>}
                  {!e.baja && <button className="btn sec chico" onClick={() => setBaja(e)}>Baja</button>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {editando && <Forma eid={eid} centros={emp.centros} persona={editando.id ? editando : null} alCerrar={() => setEditando(null)}
                          alGuardar={() => { setEditando(null); setMsj('Guardado.'); recarga() }} />}
      {baja && (
        <Modal titulo={`Dar de baja a ${baja.nombre}`} alCerrar={() => setBaja(null)}>
          <form onSubmit={daDeBaja} className="forma">
            <Campo etiqueta="Fecha de baja"><input type="date" name="fecha" required /></Campo>
            <Campo etiqueta="Motivo (opcional)"><input name="motivo" /></Campo>
            <p className="nota">Sus registros no se borran: se conservan al menos un año después de la baja (Disposición Octava).</p>
            <div className="botones"><button className="btn">Dar de baja</button><button type="button" className="btn sec" onClick={() => setBaja(null)}>Cancelar</button></div>
          </form>
        </Modal>
      )}
    </section>
  )
}
