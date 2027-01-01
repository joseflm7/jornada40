# Jornada 40

**Registro electrónico de la jornada laboral para México**, hecho a la medida de la reforma de las 40 horas (DOF 1 de mayo de 2026) y de las *Disposiciones de carácter general del Registro Electrónico de la Jornada Laboral* de la STPS (DOF 16 de diciembre de 2026).

Las personas registran su entrada, salida y descansos **con su celular** (escaneando un código QR que cambia cada 30 segundos) o **en una pantalla** del centro de trabajo con su número y PIN. El sistema calcula horas ordinarias y extra con los límites de cada año, guarda todo en un **libro que no se puede alterar** y genera los archivos que pide la autoridad.

![Panel de hoy](docs/hoy.png)

## Qué resuelve, punto por punto

| Lo que piden las reglas | Cómo lo cumple Jornada 40 |
|---|---|
| Fecha, hora de inicio y fin, horas ordinarias y extra, descansos e incidencias (Disp. Cuarta, fr. I) | Cada marcaje guarda fecha y hora automáticas; los días y semanas se calculan solos |
| Razón social, RFC o registro patronal; nombre, CURP y puesto (Disp. Cuarta, fr. II y III) | Capturados y validados (formato de CURP y RFC); salen en cada reporte |
| Identificación individual (Disp. Séptima, fr. II) | PIN personal + celular vinculado o pantalla del centro. **Sin biometría** (Disp. Décima) |
| Inalterabilidad y trazabilidad (Disp. Segunda fr. VII, Séptima fr. III, Novena) | Libro de solo agregar: la base de datos rechaza cambios y borrados; cada acto guarda la huella SHA-256 del anterior y se puede verificar en cualquier momento. Las correcciones se agregan con motivo y autor |
| Exportar en JSON o CSV, y PDF (Disp. Séptima, fr. V) | Las tres, más un paquete ZIP con las huellas de cada archivo |
| Registro alternativo ante fallas (Disp. Séptima, fr. VI) | La pantalla del centro guarda los registros sin internet con su hora original y los envía al volver |
| Consulta y aclaración en 15 días (Disp. Sexta) | Portal en el celular de cada persona: ve sus registros, pide aclaraciones y recibe la respuesta |
| Conservación de 1 año y 1 año después de la baja (Disp. Octava) | Nada se borra; respaldo diario automático en la versión de escritorio |
| Contratos, teletrabajo y capacitación (Disp. Décima Primera) | Convenio que cada persona acepta con su PIN (para la prueba plena del art. 132 fr. XXXIV), registro de teletrabajo en el mismo expediente y constancia de capacitación |
| Calendario por tamaño y exenciones (Disp. Quinta y Transitorio Segundo) | Página de cumplimiento con la fecha que le toca a la empresa y exenciones por puesto |

### Horas extra

Aplica la jornada semanal de cada año (48 h en 2026, 46 en 2027, 44 en 2028, 42 en 2029 y 40 en 2030), el tope de horas al doble (9, 9, 10, 11 y 12), hasta 4 horas al triple, máximo 4 horas extra por día en 4 días, nunca más de 12 horas en un día y ninguna hora extra para menores. Respeta el reparto semanal del artículo 59 (cinco días de 9 horas no generan extra). Si se captura el salario diario, estima el pago de horas extra.

![Tarjeta de tiempo](docs/tarjeta.png)

## Para empresas grandes: la capa de cumplimiento

Las empresas de 251 personas o más están obligadas desde el 1 de mayo de 2027, y casi todas ya tienen checador y sistema de nómina. Jornada 40 no les pide cambiar nada:

| Lo que les preocupa | Qué hace Jornada 40 |
|---|---|
| Ya tenemos checador de huella o rostro | Importa el reporte de registros (ZKTeco `attlog.dat`, Hikvision, Anviz, CSV o Excel): cada marcaje entra al libro inalterable con la huella SHA-256 del archivo original, que se conserva como evidencia. Arma los turnos solo, incluidos los nocturnos que cruzan la medianoche, y no duplica nada si el archivo se sube dos veces |
| ¿Lo que pagamos de horas extra coincide con lo registrado? | **Cruce con la nómina timbrada**: lee los XML del CFDI de nómina 1.2 (percepción 019, horas dobles y triples) y los compara semana por semana con el registro. Señala lo pagado de menos (con monto estimado), lo pagado sin soporte, las horas extra que no aparecen en ningún recibo y los recibos de personas que no están en el registro |
| ¿Qué tan expuestos estamos? | **Riesgo de multa**: tablero para dirección con lo que observaría una inspección (personas sin registro, sin convenio para la prueba plena, horas por encima de los límites de los arts. 66 y 68, menores con horas extra, aclaraciones vencidas, pagos que no cuadran), por centro de trabajo, con la multa del art. 994 fr. IV Bis en pesos |

## Para quién

- **Empresas** con uno o varios centros de trabajo.
- **Despachos contables**: una sola cuenta maneja a todas sus empresas clientes, cada una con su propio libro, personas y reportes.

## Cómo se registra

1. Se abre la **pantalla del centro** en una tableta o computadora a la entrada.
2. Con su **celular**, cada persona escanea el código (cambia cada 30 s, así que una foto vieja no sirve), vincula su celular la primera vez y después solo confirma con su PIN. Opcionalmente se señala si el registro se hizo lejos del centro.
3. **Sin celular**, teclea su número y PIN en la misma pantalla.

| Pantalla del centro | Celular de la persona |
|---|---|
| ![Kiosco](docs/kiosco.png) | ![Celular](docs/celular.png) |

## Dos formas de usarlo, el mismo código

- **Escritorio (Windows):** `Jornada40.exe` corre en la computadora del negocio y atiende a la pantalla y a los celulares por el Wi-Fi local. Datos en `%LOCALAPPDATA%\Jornada40`, respaldo diario de los últimos 30 días.
- **Nube (multiempresa):** el mismo servidor con `JORNADA_MODO=nube` y un disco persistente (ver `Dockerfile`), con registro abierto de cuentas.

## Desarrollo

```bash
pip install -r requirements-dev.txt
python -m pytest -q                       # 26 pruebas
cd web && npm ci && npm run build && cd ..
python escritorio.py                      # http://127.0.0.1:8840
```

Datos de demostración (todo ficticio): `JORNADA_DB=demo.sqlite3 python scripts/demo.py` y entra con `demo@jornada40.mx` / `demostracion-2027`.

**Tecnología:** Python, FastAPI, SQLite (WAL, disparadores de inalterabilidad), ReportLab para PDF y QR, openpyxl para los Excel de los checadores, React + Vite. Seguridad: contraseñas y PIN con scrypt, bloqueo por intentos fallidos, cookies HttpOnly, cabecera anti-CSRF, códigos QR firmados con HMAC por empresa.

## Aviso

Jornada 40 ayuda a cumplir, pero no es asesoría legal. Las plantillas de convenio y aviso de privacidad deben revisarse con un abogado o contador laboral. Si la autoridad cambia algún límite, se actualiza en `app/reglas.py`.

Proyecto de [José Francisco López Macías](https://joseflm7.github.io) · New Era Solutions.
