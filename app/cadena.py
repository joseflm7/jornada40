"""Libro de registros encadenado.

Cada acto (entrada, salida, corrección, incidencia, aclaración, aceptación del convenio...) guarda la huella SHA-256
del acto anterior de la misma empresa. Si alguien cambiara un renglón directamente en la base de datos, la cadena
se rompe en ese punto y `verifica` lo señala. Así se cumple la inalterabilidad y trazabilidad (Disposiciones,
Séptima fr. III y Novena) sin depender de un proveedor: la huella final del día se puede, además, sellar con una
constancia NOM-151 si la empresa lo desea.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3

from .db import nuevo_id
from .tiempo import ahora_utc

GENESIS = "0" * 64
MARCAJES = ("entrada", "salida", "inicio_descanso", "fin_descanso")


def _canonico(r: dict) -> str:
    campos = {k: r[k] for k in ("id", "empresa_id", "seq", "empleado_id", "tipo", "ocurrido", "registrado", "origen",
                                "datos", "autor", "hash_prev")}
    return json.dumps(campos, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def huella(r: dict) -> str:
    return hashlib.sha256(_canonico(r).encode()).hexdigest()


def agrega(c: sqlite3.Connection, empresa_id: str, tipo: str, ocurrido: str, origen: str, autor: str,
           empleado_id: str | None = None, datos: dict | None = None) -> dict:
    """Agrega un acto al final de la cadena de la empresa. Debe llamarse dentro de una transacción de escritura."""
    ultimo = c.execute("SELECT seq, hash FROM registros WHERE empresa_id=? ORDER BY seq DESC LIMIT 1",
                       (empresa_id,)).fetchone()
    r = {"id": nuevo_id(), "empresa_id": empresa_id, "seq": (ultimo["seq"] + 1) if ultimo else 1,
         "empleado_id": empleado_id, "tipo": tipo, "ocurrido": ocurrido, "registrado": ahora_utc(), "origen": origen,
         "datos": json.dumps(datos or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":")),
         "autor": autor, "hash_prev": ultimo["hash"] if ultimo else GENESIS}
    r["hash"] = huella(r)
    c.execute("INSERT INTO registros (id, empresa_id, seq, empleado_id, tipo, ocurrido, registrado, origen, datos, autor,"
              " hash_prev, hash) VALUES (:id, :empresa_id, :seq, :empleado_id, :tipo, :ocurrido, :registrado, :origen,"
              " :datos, :autor, :hash_prev, :hash)", r)
    return r


def verifica(c: sqlite3.Connection, empresa_id: str) -> dict:
    """Recorre toda la cadena y regresa si está íntegra y, si no, dónde se rompe."""
    previo, esperado_seq, total = GENESIS, 1, 0
    for fila in c.execute("SELECT * FROM registros WHERE empresa_id=? ORDER BY seq", (empresa_id,)):
        r = dict(fila)
        total += 1
        if r["seq"] != esperado_seq:
            return {"integra": False, "total": total, "problema": f"Falta el registro número {esperado_seq}.",
                    "seq": esperado_seq}
        if r["hash_prev"] != previo or huella(r) != r["hash"]:
            return {"integra": False, "total": total, "seq": r["seq"],
                    "problema": f"El registro número {r['seq']} fue alterado después de guardarse."}
        previo, esperado_seq = r["hash"], esperado_seq + 1
    return {"integra": True, "total": total, "ultima_huella": previo, "problema": ""}


def actos(c: sqlite3.Connection, empresa_id: str, empleado_id: str | None = None, desde: str | None = None,
          hasta: str | None = None, tipos: tuple[str, ...] | None = None) -> list[dict]:
    sql, params = "SELECT * FROM registros WHERE empresa_id=?", [empresa_id]
    if tipos:
        sql += f" AND tipo IN ({','.join('?' * len(tipos))})"
        params += list(tipos)
    if empleado_id:
        sql += " AND empleado_id=?"
        params.append(empleado_id)
    if desde:
        sql += " AND ocurrido>=?"
        params.append(desde)
    if hasta:
        sql += " AND ocurrido<?"
        params.append(hasta)
    sql += " ORDER BY ocurrido, seq"
    salida = []
    for fila in c.execute(sql, params):
        r = dict(fila)
        r["datos"] = json.loads(r["datos"] or "{}")
        salida.append(r)
    return salida


def actos_periodo(c: sqlite3.Connection, empresa_id: str, empleado_id: str, desde: str, hasta: str) -> list[dict]:
    """Marcajes del periodo más todas las anulaciones e incidencias de la persona: una corrección hecha hoy de un día
    pasado tiene fecha de hoy, pero afecta a ese día."""
    base = actos(c, empresa_id, empleado_id, desde, hasta)
    vistos = {a["id"] for a in base}
    extra = [a for a in actos(c, empresa_id, empleado_id, tipos=("anulacion", "incidencia")) if a["id"] not in vistos]
    return sorted(base + extra, key=lambda a: (a["ocurrido"], a["seq"]))
