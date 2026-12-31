"""Crea una base de datos de demostración con datos ficticios.

Uso:  JORNADA_DB=demo.sqlite3 python scripts/demo.py
"""
from __future__ import annotations

import datetime as dt
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient  # noqa: E402

from app import cadena, main  # noqa: E402
from app.db import bd  # noqa: E402
from app.tiempo import a_texto, ahora, zona  # noqa: E402

H = {"X-Jornada": "1"}
NOMBRES = ["María Fernanda Ruiz Ortega", "José Luis Hernández Cruz", "Ana Karen Morales Díaz", "Carlos Alberto Méndez Ríos",
           "Lucía Guadalupe Torres Vela", "Miguel Ángel Santos Pérez", "Daniela Jiménez Cortés", "Jorge Iván Castillo Luna",
           "Paola Andrea Ramírez Soto", "Ricardo Gómez Salinas", "Fernanda Vázquez Reyes", "Héctor Manuel Aguilar Ponce"]
PUESTOS = ["Almacenista", "Chofer repartidor", "Cajera", "Auxiliar de almacén", "Vendedora de mostrador", "Montacarguista",
           "Auxiliar administrativa", "Almacenista", "Cajera", "Encargado de almacén", "Auxiliar contable", "Gerente de sucursal"]


def curp(nombre: str, i: int) -> str:
    partes = nombre.upper().replace("Á", "A").replace("É", "E").replace("Í", "I").replace("Ó", "O").replace("Ú", "U").split()
    ap, am, n = partes[-2], partes[-1], partes[0]
    vocal = next((c for c in ap[1:] if c in "AEIOU"), "X")
    cons = lambda s: next((c for c in s[1:] if c not in "AEIOU"), "X")  # noqa: E731
    return f"{ap[0]}{vocal}{am[0]}{n[0]}{88 + i % 10:02d}{(i % 12) + 1:02d}{(i * 2 % 27) + 1:02d}" \
           f"{'M' if n.endswith('A') else 'H'}OC{cons(ap)}{cons(am)}{cons(n)}0{i % 10}"


