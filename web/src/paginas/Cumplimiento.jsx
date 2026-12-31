import { get } from '../api.js'
import { Aviso, Cargando, Chip, Descarga, usaDatos } from '../comunes.jsx'

export default function Cumplimiento({ eid }) {
  const [c, error] = usaDatos(() => get(`/api/e/${eid}/cumplimiento`), [eid])
  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!c) return <Cargando />
  const o = c.obligacion
  const anios = Object.keys(c.reglas.jornada)
  return (
    <section>
      <div className="titulo-pagina"><div><h1>Cumplimiento</h1><p className="sub">Lo que piden la reforma de las 40 horas y las reglas de la STPS, punto por punto.</p></div></div>
      <div className="rejilla-cumple">
        <div className="tarjeta obligacion">
          <span className="etq">Tu obligación</span>
          <h2>{o.exenta ? 'Exenta del registro electrónico' : `Desde el ${new Date(o.fecha + 'T12:00').toLocaleDateString('es-MX', { day: 'numeric', month: 'long', year: 'numeric' })}`}</h2>
          <p>{o.tamano} · {c.trabajadores} personas ({c.obligados} registran, {c.exentos} exentas por su puesto)</p>
          <p className="nota">{o.texto}</p>
        </div>
        <div className="tarjeta avance">
          <span className="etq">Avance</span>
          <div className="anillo" style={{ '--p': c.avance }} role="img" aria-label={`${c.avance} % listo`}><span>{c.avance}%</span></div>
          <p className="nota">{c.items.filter(i => i.ok).length} de {c.items.length} puntos listos</p>
        </div>
      </div>
      <div className="tarjeta sin-relleno">
        <ul className="checklist">
          {c.items.map(i => (
            <li key={i.clave} className={i.ok ? 'ok' : 'pendiente'}>
              <span className="marca-check" aria-hidden="true">{i.ok ? '✓' : '!'}</span>
              <div><b>{i.titulo}</b><span>{i.detalle}</span></div>
              <small>{i.ayuda}</small>
            </li>))}
        </ul>
      </div>
      <div className="tarjeta">
        <h2>Documentos</h2>
        <p className="nota">Plantillas de apoyo. Revísalas con tu abogado o contador laboral antes de usarlas.</p>
        <div className="docs">
          <div><b>Convenio de registro electrónico</b><span>Para que el registro haga prueba plena (LFT art. 132, fr. XXXIV). Cada persona lo acepta en su celular con su PIN; también puedes imprimirlo para firma.</span>
            <Descarga href={`/api/e/${eid}/documentos/convenio`}>Descargar PDF</Descarga></div>
          <div><b>Aviso de privacidad</b><span>Obligatorio antes de usar el sistema. Jornada 40 no usa datos biométricos.</span>
            <Descarga href={`/api/e/${eid}/documentos/aviso`}>Descargar PDF</Descarga></div>
          <div><b>Constancia de capacitación</b><span>Lista de quién confirmó su capacitación desde el celular (Disposición Décima Primera, fr. III).</span>
            <Descarga href={`/api/e/${eid}/documentos/capacitacion`}>Descargar PDF</Descarga></div>
        </div>
      </div>
      <div className="tarjeta">
        <h2>Límites que aplica el sistema</h2>
        <table className="tabla compacta">
          <thead><tr><th>Año</th>{anios.map(a => <th key={a} className="num">{a}</th>)}</tr></thead>
          <tbody>
            <tr><td>Jornada ordinaria por semana</td>{anios.map(a => <td key={a} className="num">{c.reglas.jornada[a]} h</td>)}</tr>
            <tr><td>Horas extra al doble por semana</td>{anios.map(a => <td key={a} className="num">{c.reglas.tope_doble[a]} h</td>)}</tr>
          </tbody>
        </table>
        <p className="nota">Además: hasta {c.reglas.triple_max} h más al triple por semana, máximo {c.reglas.extra_dia} h extra por día en {c.reglas.dias_extra} días, y nunca más de {c.reglas.total_dia} h de trabajo en un día. Los menores de edad no pueden hacer horas extra. <Chip>{c.fuente}</Chip></p>
      </div>
    </section>
  )
}
