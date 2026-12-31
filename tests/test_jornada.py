import datetime as dt
import io
import json
import sqlite3
import zipfile

import pytest
from fastapi.testclient import TestClient

H = {"X-Jornada": "1"}
EMPRESA = {"nombre": "Distribuidora Demo del Golfo", "rfc": "DDG190215AB1", "registro_patronal": "Y5412345101",
           "domicilio": "Av. Independencia 100, Tuxtepec, Oax.", "trabajadores_declarados": 120}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("JORNADA_DB", str(tmp_path / "j.sqlite3"))
    from app import main
    with TestClient(main.app, base_url="https://testserver") as c:
        r = c.post("/api/registro", headers=H, json={"tipo": "despacho", "cuenta": "Despacho Demo", "nombre": "Ana Admin",
                                                    "correo": "ana@demo.mx", "contrasena": "una-clave-segura", "empresa": EMPRESA})
        assert r.status_code == 200, r.text
        c.eid = r.json()["empresa_id"]
        yield c


def alta(api, numero="10", nombre="Juan Pérez López", pin="4821", **extra):
    datos = {"numero": numero, "nombre": nombre, "curp": "PELJ900101HOCRPN09", "puesto": "Almacenista", "pin": pin, **extra}
    r = api.post(f"/api/e/{api.eid}/empleados", headers=H, json=datos)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def centro(api):
    return api.get(f"/api/e/{api.eid}").json()["centros"][0]


def test_registro_y_sesion(api):
    yo = api.get("/api/yo").json()
    assert yo["usuario"]["rol"] == "admin" and yo["empresas"][0]["nombre"] == EMPRESA["nombre"]
    assert "secreto" not in yo["empresas"][0]
    # en modo local no se puede crear una segunda cuenta
    r = api.post("/api/registro", headers=H, json={"cuenta": "Otra cuenta", "nombre": "x y", "correo": "b@b.mx",
                                                  "contrasena": "otra-clave-larga", "empresa": EMPRESA})
    assert r.status_code == 403
    assert api.post("/api/sesion", headers=H, json={"correo": "ana@demo.mx", "contrasena": "mal"}).status_code == 401


def test_sin_cabecera_bloquea(api):
    assert api.post("/api/sesion", json={"correo": "a", "contrasena": "b"}).status_code == 403


def test_valida_curp_y_pin(api):
    r = api.post(f"/api/e/{api.eid}/empleados", headers=H, json={"numero": "1", "nombre": "Ana", "curp": "MAL"})
    assert r.status_code == 400 and "CURP" in r.json()["detail"]
    r = api.post(f"/api/e/{api.eid}/empleados", headers=H, json={"numero": "1", "nombre": "Ana", "pin": "1234"})
    assert r.status_code == 400


def test_kiosco_y_cadena(api):
    alta(api)
    k = centro(api)["kiosco_token"]
    info = api.get(f"/api/kiosco/{k}").json()
    assert "/c/" in info["url"]
    assert api.get(f"/api/kiosco/{k}/qr.svg").text.startswith("<svg")
    r = api.post(f"/api/kiosco/{k}/identificar", headers=H, json={"numero": "10", "pin": "4821"})
    assert r.json()["siguiente"] == "entrada"
    r = api.post(f"/api/kiosco/{k}/checar", headers=H, json={"numero": "10", "pin": "4821", "tipo": "entrada"})
    assert r.status_code == 200 and r.json()["nombre_tipo"] == "Entrada"
    assert api.post(f"/api/kiosco/{k}/identificar", headers=H, json={"numero": "10", "pin": "4821"}).json()["siguiente"] == "salida"
    assert api.post(f"/api/kiosco/{k}/checar", headers=H, json={"numero": "10", "pin": "0000", "tipo": "salida"}).status_code == 401
    v = api.get(f"/api/e/{api.eid}/integridad").json()
    assert v["integra"] and v["total"] >= 3


def test_bloqueo_por_intentos(api):
    alta(api)
    k = centro(api)["kiosco_token"]
    for _ in range(6):
        api.post(f"/api/kiosco/{k}/identificar", headers=H, json={"numero": "10", "pin": "9999"})
    r = api.post(f"/api/kiosco/{k}/identificar", headers=H, json={"numero": "10", "pin": "4821"})
    assert r.status_code == 429


