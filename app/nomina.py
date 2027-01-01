"""Cruce del registro de jornada con la nómina timbrada (CFDI con complemento de Nómina 1.2).

Lee los XML que la empresa ya timbra, toma las horas extra pagadas (percepción 019, nodos HorasExtra con
TipoHoras 01 = dobles, 02 = triples) y las compara con las horas extra que muestra el registro de jornada en el
mismo periodo. Una diferencia es un riesgo:

- Pagó MENOS de lo registrado: la persona puede reclamar esas horas y la inspección lo ve al comparar.
- Pagó MÁS de lo registrado (o sin registro): el pago de horas extra queda sin soporte ante una revisión.
- Horas extra registradas que no aparecen en ninguna nómina.

Cada semana se cuenta en el periodo de pago que contiene la mayoría de sus días, para no contarla dos veces cuando
la nómina es quincenal o mensual.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import xml.etree.ElementTree as ET
import zipfile

from . import reglas

NS_NOMINA = "http://www.sat.gob.mx/nomina12"
NS_TFD = "http://www.sat.gob.mx/TimbreFiscalDigital"
TOLERANCIA = 0.5            # horas de diferencia que se consideran redondeo
MAX_XML = 2_000_000         # bytes por archivo
MAX_ARCHIVOS = 5000


class ErrorNomina(Exception):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _busca(nodo: ET.Element, nombre: str, ns: str | None = None) -> list[ET.Element]:
    return [n for n in nodo.iter() if _local(n.tag) == nombre and (ns is None or n.tag.startswith("{" + ns))]


def _num(v: str | None) -> float:
    try:
        return float(v or 0)
    except ValueError:
        return 0.0


def lee_cfdi(contenido: bytes) -> list[dict]:
    """Un CFDI puede traer uno o más complementos de nómina; regresa uno por complemento."""
    if len(contenido) > MAX_XML:
        raise ErrorNomina("El archivo es demasiado grande para ser un CFDI.")
    if b"<!DOCTYPE" in contenido[:2000] or b"<!ENTITY" in contenido[:5000]:
        raise ErrorNomina("El XML trae declaraciones no permitidas.")
    try:
        raiz = ET.fromstring(contenido)
    except ET.ParseError as e:
        raise ErrorNomina(f"No es un XML válido ({e}).") from e
    if _local(raiz.tag) != "Comprobante":
        raise ErrorNomina("No es un CFDI (no empieza con Comprobante).")
    nominas = _busca(raiz, "Nomina", NS_NOMINA)
    if not nominas:
        raise ErrorNomina("El CFDI no tiene complemento de nómina.")
    tfd = next(iter(_busca(raiz, "TimbreFiscalDigital", NS_TFD)), None)
    uuid = (tfd.get("UUID") if tfd is not None else "") or ""
    emisor = next((n for n in raiz if _local(n.tag) == "Emisor"), None)
    receptor_cfdi = next((n for n in raiz if _local(n.tag) == "Receptor"), None)
    huella = hashlib.sha256(contenido).hexdigest()
    salida = []
    for i, nom in enumerate(nominas):
        rec = next((n for n in nom if _local(n.tag) == "Receptor"), None)
        emi = next((n for n in nom if _local(n.tag) == "Emisor"), None)
        dobles = triples = simples = importe = 0.0
        for per in _busca(nom, "Percepcion", NS_NOMINA):
            if per.get("TipoPercepcion") != "019":
                continue
            importe += _num(per.get("ImporteGravado")) + _num(per.get("ImporteExento"))
            for he in _busca(per, "HorasExtra", NS_NOMINA):
                h = _num(he.get("HorasExtra"))
                tipo = he.get("TipoHoras")
                if tipo == "01":
                    dobles += h
                elif tipo == "02":
                    triples += h
                else:
                    simples += h
        try:
            inicio = dt.date.fromisoformat(nom.get("FechaInicialPago", ""))
            fin = dt.date.fromisoformat(nom.get("FechaFinalPago", ""))
        except ValueError as e:
            raise ErrorNomina("El complemento de nómina no tiene fechas de periodo válidas.") from e
        if fin < inicio or (fin - inicio).days > 62:
            raise ErrorNomina("El periodo de pago no es válido.")
        salida.append({
            "uuid": (uuid.upper() or huella[:32]) + (f"-{i + 1}" if len(nominas) > 1 else ""),
            "rfc_emisor": (emisor.get("Rfc") if emisor is not None else "") or "",
            "registro_patronal": (emi.get("RegistroPatronal") if emi is not None else "") or "",
            "curp": ((rec.get("Curp") if rec is not None else "") or "").upper(),
            "num_empleado": ((rec.get("NumEmpleado") if rec is not None else "") or "").strip(),
            "nombre": (receptor_cfdi.get("Nombre") if receptor_cfdi is not None else "") or "",
            "fecha_pago": nom.get("FechaPago", ""),
            "inicio": inicio.isoformat(), "fin": fin.isoformat(),
            "dobles": round(dobles, 2), "triples": round(triples, 2), "simples": round(simples, 2),
            "importe_extra": round(importe, 2), "huella": huella,
        })
    return salida


def archivos(nombre: str, contenido: bytes) -> list[tuple[str, bytes]]:
    """Un XML suelto o un ZIP con muchos XML (como los descarga el SAT o el sistema de nómina)."""
    if nombre.lower().endswith(".zip") or contenido[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(contenido))
        except zipfile.BadZipFile as e:
            raise ErrorNomina(f"{nombre}: el ZIP está dañado.") from e
        salida = []
        for info in z.infolist():
            if info.is_dir() or not info.filename.lower().endswith(".xml"):
                continue
            if info.file_size > MAX_XML:
                continue
            salida.append((info.filename.rsplit("/", 1)[-1], z.read(info)))
            if len(salida) > MAX_ARCHIVOS:
                raise ErrorNomina(f"El ZIP trae más de {MAX_ARCHIVOS} archivos; divídelo en partes.")
        return salida
    return [(nombre, contenido)]


def semana_del_periodo(inicio_semana: dt.date, inicio: dt.date, fin: dt.date) -> bool:
    """La semana cuenta en el periodo si la mayoría de sus 7 días caen dentro de él."""
    dias = sum(1 for k in range(7) if inicio <= inicio_semana + dt.timedelta(days=k) <= fin)
    return dias >= 4


def tarifa_hora(empleado: dict, cfdi: dict | None = None) -> float | None:
    if empleado.get("salario_diario"):
        return empleado["salario_diario"] / reglas.JORNADA_DIARIA.get(empleado.get("jornada_tipo", "diurna"), 8.0)
    if cfdi and cfdi["importe_extra"] and (cfdi["dobles"] or cfdi["triples"]):
        return cfdi["importe_extra"] / (2 * cfdi["dobles"] + 3 * cfdi["triples"])
    return None


def compara(cfdi: dict, registradas: dict, empleado: dict | None) -> dict:
    """Compara lo pagado en un CFDI con lo registrado en sus semanas."""
    fila = {**cfdi, "reg_dobles": round(registradas["dobles"], 2), "reg_triples": round(registradas["triples"], 2),
            "semanas": registradas["semanas"]}
    if empleado is None:
        fila.update(tipo="sin_persona", severidad="media",
                    texto="No hay nadie en el registro con esa CURP o número de empleado.", monto=None)
        return fila
    fila["empleado_id"], fila["empleado"] = empleado["id"], empleado["nombre"]
    dif_d = round(cfdi["dobles"] - registradas["dobles"], 2)
    dif_t = round(cfdi["triples"] - registradas["triples"], 2)
    fila["dif_dobles"], fila["dif_triples"] = dif_d, dif_t
    tarifa = tarifa_hora(empleado, cfdi)
    if abs(dif_d) <= TOLERANCIA and abs(dif_t) <= TOLERANCIA:
        fila.update(tipo="cuadra", severidad="ok", texto="Lo pagado coincide con el registro.", monto=0.0)
    elif dif_d < -TOLERANCIA or dif_t < -TOLERANCIA:
        faltan_d, faltan_t = max(0.0, -dif_d), max(0.0, -dif_t)
        monto = round(tarifa * (2 * faltan_d + 3 * faltan_t), 2) if tarifa else None
        fila.update(tipo="de_menos", severidad="alta", monto=monto,
                    texto=f"Se pagaron {faltan_d + faltan_t:.1f} h extra menos de las registradas. La persona puede "
                          "reclamarlas y la inspección lo detecta al comparar registro y recibos.")
    else:
        sobran = max(0.0, dif_d) + max(0.0, dif_t)
        sin_registro = registradas["dobles"] + registradas["triples"] == 0
        fila.update(tipo="de_mas", severidad="media", monto=None,
                    texto=(f"Se pagaron {sobran:.1f} h extra que el registro no muestra"
                           + (" (no hay horas extra registradas en el periodo)" if sin_registro else "")
                           + ". Ese pago queda sin soporte si lo revisan."))
    return fila


RESUMEN_VACIO = {"cfdi": 0, "cuadran": 0, "de_menos": 0, "de_mas": 0, "sin_persona": 0, "sin_nomina": 0,
                 "horas_de_menos": 0.0, "monto_de_menos": 0.0, "horas_sin_nomina": 0.0}


def resume(filas: list[dict]) -> dict:
    r = dict(RESUMEN_VACIO)
    for f in filas:
        if f["tipo"] != "sin_nomina":
            r["cfdi"] += 1
        r[{"cuadra": "cuadran"}.get(f["tipo"], f["tipo"])] += 1
        if f["tipo"] == "de_menos":
            r["horas_de_menos"] += max(0.0, -f["dif_dobles"]) + max(0.0, -f["dif_triples"])
            r["monto_de_menos"] += f["monto"] or 0.0
        if f["tipo"] == "sin_nomina":
            r["horas_sin_nomina"] += f["reg_dobles"] + f["reg_triples"]
    for k in ("horas_de_menos", "monto_de_menos", "horas_sin_nomina"):
        r[k] = round(r[k], 2)
    return r
