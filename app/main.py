"""API de Jornada 40: registro electrónico de la jornada laboral."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import Cookie, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import cadena, checador, documentos, exporta, jornada, lector, nomina, reglas, seguridad as S
from .db import ajuste, bd, nuevo_id
from .tiempo import a_texto, ahora, ahora_utc, de_texto, inicio_semana

VERSION = "1.0.0"
MODO = os.environ.get("JORNADA_MODO", "local")          # local (escritorio / red del negocio) o nube
WEB = Path(__file__).resolve().parent.parent / "web" / "dist"
COOKIE_USUARIO, COOKIE_DISPOSITIVO = "j40s", "j40d"
DURACION_SESION = dt.timedelta(hours=12)
MARCAJES = cadena.MARCAJES
NOMBRES = {"entrada": "Entrada", "salida": "Salida", "inicio_descanso": "Inicio de descanso", "fin_descanso": "Fin de descanso"}


@contextlib.asynccontextmanager
async def ciclo(app: FastAPI):
    bd()
    yield


app = FastAPI(title="Jornada 40", version=VERSION, lifespan=ciclo,
              description="Registro electrónico de la jornada laboral conforme a la reforma a la LFT y las Disposiciones de la STPS.")


@app.middleware("http")
async def protege(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/") \
            and request.headers.get("x-jornada") != "1":
        return JSONResponse({"detail": "Solicitud no permitida."}, status_code=403)
    r = await call_next(request)
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("Referrer-Policy", "no-referrer")
    r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
    if not request.url.path.startswith("/api/kiosco") and "qr" not in request.url.path:
        r.headers.setdefault("X-Frame-Options", "DENY")
    return r


# ------------------------------------------------------------------ utilidades
def _uno(c, sql: str, *p) -> dict | None:
    f = c.execute(sql, p).fetchone()
    return dict(f) if f else None


def _empleado_publico(e: dict) -> dict:
    e = dict(e)
    e.pop("pin_hash", None)
    e["horario"] = json.loads(e.get("horario") or "{}")
    return e


def _limita(c, clave: str, maximo: int = 5, minutos: int = 15) -> None:
    desde = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutos)).isoformat()
    n = c.execute("SELECT COUNT(*) FROM intentos WHERE clave=? AND momento>=?", (clave, desde)).fetchone()[0]
    if n >= maximo:
        raise HTTPException(429, f"Demasiados intentos fallidos. Espera {minutos} minutos e intenta de nuevo.")


class FallaAcceso(HTTPException):
    confirmar = True          # la transacción se confirma para que el intento fallido quede contado


def _falla(c, clave: str) -> None:
    c.execute("INSERT INTO intentos(clave, momento) VALUES (?, ?)", (clave, ahora_utc()))


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _sesion_usuario(c, token: str | None) -> dict:
    if not token:
        raise HTTPException(401, "Inicia sesión.")
    s = _uno(c, "SELECT * FROM sesiones WHERE token_hash=? AND tipo='usuario'", S.huella_token(token))
    if not s or s["expira"] < ahora_utc():
        raise HTTPException(401, "Tu sesión terminó. Vuelve a entrar.")
    u = _uno(c, "SELECT id, cuenta_id, correo, nombre, rol, activo FROM usuarios WHERE id=?", s["sujeto_id"])
    if not u or not u["activo"]:
        raise HTTPException(401, "Usuario desactivado.")
    return u


def _usuario(token: str | None) -> dict:
    with bd().tx(escritura=False) as c:
        return _sesion_usuario(c, token)


def _empresa(c, u: dict, eid: str) -> dict:
    e = _uno(c, "SELECT * FROM empresas WHERE id=? AND cuenta_id=?", eid, u["cuenta_id"])
    if not e:
        raise HTTPException(404, "Esa empresa no existe o no tienes acceso.")
    return e


def _solo_admin(u: dict) -> None:
    if u["rol"] != "admin":
        raise HTTPException(403, "Solo un administrador puede hacer esto.")


def _empleado(c, eid: str, emp_id: str) -> dict:
    e = _uno(c, "SELECT * FROM empleados WHERE id=? AND empresa_id=?", emp_id, eid)
    if not e:
        raise HTTPException(404, "Esa persona no existe.")
    return e


def _empresa_publica(e: dict) -> dict:
    e = dict(e)
    e.pop("secreto", None)
    return e


def _estado_actual(c, empleado: dict, zona: str) -> dict:
    """Qué hizo por última vez hoy y qué le toca registrar."""
    hoy = ahora(zona).date()
    desde = a_texto(dt.datetime.combine(hoy - dt.timedelta(days=1), dt.time(), tzinfo=ahora(zona).tzinfo))
    actos = cadena.actos_periodo(c, empleado["empresa_id"], empleado["id"], desde, "9999")
    marcajes, _ = jornada.vigentes(actos)
    ultimo = marcajes[-1] if marcajes else None
    if ultimo and ultimo["tipo"] == "salida":
        ultimo_dt = de_texto(ultimo["ocurrido"], zona)
        if (ahora(zona) - ultimo_dt).total_seconds() > 3600 * 3:
            ultimo = None
    if not ultimo or ultimo["tipo"] == "salida":
        estado, siguiente = ("fuera" if ultimo else "sin_llegar"), "entrada"
    elif ultimo["tipo"] == "inicio_descanso":
        estado, siguiente = "descanso", "fin_descanso"
    else:
        estado, siguiente = "trabajando", "salida"
        if ultimo["tipo"] == "entrada" and ultimo["ocurrido"] < a_texto(ahora(zona) - dt.timedelta(hours=16)):
            estado, siguiente = "sin_salida", "entrada"     # olvidó salir ayer: empieza otra jornada
    return {"estado": estado, "siguiente": siguiente,
            "ultimo": {"tipo": ultimo["tipo"], "hora": de_texto(ultimo["ocurrido"], zona).strftime("%H:%M"),
                       "ocurrido": ultimo["ocurrido"]} if ultimo else None}


def _distancia_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _marca(c, empresa: dict, empleado: dict, tipo: str, origen: str, autor: str, centro: dict | None = None,
           ocurrido: str | None = None, extra: dict | None = None) -> dict:
    if tipo not in MARCAJES:
        raise HTTPException(400, "Tipo de registro no válido.")
    if empleado["baja"]:
        raise HTTPException(403, "Esta persona está dada de baja.")
    datos = {"modalidad": "presencial", **(extra or {})}
    if centro:
        datos["centro_id"] = centro["id"]
        datos["centro"] = centro["nombre"]
    r = cadena.agrega(c, empresa["id"], tipo, ocurrido or a_texto(ahora(empresa["zona"])), origen, autor,
                      empleado["id"], datos)
    return r


def _respuesta_marcaje(r: dict, empleado: dict, zona: str) -> dict:
    return {"ok": True, "tipo": r["tipo"], "nombre_tipo": NOMBRES[r["tipo"]], "hora": de_texto(r["ocurrido"], zona).strftime("%H:%M"),
            "empleado": empleado["nombre"], "folio": r["seq"], "huella": r["hash"][:12]}


# ------------------------------------------------------------------ estado y cuentas
@app.get("/api/salud")
def salud():
    return {"ok": True, "version": VERSION, "modo": MODO}


@app.get("/api/estado")
def estado():
    with bd().tx(escritura=False) as c:
        usuarios = c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
    return {"configurado": usuarios > 0, "modo": MODO, "version": VERSION, "registro_abierto": MODO == "nube" or usuarios == 0}


class EmpresaDatos(BaseModel):
    nombre: str = Field(min_length=2, max_length=160)
    rfc: str = Field("", max_length=13)
    registro_patronal: str = Field("", max_length=20)
    domicilio: str = Field("", max_length=300)
    trabajadores_declarados: int = Field(0, ge=0, le=1_000_000)
    inicio_semana: int = Field(0, ge=0, le=6)
    zona: str = Field("America/Mexico_City", max_length=60)


class Registro(BaseModel):
    tipo: Literal["empresa", "despacho"] = "empresa"
    cuenta: str = Field(min_length=2, max_length=160)
    nombre: str = Field(min_length=2, max_length=120)
    correo: str = Field(min_length=5, max_length=160)
    contrasena: str = Field(min_length=10, max_length=200)
    empresa: EmpresaDatos


def _valida_empresa(d: EmpresaDatos) -> dict:
    v = d.model_dump()
    v["rfc"] = v["rfc"].strip().upper()
    v["registro_patronal"] = v["registro_patronal"].strip().upper()
    if v["rfc"] and not S.rfc_valido(v["rfc"]):
        raise HTTPException(400, "El RFC no tiene un formato válido (12 o 13 caracteres).")
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(v["zona"])
    except Exception:
        v["zona"] = "America/Mexico_City"
    return v


def _crea_empresa(c, cuenta_id: str, datos: dict) -> dict:
    eid = nuevo_id()
    c.execute("INSERT INTO empresas (id, cuenta_id, nombre, rfc, registro_patronal, domicilio, trabajadores_declarados,"
              " inicio_semana, zona, secreto, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (eid, cuenta_id, datos["nombre"], datos["rfc"], datos["registro_patronal"], datos["domicilio"],
               datos["trabajadores_declarados"], datos["inicio_semana"], datos["zona"], S.token(), ahora_utc()))
    c.execute("INSERT INTO centros (id, empresa_id, nombre, kiosco_token, creado) VALUES (?,?,?,?,?)",
              (nuevo_id(), eid, "Principal", S.token(), ahora_utc()))
    cadena.agrega(c, eid, "alta_empresa", a_texto(ahora(datos["zona"])), "sistema", "sistema", None,
                  {"nombre": datos["nombre"], "rfc": datos["rfc"]})
    return _uno(c, "SELECT * FROM empresas WHERE id=?", eid)


def _abre_sesion(response: Response, c, usuario_id: str, request: Request) -> None:
    t = S.token()
    c.execute("INSERT INTO sesiones (token_hash, tipo, sujeto_id, expira) VALUES (?, 'usuario', ?, ?)",
              (S.huella_token(t), usuario_id, (dt.datetime.now(dt.timezone.utc) + DURACION_SESION).isoformat()))
    response.set_cookie(COOKIE_USUARIO, t, httponly=True, samesite="strict", secure=request.url.scheme == "https",
                        max_age=int(DURACION_SESION.total_seconds()), path="/")


@app.post("/api/registro")
def registro(datos: Registro, request: Request, response: Response):
    correo = datos.correo.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
        raise HTTPException(400, "Escribe un correo válido.")
    emp = _valida_empresa(datos.empresa)
    with bd().tx() as c:
        if MODO != "nube" and c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]:
            raise HTTPException(403, "Este sistema ya está configurado. Inicia sesión.")
        if _uno(c, "SELECT id FROM usuarios WHERE correo=?", correo):
            raise HTTPException(409, "Ya existe una cuenta con ese correo.")
        cid = nuevo_id()
        c.execute("INSERT INTO cuentas (id, nombre, tipo, creado) VALUES (?,?,?,?)", (cid, datos.cuenta.strip(), datos.tipo, ahora_utc()))
        uid = nuevo_id()
        c.execute("INSERT INTO usuarios (id, cuenta_id, correo, nombre, rol, hash, creado) VALUES (?,?,?,?, 'admin', ?, ?)",
                  (uid, cid, correo, datos.nombre.strip(), S.hash_secreto(datos.contrasena), ahora_utc()))
        empresa = _crea_empresa(c, cid, emp)
        _abre_sesion(response, c, uid, request)
    return {"ok": True, "empresa_id": empresa["id"]}


class Login(BaseModel):
    correo: str = Field(max_length=160)
    contrasena: str = Field(max_length=200)


@app.post("/api/sesion")
def entrar(datos: Login, request: Request, response: Response):
    correo = datos.correo.strip().lower()
    with bd().tx() as c:
        clave = f"login:{correo}"
        _limita(c, clave)
        u = _uno(c, "SELECT * FROM usuarios WHERE correo=? AND activo=1", correo)
        if not u or not S.verifica_secreto(datos.contrasena, u["hash"]):
            _falla(c, clave)
            raise FallaAcceso(401, "Correo o contraseña incorrectos.")
        c.execute("DELETE FROM sesiones WHERE expira<?", (ahora_utc(),))
        _abre_sesion(response, c, u["id"], request)
    return {"ok": True}


@app.delete("/api/sesion")
def salir(response: Response, j40s: str | None = Cookie(None)):
    if j40s:
        with bd().tx() as c:
            c.execute("DELETE FROM sesiones WHERE token_hash=?", (S.huella_token(j40s),))
    response.delete_cookie(COOKIE_USUARIO, path="/")
    return {"ok": True}


@app.get("/api/yo")
def yo(j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        cuenta = _uno(c, "SELECT * FROM cuentas WHERE id=?", u["cuenta_id"])
        empresas = [_empresa_publica(dict(e)) for e in c.execute(
            "SELECT * FROM empresas WHERE cuenta_id=? ORDER BY nombre", (u["cuenta_id"],))]
        for e in empresas:
            e["activos"] = c.execute("SELECT COUNT(*) FROM empleados WHERE empresa_id=? AND baja IS NULL", (e["id"],)).fetchone()[0]
            e["aclaraciones_abiertas"] = c.execute(
                "SELECT COUNT(*) FROM aclaraciones WHERE empresa_id=? AND estado='abierta'", (e["id"],)).fetchone()[0]
    return {"usuario": u, "cuenta": cuenta, "empresas": empresas, "modo": MODO, "version": VERSION}


class NuevoUsuario(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    correo: str = Field(min_length=5, max_length=160)
    contrasena: str = Field(min_length=10, max_length=200)
    rol: Literal["admin", "supervisor"] = "supervisor"


@app.get("/api/usuarios")
def usuarios(j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        return [dict(x) for x in c.execute("SELECT id, nombre, correo, rol, activo, creado FROM usuarios WHERE cuenta_id=?"
                                           " ORDER BY nombre", (u["cuenta_id"],))]


@app.post("/api/usuarios")
def crea_usuario(datos: NuevoUsuario, j40s: str | None = Cookie(None)):
    correo = datos.correo.strip().lower()
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        if _uno(c, "SELECT id FROM usuarios WHERE correo=?", correo):
            raise HTTPException(409, "Ya existe un usuario con ese correo.")
        c.execute("INSERT INTO usuarios (id, cuenta_id, correo, nombre, rol, hash, creado) VALUES (?,?,?,?,?,?,?)",
                  (nuevo_id(), u["cuenta_id"], correo, datos.nombre.strip(), datos.rol, S.hash_secreto(datos.contrasena), ahora_utc()))
    return {"ok": True}


@app.post("/api/usuarios/{uid}/desactivar")
def desactiva_usuario(uid: str, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        if uid == u["id"]:
            raise HTTPException(400, "No puedes desactivarte a ti mismo.")
        c.execute("UPDATE usuarios SET activo=0 WHERE id=? AND cuenta_id=?", (uid, u["cuenta_id"]))
        c.execute("DELETE FROM sesiones WHERE sujeto_id=?", (uid,))
    return {"ok": True}


# ------------------------------------------------------------------ empresas y centros
@app.post("/api/empresas")
def nueva_empresa(datos: EmpresaDatos, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        e = _crea_empresa(c, u["cuenta_id"], _valida_empresa(datos))
    return _empresa_publica(e)


@app.get("/api/e/{eid}")
def ver_empresa(eid: str, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        e = _empresa_publica(_empresa(c, u, eid))
        e["centros"] = [dict(x) for x in c.execute("SELECT * FROM centros WHERE empresa_id=? ORDER BY creado", (eid,))]
    return e


@app.patch("/api/e/{eid}")
def cambia_empresa(eid: str, datos: EmpresaDatos, j40s: str | None = Cookie(None)):
    v = _valida_empresa(datos)
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        _empresa(c, u, eid)
        c.execute("UPDATE empresas SET nombre=?, rfc=?, registro_patronal=?, domicilio=?, trabajadores_declarados=?,"
                  " inicio_semana=?, zona=? WHERE id=?", (v["nombre"], v["rfc"], v["registro_patronal"], v["domicilio"],
                                                          v["trabajadores_declarados"], v["inicio_semana"], v["zona"], eid))
        cadena.agrega(c, eid, "cambio_empresa", a_texto(ahora(v["zona"])), "web", u["id"], None,
                      {k: v[k] for k in ("nombre", "rfc", "registro_patronal")})
    return {"ok": True}


class Centro(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)
    direccion: str = Field("", max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    radio_m: int = Field(150, ge=30, le=5000)
    activo: bool = True


@app.post("/api/e/{eid}/centros")
def nuevo_centro(eid: str, datos: Centro, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        _empresa(c, u, eid)
        cid = nuevo_id()
        c.execute("INSERT INTO centros (id, empresa_id, nombre, direccion, lat, lon, radio_m, kiosco_token, creado)"
                  " VALUES (?,?,?,?,?,?,?,?,?)", (cid, eid, datos.nombre, datos.direccion, datos.lat, datos.lon,
                                                 datos.radio_m, S.token(), ahora_utc()))
    return {"ok": True, "id": cid}


@app.patch("/api/e/{eid}/centros/{cid}")
def cambia_centro(eid: str, cid: str, datos: Centro, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        _empresa(c, u, eid)
        c.execute("UPDATE centros SET nombre=?, direccion=?, lat=?, lon=?, radio_m=?, activo=? WHERE id=? AND empresa_id=?",
                  (datos.nombre, datos.direccion, datos.lat, datos.lon, datos.radio_m, int(datos.activo), cid, eid))
    return {"ok": True}


@app.post("/api/e/{eid}/centros/{cid}/nuevo-enlace")
def nuevo_enlace_kiosco(eid: str, cid: str, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        _solo_admin(u)
        _empresa(c, u, eid)
        c.execute("UPDATE centros SET kiosco_token=? WHERE id=? AND empresa_id=?", (S.token(), cid, eid))
    return {"ok": True}


# ------------------------------------------------------------------ empleados
class Empleado(BaseModel):
    numero: str = Field(min_length=1, max_length=20)
    nombre: str = Field(min_length=2, max_length=160)
    curp: str = Field("", max_length=18)
    puesto: str = Field("", max_length=120)
    centro_id: str | None = None
    modalidad: Literal["presencial", "hibrido", "teletrabajo"] = "presencial"
    jornada_tipo: Literal["diurna", "nocturna", "mixta"] = "diurna"
    horario: dict[str, list[str]] = {}
    exencion: str = ""
    menor: bool = False
    salario_diario: float | None = Field(None, ge=0, le=100000)
    alta: dt.date | None = None
    pin: str | None = None


def _valida_empleado(d: Empleado) -> dict:
    v = d.model_dump()
    v["curp"] = v["curp"].strip().upper()
    v["numero"] = v["numero"].strip()
    if v["curp"] and not S.curp_valida(v["curp"]):
        raise HTTPException(400, "La CURP no tiene un formato válido (18 caracteres).")
    if v["exencion"] not in reglas.EXENCIONES:
        raise HTTPException(400, "Exención no válida.")
    for dia, horas in v["horario"].items():
        if dia not in "0123456" or len(horas) != 2 or not all(re.fullmatch(r"\d{2}:\d{2}", h) for h in horas):
            raise HTTPException(400, "Horario no válido.")
    if v["pin"] and not S.pin_valido(v["pin"]):
        raise HTTPException(400, "El PIN debe tener de 4 a 8 números y no ser una secuencia obvia.")
    return v


@app.get("/api/e/{eid}/empleados")
def empleados(eid: str, todos: bool = False, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        sql = "SELECT * FROM empleados WHERE empresa_id=?" + ("" if todos else " AND baja IS NULL") + " ORDER BY nombre"
        salida = []
        aceptados = {r["empleado_id"] for r in c.execute(
            "SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND tipo='acepta_convenio'", (eid,))}
        capacitados = {r["empleado_id"] for r in c.execute(
            "SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND tipo='capacitacion'", (eid,))}
        for e in c.execute(sql, (eid,)):
            p = _empleado_publico(dict(e))
            p["tiene_pin"] = bool(e["pin_hash"])
            p["celular"] = bool(c.execute("SELECT 1 FROM dispositivos WHERE empleado_id=? AND revocado IS NULL",
                                          (e["id"],)).fetchone())
            p["convenio"] = e["id"] in aceptados
            p["capacitacion"] = e["id"] in capacitados
            p.update(_estado_actual(c, dict(e), empresa["zona"]))
            salida.append(p)
    return salida


@app.post("/api/e/{eid}/empleados")
def nuevo_empleado(eid: str, datos: Empleado, j40s: str | None = Cookie(None)):
    v = _valida_empleado(datos)
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        if _uno(c, "SELECT id FROM empleados WHERE empresa_id=? AND numero=?", eid, v["numero"]):
            raise HTTPException(409, f"Ya hay alguien con el número {v['numero']}.")
        if v["centro_id"] and not _uno(c, "SELECT id FROM centros WHERE id=? AND empresa_id=?", v["centro_id"], eid):
            raise HTTPException(400, "Centro de trabajo no válido.")
        emp_id = nuevo_id()
        alta = (v["alta"] or ahora(empresa["zona"]).date()).isoformat()
        c.execute("INSERT INTO empleados (id, empresa_id, numero, nombre, curp, puesto, centro_id, modalidad, jornada_tipo,"
                  " horario, exencion, menor, salario_diario, pin_hash, alta, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (emp_id, eid, v["numero"], v["nombre"].strip(), v["curp"], v["puesto"].strip(), v["centro_id"],
                   v["modalidad"], v["jornada_tipo"], json.dumps(v["horario"]), v["exencion"], int(v["menor"]),
                   v["salario_diario"], S.hash_secreto(v["pin"]) if v["pin"] else "", alta, ahora_utc()))
        cadena.agrega(c, eid, "alta_empleado", a_texto(ahora(empresa["zona"])), "web", u["id"], emp_id,
                      {"numero": v["numero"], "nombre": v["nombre"], "curp": v["curp"], "puesto": v["puesto"], "alta": alta})
    return {"ok": True, "id": emp_id}


@app.patch("/api/e/{eid}/empleados/{emp_id}")
def cambia_empleado(eid: str, emp_id: str, datos: Empleado, j40s: str | None = Cookie(None)):
    v = _valida_empleado(datos)
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        antes = _empleado(c, eid, emp_id)
        otro = _uno(c, "SELECT id FROM empleados WHERE empresa_id=? AND numero=? AND id<>?", eid, v["numero"], emp_id)
        if otro:
            raise HTTPException(409, f"Ya hay alguien con el número {v['numero']}.")
        c.execute("UPDATE empleados SET numero=?, nombre=?, curp=?, puesto=?, centro_id=?, modalidad=?, jornada_tipo=?,"
                  " horario=?, exencion=?, menor=?, salario_diario=? WHERE id=?",
                  (v["numero"], v["nombre"].strip(), v["curp"], v["puesto"].strip(), v["centro_id"], v["modalidad"],
                   v["jornada_tipo"], json.dumps(v["horario"]), v["exencion"], int(v["menor"]), v["salario_diario"], emp_id))
        if v["pin"]:
            c.execute("UPDATE empleados SET pin_hash=? WHERE id=?", (S.hash_secreto(v["pin"]), emp_id))
        cambios = {k: v[k] for k in ("numero", "nombre", "curp", "puesto", "modalidad", "jornada_tipo", "exencion")
                   if str(v[k]) != str(antes[k])}
        if cambios:
            cadena.agrega(c, eid, "cambio_empleado", a_texto(ahora(empresa["zona"])), "web", u["id"], emp_id, cambios)
    return {"ok": True}


class Baja(BaseModel):
    fecha: dt.date
    motivo: str = Field("", max_length=300)


@app.post("/api/e/{eid}/empleados/{emp_id}/baja")
def baja(eid: str, emp_id: str, datos: Baja, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        _empleado(c, eid, emp_id)
        c.execute("UPDATE empleados SET baja=? WHERE id=?", (datos.fecha.isoformat(), emp_id))
        c.execute("UPDATE dispositivos SET revocado=? WHERE empleado_id=? AND revocado IS NULL", (ahora_utc(), emp_id))
        cadena.agrega(c, eid, "baja_empleado", a_texto(ahora(empresa["zona"])), "web", u["id"], emp_id,
                      {"fecha": datos.fecha.isoformat(), "motivo": datos.motivo,
                       "conservar_hasta": (datos.fecha + dt.timedelta(days=366)).isoformat()})
    return {"ok": True}


@app.post("/api/e/{eid}/empleados/{emp_id}/liberar-celular")
def libera_celular(eid: str, emp_id: str, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        _empleado(c, eid, emp_id)
        c.execute("UPDATE dispositivos SET revocado=? WHERE empleado_id=? AND revocado IS NULL", (ahora_utc(), emp_id))
        cadena.agrega(c, eid, "libera_celular", a_texto(ahora(empresa["zona"])), "web", u["id"], emp_id, {})
    return {"ok": True}


# ------------------------------------------------------------------ hoy y tarjeta
@app.get("/api/e/{eid}/hoy")
def hoy(eid: str, j40s: str | None = Cookie(None)):
    lista = empleados(eid, False, j40s)
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        fecha = ahora(empresa["zona"]).date()
        ini = inicio_semana(fecha, empresa["inicio_semana"])
        alertas = []
        for e in lista:
            if e["exencion"]:
                continue
            actos = cadena.actos_periodo(c, eid, e["id"], (ini - dt.timedelta(days=1)).isoformat(), "9999")
            r = jornada.resumen(actos, e, empresa["zona"], ini, fecha, empresa["inicio_semana"])
            e["semana"] = r["semanas"][-1] if r["semanas"] else None
            hoy_d = next((d for d in r["dias"] if d["fecha"] == fecha.isoformat()), None)
            e["hoy"] = hoy_d
            for s in r["semanas"]:
                for a in s["alertas"]:
                    alertas.append({"empleado_id": e["id"], "nombre": e["nombre"], "texto": a})
        cuenta = {k: sum(1 for e in lista if e["estado"] == k) for k in ("trabajando", "descanso", "fuera", "sin_llegar", "sin_salida")}
        abiertas = c.execute("SELECT COUNT(*) FROM aclaraciones WHERE empresa_id=? AND estado='abierta'", (eid,)).fetchone()[0]
    return {"fecha": fecha.isoformat(), "empleados": lista, "cuenta": cuenta, "alertas": alertas, "aclaraciones": abiertas,
            "limite_semana": reglas.jornada_semanal(fecha), "tope_doble": reglas.tope_doble(fecha)}


def _rango(desde: dt.date | None, hasta: dt.date | None, zona: str) -> tuple[dt.date, dt.date]:
    hoy_ = ahora(zona).date()
    hasta = hasta or hoy_
    desde = desde or (hasta - dt.timedelta(days=13))
    if desde > hasta:
        raise HTTPException(400, "La fecha inicial es posterior a la final.")
    if (hasta - desde).days > 400:
        raise HTTPException(400, "El periodo máximo es de 400 días.")
    return desde, hasta


def _informe(c, empresa: dict, e: dict, desde: dt.date, hasta: dt.date) -> dict:
    margen = inicio_semana(desde, empresa["inicio_semana"]) - dt.timedelta(days=1)
    actos = cadena.actos_periodo(c, empresa["id"], e["id"], margen.isoformat(), (hasta + dt.timedelta(days=8)).isoformat())
    r = jornada.resumen(actos, e, empresa["zona"], desde, hasta, empresa["inicio_semana"])
    r["empleado"] = _empleado_publico(e)
    r["actos"] = actos
    return r


@app.get("/api/e/{eid}/empleados/{emp_id}/tarjeta")
def tarjeta(eid: str, emp_id: str, desde: dt.date | None = None, hasta: dt.date | None = None,
            j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        e = _empleado(c, eid, emp_id)
        d, h = _rango(desde, hasta, empresa["zona"])
        inf = _informe(c, empresa, e, d, h)
        anulados = {a["datos"].get("anula"): a for a in inf["actos"] if a["tipo"] == "anulacion"}
        for a in inf["actos"]:
            a["anulado_por"] = anulados.get(a["id"], {}).get("seq")
        inf["aclaraciones"] = [dict(x) for x in c.execute(
            "SELECT * FROM aclaraciones WHERE empleado_id=? ORDER BY creada DESC LIMIT 20", (emp_id,))]
        inf["desde"], inf["hasta"] = d.isoformat(), h.isoformat()
        inf.pop("dias_todos", None)
    return inf


class Correccion(BaseModel):
    tipo: Literal["entrada", "salida", "inicio_descanso", "fin_descanso"]
    ocurrido: dt.datetime
    motivo: str = Field(min_length=5, max_length=500)
    aclaracion_id: str | None = None


@app.post("/api/e/{eid}/empleados/{emp_id}/correcciones")
def corrige(eid: str, emp_id: str, datos: Correccion, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        e = _empleado(c, eid, emp_id)
        cuando = datos.ocurrido if datos.ocurrido.tzinfo else datos.ocurrido.replace(tzinfo=ahora(empresa["zona"]).tzinfo)
        if cuando > ahora(empresa["zona"]) + dt.timedelta(minutes=5):
            raise HTTPException(400, "No se puede registrar una hora en el futuro.")
        r = _marca(c, empresa, e, datos.tipo, "correccion", u["id"], ocurrido=a_texto(cuando),
                   extra={"motivo": datos.motivo, "aclaracion_id": datos.aclaracion_id, "por": u["nombre"]})
    return {"ok": True, "folio": r["seq"]}


class Anulacion(BaseModel):
    motivo: str = Field(min_length=5, max_length=500)


@app.post("/api/e/{eid}/registros/{rid}/anular")
def anula(eid: str, rid: str, datos: Anulacion, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        r = _uno(c, "SELECT * FROM registros WHERE id=? AND empresa_id=?", rid, eid)
        if not r or r["tipo"] not in MARCAJES + ("incidencia",):
            raise HTTPException(404, "Ese registro no existe o no se puede anular.")
        if _uno(c, "SELECT id FROM registros WHERE empresa_id=? AND tipo='anulacion' AND json_extract(datos,'$.anula')=?", eid, rid):
            raise HTTPException(409, "Ese registro ya está anulado.")
        a = cadena.agrega(c, eid, "anulacion", a_texto(ahora(empresa["zona"])), "correccion", u["id"], r["empleado_id"],
                          {"anula": rid, "anula_seq": r["seq"], "motivo": datos.motivo, "por": u["nombre"]})
    return {"ok": True, "folio": a["seq"]}


class Incidencia(BaseModel):
    clase: str
    desde: dt.date
    hasta: dt.date | None = None
    nota: str = Field("", max_length=500)


@app.post("/api/e/{eid}/empleados/{emp_id}/incidencias")
def incidencia(eid: str, emp_id: str, datos: Incidencia, j40s: str | None = Cookie(None)):
    if datos.clase not in jornada.INCIDENCIAS:
        raise HTTPException(400, "Tipo de incidencia no válido.")
    hasta = datos.hasta or datos.desde
    if hasta < datos.desde or (hasta - datos.desde).days > 366:
        raise HTTPException(400, "Fechas no válidas.")
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        _empleado(c, eid, emp_id)
        r = cadena.agrega(c, eid, "incidencia", a_texto(ahora(empresa["zona"])), "web", u["id"], emp_id,
                          {"clase": datos.clase, "desde": datos.desde.isoformat(), "hasta": hasta.isoformat(),
                           "nota": datos.nota, "por": u["nombre"]})
    return {"ok": True, "folio": r["seq"]}


# ------------------------------------------------------------------ aclaraciones
@app.get("/api/e/{eid}/aclaraciones")
def aclaraciones(eid: str, estado: str = "abierta", j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        _empresa(c, u, eid)
        sql = ("SELECT a.*, e.nombre, e.numero FROM aclaraciones a JOIN empleados e ON e.id=a.empleado_id "
               "WHERE a.empresa_id=?" + (" AND a.estado=?" if estado != "todas" else "") + " ORDER BY a.creada DESC")
        return [dict(x) for x in c.execute(sql, (eid, estado) if estado != "todas" else (eid,))]


class Resolucion(BaseModel):
    estado: Literal["resuelta", "rechazada"]
    respuesta: str = Field(min_length=3, max_length=1000)


@app.post("/api/e/{eid}/aclaraciones/{aid}/resolver")
def resuelve(eid: str, aid: str, datos: Resolucion, j40s: str | None = Cookie(None)):
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        a = _uno(c, "SELECT * FROM aclaraciones WHERE id=? AND empresa_id=?", aid, eid)
        if not a:
            raise HTTPException(404, "Esa aclaración no existe.")
        if a["estado"] != "abierta":
            raise HTTPException(409, "Esa aclaración ya se respondió.")
        c.execute("UPDATE aclaraciones SET estado=?, respuesta=?, resuelta=?, resuelta_por=? WHERE id=?",
                  (datos.estado, datos.respuesta, ahora_utc(), u["nombre"], aid))
        cadena.agrega(c, eid, "respuesta_aclaracion", a_texto(ahora(empresa["zona"])), "web", u["id"], a["empleado_id"],
                      {"aclaracion_id": aid, "estado": datos.estado, "respuesta": datos.respuesta, "por": u["nombre"]})
    return {"ok": True}


# ------------------------------------------------------------------ reportes, exportación e integridad
def _informes(c, empresa: dict, desde: dt.date, hasta: dt.date, empleado_id: str | None) -> list[dict]:
    sql = "SELECT * FROM empleados WHERE empresa_id=? AND exencion='' AND (baja IS NULL OR baja>=?)"
    params: list = [empresa["id"], desde.isoformat()]
    if empleado_id:
        sql += " AND id=?"
        params.append(empleado_id)
    return [_informe(c, empresa, dict(e), desde, hasta) for e in c.execute(sql + " ORDER BY nombre", params)]


@app.get("/api/e/{eid}/reporte")
def reporte(eid: str, desde: dt.date | None = None, hasta: dt.date | None = None, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        d, h = _rango(desde, hasta, empresa["zona"])
        filas = []
        for inf in _informes(c, empresa, d, h, None):
            e = inf["empleado"]
            dias_trab = [x for x in inf["dias"] if x["trabajadas"] > 0]
            filas.append({"id": e["id"], "numero": e["numero"], "nombre": e["nombre"], "puesto": e["puesto"],
                          "dias": len(dias_trab), **inf["totales"],
                          "incompletos": sum(1 for x in inf["dias"] if x["pendiente"]),
                          "incidencias": sum(len(x["incidencias"]) for x in inf["dias"]),
                          "alertas": [a for s in inf["semanas"] for a in s["alertas"]],
                          "pago_extra": round(sum(s["pago_extra_estimado"] or 0 for s in inf["semanas"]), 2)})
    return {"desde": d.isoformat(), "hasta": h.isoformat(), "filas": filas}


@app.get("/api/e/{eid}/exportar/{formato}")
def exportar(eid: str, formato: Literal["csv", "json", "pdf", "zip"], desde: dt.date | None = None,
             hasta: dt.date | None = None, empleado: str | None = None, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        d, h = _rango(desde, hasta, empresa["zona"])
        informes = _informes(c, empresa, d, h, empleado)
        verif = cadena.verifica(c, eid)
        periodo = {"desde": d.isoformat(), "hasta": h.isoformat(), "generado": a_texto(ahora(empresa["zona"])),
                   "generado_por": u["nombre"]}
        unicos = {a["id"]: a for i in informes for a in i["actos"]}
        actos = sorted(unicos.values(), key=lambda a: a["seq"])
    nombre = f"jornada_{re.sub(r'[^A-Za-z0-9]+', '_', empresa['nombre'])[:40]}_{d}_{h}"
    if formato == "csv":
        cuerpo, tipo = exporta.a_csv(empresa, informes), "text/csv; charset=utf-8"
    elif formato == "json":
        cuerpo, tipo = exporta.a_json(empresa, informes, periodo, verif, actos), "application/json"
    elif formato == "pdf":
        cuerpo, tipo = exporta.a_pdf(empresa, informes, periodo, verif), "application/pdf"
    else:
        cuerpo, tipo = exporta.paquete(empresa, informes, periodo, verif, actos), "application/zip"
    return Response(cuerpo, media_type=tipo, headers={
        "Content-Disposition": f'attachment; filename="{nombre}.{formato}"', "X-Huella-SHA256": exporta.huella(cuerpo)})


@app.get("/api/e/{eid}/integridad")
def integridad(eid: str, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        _empresa(c, u, eid)
        return cadena.verifica(c, eid)


@app.get("/api/respaldo")
def respaldo(j40s: str | None = Cookie(None)):
    u = _usuario(j40s)
    _solo_admin(u)
    if MODO == "nube":
        raise HTTPException(403, "En la nube los respaldos los hace el servidor.")
    tmp = Path(tempfile.mkdtemp()) / f"respaldo_jornada40_{ahora().strftime('%Y%m%d_%H%M')}.sqlite3"
    bd().respaldo(str(tmp))
    return FileResponse(tmp, filename=tmp.name, media_type="application/octet-stream")


# ------------------------------------------------------------------ cruce con la nómina timbrada
@app.post("/api/e/{eid}/nomina")
async def importa_nomina(eid: str, archivos: list[UploadFile] = File(...), j40s: str | None = Cookie(None)):
    """Recibe XML de CFDI de nómina (sueltos o en ZIP) y los guarda para cruzarlos con el registro."""
    u = _usuario(j40s)
    _solo_admin(u)
    leidos, errores = [], []
    total_bytes = 0
    for a in archivos[:50]:
        contenido = await a.read(60_000_001)
        total_bytes += len(contenido)
        if len(contenido) > 60_000_000 or total_bytes > 200_000_000:
            raise HTTPException(413, "Los archivos son demasiado grandes. Súbelos en partes de hasta 60 MB.")
        try:
            partes = nomina.archivos(a.filename or "archivo.xml", contenido)
        except nomina.ErrorNomina as e:
            errores.append({"archivo": a.filename, "error": str(e)})
            continue
        for nombre, xml in partes:
            try:
                leidos += [(nombre, x) for x in nomina.lee_cfdi(xml)]
            except nomina.ErrorNomina as e:
                errores.append({"archivo": nombre, "error": str(e)})
    nuevos = repetidos = otro_rfc = sin_persona = 0
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        por_curp, por_numero = {}, {}
        for e in c.execute("SELECT id, curp, numero FROM empleados WHERE empresa_id=?", (eid,)):
            if e["curp"]:
                por_curp[e["curp"].upper()] = e["id"]
            por_numero[e["numero"].strip()] = e["id"]
        rfc = (empresa["rfc"] or "").upper()
        huellas = []
        for nombre, x in leidos:
            if rfc and x["rfc_emisor"] and x["rfc_emisor"].upper() != rfc:
                otro_rfc += 1
                errores.append({"archivo": nombre, "error": f"Es de otro RFC ({x['rfc_emisor']}); súbelo en esa empresa."})
                continue
            emp_id = por_curp.get(x["curp"]) or por_numero.get(x["num_empleado"])
            sin_persona += emp_id is None
            cur = c.execute(
                "INSERT OR IGNORE INTO nominas (id, empresa_id, uuid, empleado_id, curp, num_empleado, nombre, rfc_emisor,"
                " fecha_pago, inicio, fin, dobles, triples, simples, importe_extra, huella, importado)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (nuevo_id(), eid, x["uuid"], emp_id, x["curp"], x["num_empleado"], x["nombre"], x["rfc_emisor"],
                 x["fecha_pago"], x["inicio"], x["fin"], x["dobles"], x["triples"], x["simples"], x["importe_extra"],
                 x["huella"], ahora_utc()))
            if cur.rowcount:
                nuevos += 1
                huellas.append(x["huella"])
            else:
                repetidos += 1
        if nuevos:   # queda constancia en el libro de qué nómina se cruzó y cuándo
            cadena.agrega(c, eid, "nomina_importada", a_texto(ahora(empresa["zona"])), "web", u["id"], None,
                          {"cfdi": nuevos, "huella_lote": nomina.hashlib.sha256("".join(sorted(huellas)).encode()).hexdigest(),
                           "por": u["nombre"]})
    return {"nuevos": nuevos, "repetidos": repetidos, "otro_rfc": otro_rfc, "sin_persona": sin_persona,
            "errores": errores[:50], "total_errores": len(errores)}


def _cruce(c, empresa: dict, desde: dt.date, hasta: dt.date) -> dict:
    eid = empresa["id"]
    cfdis = [dict(r) for r in c.execute("SELECT * FROM nominas WHERE empresa_id=? AND fin>=? AND inicio<=? "
                                         "ORDER BY inicio, nombre", (eid, desde.isoformat(), hasta.isoformat()))]
    empleados = {e["id"]: dict(e) for e in c.execute("SELECT * FROM empleados WHERE empresa_id=?", (eid,))}
    if not cfdis:
        return {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "resumen": dict(nomina.RESUMEN_VACIO),
                "filas": [], "sin_nomina_importada": True}
    ini = min(dt.date.fromisoformat(x["inicio"]) for x in cfdis)
    fin = max(dt.date.fromisoformat(x["fin"]) for x in cfdis)
    semanas_de: dict[str, list[dict]] = {}

    def semanas(emp: dict) -> list[dict]:
        if emp["id"] not in semanas_de:
            semanas_de[emp["id"]] = _informe(c, empresa, emp, ini - dt.timedelta(days=7), fin + dt.timedelta(days=7))["semanas"]
        return semanas_de[emp["id"]]

    filas, cubiertas = [], {}
    for x in cfdis:
        emp = empleados.get(x["empleado_id"])
        a, b = dt.date.fromisoformat(x["inicio"]), dt.date.fromisoformat(x["fin"])
        suyas = [s for s in semanas(emp) if nomina.semana_del_periodo(dt.date.fromisoformat(s["inicio"]), a, b)] if emp else []
        if emp:
            cubiertas.setdefault(emp["id"], set()).update(s["inicio"] for s in suyas)
        reg = {"dobles": sum(s["dobles"] for s in suyas), "triples": sum(s["triples"] for s in suyas),
               "semanas": [s["inicio"] for s in suyas]}
        fila = nomina.compara(x, reg, emp)
        fila.pop("huella", None)
        filas.append(fila)
    # Semanas con horas extra registradas que no aparecen en ninguna nómina importada (dentro de lo que sí se importó)
    for emp in empleados.values():
        if emp["exencion"] or (emp["baja"] and emp["baja"] < ini.isoformat()):
            continue
        for s in semanas(emp):
            w = dt.date.fromisoformat(s["inicio"])
            if s["dobles"] + s["triples"] <= nomina.TOLERANCIA or s["inicio"] in cubiertas.get(emp["id"], set()):
                continue
            if not nomina.semana_del_periodo(w, max(ini, desde), min(fin, hasta)):
                continue
            tarifa = nomina.tarifa_hora(emp)
            filas.append({"tipo": "sin_nomina", "severidad": "alta", "empleado_id": emp["id"], "empleado": emp["nombre"],
                          "num_empleado": emp["numero"], "curp": emp["curp"], "inicio": s["inicio"],
                          "fin": (w + dt.timedelta(days=6)).isoformat(), "uuid": "", "dobles": 0, "triples": 0,
                          "reg_dobles": s["dobles"], "reg_triples": s["triples"],
                          "monto": round(tarifa * (2 * s["dobles"] + 3 * s["triples"]), 2) if tarifa else None,
                          "texto": f"Hay {s['dobles'] + s['triples']:.1f} h extra registradas esta semana que no aparecen "
                                   "en ningún recibo de nómina."})
    orden = {"de_menos": 0, "sin_nomina": 1, "de_mas": 2, "sin_persona": 3, "cuadra": 4}
    filas.sort(key=lambda f: (orden[f["tipo"]], f.get("empleado") or f.get("nombre") or "", f["inicio"]))
    return {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "resumen": nomina.resume(filas), "filas": filas,
            "sin_nomina_importada": False}


@app.post("/api/e/{eid}/checador")
async def importa_checador(eid: str, archivo: UploadFile = File(...), confirmar: bool = False,
                           j40s: str | None = Cookie(None)):
    """Marcajes del checador que la empresa ya tiene (ZKTeco, Hikvision, Anviz, CSV o Excel).

    Sin confirmar regresa una vista previa; con confirmar=true los agrega al libro y guarda el archivo original."""
    u = _usuario(j40s)
    _solo_admin(u)
    contenido = await archivo.read(30_000_001)
    if len(contenido) > 30_000_000:
        raise HTTPException(413, "El archivo es demasiado grande. Exporta un periodo más corto.")
    try:
        leido = lector.lee(contenido, archivo.filename or "")
    except lector.ArchivoInvalido as e:
        raise HTTPException(400, str(e)) from e
    huella = nomina.hashlib.sha256(contenido).hexdigest()
    with bd().tx() as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        tz = ahora(empresa["zona"]).tzinfo
        limite = ahora(empresa["zona"]) + dt.timedelta(minutes=5)
        empleados = {checador.sin_ceros(e["numero"]): dict(e) for e in
                     c.execute("SELECT id, numero, nombre FROM empleados WHERE empresa_id=?", (eid,))}
        marcas = [(i, n, m.replace(tzinfo=tz) if m.tzinfo is None else m) for i, n, m in leido["marcas"]]
        futuras = [m for m in marcas if m[2] > limite]
        g = checador.agrupa([m for m in marcas if m[2] <= limite], empleados)
        # Lo que ya está en el libro (mismo minuto y tipo) no se vuelve a agregar: subir el archivo dos veces es seguro
        existentes = {(r["empleado_id"], r["tipo"], r["ocurrido"][:16]) for r in c.execute(
            "SELECT empleado_id, tipo, ocurrido FROM registros WHERE empresa_id=? AND tipo IN "
            "('entrada','salida','inicio_descanso','fin_descanso')", (eid,))}
        nuevos = [a for a in g["actos"] if (a["empleado_id"], a["tipo"], a_texto(a["momento"])[:16]) not in existentes]
        fechas = sorted(a["momento"] for a in g["actos"])
        resumen = {"archivo": archivo.filename, "huella": huella, "columnas": leido["columnas"],
                   "marcas_leidas": len(marcas), "ignoradas": leido["ignoradas"], "futuras": len(futuras),
                   "personas": len({a["empleado_id"] for a in g["actos"]}), "actos": len(g["actos"]),
                   "nuevos": len(nuevos), "ya_estaban": len(g["actos"]) - len(nuevos),
                   "desconocidos": g["desconocidos"][:30], "total_desconocidos": len(g["desconocidos"]),
                   "desde": a_texto(fechas[0])[:10] if fechas else None, "hasta": a_texto(fechas[-1])[:10] if fechas else None,
                   "muestra": [{"empleado": a["empleado"], "tipo": a["tipo"], "momento": a_texto(a["momento"])}
                               for a in nuevos[:12]],
                   "confirmado": False}
        if not confirmar:
            return resumen
        imp_id = nuevo_id()
        c.execute("INSERT INTO importaciones (id, empresa_id, nombre, huella, contenido, marcajes, autor, importado)"
                  " VALUES (?,?,?,?,?,?,?,?)", (imp_id, eid, (archivo.filename or "checador")[:120], huella, contenido,
                                                len(nuevos), u["id"], ahora_utc()))
        for a in nuevos:
            cadena.agrega(c, eid, a["tipo"], a_texto(a["momento"]), "checador", u["id"], a["empleado_id"],
                          {"importacion": imp_id, "archivo_huella": huella})
        cadena.agrega(c, eid, "checador_importado", a_texto(ahora(empresa["zona"])), "web", u["id"], None,
                      {"importacion": imp_id, "archivo": archivo.filename, "archivo_huella": huella, "marcajes": len(nuevos),
                       "por": u["nombre"]})
    return {**resumen, "confirmado": True, "importacion": imp_id}


@app.get("/api/e/{eid}/nomina/cruce")
def cruce_nomina(eid: str, desde: dt.date | None = None, hasta: dt.date | None = None, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        hoy_ = ahora(empresa["zona"]).date()
        d, h = _rango(desde or (hoy_ - dt.timedelta(days=90)), hasta, empresa["zona"])
        return _cruce(c, empresa, d, h)


@app.get("/api/e/{eid}/nomina/cruce.csv")
def cruce_nomina_csv(eid: str, desde: dt.date | None = None, hasta: dt.date | None = None, j40s: str | None = Cookie(None)):
    import csv
    import io
    datos = cruce_nomina(eid, desde, hasta, j40s)
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["Resultado", "Persona", "Num. empleado", "CURP", "Periodo inicio", "Periodo fin", "UUID",
                "Dobles pagadas", "Triples pagadas", "Dobles registradas", "Triples registradas", "Monto estimado",
                "Explicación"])
    nombres = {"cuadra": "Cuadra", "de_menos": "Pagó de menos", "de_mas": "Pagó de más", "sin_persona": "Sin persona",
               "sin_nomina": "Sin recibo"}
    for x in datos["filas"]:
        w.writerow([nombres[x["tipo"]], x.get("empleado") or x.get("nombre", ""), x.get("num_empleado", ""), x.get("curp", ""),
                    x["inicio"], x["fin"], x.get("uuid", ""), x["dobles"], x["triples"], x["reg_dobles"], x["reg_triples"],
                    "" if x.get("monto") is None else x["monto"], x["texto"]])
    return Response("\ufeff" + f.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="cruce_nomina_{datos["desde"]}_{datos["hasta"]}.csv"'})


# ------------------------------------------------------------------ cumplimiento y documentos
@app.get("/api/e/{eid}/cumplimiento")
def cumplimiento(eid: str, j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        activos = [dict(e) for e in c.execute("SELECT * FROM empleados WHERE empresa_id=? AND baja IS NULL", (eid,))]
        obligados = [e for e in activos if not e["exencion"]]
        n = max(empresa["trabajadores_declarados"], len(activos))
        oblig = reglas.obligacion(n)
        aceptados = {r[0] for r in c.execute("SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND tipo='acepta_convenio'", (eid,))}
        capacitados = {r[0] for r in c.execute("SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND tipo='capacitacion'", (eid,))}
        verif = cadena.verifica(c, eid)
        hace15 = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=15)).isoformat()
        vencidas = c.execute("SELECT COUNT(*) FROM aclaraciones WHERE empresa_id=? AND estado='abierta' AND creada<?",
                             (eid, hace15)).fetchone()[0]
        sin_curp = [e["nombre"] for e in obligados if not S.curp_valida(e["curp"])]
        sin_puesto = [e["nombre"] for e in obligados if not e["puesto"]]
        sin_pin = [e["nombre"] for e in obligados if not e["pin_hash"]]

    def item(clave, titulo, ok, detalle, ayuda=""):
        return {"clave": clave, "titulo": titulo, "ok": ok, "detalle": detalle, "ayuda": ayuda}

    total = len(obligados) or 1
    items = [
        item("empresa", "Datos de la empleadora", bool(empresa["rfc"] and (empresa["registro_patronal"] or empresa["rfc"])),
             "RFC y registro patronal capturados" if empresa["rfc"] else "Falta el RFC o el registro patronal",
             "Disposición Cuarta, fr. II"),
        item("curp", "CURP y puesto de cada persona", not sin_curp and not sin_puesto,
             "Completo" if not sin_curp and not sin_puesto else
             f"{len(sin_curp)} sin CURP válida y {len(sin_puesto)} sin puesto", "Disposición Cuarta, fr. III"),
        item("pin", "Cada persona tiene su medio de identificación", not sin_pin,
             "Todos tienen PIN" if not sin_pin else f"{len(sin_pin)} personas sin PIN", "Disposición Séptima, fr. II"),
        item("convenio", "Convenio aceptado (para que el registro haga prueba plena)",
             len(aceptados & {e['id'] for e in obligados}) == len(obligados) and bool(obligados),
             f"{len(aceptados & {e['id'] for e in obligados})} de {len(obligados)} lo aceptaron",
             "LFT art. 132 fr. XXXIV y Disposición Décima Primera, fr. I"),
        item("capacitacion", "Capacitación para registrar y consultar",
             len(capacitados & {e['id'] for e in obligados}) == len(obligados) and bool(obligados),
             f"{len(capacitados & {e['id'] for e in obligados})} de {len(obligados)} confirmaron",
             "Disposición Décima Primera, fr. III"),
        item("integridad", "Cadena de registros íntegra", verif["integra"],
             f"{verif['total']} actos verificados" if verif["integra"] else verif["problema"], "Disposiciones Séptima y Novena"),
        item("aclaraciones", "Aclaraciones respondidas a tiempo", vencidas == 0,
             "Sin aclaraciones vencidas" if not vencidas else f"{vencidas} con más de 15 días sin respuesta", "Disposición Sexta"),
        item("biometria", "Sin datos biométricos", True, "El sistema identifica con PIN y código QR; no guarda huellas ni rostros",
             "Disposición Décima"),
        item("formatos", "Exportación en JSON, CSV y PDF", True, "Disponible en Reportes", "Disposición Séptima, fr. V"),
        item("alternativo", "Registro alternativo sin internet", True,
             "La pantalla del centro guarda los registros sin conexión y los envía al volver", "Disposición Séptima, fr. VI"),
    ]
    listos = sum(1 for i in items if i["ok"])
    return {"obligacion": oblig, "trabajadores": n, "obligados": len(obligados), "exentos": len(activos) - len(obligados),
            "items": items, "avance": round(listos * 100 / len(items)), "fuente": reglas.FUENTE,
            "reglas": {"jornada": reglas.JORNADA_SEMANAL, "tope_doble": reglas.TOPE_DOBLE,
                       "triple_max": reglas.TRIPLE_MAX_SEMANA, "extra_dia": reglas.EXTRA_MAX_DIA,
                       "dias_extra": reglas.DIAS_EXTRA_MAX, "total_dia": reglas.TOTAL_MAX_DIA},
            "exenciones": reglas.EXENCIONES}


@app.get("/api/e/{eid}/riesgo")
def riesgo(eid: str, desde: dt.date | None = None, hasta: dt.date | None = None, j40s: str | None = Cookie(None)):
    """Tablero para dirección: qué podría observar una inspección, a cuántas personas afecta y qué hacer."""
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        hoy_ = ahora(empresa["zona"]).date()
        d, h = _rango(desde or (hoy_ - dt.timedelta(days=90)), hasta, empresa["zona"])
        centros = {r["id"]: r["nombre"] for r in c.execute("SELECT id, nombre FROM centros WHERE empresa_id=?", (eid,))}
        informes = _informes(c, empresa, d, h, None)
        activos = [dict(e) for e in c.execute("SELECT * FROM empleados WHERE empresa_id=? AND baja IS NULL AND exencion=''", (eid,))]
        aceptados = {r[0] for r in c.execute("SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND tipo='acepta_convenio'", (eid,))}
        hace14 = (hoy_ - dt.timedelta(days=14)).isoformat()
        con_marcas = {r[0] for r in c.execute("SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND ocurrido>=? AND "
                                              "tipo IN ('entrada','salida')", (eid, hace14))}
        con_incidencia = {r[0] for r in c.execute("SELECT DISTINCT empleado_id FROM registros WHERE empresa_id=? AND tipo='incidencia' "
                                                  "AND json_extract(datos,'$.hasta')>=?", (eid, hace14))}
        verif = cadena.verifica(c, eid)
        hace15 = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=15)).isoformat()
        vencidas = [dict(r) for r in c.execute("SELECT a.*, e.nombre FROM aclaraciones a JOIN empleados e ON e.id=a.empleado_id "
                                               "WHERE a.empresa_id=? AND a.estado='abierta' AND a.creada<?", (eid, hace15))]
        cruce = _cruce(c, empresa, d, h)
        n = max(empresa["trabajadores_declarados"], len(activos))
    oblig = reglas.obligacion(n)
    obligada = bool(oblig["fecha"]) and oblig["fecha"] <= hoy_.isoformat()
    multa = [round(x * reglas.UMA["valor"]) for x in reglas.MULTA_REGISTRO_UMA]

    excesos: dict[str, list[dict]] = {"triples": [], "dia12": [], "extra_dia": [], "dias_extra": [], "menores": []}
    for inf in informes:
        e = inf["empleado"]
        lugar = centros.get(e.get("centro_id"), "Sin centro")
        for s in inf["semanas"]:
            dias_s = [x for x in inf["dias_todos"] if s["inicio"] <= x["fecha"] <= (dt.date.fromisoformat(s["inicio"]) + dt.timedelta(days=6)).isoformat()]
            ficha = {"empleado": e["nombre"], "centro": lugar, "semana": s["inicio"]}
            if s["triples"] > reglas.TRIPLE_MAX_SEMANA:
                excesos["triples"].append(ficha)
            if any(x["trabajadas"] > reglas.TOTAL_MAX_DIA for x in dias_s):
                excesos["dia12"].append(ficha)
            if any(x.get("extra_dia", 0) > reglas.EXTRA_MAX_DIA for x in dias_s):
                excesos["extra_dia"].append(ficha)
            if sum(1 for x in dias_s if x.get("extra_dia", 0) > 0) > reglas.DIAS_EXTRA_MAX:
                excesos["dias_extra"].append(ficha)
            if e.get("menor") and s["extra"] > 0:
                excesos["menores"].append(ficha)

    def personas(fichas):
        return sorted({f["empleado"] for f in fichas})

    def por_centro(fichas):
        cuenta: dict[str, int] = {}
        for f in fichas:
            cuenta[f["centro"]] = cuenta.get(f["centro"], 0) + 1
        return dict(sorted(cuenta.items(), key=lambda x: -x[1]))

    items = []

    def item(clave, severidad, titulo, afectados, detalle, fundamento, accion, multa_rango=None, monto=None, centros_=None):
        if afectados:
            items.append({"clave": clave, "severidad": severidad, "titulo": titulo, "afectados": len(afectados),
                          "nombres": afectados[:8], "detalle": detalle, "fundamento": fundamento, "accion": accion,
                          "multa": multa_rango, "monto": monto, "por_centro": centros_ or {}})

    if not verif["integra"]:
        items.append({"clave": "integridad", "severidad": "critica", "titulo": "El libro de registros fue alterado",
                      "afectados": 1, "nombres": [], "detalle": verif["problema"], "fundamento": "Disposiciones Séptima y Novena",
                      "accion": "Restaura el último respaldo íntegro y revisa quién tuvo acceso a la base de datos.",
                      "multa": multa, "monto": None, "por_centro": {}})
    sin_registro = [e["nombre"] for e in activos if e["id"] not in con_marcas and e["id"] not in con_incidencia]
    item("sin_registro", "critica" if obligada else "media", "Personas sin registro de jornada en los últimos 14 días",
         sin_registro, ("La empresa ya está obligada: cada persona sin registro es un incumplimiento."
                        if obligada else f"La obligación empieza el {oblig['fecha']}; conviene que ya registren."),
         "LFT art. 132 fr. XXXIV y art. 994 fr. IV Bis", "Que registren en la pantalla del centro o con su celular, o "
         "captura su incidencia (vacaciones, incapacidad) si no trabajaron.", multa if obligada else None)
    sin_convenio = [e["nombre"] for e in activos if e["id"] not in aceptados]
    item("convenio", "alta", "El registro no hace prueba plena para estas personas", sin_convenio,
         "La ley dice que el registro hace prueba plena solo si la persona y la empresa lo acordaron. Sin convenio, en "
         "una demanda pesa menos que el dicho de la persona.", "LFT art. 132 fr. XXXIV",
         "Que acepten el convenio desde su celular (Mi jornada → Convenio).")
    item("pago_de_menos", "alta", "Horas extra registradas que se pagaron de menos",
         sorted({f["empleado"] for f in cruce["filas"] if f["tipo"] in ("de_menos", "sin_nomina")}),
         f"{cruce['resumen']['horas_de_menos'] + cruce['resumen']['horas_sin_nomina']:.1f} h sin pagar según la nómina timbrada.",
         "LFT arts. 66 a 68", "Revisa el cruce con la nómina y paga la diferencia en el siguiente periodo.",
         monto=round(cruce["resumen"]["monto_de_menos"] + sum(f.get("monto") or 0 for f in cruce["filas"] if f["tipo"] == "sin_nomina"), 2))
    item("pago_sin_registro", "media", "Horas extra pagadas que el registro no respalda",
         sorted({f["empleado"] for f in cruce["filas"] if f["tipo"] == "de_mas"}),
         "Pagos de horas extra sin soporte en el registro: en una revisión no hay cómo demostrarlos.",
         "LFT art. 132 fr. XXXIV", "Corrige el registro con su motivo (si sí se trabajaron) o ajusta la nómina.")
    item("triples", "alta", f"Más de {reglas.TRIPLE_MAX_SEMANA} horas al triple en una semana", personas(excesos["triples"]),
         f"{len(excesos['triples'])} semanas-persona rebasan el máximo legal de tiempo extra.", "LFT art. 68",
         "Reparte la carga o contrata apoyo: ese tiempo no se puede pedir aunque se pague.", centros_=por_centro(excesos["triples"]))
    item("dia12", "alta", f"Días de más de {reglas.TOTAL_MAX_DIA} horas", personas(excesos["dia12"]),
         f"{len(excesos['dia12'])} semanas-persona con algún día de más de {reglas.TOTAL_MAX_DIA} horas.", "LFT art. 68",
         "Ajusta turnos: la ley no permite pasar de 12 horas en un día.", centros_=por_centro(excesos["dia12"]))
    item("extra_dia", "media", f"Más de {reglas.EXTRA_MAX_DIA} horas extra en un día", personas(excesos["extra_dia"]),
         f"{len(excesos['extra_dia'])} semanas-persona.", "LFT art. 66", "Limita el tiempo extra diario a 4 horas.",
         centros_=por_centro(excesos["extra_dia"]))
    item("dias_extra", "media", f"Horas extra en más de {reglas.DIAS_EXTRA_MAX} días de la semana", personas(excesos["dias_extra"]),
         f"{len(excesos['dias_extra'])} semanas-persona.", "LFT art. 66", "Concentra el tiempo extra en un máximo de 4 días.",
         centros_=por_centro(excesos["dias_extra"]))
    item("menores", "critica", "Menores de edad con horas extra", personas(excesos["menores"]),
         "La ley prohíbe el tiempo extra a menores de 18 años.", "LFT art. 178", "Suspende de inmediato el tiempo extra de estas personas.")
    item("aclaraciones", "media", "Aclaraciones sin respuesta en 15 días", sorted({a["nombre"] for a in vencidas}),
         f"{len(vencidas)} solicitudes vencidas.", "Disposición Sexta", "Respóndelas en Aclaraciones.")

    orden = {"critica": 0, "alta": 1, "media": 2}
    items.sort(key=lambda i: (orden[i["severidad"]], -i["afectados"]))
    nivel = "critico" if any(i["severidad"] == "critica" for i in items) else "alto" if any(
        i["severidad"] == "alta" for i in items) else "medio" if items else "bajo"
    return {"desde": d.isoformat(), "hasta": h.isoformat(), "nivel": nivel, "obligacion": oblig, "obligada": obligada,
            "trabajadores": n, "items": items, "uma": reglas.UMA, "multa_registro": {"uma": reglas.MULTA_REGISTRO_UMA, "pesos": multa},
            "nomina_importada": not cruce["sin_nomina_importada"],
            "aviso": "Estimación para priorizar, no asesoría legal. La multa del registro es la del art. 994 fr. IV Bis; "
                     "las demás observaciones pueden generar otras sanciones y adeudos."}


@app.get("/api/e/{eid}/documentos/{doc}")
def documento(eid: str, doc: Literal["convenio", "aviso", "capacitacion"], empleado: str | None = None,
              j40s: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        u = _sesion_usuario(c, j40s)
        empresa = _empresa(c, u, eid)
        if doc == "convenio":
            e = _empleado(c, eid, empleado) if empleado else None
            acepto = _uno(c, "SELECT * FROM registros WHERE empresa_id=? AND empleado_id=? AND tipo='acepta_convenio'"
                             " ORDER BY seq DESC LIMIT 1", eid, empleado) if empleado else None
            cuerpo = documentos.convenio_pdf(empresa, e, acepto)
        elif doc == "aviso":
            cuerpo = documentos.aviso_privacidad_pdf(empresa)
        else:
            filas = []
            for e in c.execute("SELECT * FROM empleados WHERE empresa_id=? AND baja IS NULL AND exencion='' ORDER BY nombre", (eid,)):
                r = _uno(c, "SELECT ocurrido FROM registros WHERE empleado_id=? AND tipo='capacitacion' ORDER BY seq DESC LIMIT 1", e["id"])
                filas.append({"numero": e["numero"], "nombre": e["nombre"], "puesto": e["puesto"],
                              "fecha": r["ocurrido"][:10] if r else ""})
            cuerpo = documentos.constancia_capacitacion_pdf(empresa, filas)
    return Response(cuerpo, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{doc}.pdf"'})


# ------------------------------------------------------------------ kiosco (pantalla del centro de trabajo)
def _centro_por_token(c, token: str) -> tuple[dict, dict]:
    centro = _uno(c, "SELECT * FROM centros WHERE kiosco_token=? AND activo=1", token)
    if not centro:
        raise HTTPException(404, "Esta pantalla ya no es válida. Pide al administrador el enlace nuevo.")
    return centro, _uno(c, "SELECT * FROM empresas WHERE id=?", centro["empresa_id"])


def _url_base(request: Request) -> str:
    return os.environ.get("JORNADA_URL") or str(request.base_url).rstrip("/")


@app.get("/api/kiosco/{token}")
def kiosco(token: str, request: Request):
    with bd().tx(escritura=False) as c:
        centro, empresa = _centro_por_token(c, token)
    v = S.ventana_actual()
    return {"centro": centro["nombre"], "empresa": empresa["nombre"], "hora": ahora(empresa["zona"]).strftime("%H:%M"),
            "ventana": v, "segundos": S.VENTANA_QR - int(dt.datetime.now().timestamp()) % S.VENTANA_QR,
            "url": f"{_url_base(request)}/c/{centro['id']}/{v}.{S.firma_qr(empresa['secreto'], centro['id'], v)}"}


@app.get("/api/kiosco/{token}/qr.svg")
def kiosco_qr(token: str, request: Request):
    datos = kiosco(token, request)
    return Response(exporta.qr_svg(datos["url"]), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


class KioscoPin(BaseModel):
    numero: str = Field(min_length=1, max_length=20)
    pin: str = Field(min_length=4, max_length=8)


class KioscoMarca(KioscoPin):
    tipo: Literal["entrada", "salida", "inicio_descanso", "fin_descanso"]
    ocurrido: dt.datetime | None = None          # solo para registros guardados sin conexión
    local_id: str | None = Field(None, max_length=60)


def _empleado_pin(c, empresa: dict, numero: str, pin: str, clave: str) -> dict:
    _limita(c, clave, maximo=6, minutos=10)
    e = _uno(c, "SELECT * FROM empleados WHERE empresa_id=? AND numero=? AND baja IS NULL", empresa["id"], numero.strip())
    if not e or not e["pin_hash"] or not S.verifica_secreto(pin, e["pin_hash"]):
        _falla(c, clave)
        raise FallaAcceso(401, "Número o PIN incorrectos.")
    return e


@app.post("/api/kiosco/{token}/identificar")
def kiosco_identifica(token: str, datos: KioscoPin):
    with bd().tx() as c:
        centro, empresa = _centro_por_token(c, token)
        e = _empleado_pin(c, empresa, datos.numero, datos.pin, f"kiosco:{centro['id']}:{datos.numero}")
        est = _estado_actual(c, e, empresa["zona"])
    return {"nombre": e["nombre"], **est}


@app.post("/api/kiosco/{token}/checar")
def kiosco_checa(token: str, datos: KioscoMarca):
    with bd().tx() as c:
        centro, empresa = _centro_por_token(c, token)
        e = _empleado_pin(c, empresa, datos.numero, datos.pin, f"kiosco:{centro['id']}:{datos.numero}")
        origen, ocurrido, extra = "kiosco", None, {"metodo": "numero_y_pin"}
        if datos.ocurrido:                       # registro alternativo: se guardó en la pantalla sin conexión
            cuando = datos.ocurrido if datos.ocurrido.tzinfo else datos.ocurrido.replace(tzinfo=ahora(empresa["zona"]).tzinfo)
            atraso = (ahora(empresa["zona"]) - cuando).total_seconds()
            if atraso < -120 or atraso > 7 * 86400:
                raise HTTPException(400, "La fecha del registro guardado sin conexión no es válida.")
            if datos.local_id and _uno(c, "SELECT id FROM registros WHERE empresa_id=? AND json_extract(datos,'$.local_id')=?",
                                       empresa["id"], datos.local_id):
                return {"ok": True, "duplicado": True}
            if atraso > 90:
                origen, ocurrido = "alternativo", a_texto(cuando)
                extra.update({"local_id": datos.local_id, "motivo": "Guardado en la pantalla sin conexión"})
        r = _marca(c, empresa, e, datos.tipo, origen, f"empleado:{e['id']}", centro, ocurrido, extra)
    return _respuesta_marcaje(r, e, empresa["zona"])


# ------------------------------------------------------------------ celular de la persona trabajadora
@app.get("/c/{centro_id}/{codigo}")
def entra_por_qr(centro_id: str, codigo: str):
    if not re.fullmatch(r"\d+\.[A-Za-z0-9_-]{12}", codigo) or not re.fullmatch(r"[a-f0-9]{32}", centro_id):
        raise HTTPException(404)
    ventana, firma = codigo.split(".")
    return RedirectResponse(f"/#/checar/{centro_id}/{ventana}/{firma}", status_code=303)


def _sesion_empleado(c, token: str | None) -> tuple[dict, dict]:
    if not token:
        raise HTTPException(401, "Vincula tu celular primero.")
    d = _uno(c, "SELECT * FROM dispositivos WHERE token_hash=? AND revocado IS NULL", S.huella_token(token))
    if not d:
        raise HTTPException(401, "Este celular ya no está vinculado. Vuelve a vincularlo.")
    e = _uno(c, "SELECT * FROM empleados WHERE id=?", d["empleado_id"])
    if not e or e["baja"]:
        raise HTTPException(403, "Esta persona está dada de baja.")
    return e, _uno(c, "SELECT * FROM empresas WHERE id=?", e["empresa_id"])


class Vincular(BaseModel):
    centro_id: str = Field(max_length=40)
    numero: str = Field(min_length=1, max_length=20)
    pin: str = Field(min_length=4, max_length=8)
    nombre_dispositivo: str = Field("", max_length=80)


@app.post("/api/t/vincular")
def vincula(datos: Vincular, request: Request, response: Response):
    with bd().tx() as c:
        centro = _uno(c, "SELECT * FROM centros WHERE id=? AND activo=1", datos.centro_id)
        if not centro:
            raise HTTPException(404, "Código no válido. Escanea de nuevo la pantalla del centro de trabajo.")
        empresa = _uno(c, "SELECT * FROM empresas WHERE id=?", centro["empresa_id"])
        e = _empleado_pin(c, empresa, datos.numero, datos.pin, f"vincular:{empresa['id']}:{datos.numero}")
        if _uno(c, "SELECT id FROM dispositivos WHERE empleado_id=? AND revocado IS NULL", e["id"]):
            raise HTTPException(409, "Ya tienes otro celular vinculado. Pide a tu supervisor que lo libere.")
        t = S.token()
        c.execute("INSERT INTO dispositivos (id, empleado_id, token_hash, nombre, creado) VALUES (?,?,?,?,?)",
                  (nuevo_id(), e["id"], S.huella_token(t), datos.nombre_dispositivo[:80], ahora_utc()))
        cadena.agrega(c, empresa["id"], "vincula_celular", a_texto(ahora(empresa["zona"])), "celular",
                      f"empleado:{e['id']}", e["id"], {"dispositivo": datos.nombre_dispositivo[:80]})
    response.set_cookie(COOKIE_DISPOSITIVO, t, httponly=True, samesite="lax", secure=request.url.scheme == "https",
                        max_age=60 * 60 * 24 * 730, path="/")
    return {"ok": True, "nombre": e["nombre"]}


@app.get("/api/t/yo")
def trabajador(j40d: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        e, empresa = _sesion_empleado(c, j40d)
        acepto = _uno(c, "SELECT ocurrido FROM registros WHERE empleado_id=? AND tipo='acepta_convenio' ORDER BY seq DESC LIMIT 1", e["id"])
        capac = _uno(c, "SELECT ocurrido FROM registros WHERE empleado_id=? AND tipo='capacitacion' ORDER BY seq DESC LIMIT 1", e["id"])
        est = _estado_actual(c, e, empresa["zona"])
    return {"empleado": {k: e[k] for k in ("id", "numero", "nombre", "puesto", "modalidad")}, "empresa": empresa["nombre"],
            "convenio_aceptado": acepto["ocurrido"] if acepto else None, "capacitacion": capac["ocurrido"] if capac else None,
            "puede_teletrabajo": e["modalidad"] != "presencial", **est}


class MarcaCelular(BaseModel):
    tipo: Literal["entrada", "salida", "inicio_descanso", "fin_descanso"]
    pin: str = Field(min_length=4, max_length=8)
    centro_id: str | None = Field(None, max_length=40)
    ventana: int | None = None
    firma: str | None = Field(None, max_length=20)
    teletrabajo: bool = False
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    precision_m: float | None = Field(None, ge=0, le=100000)


@app.post("/api/t/checar")
def checa_celular(datos: MarcaCelular, j40d: str | None = Cookie(None)):
    with bd().tx() as c:
        e, empresa = _sesion_empleado(c, j40d)
        clave = f"pin:{e['id']}"
        _limita(c, clave, maximo=6, minutos=10)
        if not S.verifica_secreto(datos.pin, e["pin_hash"] or ""):
            _falla(c, clave)
            raise FallaAcceso(401, "PIN incorrecto.")
        centro, extra = None, {"metodo": "celular_qr_pin"}
        if datos.teletrabajo:
            if e["modalidad"] == "presencial":
                raise HTTPException(403, "Tu modalidad es presencial: registra en la pantalla del centro de trabajo.")
            extra.update({"modalidad": "teletrabajo", "metodo": "celular_pin"})
        else:
            centro = _uno(c, "SELECT * FROM centros WHERE id=? AND empresa_id=? AND activo=1", datos.centro_id or "", empresa["id"])
            if not centro or datos.ventana is None or not S.qr_vigente(empresa["secreto"], centro["id"], datos.ventana, datos.firma or ""):
                raise HTTPException(400, "El código ya caducó. Vuelve a escanear la pantalla del centro de trabajo.")
            if centro["lat"] is not None and datos.lat is not None:
                dist = _distancia_m(centro["lat"], centro["lon"], datos.lat, datos.lon)
                extra.update({"distancia_m": round(dist), "fuera_de_zona": dist > centro["radio_m"] + (datos.precision_m or 0)})
        c.execute("UPDATE dispositivos SET ultimo_uso=? WHERE token_hash=?", (ahora_utc(), S.huella_token(j40d)))
        r = _marca(c, empresa, e, datos.tipo, "celular", f"empleado:{e['id']}", centro, None, extra)
    return _respuesta_marcaje(r, e, empresa["zona"])


@app.get("/api/t/registros")
def mis_registros(desde: dt.date | None = None, hasta: dt.date | None = None, j40d: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        e, empresa = _sesion_empleado(c, j40d)
        d, h = _rango(desde, hasta, empresa["zona"])
        inf = _informe(c, empresa, e, d, h)
        acl = [dict(x) for x in c.execute("SELECT * FROM aclaraciones WHERE empleado_id=? ORDER BY creada DESC LIMIT 30", (e["id"],))]
    return {"dias": list(reversed(inf["dias"])), "semanas": list(reversed(inf["semanas"])), "aclaraciones": acl,
            "limite_aclaracion": (ahora(empresa["zona"]).date() - dt.timedelta(days=15)).isoformat()}


class NuevaAclaracion(BaseModel):
    fecha: dt.date
    mensaje: str = Field(min_length=5, max_length=1000)


@app.post("/api/t/aclaraciones")
def pide_aclaracion(datos: NuevaAclaracion, j40d: str | None = Cookie(None)):
    with bd().tx() as c:
        e, empresa = _sesion_empleado(c, j40d)
        hoy_ = ahora(empresa["zona"]).date()
        if datos.fecha > hoy_ or (hoy_ - datos.fecha).days > 15:
            raise HTTPException(400, "Solo puedes pedir aclaraciones de los últimos 15 días.")
        aid = nuevo_id()
        c.execute("INSERT INTO aclaraciones (id, empresa_id, empleado_id, fecha, mensaje, creada) VALUES (?,?,?,?,?,?)",
                  (aid, empresa["id"], e["id"], datos.fecha.isoformat(), datos.mensaje.strip(), ahora_utc()))
        cadena.agrega(c, empresa["id"], "aclaracion", a_texto(ahora(empresa["zona"])), "celular", f"empleado:{e['id']}",
                      e["id"], {"aclaracion_id": aid, "fecha": datos.fecha.isoformat(), "mensaje": datos.mensaje.strip()})
    return {"ok": True}


@app.get("/api/t/convenio")
def ver_convenio(j40d: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        e, empresa = _sesion_empleado(c, j40d)
    return {"version": documentos.VERSION_CONVENIO,
            "clausulas": [{"titulo": t, "texto": x} for t, x in documentos.clausulas(empresa, e)]}


class ConPin(BaseModel):
    pin: str = Field(min_length=4, max_length=8)


def _acto_con_pin(tipo: str, datos: ConPin, token: str | None, extra_fn) -> dict:
    with bd().tx() as c:
        e, empresa = _sesion_empleado(c, token)
        clave = f"pin:{e['id']}"
        _limita(c, clave, maximo=6, minutos=10)
        if not S.verifica_secreto(datos.pin, e["pin_hash"] or ""):
            _falla(c, clave)
            raise FallaAcceso(401, "PIN incorrecto.")
        r = cadena.agrega(c, empresa["id"], tipo, a_texto(ahora(empresa["zona"])), "celular", f"empleado:{e['id']}",
                          e["id"], extra_fn(empresa, e))
    return {"ok": True, "folio": r["seq"]}


@app.post("/api/t/convenio/aceptar")
def acepta_convenio(datos: ConPin, j40d: str | None = Cookie(None)):
    return _acto_con_pin("acepta_convenio", datos, j40d, lambda emp, e: {
        "version": documentos.VERSION_CONVENIO, "huella_texto": documentos.huella_convenio(emp, e)})


@app.post("/api/t/capacitacion")
def confirma_capacitacion(datos: ConPin, j40d: str | None = Cookie(None)):
    return _acto_con_pin("capacitacion", datos, j40d, lambda emp, e: {
        "confirma": "Recibí capacitación para registrar entrada y salida, registrar incidencias y consultar mis registros."})


class CambioPin(BaseModel):
    actual: str = Field(min_length=4, max_length=8)
    nuevo: str = Field(min_length=4, max_length=8)


@app.post("/api/t/pin")
def cambia_pin(datos: CambioPin, j40d: str | None = Cookie(None)):
    if not S.pin_valido(datos.nuevo):
        raise HTTPException(400, "El PIN nuevo debe tener de 4 a 8 números y no ser una secuencia obvia.")
    with bd().tx() as c:
        e, empresa = _sesion_empleado(c, j40d)
        clave = f"pin:{e['id']}"
        _limita(c, clave, maximo=6, minutos=10)
        if not S.verifica_secreto(datos.actual, e["pin_hash"] or ""):
            _falla(c, clave)
            raise FallaAcceso(401, "PIN actual incorrecto.")
        c.execute("UPDATE empleados SET pin_hash=? WHERE id=?", (S.hash_secreto(datos.nuevo), e["id"]))
    return {"ok": True}


@app.get("/api/t/registros.pdf")
def mis_registros_pdf(desde: dt.date | None = None, hasta: dt.date | None = None, j40d: str | None = Cookie(None)):
    with bd().tx(escritura=False) as c:
        e, empresa = _sesion_empleado(c, j40d)
        d, h = _rango(desde, hasta, empresa["zona"])
        inf = _informe(c, empresa, e, d, h)
        verif = cadena.verifica(c, empresa["id"])
    cuerpo = exporta.a_pdf(empresa, [inf], {"desde": d.isoformat(), "hasta": h.isoformat()}, verif)
    return Response(cuerpo, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="mis_registros.pdf"'})


# ------------------------------------------------------------------ interfaz web
if WEB.exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/{ruta:path}", include_in_schema=False)
def interfaz(ruta: str):
    if ruta.startswith("api/"):
        raise HTTPException(404)
    archivo = (WEB / ruta).resolve()
    if ruta and archivo.is_file() and WEB.resolve() in archivo.parents:
        return FileResponse(archivo)
    indice = WEB / "index.html"
    if indice.exists():
        return FileResponse(indice, headers={"Cache-Control": "no-cache"})
    return HTMLResponse("<h1>Jornada 40</h1><p>Falta compilar la interfaz (web/dist).</p>")