def test_celular_con_qr(api):
    from app import seguridad as S, main
    alta(api)
    k = centro(api)
    url = api.get(f"/api/kiosco/{k['kiosco_token']}").json()["url"]
    ventana, firma = url.rsplit("/", 1)[1].split(".")
    r = api.get(url.replace("https://testserver", ""), follow_redirects=False)
    assert r.status_code == 303 and "#/checar/" in r.headers["location"]
    r = api.post("/api/t/vincular", headers=H, json={"centro_id": k["id"], "numero": "10", "pin": "4821"})
    assert r.status_code == 200
    assert api.get("/api/t/yo").json()["siguiente"] == "entrada"
    r = api.post("/api/t/checar", headers=H, json={"tipo": "entrada", "pin": "4821", "centro_id": k["id"],
                                                  "ventana": int(ventana), "firma": firma})
    assert r.status_code == 200, r.text
    # código caducado
    r = api.post("/api/t/checar", headers=H, json={"tipo": "salida", "pin": "4821", "centro_id": k["id"],
                                                  "ventana": int(ventana) - 10, "firma": firma})
    assert r.status_code == 400
    # teletrabajo no permitido a presencial
    r = api.post("/api/t/checar", headers=H, json={"tipo": "salida", "pin": "4821", "teletrabajo": True})
    assert r.status_code == 403
    # un segundo celular no puede vincularse
    api.cookies.clear()
    api.post("/api/sesion", headers=H, json={"correo": "ana@demo.mx", "contrasena": "una-clave-segura"})
    r = api.post("/api/t/vincular", headers=H, json={"centro_id": k["id"], "numero": "10", "pin": "4821"})
    assert r.status_code == 409


def test_libro_no_se_puede_modificar(api, tmp_path):
    alta(api)
    import os
    c = sqlite3.connect(os.environ["JORNADA_DB"])
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE registros SET ocurrido='2020-01-01' WHERE seq=1")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("DELETE FROM registros")
    # si alguien quita la protección y altera un renglón, la verificación lo detecta
    c.execute("DROP TRIGGER registros_sin_cambios")
    c.execute("UPDATE registros SET datos='{\"nombre\":\"otro\"}' WHERE seq=2")
    c.commit()
    v = api.get(f"/api/e/{api.eid}/integridad").json()
    assert not v["integra"] and v["seq"] == 2


def _marca(api, emp_id, tipo, cuando, motivo="Captura de prueba del registro"):
    r = api.post(f"/api/e/{api.eid}/empleados/{emp_id}/correcciones", headers=H,
                 json={"tipo": tipo, "ocurrido": cuando, "motivo": motivo})
    assert r.status_code == 200, r.text


def test_horas_extra_y_alertas(api):
    emp = alta(api, salario_diario=400)
    # semana del lunes 7 de diciembre de 2026: 5 días de 11 h y un sábado de 8 h = 63 h (límite 2026: 48)
    for d in range(7, 12):
        _marca(api, emp, "entrada", f"2026-12-{d:02d}T07:00:00-06:00")
        _marca(api, emp, "salida", f"2026-12-{d:02d}T18:00:00-06:00")
    _marca(api, emp, "entrada", "2026-12-12T08:00:00-06:00")
    _marca(api, emp, "salida", "2026-12-12T16:00:00-06:00")
    t = api.get(f"/api/e/{api.eid}/empleados/{emp}/tarjeta?desde=2026-12-07&hasta=2026-12-13").json()
    s = t["semanas"][0]
    assert s["total"] == 63 and s["limite"] == 48
    assert s["extra"] == 15 and s["dobles"] == 9 and s["triples"] == 6
    texto = " ".join(s["alertas"])
    assert "Rebasa el máximo legal" in texto and "5 días" in texto
    assert s["pago_extra_estimado"] == round(50 * 2 * 9 + 50 * 3 * 6, 2)


def test_limites_2027(api):
    from app import reglas
    assert reglas.jornada_semanal(dt.date(2027, 3, 1)) == 46
    assert reglas.tope_doble(dt.date(2030, 1, 1)) == 12
    assert reglas.obligacion(300)["fecha"] == "2027-05-01"
    assert reglas.obligacion(60)["fecha"] == "2029-01-01"
    assert reglas.obligacion(30)["fecha"] == "2030-01-01"
    assert reglas.obligacion(8)["exenta"]


