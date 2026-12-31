"""Convierte los actos del libro en días y semanas de trabajo: horas ordinarias, extra al doble y al triple,
incidencias y alertas."""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from . import reglas
from .cadena import MARCAJES
from .tiempo import DIAS, MESES, ahora, de_texto, inicio_semana

INCIDENCIAS = {
    "vacaciones": "Vacaciones",
    "incapacidad": "Incapacidad",
    "falta_justificada": "Falta justificada",
    "permiso": "Permiso",
    "comision": "Comisión fuera del centro de trabajo",
    "falta": "Falta injustificada",
    "falla_tecnica": "Falla técnica del sistema",
    "omision": "Omisión de registro",
    "dia_descanso_trabajado": "Trabajó en su día de descanso",
}


def vigentes(actos: list[dict]) -> tuple[list[dict], list[dict]]:
    """Aplica las anulaciones: regresa (marcajes vigentes, incidencias vigentes). Los anulados siguen en el libro."""
    anulados = {a["datos"].get("anula") for a in actos if a["tipo"] == "anulacion"}
    marcajes = [a for a in actos if a["tipo"] in MARCAJES and a["id"] not in anulados]
    incidencias = [a for a in actos if a["tipo"] == "incidencia" and a["id"] not in anulados]
    return marcajes, incidencias


def _horas(a: dt.datetime, b: dt.datetime) -> float:
    return max(0.0, (b - a).total_seconds() / 3600)


def timedelta_horas(a: dt.datetime, b: dt.datetime) -> float:
    return (b - a).total_seconds() / 3600


def corta(fecha: str) -> str:
    d = dt.date.fromisoformat(fecha)
    return f"{DIAS[d.weekday()][:3]} {d.day} {MESES[d.month - 1][:3]}"


def dias(actos: list[dict], zona: str, jornada_tipo: str = "diurna", momento: dt.datetime | None = None) -> dict[str, dict]:
    """Agrupa los marcajes por día (el día de la entrada, aunque la salida sea después de medianoche).

    Una jornada abierta de las últimas 16 horas se cuenta como «en curso» hasta este momento, no como pendiente."""
    momento = momento or ahora(zona)
    marcajes, incidencias = vigentes(actos)
    marcajes.sort(key=lambda a: (a["ocurrido"], a["seq"]))
    resultado: dict[str, dict] = {}

    def dia(fecha: str) -> dict:
        return resultado.setdefault(fecha, {
            "fecha": fecha, "entrada": None, "salida": None, "trabajadas": 0.0, "descanso": 0.0, "tramos": [],
            "incidencias": [], "pendiente": "", "alternativo": False, "corregido": False, "teletrabajo": False,
            "fuera_de_zona": False, "en_curso": False, "marcajes": []})

    abierto: dt.datetime | None = None
    fecha_abierta = ""
    descanso_desde: dt.datetime | None = None
    for m in marcajes:
        t = de_texto(m["ocurrido"], zona)
        fecha = fecha_abierta if abierto and m["tipo"] != "entrada" else t.date().isoformat()
        d = dia(fecha)
        d["marcajes"].append({"id": m["id"], "tipo": m["tipo"], "hora": t.strftime("%H:%M"), "ocurrido": m["ocurrido"],
                              "origen": m["origen"], "modalidad": m["datos"].get("modalidad", "presencial"),
                              "fuera_de_zona": bool(m["datos"].get("fuera_de_zona")), "motivo": m["datos"].get("motivo", "")})
        d["alternativo"] |= m["origen"] == "alternativo"
        d["corregido"] |= m["origen"] == "correccion"
        d["teletrabajo"] |= m["datos"].get("modalidad") == "teletrabajo"
        d["fuera_de_zona"] |= bool(m["datos"].get("fuera_de_zona"))
        if m["tipo"] == "entrada":
            if abierto:            # dos entradas seguidas: el tramo anterior quedó sin salida
                dia(fecha_abierta)["pendiente"] = "Falta registrar una salida"
            abierto, fecha_abierta, descanso_desde = t, fecha, None
            d["entrada"] = d["entrada"] or t.strftime("%H:%M")
        elif m["tipo"] == "salida":
            if not abierto:
                d["pendiente"] = "Hay una salida sin entrada"
                continue
            fin = t
            if descanso_desde:      # olvidó marcar el fin del descanso: se cierra al salir
                d["descanso"] += _horas(descanso_desde, fin)
                descanso_desde = None
            d["trabajadas"] += _horas(abierto, fin)
            d["tramos"].append([abierto.strftime("%H:%M"), fin.strftime("%H:%M")])
            d["salida"] = fin.strftime("%H:%M")
            abierto = None
        elif m["tipo"] == "inicio_descanso" and abierto:
            descanso_desde = t
        elif m["tipo"] == "fin_descanso" and descanso_desde:
            d["descanso"] += _horas(descanso_desde, t)
            descanso_desde = None
    if abierto:
        d = dia(fecha_abierta)
        if timedelta_horas(abierto, momento) < 16:
            d["en_curso"] = True
            d["trabajadas"] += _horas(abierto, momento)
            if descanso_desde:
                d["descanso"] += _horas(descanso_desde, momento)
        else:
            d["pendiente"] = "Falta registrar la salida"

    for inc in incidencias:
        desde = dt.date.fromisoformat(inc["datos"]["desde"])
        hasta = dt.date.fromisoformat(inc["datos"].get("hasta") or inc["datos"]["desde"])
        while desde <= hasta:
            dia(desde.isoformat())["incidencias"].append({"id": inc["id"], "clase": inc["datos"]["clase"],
                                                          "texto": INCIDENCIAS.get(inc["datos"]["clase"], inc["datos"]["clase"]),
                                                          "nota": inc["datos"].get("nota", "")})
            desde += dt.timedelta(days=1)

    limite_dia = reglas.JORNADA_DIARIA.get(jornada_tipo, 8.0)
    for d in resultado.values():
        d["trabajadas"] = round(max(0.0, d["trabajadas"] - d["descanso"]), 4)
        d["descanso"] = round(d["descanso"], 4)
        d["extra_dia"] = round(max(0.0, d["trabajadas"] - limite_dia), 4)
    return dict(sorted(resultado.items()))


