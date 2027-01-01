"""Lee lo que exportan los checadores de huella, rostro o tarjeta (ZKTeco, Hikvision, Anviz y parecidos): quién marcó y cuándo.

(El mismo lector que usa Racha; aquí alimenta el libro de jornada.)

Acepta CSV, TXT y el archivo de registros de ZKTeco (attlog.dat, separado por tabuladores y sin encabezado), y Excel (.xlsx).
Cada lector nombra distinto sus columnas, así que se buscan por palabras: el número de la persona, su nombre, y la fecha y hora
(juntas en una columna o en dos).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import unicodedata

MAX_FILAS = 200_000


class ArchivoInvalido(ValueError):
    pass


def _plano(t) -> str:
    t = "".join(ch for ch in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


COL_ID = ("ac no", "no", "id", "user id", "userid", "user no", "id de usuario", "id usuario", "employee id", "id empleado",
          "no de empleado", "num de empleado", "numero de empleado", "numero", "num", "person id", "id persona", "pin", "badge",
          "enroll number", "enrollnumber", "card no", "no empleado", "clave", "codigo", "employee no", "personal id")
COL_NOMBRE = ("name", "nombre", "employee name", "nombre completo", "full name", "person name", "first name", "nombre del empleado")
COL_FECHAHORA = ("time", "date time", "datetime", "fecha hora", "fecha y hora", "check time", "checktime", "punch time",
                 "attendance time", "hora de marcaje", "marcaje", "registro", "date and time", "event time", "access time", "fecha hora de acceso")
COL_FECHA = ("date", "fecha", "dia", "attendance date")
COL_HORA = ("hora", "clock", "hour", "check in", "entrada")


def _busca(encabezados: list[str], opciones: tuple[str, ...], excluir: set[int] = frozenset()) -> int | None:
    planos = [_plano(h) for h in encabezados]
    for op in opciones:                       # coincidencia exacta primero, en el orden de preferencia
        for i, h in enumerate(planos):
            if i not in excluir and h == op:
                return i
    for op in opciones:
        if len(op) < 3:
            continue
        for i, h in enumerate(planos):
            if i not in excluir and op in h:
                return i
    return None


FORMATOS = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
            "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%dT%H:%M:%S", "%d.%m.%Y %H:%M:%S",
            "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%Y-%m-%d %I:%M:%S %p", "%Y-%m-%d %I:%M %p"]


def fecha_hora(valor, hora=None, dia_primero: bool = True) -> dt.datetime | None:
    """Convierte lo que venga (texto o fecha de Excel) a fecha y hora. En México el día va primero: 03/01 es 3 de enero."""
    if isinstance(valor, dt.datetime):
        d = valor
        if hora is not None:
            h = fecha_hora("2000-01-01 " + str(hora)) if not isinstance(hora, (dt.time, dt.datetime)) else hora
            if h is None:
                return None
            d = dt.datetime.combine(valor.date(), h.time() if isinstance(h, dt.datetime) else h)
        return d.replace(tzinfo=None)
    if isinstance(valor, dt.date):
        return fecha_hora(dt.datetime.combine(valor, dt.time()), hora) if hora is not None else None
    texto = str(valor or "").strip()
    if hora is not None:
        texto += " " + (hora.strftime("%H:%M:%S") if isinstance(hora, (dt.time, dt.datetime)) else str(hora).strip())
    texto = re.sub(r"\s+", " ", texto)
    texto = re.sub(r"\b([ap])\.?\s?m\.?", lambda m: m.group(1).upper() + "M", texto, flags=re.I)   # "7:05 p. m." -> "7:05 PM"
    texto = re.sub(r"\.\d+$", "", texto)                                                            # milisegundos
    formatos = FORMATOS if dia_primero else [f.replace("%d/%m", "%m/%d") if f.startswith("%d/%m") else f for f in FORMATOS]
    for f in formatos:
        try:
            return dt.datetime.strptime(texto, f)
        except ValueError:
            continue
    return None


def _filas_texto(contenido: bytes) -> list[list[str]]:
    for cod in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            texto = contenido.decode(cod)
            if cod == "utf-16" and not contenido[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            break
        except UnicodeDecodeError:
            continue
    lineas = [ln for ln in texto.splitlines() if ln.strip()]
    if not lineas:
        raise ArchivoInvalido("El archivo está vacío.")
    muestra = "\n".join(lineas[:20])
    if "\t" in muestra:
        sep = "\t"
    else:
        try:
            sep = csv.Sniffer().sniff(muestra, delimiters=",;|").delimiter
        except csv.Error:
            sep = ","
    return [[c.strip() for c in fila] for fila in csv.reader(lineas, delimiter=sep)]


def _hojas_excel(contenido: bytes) -> list[list[list]]:
    """Todas las hojas del libro, en orden, cada una como lista de filas con datos."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ArchivoInvalido("No se pudo abrir el Excel. Guárdalo como .xlsx o .csv e inténtalo otra vez.") from e
    return [[list(f) for f in ws.iter_rows(values_only=True) if any(v not in (None, "") for v in f)] for ws in wb.worksheets]


