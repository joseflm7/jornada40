"""Documentos electrónicos que pide la Disposición Séptima, fr. V: JSON o CSV, y PDF.

Cada documento lleva su propia huella SHA-256 y la huella del último acto de la cadena, para que se pueda
comprobar después que no se alteró (Disposición Novena: autenticidad e integridad).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile

from reportlab.graphics.barcode import qr
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .tiempo import horas_texto

COLUMNAS = ["razon_social", "rfc", "registro_patronal", "numero", "nombre", "curp", "puesto", "fecha", "hora_inicio",
            "hora_fin", "horas_ordinarias", "horas_extra_dobles", "horas_extra_triples", "horas_trabajadas",
            "descanso_horas", "incidencias", "modalidad", "observaciones"]


def filas(empresa: dict, informes: list[dict]) -> list[dict]:
    """Un renglón por persona y día con los campos de la Disposición Cuarta."""
    salida = []
    for inf in informes:
        e = inf["empleado"]
        # reparte las horas extra de cada semana en los días que las generaron, para que el renglón diario cuadre
        extra_por_dia = _reparto_extra(inf)
        for d in inf["dias"]:
            dobles, triples = extra_por_dia.get(d["fecha"], (0.0, 0.0))
            obs = [x for x in (d["pendiente"], "Jornada en curso" if d.get("en_curso") else "",
                               "Registro alternativo" if d["alternativo"] else "",
                               "Con corrección" if d["corregido"] else "",
                               "Fuera de la zona del centro" if d["fuera_de_zona"] else "") if x]
            salida.append({
                "razon_social": empresa["nombre"], "rfc": empresa["rfc"], "registro_patronal": empresa["registro_patronal"],
                "numero": e["numero"], "nombre": e["nombre"], "curp": e["curp"], "puesto": e["puesto"],
                "fecha": d["fecha"], "hora_inicio": d["entrada"] or "", "hora_fin": d["salida"] or "",
                "horas_ordinarias": round(d["trabajadas"] - dobles - triples, 2), "horas_extra_dobles": round(dobles, 2),
                "horas_extra_triples": round(triples, 2), "horas_trabajadas": round(d["trabajadas"], 2),
                "descanso_horas": round(d["descanso"], 2), "incidencias": "; ".join(i["texto"] for i in d["incidencias"]),
                "modalidad": "teletrabajo" if d["teletrabajo"] else "presencial", "observaciones": "; ".join(obs)})
    return salida


def _reparto_extra(inf: dict) -> dict[str, tuple[float, float]]:
    import datetime as dt
    reparto: dict[str, tuple[float, float]] = {}
    for s in inf["semanas"]:
        ini = dt.date.fromisoformat(s["inicio"])
        fin = (ini + dt.timedelta(days=6)).isoformat()
        dias_sem = [d for d in inf["dias_todos"] if s["inicio"] <= d["fecha"] <= fin]
        dobles, triples = s["dobles"], s["triples"]
        # primero se asigna la extra diaria; si la semanal es mayor, el resto se carga a los últimos días trabajados
        pendientes = []
        for d in dias_sem:
            pendientes.append([d["fecha"], d["extra_dia"]])
        resto = s["extra"] - sum(p[1] for p in pendientes)
        for p in reversed(pendientes):
            if resto <= 0:
                break
            d = next(x for x in dias_sem if x["fecha"] == p[0])
            hueco = d["trabajadas"] - p[1]
            toma = min(hueco, resto)
            p[1] += toma
            resto -= toma
        for fecha, ext in pendientes:
            dd = min(ext, dobles)
            dobles -= dd
            tt = min(ext - dd, triples)
            triples -= tt
            reparto[fecha] = (dd, tt)
    return reparto


def a_csv(empresa: dict, informes: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS)
    w.writeheader()
    w.writerows(filas(empresa, informes))
    return ("\ufeff" + buf.getvalue()).encode("utf-8")       # BOM para que Excel respete los acentos


def a_json(empresa: dict, informes: list[dict], periodo: dict, verificacion: dict, actos: list[dict]) -> bytes:
    doc = {
        "documento": "Registro electrónico de la jornada laboral",
        "fundamento": "LFT art. 132 fr. XXXIV; Disposiciones de carácter general de la STPS (DOF 16-dic-2026)",
        "empleadora": {"razon_social": empresa["nombre"], "rfc": empresa["rfc"],
                       "registro_patronal": empresa["registro_patronal"], "domicilio": empresa.get("domicilio", "")},
        "periodo": periodo,
        "registros": filas(empresa, informes),
        "semanas": [{"numero": i["empleado"]["numero"], "nombre": i["empleado"]["nombre"], **s}
                    for i in informes for s in i["semanas"]],
        "actos": [{k: a[k] for k in ("seq", "id", "empleado_id", "tipo", "ocurrido", "registrado", "origen", "datos",
                                     "autor", "hash_prev", "hash")} for a in actos],
        "integridad": verificacion,
    }
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")


def huella(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _estilos():
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle("t", parent=base["Title"], fontSize=15, leading=18, spaceAfter=4, alignment=0),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontSize=9, leading=12, textColor=colors.HexColor("#4a5565")),
        "n": ParagraphStyle("n", parent=base["Normal"], fontSize=8.5, leading=11),
        "h": ParagraphStyle("h", parent=base["Heading3"], fontSize=11, leading=14, spaceBefore=8, spaceAfter=4),
        "chico": ParagraphStyle("c", parent=base["Normal"], fontSize=7.5, leading=9.5, textColor=colors.HexColor("#4a5565")),
    }


def a_pdf(empresa: dict, informes: list[dict], periodo: dict, verificacion: dict) -> bytes:
    buf = io.BytesIO()
    es = _estilos()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title="Registro electrónico de la jornada laboral",
                            author=empresa["nombre"])
    contenido = []
    for n, inf in enumerate(informes):
        e = inf["empleado"]
        if n:
            contenido.append(PageBreak())
        contenido += [
            Paragraph("Registro electrónico de la jornada laboral", es["titulo"]),
            Paragraph(f"{empresa['nombre']} · RFC {empresa['rfc'] or '—'} · Registro patronal "
                      f"{empresa['registro_patronal'] or '—'}", es["sub"]),
            Paragraph(f"<b>{e['nombre']}</b> · Núm. {e['numero']} · CURP {e['curp'] or '—'} · Puesto: {e['puesto'] or '—'}"
                      f" · Periodo del {periodo['desde']} al {periodo['hasta']}", es["sub"]),
            Spacer(1, 6)]
        extra = _reparto_extra(inf)
        datos = [["Fecha", "Inicio", "Fin", "Descanso", "Trabajadas", "Ordinarias", "Extra doble", "Extra triple",
                  "Incidencias y observaciones"]]
        for d in inf["dias"]:
            dob, tri = extra.get(d["fecha"], (0.0, 0.0))
            obs = ", ".join([i["texto"] for i in d["incidencias"]] + [x for x in (
                d["pendiente"], "registro alternativo" if d["alternativo"] else "",
                "con corrección" if d["corregido"] else "", "teletrabajo" if d["teletrabajo"] else "") if x])
            datos.append([d["fecha"], d["entrada"] or "—", d["salida"] or "—", horas_texto(d["descanso"]),
                          horas_texto(d["trabajadas"]), horas_texto(d["trabajadas"] - dob - tri), horas_texto(dob),
                          horas_texto(tri), Paragraph(obs, es["n"])])
        if len(datos) == 1:
            datos.append(["Sin registros en el periodo", "", "", "", "", "", "", "", ""])
        t = Table(datos, colWidths=[22 * mm, 16 * mm, 16 * mm, 18 * mm, 20 * mm, 20 * mm, 20 * mm, 20 * mm, 96 * mm],
                  repeatRows=1)
        t.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7efe9")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d3cc")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f9f8")])]))
        contenido.append(t)
        contenido.append(Paragraph("Resumen por semana", es["h"]))
        sem = [["Semana desde", "Trabajadas", "Límite ordinario", "Ordinarias", "Extra doble", "Extra triple", "Alertas"]]
        for s in inf["semanas"]:
            sem.append([s["inicio"], horas_texto(s["total"]), f"{s['limite']:.0f} h", horas_texto(s["ordinarias"]),
                        horas_texto(s["dobles"]), horas_texto(s["triples"]),
                        Paragraph("<br/>".join(s["alertas"]) or "—", es["n"])])
        t2 = Table(sem, colWidths=[24 * mm, 20 * mm, 24 * mm, 20 * mm, 20 * mm, 20 * mm, 120 * mm], repeatRows=1)
        t2.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7efe9")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d3cc"))]))
        contenido.append(t2)
    if not informes:
        contenido.append(Paragraph("No hay personas en este reporte.", es["n"]))
    contenido += [Spacer(1, 10), Paragraph(
        f"Integridad de la cadena de registros: {'íntegra' if verificacion['integra'] else 'CON PROBLEMAS: ' + verificacion['problema']}"
        f" · {verificacion['total']} actos · huella del último acto {verificacion.get('ultima_huella', '')[:32]}…", es["chico"]),
        Paragraph("Documento electrónico generado por el sistema de registro. Las correcciones se agregan como actos "
                  "nuevos con su motivo y autor; ningún registro se borra.", es["chico"])]
    doc.build(contenido)
    return buf.getvalue()


def paquete(empresa: dict, informes: list[dict], periodo: dict, verificacion: dict, actos: list[dict]) -> bytes:
    """ZIP para entregar a la autoridad laboral: JSON, CSV, PDF y un archivo con las huellas."""
    j = a_json(empresa, informes, periodo, verificacion, actos)
    c = a_csv(empresa, informes)
    p = a_pdf(empresa, informes, periodo, verificacion)
    nombre = f"registro_jornada_{periodo['desde']}_{periodo['hasta']}"
    huellas = (f"Huellas SHA-256 de los documentos ({empresa['nombre']}, {periodo['desde']} a {periodo['hasta']})\n\n"
               f"{huella(j)}  {nombre}.json\n{huella(c)}  {nombre}.csv\n{huella(p)}  {nombre}.pdf\n\n"
               f"Cadena de registros: {'íntegra' if verificacion['integra'] else verificacion['problema']}\n"
               f"Huella del último acto: {verificacion.get('ultima_huella', '')}\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{nombre}.json", j)
        z.writestr(f"{nombre}.csv", c)
        z.writestr(f"{nombre}.pdf", p)
        z.writestr("huellas.txt", huellas)
    return buf.getvalue()


def qr_svg(texto: str, borde: int = 2) -> str:
    """SVG nítido (un módulo = una unidad, sin antialias) para que cualquier cámara lo lea."""
    w = qr.QrCodeWidget(texto, barLevel="M")
    w.qr.make()
    filas = w.qr.modules
    n = len(filas)
    trazos = []
    for r, fila in enumerate(filas):
        c = 0
        while c < n:
            if fila[c]:
                ini = c
                while c < n and fila[c]:
                    c += 1
                trazos.append(f"M{ini + borde} {r + borde}h{c - ini}v1h-{c - ini}z")
            else:
                c += 1
    lado = n + 2 * borde
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lado} {lado}" shape-rendering="crispEdges">'
            f'<rect width="{lado}" height="{lado}" fill="#fff"/><path fill="#000" d="{"".join(trazos)}"/></svg>')