def semana(dias_semana: list[dict], inicio: dt.date, jornada_tipo: str = "diurna", menor: bool = False,
           salario_diario: float | None = None) -> dict:
    total = round(sum(d["trabajadas"] for d in dias_semana), 4)
    limite = reglas.jornada_semanal(inicio)
    tope = reglas.tope_doble(inicio)
    # La LFT (art. 59) permite repartir las horas de la semana para descansar el sábado: un día solo genera extra
    # si pasa de la jornada diaria o del reparto de la jornada semanal entre los días trabajados, lo que sea mayor.
    trabajados = [d for d in dias_semana if d["trabajadas"] > 0]
    umbral = max(reglas.JORNADA_DIARIA.get(jornada_tipo, 8.0), limite / max(len(trabajados), 1))
    for d in dias_semana:
        d["extra_dia"] = round(max(0.0, d["trabajadas"] - umbral), 4)
    extra = max(sum(d["extra_dia"] for d in dias_semana), total - limite, 0.0)
    extra = round(min(extra, total), 4)
    dobles = round(min(extra, tope), 4)
    triples = round(extra - dobles, 4)
    ordinarias = round(total - extra, 4)
    alertas = []
    if triples > reglas.TRIPLE_MAX_SEMANA:
        alertas.append(f"Rebasa el máximo legal de horas extra: {extra:.1f} h esta semana "
                       f"(máximo {tope:.0f} al doble + {reglas.TRIPLE_MAX_SEMANA} al triple).")
    elif triples > 0:
        alertas.append(f"{triples:.1f} h extra se pagan al triple porque pasan del tope de {tope:.0f} h.")
    dias_con_extra = [d for d in dias_semana if d["extra_dia"] > 0]
    if len(dias_con_extra) > reglas.DIAS_EXTRA_MAX:
        alertas.append(f"Hubo horas extra en {len(dias_con_extra)} días; el máximo son {reglas.DIAS_EXTRA_MAX} por semana.")
    for d in dias_semana:
        if d["extra_dia"] > reglas.EXTRA_MAX_DIA:
            alertas.append(f"El {corta(d['fecha'])} hizo {d['extra_dia']:.1f} h extra; el máximo son {reglas.EXTRA_MAX_DIA} por día.")
        if d["trabajadas"] > reglas.TOTAL_MAX_DIA:
            alertas.append(f"El {corta(d['fecha'])} trabajó {d['trabajadas']:.1f} h; la ley no permite más de "
                           f"{reglas.TOTAL_MAX_DIA} en un día.")
        if d["pendiente"]:
            alertas.append(f"{corta(d['fecha']).capitalize()}: {d['pendiente'].lower()}.")
    if menor and extra > 0:
        alertas.append("Es menor de edad: la ley prohíbe que haga horas extra.")
    pago = None
    if salario_diario:
        por_hora = salario_diario / reglas.JORNADA_DIARIA.get(jornada_tipo, 8.0)
        pago = round(por_hora * 2 * dobles + por_hora * 3 * triples, 2)
    return {"inicio": inicio.isoformat(), "total": total, "ordinarias": ordinarias, "extra": extra, "dobles": dobles,
            "triples": triples, "limite": limite, "tope_doble": tope, "alertas": alertas, "pago_extra_estimado": pago}


def resumen(actos: list[dict], empleado: dict, zona: str, desde: dt.date, hasta: dt.date, primer_dia: int = 0) -> dict:
    """Días y semanas de un empleado entre dos fechas (inclusive)."""
    todos = dias(actos, zona, empleado.get("jornada_tipo", "diurna"))
    en_rango = {f: d for f, d in todos.items() if desde.isoformat() <= f <= hasta.isoformat()}
    por_semana: dict[dt.date, list[dict]] = defaultdict(list)
    for f, d in todos.items():
        ini = inicio_semana(dt.date.fromisoformat(f), primer_dia)
        if inicio_semana(desde, primer_dia) <= ini <= hasta:
            por_semana[ini].append(d)
    semanas = [semana(ds, ini, empleado.get("jornada_tipo", "diurna"), bool(empleado.get("menor")),
                      empleado.get("salario_diario")) for ini, ds in sorted(por_semana.items())]
    return {"dias": list(en_rango.values()), "semanas": semanas,
            "dias_todos": [d for ds in por_semana.values() for d in ds],
            "totales": {k: round(sum(s[k] for s in semanas), 2) for k in ("total", "ordinarias", "dobles", "triples")}}