def _filas_excel(contenido: bytes) -> list[list]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ArchivoInvalido("No se pudo abrir el Excel. Guárdalo como .xlsx o .csv e inténtalo otra vez.") from e
    mejor: list[list] = []
    for ws in wb.worksheets:                  # la hoja con más filas suele ser la de registros
        filas = [list(f) for f in ws.iter_rows(values_only=True) if any(v not in (None, "") for v in f)]
        if len(filas) > len(mejor):
            mejor = filas
        if len(mejor) > MAX_FILAS:
            break
    return mejor


def lee(contenido: bytes, nombre_archivo: str) -> dict:
    """Devuelve las marcas encontradas: [(id, nombre, fecha y hora)], qué columnas se usaron y avisos."""
    nombre_archivo = (nombre_archivo or "").lower()
    if nombre_archivo.endswith(".xls"):
        raise ArchivoInvalido("Ese Excel es del formato viejo (.xls). Ábrelo y guárdalo como .xlsx o como .csv.")
    if contenido[:2] == b"PK" or nombre_archivo.endswith((".xlsx", ".xlsm")):
        filas = _filas_excel(contenido)
    else:
        filas = _filas_texto(contenido)
    if len(filas) > MAX_FILAS:
        raise ArchivoInvalido(f"El archivo tiene más de {MAX_FILAS:,} filas. Exporta un periodo más corto.")

    # ¿Hay encabezado? Se busca en las primeras 15 filas una con columna de número y de fecha.
    enc_fila, cols = None, None
    for i, fila in enumerate(filas[:15]):
        textos = [str(v or "") for v in fila]
        if any(isinstance(v, (dt.date, dt.datetime)) for v in fila):
            continue
        c_id = _busca(textos, COL_ID)
        c_fh = _busca(textos, COL_FECHAHORA, {c_id} if c_id is not None else set())
        usados = {x for x in (c_id, c_fh) if x is not None}
        c_f = _busca(textos, COL_FECHA, usados) if c_fh is None else None
        c_h = _busca(textos, COL_HORA, usados | ({c_f} if c_f is not None else set())) if c_f is not None else None
        if c_id is not None and (c_fh is not None or (c_f is not None and c_h is not None)):
            c_n = _busca(textos, COL_NOMBRE, {x for x in (c_id, c_fh, c_f, c_h) if x is not None})
            if c_fh is not None:
                # "Time" a veces trae solo la hora y la fecha viene en otra columna (Anviz y otros)
                c_dia = _busca(textos, COL_FECHA, {x for x in (c_id, c_fh, c_n) if x is not None})
                prueba = next((f for f in filas[i + 1:i + 6] if c_fh < len(f) and f[c_fh] not in (None, "")), None)
                if c_dia is not None and prueba is not None and fecha_hora(prueba[c_fh]) is None:
                    c_f, c_h, c_fh = c_dia, c_fh, None
            enc_fila, cols = i, {"id": c_id, "nombre": c_n, "fechahora": c_fh, "fecha": c_f, "hora": c_h, "titulos": textos}
            break
    if cols is None:
        # sin encabezado: el de ZKTeco (attlog.dat) trae número y luego fecha y hora
        primera = filas[0]
        if len(primera) >= 2 and fecha_hora(primera[1]):
            cols = {"id": 0, "nombre": None, "fechahora": 1, "fecha": None, "hora": None, "titulos": None}
            enc_fila = -1
        else:
            raise ArchivoInvalido("No encontramos las columnas del número de la persona y de la fecha y hora. "
                                  "Exporta el reporte de registros (no el de horarios) en CSV o Excel.")

    datos = filas[enc_fila + 1:]
    # si alguna fecha trae un número mayor a 12 en el segundo lugar (01/25/2027), el archivo va con el mes primero
    dia_primero = True
    for f in datos[:500]:
        v = f[cols["fechahora"]] if cols["fechahora"] is not None and cols["fechahora"] < len(f) else (f[cols["fecha"]] if cols["fecha"] is not None and cols["fecha"] < len(f) else None)
        m = re.match(r"\s*(\d{1,2})[/-](\d{1,2})[/-]\d{4}", str(v or ""))
        if m and int(m.group(2)) > 12:
            dia_primero = False
            break
    marcas, malas = [], 0
    for f in datos:
        try:
            ident = f[cols["id"]]
            if cols["fechahora"] is not None:
                momento = fecha_hora(f[cols["fechahora"]], dia_primero=dia_primero)
            else:
                momento = fecha_hora(f[cols["fecha"]], f[cols["hora"]], dia_primero=dia_primero)
        except IndexError:
            malas += 1
            continue
        ident = str(ident if ident is not None else "").strip()
        if isinstance(f[cols["id"]], float) and f[cols["id"]].is_integer():
            ident = str(int(f[cols["id"]]))
        ident = re.sub(r"^0+(?=\d)", "", ident)                 # "0012" y "12" son la misma persona
        if not ident or momento is None:
            malas += 1
            continue
        nombre = str(f[cols["nombre"]] or "").strip() if cols["nombre"] is not None and cols["nombre"] < len(f) else ""
        marcas.append((ident, nombre, momento))
    if not marcas:
        raise ArchivoInvalido("No pudimos leer ninguna fecha y hora del archivo.")
    titulos = cols["titulos"]
    usadas = {k: (titulos[v] if titulos and v is not None else None) for k, v in cols.items() if k != "titulos"}
    return {"marcas": marcas, "columnas": usadas, "ignoradas": malas, "dia_primero": dia_primero}
