"""Límites legales de la jornada (reforma a la LFT publicada el 1 de mayo de 2026) y calendario del registro
electrónico (Disposiciones de la STPS, DOF 16 de diciembre de 2026).

Están en un solo lugar para poder actualizarlos si la autoridad cambia algo.
"""
from __future__ import annotations

import datetime as dt

# Jornada ordinaria máxima por semana, según el año (Transitorio de la reforma)
JORNADA_SEMANAL = {2026: 48, 2027: 46, 2028: 44, 2029: 42, 2030: 40}
# Horas extra por semana que se pagan al doble (art. 66-67 LFT y su transitorio)
TOPE_DOBLE = {2026: 9, 2027: 9, 2028: 10, 2029: 11, 2030: 12}
TRIPLE_MAX_SEMANA = 4          # lo que exceda el tope, hasta 4 horas, se paga al triple (art. 68)
EXTRA_MAX_DIA = 4              # hasta 4 horas extra por día
DIAS_EXTRA_MAX = 4             # en un máximo de 4 días por semana
TOTAL_MAX_DIA = 12             # jornada ordinaria + extraordinaria nunca más de 12 horas en un día
JORNADA_DIARIA = {"diurna": 8.0, "nocturna": 7.0, "mixta": 7.5}   # art. 61 LFT

FUENTE = ("Reforma a la Ley Federal del Trabajo (DOF 1 de mayo de 2026) y Disposiciones de carácter general del "
          "Registro Electrónico de la Jornada Laboral (DOF 16 de diciembre de 2026).")

# Exenciones del registro electrónico (Disposición Quinta). Solo eximen del registro, no de los límites.
EXENCIONES = {
    "": "No exento: registra su jornada",
    "XIV": "Agente de comercio, vendedor o promotor que trabaja fuera del local (fr. XIV)",
    "XV": "Personal de confianza o mando: director, gerente, jefe de departamento, supervisor (fr. XV)",
    "VII-IX": "Trabajo a domicilio, del hogar o industria familiar (fr. IX a XI)",
    "II-VI": "Transporte, buques, aviación, ferrocarril o maniobras (fr. II a VI)",
    "OTRA": "Otro trabajo especial del Título Sexto de la LFT",
}

# Cuándo empieza la obligación según el tamaño (Transitorio Segundo)
CALENDARIO = [
    (251, dt.date(2027, 5, 1), "Grande (251 o más personas)"),
    (51, dt.date(2029, 1, 1), "Mediana (51 a 250 personas)"),
    (11, dt.date(2030, 1, 1), "Pequeña (11 a 50 personas)"),
]


def anio_regla(d: dt.date) -> int:
    return min(max(d.year, 2026), 2030)


def jornada_semanal(d: dt.date) -> float:
    return float(JORNADA_SEMANAL[anio_regla(d)])


def tope_doble(d: dt.date) -> float:
    return float(TOPE_DOBLE[anio_regla(d)])


def obligacion(trabajadores: int) -> dict:
    """A partir de cuándo la empresa debe llevar el registro electrónico."""
    if trabajadores <= 10:
        return {"tamano": "Microempresa (1 a 10 personas)", "fecha": None, "exenta": True,
                "texto": "Exenta del registro electrónico (Disposición Quinta, fr. I). Puede usarlo de forma "
                         "voluntaria y debe respetar los límites de jornada y horas extra."}
    for minimo, fecha, nombre in CALENDARIO:
        if trabajadores >= minimo:
            return {"tamano": nombre, "fecha": fecha.isoformat(), "exenta": False,
                    "texto": f"Obligada a partir del {fecha.day} de "
                             f"{['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'][fecha.month-1]}"
                             f" de {fecha.year}."}
    raise AssertionError


# Multa por no llevar el registro electrónico o no entregarlo a la autoridad (LFT art. 994 fr. IV Bis)
MULTA_REGISTRO_UMA = (250, 5000)
# Valor diario de la UMA publicado por el INEGI para 2026 (vigente hasta el 31 de enero de 2027). Actualízalo cada febrero.
UMA = {"valor": 117.31, "vigencia": "2026 (hasta el 31 de enero de 2027)"}
