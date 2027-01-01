import { useState } from 'react'
import { get } from '../api.js'
import { Aviso, Cargando, Chip, usaDatos } from '../comunes.jsx'

const SEV = { critica: ['mal', 'Crítico'], alta: ['aviso', 'Alto'], media: ['info', 'Medio'] }
const NIVEL = {
  critico: ['kpi-mal', 'Crítico', 'Hay puntos que una inspección observaría de inmediato.'],
  alto: ['kpi-aviso', 'Alto', 'Hay excesos o pagos que conviene corregir antes de una revisión.'],
  medio: ['', 'Medio', 'Detalles por cerrar; nada grave.'],
  bajo: ['', 'Bajo', 'Sin observaciones en el periodo.'],
}
const pesos = n => '$' + Math.round(n).toLocaleString('es-MX')

export default function Riesgo({ eid }) {
  const [dias, setDias] = useState(90)
  const hoy = new Date().toISOString().slice(0, 10)
  const desde = new Date(Date.now() - dias * 864e5).toISOString().slice(0, 10)
  const [r, error] = usaDatos(() => get(`/api/e/${eid}/riesgo?desde=${desde}&hasta=${hoy}`), [eid, dias])
  if (error) return <Aviso tipo="error">{error}</Aviso>
  if (!r) return <Cargando />
  const [clase, nombre, frase] = NIVEL[r.nivel]
  const sinPagar = r.items.filter(i => i.monto).reduce((s, i) => s + i.monto, 0)
  const afectadas = new Set(r.items.flatMap(i => i.nombres)).size
  const registro = r.items.find(i => i.clave === 'sin_registro')
  return (
    <section>
      <div className="titulo-pagina"><div><h1>Riesgo de multa</h1>
        <p className="sub">Lo que vería una inspección hoy, a quién afecta y qué hacer primero.</p></div>
        <div className="pestanas" role="group" aria-label="Periodo">
          {[30, 90, 180].map(d => <button key={d} className={dias === d ? 'activa' : ''} onClick={() => setDias(d)}>{d} días</button>)}
        </div>
      </div>
      <div className="kpis">
        <div className={`kpi ${clase}`}><span className="n">{nombre}</span><span>nivel de riesgo</span><small>{frase}</small></div>
        <div className={`kpi ${registro?.multa ? 'kpi-mal' : ''}`}>
          <span className="n">{registro?.multa ? `hasta ${pesos(registro.multa[1])}` : r.obligada ? 'Cumple' : 'Aún no aplica'}</span>
          <span>multa por el registro</span>
          <small>{r.obligada ? `${r.multa_registro.uma[0]} a ${r.multa_registro.uma[1]} UMA (LFT art. 994 fr. IV Bis)` : `Obligación desde ${r.obligacion.fecha || '—'} · ${r.obligacion.tamano}`}</small>
        </div>
        <div className={`kpi ${sinPagar ? 'kpi-aviso' : ''}`}><span className="n">{pesos(sinPagar)}</span><span>horas extra sin pagar</span>
          <small>{r.nomina_importada ? 'según la nómina timbrada' : <a href="#/nomina">Sube tu nómina para calcularlo</a>}</small></div>
        <div className="kpi"><span className="n">{afectadas}</span><span>personas con alguna observación</span><small>de {r.trabajadores}</small></div>
      </div>
      {r.items.length === 0 ? <div className="tarjeta"><p>Sin observaciones del {r.desde} al {r.hasta}.</p></div> : r.items.map(i => (
        <article key={i.clave} className="tarjeta riesgo">
          <div className="riesgo-cabeza">
            <Chip clase={SEV[i.severidad][0]}>{SEV[i.severidad][1]}</Chip>
            <h2>{i.titulo}</h2>
            <span className="riesgo-n">{i.afectados} {i.afectados === 1 ? 'persona' : 'personas'}</span>
          </div>
          <p>{i.detalle}{i.monto ? <> Estimado: <b>{pesos(i.monto)}</b>.</> : null}{i.multa ? <> Multa posible: <b>{pesos(i.multa[0])} a {pesos(i.multa[1])}</b>.</> : null}</p>
          <p><b>Qué hacer:</b> {i.accion}</p>
          {Object.keys(i.por_centro).length > 0 && <p className="nota">Por centro: {Object.entries(i.por_centro).map(([c, n]) => `${c} (${n})`).join(' · ')}</p>}
          {i.nombres.length > 0 && <p className="nota">{i.nombres.join(', ')}{i.afectados > i.nombres.length ? ` y ${i.afectados - i.nombres.length} más` : ''}</p>}
          <small className="nota">{i.fundamento}</small>
        </article>))}
      <p className="nota">{r.aviso} UMA: ${r.uma.valor} diarios ({r.uma.vigencia}).</p>
    </section>
  )
}