def main_demo():
    random.seed(7)
    with TestClient(main.app, base_url="http://127.0.0.1:8840") as c:
        r = c.post("/api/registro", headers=H, json={
            "tipo": "despacho", "cuenta": "Despacho Contable Demo", "nombre": "Laura Contreras", "correo": "demo@jornada40.mx",
            "contrasena": "demostracion-2027", "empresa": {"nombre": "Distribuidora Demo del Golfo, S.A. de C.V.", "rfc": "DDG190215AB1",
                                                             "registro_patronal": "Y5412345101", "domicilio": "Av. Independencia 100, Centro, Tuxtepec, Oax.",
                                                             "trabajadores_declarados": 86}})
        eid = r.json()["empresa_id"]
        c.post("/api/empresas", headers=H, json={"nombre": "Ferretería Demo del Papaloapan", "rfc": "FDP200110KL3", "trabajadores_declarados": 34})
        c.post("/api/empresas", headers=H, json={"nombre": "Restaurante Demo La Cuenca", "trabajadores_declarados": 18})
        emp = c.get(f"/api/e/{eid}").json()
        centro = emp["centros"][0]
        c.patch(f"/api/e/{eid}/centros/{centro['id']}", headers=H, json={"nombre": "Bodega Centro", "direccion": "Av. Independencia 100",
                                                                         "lat": 18.0878, "lon": -96.1225, "radio_m": 150, "activo": True})
        c.post(f"/api/e/{eid}/centros", headers=H, json={"nombre": "Sucursal Oaxaca", "direccion": "Blvd. Benito Juárez 450"})
        ids = []
        for i, (n, p) in enumerate(zip(NOMBRES, PUESTOS)):
            r = c.post(f"/api/e/{eid}/empleados", headers=H, json={
                "numero": str(101 + i), "nombre": n, "curp": curp(n, i), "puesto": p, "pin": f"{4821 + i * 37}",
                "modalidad": "hibrido" if p.startswith("Auxiliar cont") else "presencial",
                "exencion": "XV" if p == "Gerente de sucursal" else "XIV" if p == "Chofer repartidor" and i > 5 else "",
                "salario_diario": random.choice([315.04, 350, 380, 420, 465]), "alta": "2026-03-02"})
            assert r.status_code == 200, r.text
            ids.append(r.json()["id"])

    z = "America/Mexico_City"
    tz = zona(z)
    hoy = ahora(z).date()
    with bd().tx() as db:
        empleados = [dict(x) for x in db.execute("SELECT * FROM empleados WHERE empresa_id=? AND exencion='' ORDER BY numero", (eid,))]
        centro = dict(db.execute("SELECT * FROM centros WHERE empresa_id=? ORDER BY creado LIMIT 1", (eid,)).fetchone())
        for k, e in enumerate(empleados):
            for d in range(20, -1, -1):
                dia = hoy - dt.timedelta(days=d)
                if dia.weekday() == 6 or (dia.weekday() == 5 and k % 2):
                    continue
                entra = dt.datetime.combine(dia, dt.time(8, 0), tzinfo=tz) + dt.timedelta(minutes=random.randint(-12, 14))
                largo = 9 + (2.5 if k in (0, 3) and dia.weekday() < 5 else 0) + random.choice([0, 0, 0, .25, .5])
                sale = entra + dt.timedelta(hours=largo)
                comida = entra + dt.timedelta(hours=5, minutes=random.randint(0, 20))
                origen = random.choice(["celular", "celular", "kiosco"])
                datos = {"modalidad": "presencial", "centro_id": centro["id"], "centro": centro["nombre"],
                         "metodo": "celular_qr_pin" if origen == "celular" else "numero_y_pin"}
                if d == 0:
                    if k in (2, 5):
                        continue
                    if entra > ahora(z):
                        entra = ahora(z) - dt.timedelta(hours=2)
                    cadena.agrega(db, eid, "entrada", a_texto(entra), origen, f"empleado:{e['id']}", e["id"], datos)
                    if k == 1 and comida < ahora(z):
                        cadena.agrega(db, eid, "inicio_descanso", a_texto(comida), origen, f"empleado:{e['id']}", e["id"], datos)
                    continue
                cadena.agrega(db, eid, "entrada", a_texto(entra), origen, f"empleado:{e['id']}", e["id"], datos)
                cadena.agrega(db, eid, "inicio_descanso", a_texto(comida), origen, f"empleado:{e['id']}", e["id"], datos)
                cadena.agrega(db, eid, "fin_descanso", a_texto(comida + dt.timedelta(minutes=30)), origen, f"empleado:{e['id']}", e["id"], datos)
                if k == 4 and d == 3:
                    continue                                    # olvidó registrar su salida
                cadena.agrega(db, eid, "salida", a_texto(sale), "alternativo" if (k == 6 and d == 8) else origen,
                              f"empleado:{e['id']}", e["id"], datos)
            if k % 3 != 2:
                cadena.agrega(db, eid, "acepta_convenio", a_texto(ahora(z) - dt.timedelta(days=12)), "celular", f"empleado:{e['id']}",
                              e["id"], {"version": "2027.1"})
            if k % 4 != 3:
                cadena.agrega(db, eid, "capacitacion", a_texto(ahora(z) - dt.timedelta(days=11)), "celular", f"empleado:{e['id']}",
                              e["id"], {"confirma": True})
        e = empleados[4]
        dia = hoy - dt.timedelta(days=3)
        db.execute("INSERT INTO aclaraciones (id, empresa_id, empleado_id, fecha, mensaje, creada) VALUES (?,?,?,?,?,?)",
                   ("acl1demo" + "0" * 24, eid, e["id"], dia.isoformat(),
                    "Salí a las 17:30 pero se fue la señal y no se guardó mi salida.", a_texto(ahora(z) - dt.timedelta(days=2))))
        cadena.agrega(db, eid, "incidencia", a_texto(ahora(z) - dt.timedelta(days=6)), "web", "demo", empleados[7]["id"],
                      {"clase": "incapacidad", "desde": (hoy - dt.timedelta(days=6)).isoformat(),
                       "hasta": (hoy - dt.timedelta(days=5)).isoformat(), "nota": "Incapacidad IMSS"})
    print("Listo:", os.environ.get("JORNADA_DB"), "· usuario demo@jornada40.mx / demostracion-2027")
    print("Kiosco:", f"/#/kiosco/{centro['kiosco_token']}")
    return eid, centro


if __name__ == "__main__":
    main_demo()
