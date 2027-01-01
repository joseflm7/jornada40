"""Base de datos (SQLite en modo WAL). Las escrituras van de una en una con un candado.

Los registros de jornada viven en la tabla `registros`, que es un libro de solo agregar: unos disparadores
(triggers) impiden modificar o borrar cualquier renglón. Las correcciones se agregan como actos nuevos
(Disposiciones de la STPS, Segunda fr. VII: inalterabilidad).
"""
from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cuentas (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('empresa', 'despacho')),
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usuarios (
    id TEXT PRIMARY KEY,
    cuenta_id TEXT NOT NULL REFERENCES cuentas(id),
    correo TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('admin', 'supervisor')),
    hash TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1,
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS empresas (
    id TEXT PRIMARY KEY,
    cuenta_id TEXT NOT NULL REFERENCES cuentas(id),
    nombre TEXT NOT NULL,
    rfc TEXT NOT NULL DEFAULT '',
    registro_patronal TEXT NOT NULL DEFAULT '',
    domicilio TEXT NOT NULL DEFAULT '',
    trabajadores_declarados INTEGER NOT NULL DEFAULT 0,
    inicio_semana INTEGER NOT NULL DEFAULT 0,          -- 0 = lunes ... 6 = domingo
    zona TEXT NOT NULL DEFAULT 'America/Mexico_City',
    secreto TEXT NOT NULL,                              -- firma de los códigos QR del kiosco
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS centros (
    id TEXT PRIMARY KEY,
    empresa_id TEXT NOT NULL REFERENCES empresas(id),
    nombre TEXT NOT NULL,
    direccion TEXT NOT NULL DEFAULT '',
    lat REAL,
    lon REAL,
    radio_m INTEGER NOT NULL DEFAULT 150,
    kiosco_token TEXT NOT NULL UNIQUE,
    activo INTEGER NOT NULL DEFAULT 1,
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS empleados (
    id TEXT PRIMARY KEY,
    empresa_id TEXT NOT NULL REFERENCES empresas(id),
    numero TEXT NOT NULL,
    nombre TEXT NOT NULL,
    curp TEXT NOT NULL DEFAULT '',
    puesto TEXT NOT NULL DEFAULT '',
    centro_id TEXT REFERENCES centros(id),
    modalidad TEXT NOT NULL DEFAULT 'presencial' CHECK (modalidad IN ('presencial', 'hibrido', 'teletrabajo')),
    jornada_tipo TEXT NOT NULL DEFAULT 'diurna' CHECK (jornada_tipo IN ('diurna', 'nocturna', 'mixta')),
    horario TEXT NOT NULL DEFAULT '{}',                -- {"0": ["09:00","18:00"], ...} por día de la semana
    exencion TEXT NOT NULL DEFAULT '',                 -- '' o la fracción de la Disposición Quinta que aplica
    menor INTEGER NOT NULL DEFAULT 0,
    salario_diario REAL,
    pin_hash TEXT NOT NULL DEFAULT '',
    alta TEXT NOT NULL,
    baja TEXT,
    creado TEXT NOT NULL,
    UNIQUE (empresa_id, numero)
);
CREATE TABLE IF NOT EXISTS dispositivos (
    id TEXT PRIMARY KEY,
    empleado_id TEXT NOT NULL REFERENCES empleados(id),
    token_hash TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL DEFAULT '',
    creado TEXT NOT NULL,
    ultimo_uso TEXT,
    revocado TEXT
);
CREATE TABLE IF NOT EXISTS registros (
    id TEXT PRIMARY KEY,
    empresa_id TEXT NOT NULL REFERENCES empresas(id),
    seq INTEGER NOT NULL,                              -- orden dentro de la cadena de la empresa
    empleado_id TEXT REFERENCES empleados(id),
    tipo TEXT NOT NULL,
    ocurrido TEXT NOT NULL,                            -- fecha y hora del hecho (zona de la empresa)
    registrado TEXT NOT NULL,                          -- fecha y hora en que el sistema lo guardó
    origen TEXT NOT NULL,
    datos TEXT NOT NULL DEFAULT '{}',
    autor TEXT NOT NULL,
    hash_prev TEXT NOT NULL,
    hash TEXT NOT NULL,
    UNIQUE (empresa_id, seq)
);
CREATE INDEX IF NOT EXISTS registros_empleado ON registros (empleado_id, ocurrido);
CREATE INDEX IF NOT EXISTS registros_tipo ON registros (empresa_id, tipo, ocurrido);
CREATE TRIGGER IF NOT EXISTS registros_sin_cambios BEFORE UPDATE ON registros
BEGIN SELECT RAISE(ABORT, 'Los registros de jornada no se pueden modificar; agrega una corrección.'); END;
CREATE TRIGGER IF NOT EXISTS registros_sin_borrar BEFORE DELETE ON registros
BEGIN SELECT RAISE(ABORT, 'Los registros de jornada no se pueden borrar.'); END;
CREATE TABLE IF NOT EXISTS aclaraciones (
    id TEXT PRIMARY KEY,
    empresa_id TEXT NOT NULL REFERENCES empresas(id),
    empleado_id TEXT NOT NULL REFERENCES empleados(id),
    fecha TEXT NOT NULL,                               -- día del registro que se quiere aclarar
    mensaje TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'abierta' CHECK (estado IN ('abierta', 'resuelta', 'rechazada')),
    respuesta TEXT NOT NULL DEFAULT '',
    creada TEXT NOT NULL,
    resuelta TEXT,
    resuelta_por TEXT
);
CREATE TABLE IF NOT EXISTS nominas (
    id TEXT PRIMARY KEY,
    empresa_id TEXT NOT NULL REFERENCES empresas(id),
    uuid TEXT NOT NULL,                                -- folio fiscal del CFDI de nómina
    empleado_id TEXT REFERENCES empleados(id),
    curp TEXT NOT NULL DEFAULT '',
    num_empleado TEXT NOT NULL DEFAULT '',
    nombre TEXT NOT NULL DEFAULT '',
    rfc_emisor TEXT NOT NULL DEFAULT '',
    fecha_pago TEXT NOT NULL DEFAULT '',
    inicio TEXT NOT NULL,
    fin TEXT NOT NULL,
    dobles REAL NOT NULL DEFAULT 0,
    triples REAL NOT NULL DEFAULT 0,
    simples REAL NOT NULL DEFAULT 0,
    importe_extra REAL NOT NULL DEFAULT 0,
    huella TEXT NOT NULL,                              -- SHA-256 del XML original
    importado TEXT NOT NULL,
    UNIQUE (empresa_id, uuid)
);
CREATE INDEX IF NOT EXISTS nominas_periodo ON nominas (empresa_id, inicio, fin);
CREATE TABLE IF NOT EXISTS importaciones (          -- archivo original de un checador, se conserva como evidencia
    id TEXT PRIMARY KEY,
    empresa_id TEXT NOT NULL REFERENCES empresas(id),
    nombre TEXT NOT NULL,
    huella TEXT NOT NULL,
    contenido BLOB NOT NULL,
    marcajes INTEGER NOT NULL DEFAULT 0,
    autor TEXT NOT NULL,
    importado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sesiones (
    token_hash TEXT PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('usuario', 'empleado')),
    sujeto_id TEXT NOT NULL,
    empresa_id TEXT,
    expira TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intentos (
    clave TEXT NOT NULL,
    momento TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS intentos_clave ON intentos (clave, momento);
"""


def nuevo_id() -> str:
    return uuid.uuid4().hex


class BaseDatos:
    def __init__(self, ruta: str):
        self.ruta = ruta
        self._candado = threading.RLock()
        if ruta != ":memory:":
            Path(ruta).parent.mkdir(parents=True, exist_ok=True)

    def conexion(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.ruta, timeout=30, isolation_level=None, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=FULL")              # no perder registros si se va la luz
        return c

    @contextmanager
    def tx(self, escritura: bool = True) -> Iterator[sqlite3.Connection]:
        c = self.conexion()
        try:
            if escritura:
                with self._candado:
                    c.execute("BEGIN IMMEDIATE")
                    try:
                        yield c
                        c.execute("COMMIT")
                    except BaseException as e:
                        # algunos errores deben guardar lo hecho antes de avisar (por ejemplo, un intento fallido de PIN)
                        c.execute("COMMIT" if getattr(e, "confirmar", False) else "ROLLBACK")
                        raise
            else:
                yield c
        finally:
            c.close()

    def crea_esquema(self) -> None:
        c = self.conexion()
        try:
            c.executescript(ESQUEMA)
        finally:
            c.close()

    def respaldo(self, destino: str) -> None:
        """Copia consistente de la base de datos (API de respaldo de SQLite)."""
        origen = self.conexion()
        copia = sqlite3.connect(destino)
        try:
            with self._candado:
                origen.backup(copia)
        finally:
            copia.close()
            origen.close()


_bd: BaseDatos | None = None


def bd() -> BaseDatos:
    global _bd
    ruta = os.environ.get("JORNADA_DB", "jornada40.sqlite3")
    if _bd is None or _bd.ruta != ruta:
        _bd = BaseDatos(ruta)
        _bd.crea_esquema()
    return _bd


def ajuste(c: sqlite3.Connection, clave: str, defecto: str = "") -> str:
    r = c.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
    return r["valor"] if r else defecto


def guarda_ajuste(c: sqlite3.Connection, clave: str, valor: str) -> None:
    c.execute("INSERT INTO ajustes(clave, valor) VALUES(?, ?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
              (clave, valor))
