"""Convierte los marcajes crudos de un checador (solo "quién y a qué hora") en entradas, salidas y descansos.

Los checadores no dicen si un marcaje es entrada o salida. Se agrupan los marcajes de cada persona en turnos:
- si el turno está abierto (número impar de marcajes), el siguiente marcaje lo cierra si llega antes de 16 horas;
  así un turno nocturno que cruza la medianoche queda junto;
- si está cerrado, un marcaje a menos de 3 horas es el regreso de un descanso; más tarde, empieza otro turno.
Dentro del turno, el primero es la entrada, el último la salida y los de en medio, en pares, inicio y fin de descanso.
Los marcajes repetidos con menos de 2 minutos de diferencia se toman como uno solo.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

TURNO_MAXIMO = dt.timedelta(hours=16)
REGRESO_DESCANSO = dt.timedelta(hours=3)
REPETIDO = dt.timedelta(minutes=2)


def sin_ceros(ident: str) -> str:
    ident = str(ident or "").strip()
    return ident.lstrip("0") or ident


def turnos(momentos: list[dt.datetime]) -> list[list[dt.datetime]]:
    salida: list[list[dt.datetime]] = []
    for m in sorted(momentos):
        if salida and m - salida[-1][-1] < REPETIDO:
            continue
        if salida:
            hueco = m - salida[-1][-1]
            abierto = len(salida[-1]) % 2 == 1
            if (abierto and hueco < TURNO_MAXIMO) or (not abierto and hueco < REGRESO_DESCANSO):
                salida[-1].append(m)
                continue
        salida.append([m])
    return salida


def tipos(turno: list[dt.datetime]) -> list[tuple[str, dt.datetime]]:
    if len(turno) == 1:
        return [("entrada", turno[0])]
    medio = turno[1:-1]
    pares = [("inicio_descanso" if i % 2 == 0 else "fin_descanso", m) for i, m in enumerate(medio)]
    if len(medio) % 2:               # un descanso sin regreso: el último de en medio se descarta por ambiguo
        pares = pares[:-1]
    return [("entrada", turno[0]), *pares, ("salida", turno[-1])]


def agrupa(marcas: list[tuple[str, str, dt.datetime]], empleados: dict[str, dict]) -> dict:
    """marcas: [(id del checador, nombre, fecha y hora)]. empleados: número sin ceros → empleado.

    Regresa los actos a registrar por persona y a quién no se pudo relacionar."""
    por_id: dict[str, list[dt.datetime]] = defaultdict(list)
    nombres: dict[str, str] = {}
    for ident, nombre, momento in marcas:
        k = sin_ceros(ident)
        por_id[k].append(momento)
        nombres.setdefault(k, nombre)
    actos, desconocidos = [], []
    for k, momentos in por_id.items():
        emp = empleados.get(k)
        if emp is None:
            desconocidos.append({"id": k, "nombre": nombres.get(k, ""), "marcas": len(momentos)})
            continue
        for t in turnos(momentos):
            for tipo, m in tipos(t):
                actos.append({"empleado_id": emp["id"], "empleado": emp["nombre"], "tipo": tipo, "momento": m})
    actos.sort(key=lambda a: (a["momento"], a["empleado"]))
    return {"actos": actos, "desconocidos": sorted(desconocidos, key=lambda d: -d["marcas"])}
