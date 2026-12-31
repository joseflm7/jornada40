export class ErrorApi extends Error {
  constructor(mensaje, estado) { super(mensaje); this.estado = estado }
}

export async function api(ruta, { metodo = 'GET', datos } = {}) {
  let r
  try {
    r = await fetch(ruta, {
      method: metodo,
      credentials: 'same-origin',
      headers: { 'X-Jornada': '1', ...(datos !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: datos !== undefined ? JSON.stringify(datos) : undefined,
    })
  } catch {
    throw new ErrorApi('Sin conexión con el sistema.', 0)
  }
  const tipo = r.headers.get('content-type') || ''
  const cuerpo = tipo.includes('json') ? await r.json() : await r.text()
  if (!r.ok) {
    let m = cuerpo?.detail ?? cuerpo
    if (Array.isArray(m)) m = m.map(x => x.msg).join('. ')
    throw new ErrorApi(typeof m === 'string' && m ? m : 'Algo salió mal. Intenta de nuevo.', r.status)
  }
  return cuerpo
}

export const get = r => api(r)
export const post = (r, datos = {}) => api(r, { metodo: 'POST', datos })
export const patch = (r, datos) => api(r, { metodo: 'PATCH', datos })
export const del = r => api(r, { metodo: 'DELETE' })

export const TIPOS = {
  entrada: { texto: 'Entrada', corto: 'Entrada' },
  salida: { texto: 'Salida', corto: 'Salida' },
  inicio_descanso: { texto: 'Inicio de descanso', corto: 'Descanso' },
  fin_descanso: { texto: 'Fin de descanso', corto: 'Regreso' },
}

export const ESTADOS = {
  trabajando: { texto: 'Trabajando', clase: 'ok' },
  descanso: { texto: 'En descanso', clase: 'aviso' },
  fuera: { texto: 'Ya salió', clase: 'gris' },
  sin_llegar: { texto: 'Sin registro hoy', clase: 'gris' },
  sin_salida: { texto: 'Sin salida', clase: 'mal' },
}

export const INCIDENCIAS = {
  vacaciones: 'Vacaciones', incapacidad: 'Incapacidad', falta_justificada: 'Falta justificada', permiso: 'Permiso',
  comision: 'Comisión fuera del centro', falta: 'Falta injustificada', falla_tecnica: 'Falla técnica del sistema',
  omision: 'Omisión de registro', dia_descanso_trabajado: 'Trabajó en su día de descanso',
}

export const DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']

export const horas = h => {
  const m = Math.round((h || 0) * 60)
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`
}

export const fechaCorta = iso => {
  if (!iso) return ''
  const d = new Date(iso.length === 10 ? iso + 'T12:00' : iso)
  return d.toLocaleDateString('es-MX', { weekday: 'short', day: 'numeric', month: 'short' })
}

export const fechaLarga = iso => new Date(iso + 'T12:00').toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

export const hoyISO = () => {
  const d = new Date()
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}

export const sumaDias = (iso, n) => {
  const d = new Date(iso + 'T12:00')
  d.setDate(d.getDate() + n)
  return d.toISOString().slice(0, 10)
}

export const pesos = n => '$' + (n || 0).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
