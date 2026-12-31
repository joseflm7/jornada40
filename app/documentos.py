"""Plantillas de los documentos que pide la implementación (Disposición Décima Primera y LFT art. 132 fr. XXXIV):
convenio para que el registro haga prueba plena, aviso de privacidad y constancia de capacitación.

Son plantillas de apoyo: la empresa debe revisarlas con su abogado o contador laboral antes de usarlas.
"""
from __future__ import annotations

import hashlib
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

VERSION_CONVENIO = "2027.1"


def _metodos(centro_qr: bool = True) -> str:
    return ("escaneando con su teléfono celular el código QR dinámico que muestra la pantalla del centro de trabajo "
            "(cambia cada 30 segundos) y confirmando con su número de identificación personal (PIN), o tecleando su "
            "número de empleado y PIN en la pantalla del centro de trabajo")


def clausulas(empresa: dict, empleado: dict | None = None) -> list[tuple[str, str]]:
    """Las cláusulas del convenio. Se usan igual en el PDF y en el texto que la persona acepta en su celular."""
    quien = empleado["nombre"] if empleado else "la persona trabajadora"
    return [
        ("Objeto", f"{empresa['nombre']} (la empleadora) y {quien} acuerdan que la jornada de trabajo se registrará "
                   "por medios electrónicos conforme al artículo 132, fracción XXXIV, de la Ley Federal del Trabajo y a "
                   "las Disposiciones de carácter general publicadas por la STPS el 16 de diciembre de 2026."),
        ("Sistema e identificación", "El registro se hace en el sistema Jornada 40, " + _metodos() + ". No se usan "
                   "datos biométricos (huella, rostro, voz o iris). Cada registro guarda automáticamente la fecha y "
                   "hora exactas."),
        ("Datos que se registran", "Fecha; hora de inicio y de fin de la jornada; horas ordinarias y extraordinarias; "
                   "periodos de descanso, en su caso; incidencias; nombre, CURP y puesto de la persona trabajadora; "
                   "y nombre o razón social, RFC o registro patronal de la empleadora."),
        ("Correcciones", "Ningún registro se borra ni se modifica. Toda corrección se agrega como un registro nuevo que "
                   "indica quién la hizo, cuándo y por qué, y conserva el registro original, de modo que cada cambio "
                   "queda trazable."),
        ("Fallas del sistema", "Si falla la conexión, la energía o el equipo, la pantalla del centro de trabajo guarda "
                   "los registros con su fecha y hora originales y los envía al sistema en cuanto se restablece la "
                   "operación. Si tampoco es posible, se usa un formato alternativo que se captura después marcado "
                   "como registro alternativo."),
        ("Consulta y aclaraciones", "La persona trabajadora puede consultar en todo momento sus registros desde su "
                   "celular y pedir la aclaración o corrección de una inconsistencia dentro de los 15 días siguientes "
                   "a la fecha del registro. La empleadora responderá por el mismo medio y la respuesta quedará "
                   "registrada."),
        ("Teletrabajo", "Cuando la persona trabaje a distancia en los días acordados, registrará su jornada desde la "
                   "sección de teletrabajo de su celular; esos días quedan en el mismo expediente que los presenciales."),
        ("Conservación", "Los registros se conservan por lo menos el último año y durante un año después de que termine "
                   "la relación de trabajo, y se entregan a la autoridad laboral cuando lo requiera en formato JSON, "
                   "CSV y PDF."),
        ("Acuerdo", "Ambas partes manifiestan que el método aquí descrito es el que acordaron para registrar la jornada, "
                   "por lo que su contenido hará prueba plena en términos del artículo 132, fracción XXXIV, de la "
                   "Ley Federal del Trabajo."),
    ]


def texto_convenio(empresa: dict, empleado: dict | None = None) -> str:
    return "\n\n".join(f"{i}. {t}. {c}" for i, (t, c) in enumerate(clausulas(empresa, empleado), 1))


def huella_convenio(empresa: dict, empleado: dict) -> str:
    return hashlib.sha256((VERSION_CONVENIO + texto_convenio(empresa, empleado)).encode()).hexdigest()


def _doc(titulo: str):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm,
                            bottomMargin=20 * mm, title=titulo)
    base = getSampleStyleSheet()
    es = {"t": ParagraphStyle("t", parent=base["Title"], fontSize=15, leading=19, spaceAfter=8),
          "n": ParagraphStyle("n", parent=base["Normal"], fontSize=11, leading=15, spaceAfter=7, alignment=4),
          "nota": ParagraphStyle("x", parent=base["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#555"))}
    return buf, doc, es