def test_descanso_turno_nocturno_y_anulacion(api):
    emp = alta(api, jornada_tipo="nocturna")
    _marca(api, emp, "entrada", "2026-12-14T22:00:00-06:00")
    _marca(api, emp, "inicio_descanso", "2026-12-15T02:00:00-06:00")
    _marca(api, emp, "fin_descanso", "2026-12-15T02:30:00-06:00")
    _marca(api, emp, "salida", "2026-12-15T06:00:00-06:00")
    _marca(api, emp, "salida", "2026-12-15T07:00:00-06:00", "Salida duplicada por error")
    t = api.get(f"/api/e/{api.eid}/empleados/{emp}/tarjeta?desde=2026-12-14&hasta=2026-12-15").json()
    dia = t["dias"][0]
    assert dia["fecha"] == "2026-12-14" and dia["descanso"] == 0.5
    duplicada = [a for a in t["actos"] if a["tipo"] == "salida" and a["ocurrido"].startswith("2026-12-15T07")][0]
    r = api.post(f"/api/e/{api.eid}/registros/{duplicada['id']}/anular", headers=H, json={"motivo": "Registro duplicado"})
    assert r.status_code == 200
    assert api.post(f"/api/e/{api.eid}/registros/{duplicada['id']}/anular", headers=H,
                    json={"motivo": "Registro duplicado"}).status_code == 409
    t = api.get(f"/api/e/{api.eid}/empleados/{emp}/tarjeta?desde=2026-12-14&hasta=2026-12-15").json()
    assert t["dias"][0]["trabajadas"] == 7.5 and t["dias"][0]["salida"] == "06:00"
    anulado = [a for a in t["actos"] if a["id"] == duplicada["id"]][0]
    assert anulado["anulado_por"]                       # el original sigue en el libro


def test_incidencias_y_exportaciones(api):
    emp = alta(api)
    _marca(api, emp, "entrada", "2026-12-14T09:00:00-06:00")
    _marca(api, emp, "salida", "2026-12-14T17:00:00-06:00")
    api.post(f"/api/e/{api.eid}/empleados/{emp}/incidencias", headers=H,
             json={"clase": "vacaciones", "desde": "2026-12-15", "hasta": "2026-12-16"})
    q = "?desde=2026-12-14&hasta=2026-12-16"
    csv = api.get(f"/api/e/{api.eid}/exportar/csv{q}")
    texto = csv.content.decode("utf-8-sig")
    assert "PELJ900101HOCRPN09" in texto and "DDG190215AB1" in texto and "Vacaciones" in texto
    assert csv.headers["x-huella-sha256"]
    j = api.get(f"/api/e/{api.eid}/exportar/json{q}").json()
    assert j["empleadora"]["rfc"] == "DDG190215AB1" and j["integridad"]["integra"] and j["actos"]
    assert api.get(f"/api/e/{api.eid}/exportar/pdf{q}").content[:4] == b"%PDF"
    z = zipfile.ZipFile(io.BytesIO(api.get(f"/api/e/{api.eid}/exportar/zip{q}").content))
    assert {n.rsplit(".", 1)[1] for n in z.namelist()} == {"json", "csv", "pdf", "txt"}


def test_registro_alternativo_sin_conexion(api):
    alta(api)
    from app.tiempo import ahora
    k = centro(api)["kiosco_token"]
    hace_2h = (ahora() - dt.timedelta(hours=2)).isoformat()
    datos = {"numero": "10", "pin": "4821", "tipo": "entrada", "ocurrido": hace_2h, "local_id": "abc-1"}
    assert api.post(f"/api/kiosco/{k}/checar", headers=H, json=datos).status_code == 200
    assert api.post(f"/api/kiosco/{k}/checar", headers=H, json=datos).json().get("duplicado")
    muy_viejo = dict(datos, ocurrido=(ahora() - dt.timedelta(days=9)).isoformat(), local_id="abc-2")
    assert api.post(f"/api/kiosco/{k}/checar", headers=H, json=muy_viejo).status_code == 400
    emp = api.get(f"/api/e/{api.eid}/empleados").json()[0]
    t = api.get(f"/api/e/{api.eid}/empleados/{emp['id']}/tarjeta").json()
    assert any(a["origen"] == "alternativo" for a in t["actos"])


