"""Fechas y horas en la zona de cada empresa."""
from __future__ import annotations

import datetime as dt
import os
from functools import lru_cache

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


@lru_cache(maxsize=32)
def zona(nombre: str) -> dt.tzinfo:
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(nombre)
    except Exception:            # Windows sin base de zonas: México centro no tiene horario de verano desde 2022
        return dt.timezone(dt.timedelta(hours=-6), "CST")


def ahora(z: str = "America/Mexico_City") -> dt.datetime:
    # JORNADA_DESFASE_HORAS solo sirve para demostraciones y pruebas (mover el reloj del sistema)
    desfase = float(os.environ.get("JORNADA_DESFASE_HORAS") or 0)
    return (dt.datetime.now(zona(z)) + dt.timedelta(hours=desfase)).replace(microsecond=0)


def ahora_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def a_texto(d: dt.datetime) -> str:
    return d.replace(microsecond=0).isoformat()


def de_texto(t: str, z: str = "America/Mexico_City") -> dt.datetime:
    d = dt.datetime.fromisoformat(t)
    if d.tzinfo is None:
        d = d.replace(tzinfo=zona(z))
    return d


def inicio_semana(dia: dt.date, primer_dia: int = 0) -> dt.date:
    return dia - dt.timedelta(days=(dia.weekday() - primer_dia) % 7)


def fecha_larga(d: dt.date) -> str:
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def hora(d: dt.datetime) -> str:
    return d.strftime("%H:%M")


def horas_texto(h: float) -> str:
    minutos = round(h * 60)
    return f"{minutos // 60}:{minutos % 60:02d}"