def convenio_pdf(empresa: dict, empleado: dict | None = None, aceptado: dict | None = None) -> bytes:
    buf, doc, es = _doc("Convenio de registro electrónico de la jornada")
    partes = [Paragraph("Convenio para el registro electrónico de la jornada laboral", es["t"])]
    for i, (t, c) in enumerate(clausulas(empresa, empleado), 1):
        partes.append(Paragraph(f"<b>{i}. {t}.</b> {c}", es["n"]))
    partes.append(Spacer(1, 18))
    if aceptado:
        partes.append(Paragraph(f"<b>Aceptado electrónicamente</b> por {empleado['nombre']} el {aceptado['ocurrido']} "
                                f"con su PIN personal (acto {aceptado['seq']} de la cadena, huella "
                                f"{aceptado['hash'][:24]}…). Versión {VERSION_CONVENIO}.", es["n"]))
    firmas = Table([["", ""], ["La empleadora", "La persona trabajadora"]], colWidths=[75 * mm, 75 * mm])
    firmas.setStyle(TableStyle([("LINEABOVE", (0, 1), (0, 1), 0.6, colors.black),
                                ("LINEABOVE", (1, 1), (1, 1), 0.6, colors.black), ("TOPPADDING", (0, 0), (-1, 0), 30),
                                ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 0), (-1, -1), 10)]))
    partes += [firmas, Spacer(1, 14), Paragraph(
        "Plantilla de apoyo. Revísala con tu abogado o contador laboral antes de firmarla; puede integrarse al contrato "
        "individual o colectivo como lo pide la Disposición Décima Primera.", es["nota"])]
    doc.build(partes)
    return buf.getvalue()


def aviso_privacidad_pdf(empresa: dict) -> bytes:
    buf, doc, es = _doc("Aviso de privacidad del registro de jornada")
    p = [Paragraph("Aviso de privacidad del registro electrónico de la jornada", es["t"]),
         Paragraph(f"<b>Responsable.</b> {empresa['nombre']}, con domicilio en {empresa.get('domicilio') or '[DOMICILIO]'}, "
                   "es responsable del tratamiento de tus datos personales para el registro de tu jornada.", es["n"]),
         Paragraph("<b>Datos que usamos.</b> Nombre, CURP, número de empleado, puesto, centro de trabajo, fecha y hora de "
                   "tus entradas, salidas y descansos, incidencias y, solo en el momento de registrar desde tu celular, "
                   "la ubicación aproximada para comprobar que estás en el centro de trabajo. No usamos datos biométricos.",
                   es["n"]),
         Paragraph("<b>Para qué.</b> Exclusivamente para registrar tu jornada, calcular horas ordinarias y extraordinarias, "
                   "pagarlas correctamente y cumplir con la Ley Federal del Trabajo. No se usan para ningún otro fin.",
                   es["n"]),
         Paragraph("<b>Con quién se comparten.</b> Con la autoridad laboral cuando lo requiera y, en su caso, con quien "
                   "procese la nómina por cuenta de la empresa.", es["n"]),
         Paragraph("<b>Conservación.</b> Por lo menos el último año y un año después de que termine la relación de trabajo.",
                   es["n"]),
         Paragraph("<b>Tus derechos.</b> Puedes consultar tus registros en tu celular en todo momento y ejercer tus "
                   "derechos de acceso, rectificación, cancelación u oposición en [CORREO O ÁREA RESPONSABLE].", es["n"]),
         Spacer(1, 10),
         Paragraph("Plantilla de apoyo conforme a la Ley Federal de Protección de Datos Personales en Posesión de los "
                   "Particulares. Revísala con tu asesor.", es["nota"])]
    doc.build(p)
    return buf.getvalue()


def constancia_capacitacion_pdf(empresa: dict, filas: list[dict]) -> bytes:
    buf, doc, es = _doc("Constancia de capacitación")
    p = [Paragraph("Constancia de capacitación en el registro electrónico de la jornada", es["t"]),
         Paragraph(f"{empresa['nombre']} hace constar que las siguientes personas recibieron capacitación para registrar "
                   "su entrada y salida, registrar incidencias y consultar sus registros (Disposición Décima Primera, "
                   "fr. III).", es["n"])]
    datos = [["Núm.", "Nombre", "Puesto", "Capacitación confirmada"]]
    for f in filas:
        datos.append([f["numero"], f["nombre"], f["puesto"], f.get("fecha") or "Pendiente"])
    t = Table(datos, colWidths=[18 * mm, 70 * mm, 45 * mm, 38 * mm], repeatRows=1)
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7efe9"))]))
    p.append(t)
    doc.build(p)
    return buf.getvalue()