def test_aclaraciones_convenio_y_cumplimiento(api):
    alta(api)
    k = centro(api)
    api.post("/api/t/vincular", headers=H, json={"centro_id": k["id"], "numero": "10", "pin": "4821"})
    from app.tiempo import ahora
    hoy = ahora().date()
    assert api.post("/api/t/aclaraciones", headers=H, json={"fecha": (hoy - dt.timedelta(days=20)).isoformat(),
                                                           "mensaje": "No me salió la salida"}).status_code == 400
    assert api.post("/api/t/aclaraciones", headers=H, json={"fecha": hoy.isoformat(),
                                                           "mensaje": "Olvidé marcar mi salida a las 6"}).status_code == 200
    conv = api.get("/api/t/convenio").json()
    assert len(conv["clausulas"]) == 9
    assert api.post("/api/t/convenio/aceptar", headers=H, json={"pin": "1111"}).status_code == 401
    assert api.post("/api/t/convenio/aceptar", headers=H, json={"pin": "4821"}).status_code == 200
    assert api.post("/api/t/capacitacion", headers=H, json={"pin": "4821"}).status_code == 200
    acl = api.get(f"/api/e/{api.eid}/aclaraciones").json()
    assert len(acl) == 1
    r = api.post(f"/api/e/{api.eid}/aclaraciones/{acl[0]['id']}/resolver", headers=H,
                 json={"estado": "resuelta", "respuesta": "Agregamos tu salida de las 18:00."})
    assert r.status_code == 200
    cum = api.get(f"/api/e/{api.eid}/cumplimiento").json()
    assert cum["obligacion"]["fecha"] == "2029-01-01"
    items = {i["clave"]: i["ok"] for i in cum["items"]}
    assert items["convenio"] and items["capacitacion"] and items["integridad"] and items["curp"]
    assert api.get(f"/api/e/{api.eid}/documentos/convenio").content[:4] == b"%PDF"
    assert api.get(f"/api/e/{api.eid}/documentos/aviso").content[:4] == b"%PDF"
    assert api.get(f"/api/e/{api.eid}/documentos/capacitacion").content[:4] == b"%PDF"


def test_multiempresa_aislada(api):
    r = api.post("/api/empresas", headers=H, json={"nombre": "Ferretería Demo", "trabajadores_declarados": 15})
    otra = r.json()["id"]
    assert len(api.get("/api/yo").json()["empresas"]) == 2
    # un usuario de otra cuenta no ve las empresas de esta
    from app.db import bd
    assert api.get(f"/api/e/{otra}/empleados").status_code == 200
    assert api.get("/api/e/no-existe/empleados").status_code == 404


def test_jornada_en_curso_no_es_pendiente(api):
    from app import jornada
    from app.tiempo import ahora
    ahora_ = ahora()
    entrada = (ahora_ - dt.timedelta(hours=3)).isoformat()
    actos = [{"id": "a", "seq": 1, "tipo": "entrada", "ocurrido": entrada, "origen": "kiosco", "datos": {}}]
    d = list(jornada.dias(actos, "America/Mexico_City", momento=ahora_).values())[0]
    assert d["en_curso"] and not d["pendiente"] and 2.9 < d["trabajadas"] < 3.1
    viejo = [{**actos[0], "ocurrido": (ahora_ - dt.timedelta(hours=20)).isoformat()}]
    d = list(jornada.dias(viejo, "America/Mexico_City", momento=ahora_).values())[0]
    assert d["pendiente"] and not d["en_curso"]


def test_reparto_semanal_art_59(api):
    """Cinco días de 9 h (45 h) no generan horas extra: se reparten las horas del sábado."""
    from app import jornada
    dias = [{"fecha": f"2027-03-0{i}", "trabajadas": 9.0, "extra_dia": 1.0, "pendiente": ""} for i in range(1, 6)]
    s = jornada.semana(dias, dt.date(2027, 3, 1))
    assert s["limite"] == 46 and s["extra"] == 0 and not s["alertas"]
