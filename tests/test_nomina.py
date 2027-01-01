"""Cruce del registro con la nómina timbrada."""
import io
import zipfile

from app import nomina
from tests.test_jornada import H, _marca, alta, api  # noqa: F401  (fixture)


def cfdi(uuid, curp="PELJ900101HOCRPN09", num="10", inicio="2026-12-07", fin="2026-12-13", dobles=9, triples=0,
         rfc="DDG190215AB1", importe=None):
    horas = ""
    if dobles:
        horas += f'<nomina12:HorasExtra Dias="3" TipoHoras="01" HorasExtra="{dobles}" ImportePagado="{dobles * 100}"/>'
    if triples:
        horas += f'<nomina12:HorasExtra Dias="1" TipoHoras="02" HorasExtra="{triples}" ImportePagado="{triples * 150}"/>'
    importe = importe if importe is not None else dobles * 100 + triples * 150
    percepcion = (f'<nomina12:Percepcion TipoPercepcion="019" Clave="HE" Concepto="Horas extra" ImporteGravado="{importe / 2}" '
                  f'ImporteExento="{importe / 2}">{horas}</nomina12:Percepcion>') if (dobles or triples) else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" xmlns:nomina12="http://www.sat.gob.mx/nomina12"
  xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" Version="4.0" TipoDeComprobante="N">
  <cfdi:Emisor Rfc="{rfc}" Nombre="DISTRIBUIDORA DEMO DEL GOLFO"/>
  <cfdi:Receptor Rfc="PELJ900101AB1" Nombre="JUAN PEREZ LOPEZ"/>
  <cfdi:Complemento>
    <nomina12:Nomina Version="1.2" TipoNomina="O" FechaPago="{fin}" FechaInicialPago="{inicio}" FechaFinalPago="{fin}" NumDiasPagados="7">
      <nomina12:Emisor RegistroPatronal="Y5412345101"/>
      <nomina12:Receptor Curp="{curp}" NumEmpleado="{num}" TipoContrato="01" TipoRegimen="02"/>
      <nomina12:Percepciones TotalSueldos="3000">
        <nomina12:Percepcion TipoPercepcion="001" Clave="SUE" Concepto="Sueldo" ImporteGravado="2800" ImporteExento="0"/>
        {percepcion}
      </nomina12:Percepciones>
    </nomina12:Nomina>
    <tfd:TimbreFiscalDigital Version="1.1" UUID="{uuid}"/>
  </cfdi:Complemento>
</cfdi:Comprobante>""".encode()


def semana_de_63_horas(api, emp):
    # 5 días de 11 h y un sábado de 8 h: 15 h extra (9 al doble y 6 al triple con las reglas de 2026)
    for d in range(7, 12):
        _marca(api, emp, "entrada", f"2026-12-{d:02d}T07:00:00-06:00")
        _marca(api, emp, "salida", f"2026-12-{d:02d}T18:00:00-06:00")
    _marca(api, emp, "entrada", "2026-12-12T08:00:00-06:00")
    _marca(api, emp, "salida", "2026-12-12T16:00:00-06:00")


def sube(api, *archivos):
    r = api.post(f"/api/e/{api.eid}/nomina", headers=H,
                 files=[("archivos", (nombre, datos, "application/xml")) for nombre, datos in archivos])
    assert r.status_code == 200, r.text
    return r.json()


def test_lee_el_complemento_de_nomina():
    x, = nomina.lee_cfdi(cfdi("AAAA-1111", dobles=6, triples=2))
    assert x["uuid"] == "AAAA-1111" and x["dobles"] == 6 and x["triples"] == 2 and x["importe_extra"] == 900
    assert x["curp"] == "PELJ900101HOCRPN09" and x["inicio"] == "2026-12-07" and x["rfc_emisor"] == "DDG190215AB1"


def test_rechaza_xml_peligroso_o_que_no_es_nomina():
    bomba = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    for malo in (bomba, b"<factura/>", b"no es xml"):
        try:
            nomina.lee_cfdi(malo)
        except nomina.ErrorNomina:
            continue
        raise AssertionError("debió rechazarse")


def test_pago_de_menos_se_detecta_con_su_monto(api):
    emp = alta(api, salario_diario=400)
    semana_de_63_horas(api, emp)
    r = sube(api, ("recibo.xml", cfdi("UUID-MENOS", dobles=9, triples=0)))
    assert r["nuevos"] == 1 and r["sin_persona"] == 0
    c = api.get(f"/api/e/{api.eid}/nomina/cruce?desde=2026-12-01&hasta=2026-12-31").json()
    f, = [x for x in c["filas"] if x["uuid"] == "UUID-MENOS"]
    assert f["tipo"] == "de_menos" and f["reg_dobles"] == 9 and f["reg_triples"] == 6 and f["dif_triples"] == -6
    assert f["monto"] == 900.0                     # 6 h al triple con $50 la hora (400 / 8)
    assert c["resumen"]["de_menos"] == 1 and c["resumen"]["horas_de_menos"] == 6
    # Queda constancia en el libro y la cadena sigue íntegra
    assert api.get(f"/api/e/{api.eid}/integridad").json()["integra"]
    # Subir el mismo recibo otra vez no lo duplica
    assert sube(api, ("recibo.xml", cfdi("UUID-MENOS", dobles=9)))["repetidos"] == 1


def test_cuadra_de_mas_sin_persona_y_zip(api):
    emp = alta(api)
    semana_de_63_horas(api, emp)
    alta(api, numero="11", nombre="Rosa Díaz", curp="DIRR850505MOCZSS08", pin="7391")
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("nomina/ok.xml", cfdi("UUID-OK", dobles=9, triples=6))
        zf.writestr("nomina/rosa.xml", cfdi("UUID-ROSA", curp="DIRR850505MOCZSS08", num="11", dobles=5))
        zf.writestr("nomina/nadie.xml", cfdi("UUID-NADIE", curp="XEXX010101HNEXXXA4", num="999", dobles=2))
        zf.writestr("leeme.txt", "no es xml")
    r = sube(api, ("nomina.zip", z.getvalue()))
    assert r["nuevos"] == 3 and r["sin_persona"] == 1
    c = api.get(f"/api/e/{api.eid}/nomina/cruce?desde=2026-12-01&hasta=2026-12-31").json()
    tipos = {x["uuid"]: x["tipo"] for x in c["filas"]}
    assert tipos == {"UUID-OK": "cuadra", "UUID-ROSA": "de_mas", "UUID-NADIE": "sin_persona"}
    csv = api.get(f"/api/e/{api.eid}/nomina/cruce.csv?desde=2026-12-01&hasta=2026-12-31")
    assert "Pagó de más" in csv.text and csv.text.startswith("\ufeff")


def test_horas_registradas_sin_recibo(api):
    emp = alta(api, salario_diario=400)
    semana_de_63_horas(api, emp)
    # Se importó la nómina de la semana, pero de otra persona: la de Juan no aparece en ningún recibo
    alta(api, numero="11", nombre="Rosa Díaz", curp="DIRR850505MOCZSS08", pin="7391")
    sube(api, ("rosa.xml", cfdi("UUID-ROSA", curp="DIRR850505MOCZSS08", num="11", dobles=0)))
    c = api.get(f"/api/e/{api.eid}/nomina/cruce?desde=2026-12-01&hasta=2026-12-31").json()
    f, = [x for x in c["filas"] if x["tipo"] == "sin_nomina"]
    assert f["empleado_id"] == emp and f["reg_dobles"] == 9 and f["reg_triples"] == 6 and f["monto"] == 1800.0


def test_otro_rfc_y_sin_nomina(api):
    alta(api)
    r = sube(api, ("otro.xml", cfdi("UUID-X", rfc="OTR010101AAA")))
    assert r["nuevos"] == 0 and r["otro_rfc"] == 1
    c = api.get(f"/api/e/{api.eid}/nomina/cruce").json()
    assert c["sin_nomina_importada"] and c["filas"] == []


def test_quincena_cuenta_cada_semana_una_sola_vez():
    import datetime as dt
    lunes = dt.date(2026, 12, 14)                         # semana del 14 al 20
    assert nomina.semana_del_periodo(lunes, dt.date(2026, 12, 1), dt.date(2026, 12, 15)) is False
    assert nomina.semana_del_periodo(lunes, dt.date(2026, 12, 16), dt.date(2026, 12, 31)) is True


# ------------------------------------------------------------------ checadores que la empresa ya tiene
ATTLOG = (
    "    10\t2026-12-07 07:01:12\t1\t0\t1\t0\n"
    "    10\t2026-12-07 07:01:40\t1\t0\t1\t0\n"          # repetido a los pocos segundos
    "    10\t2026-12-07 13:00:00\t1\t1\t1\t0\n"
    "    10\t2026-12-07 14:00:00\t1\t0\t1\t0\n"
    "    10\t2026-12-07 18:05:00\t1\t1\t1\t0\n"
    "    11\t2026-12-07 22:00:00\t1\t0\t1\t0\n"          # turno nocturno que cruza la medianoche
    "    11\t2026-12-08 05:58:00\t1\t1\t1\t0\n"
    "    77\t2026-12-07 08:00:00\t1\t0\t1\t0\n"          # nadie con ese número
)


def test_importa_attlog_de_zkteco(api):
    juan = alta(api, salario_diario=400)
    rosa = alta(api, numero="0011", nombre="Rosa Díaz", curp="DIRR850505MOCZSS08", pin="7391", jornada_tipo="nocturna")
    archivo = ("attlog.dat", ATTLOG.encode(), "text/plain")
    vista = api.post(f"/api/e/{api.eid}/checador", headers=H, files={"archivo": archivo}).json()
    assert not vista["confirmado"] and vista["personas"] == 2 and vista["nuevos"] == 6
    assert vista["desconocidos"] == [{"id": "77", "nombre": "", "marcas": 1}]
    # nada se guardó todavía
    t = api.get(f"/api/e/{api.eid}/empleados/{juan}/tarjeta?desde=2026-12-07&hasta=2026-12-07").json()
    assert t["dias"][0]["trabajadas"] == 0 if t["dias"] else True
    r = api.post(f"/api/e/{api.eid}/checador?confirmar=true", headers=H, files={"archivo": archivo}).json()
    assert r["confirmado"] and r["nuevos"] == 6
    t = api.get(f"/api/e/{api.eid}/empleados/{juan}/tarjeta?desde=2026-12-07&hasta=2026-12-07").json()
    d = t["dias"][0]
    assert d["entrada"] == "07:01" and d["descanso"] == 1.0 and round(d["trabajadas"], 2) == 10.06
    t = api.get(f"/api/e/{api.eid}/empleados/{rosa}/tarjeta?desde=2026-12-07&hasta=2026-12-08").json()
    assert [x["fecha"] for x in t["dias"] if x["trabajadas"]] == ["2026-12-07"]     # el turno nocturno queda en un día
    # volver a subirlo no duplica nada y la cadena sigue íntegra
    otra = api.post(f"/api/e/{api.eid}/checador?confirmar=true", headers=H, files={"archivo": archivo}).json()
    assert otra["nuevos"] == 0 and otra["ya_estaban"] == 6
    assert api.get(f"/api/e/{api.eid}/integridad").json()["integra"]


def test_importa_csv_con_encabezados(api):
    alta(api)
    csv_ = "No.,Nombre,Fecha,Hora\n10,Juan Perez,07/12/2026,07:00\n10,Juan Perez,07/12/2026,15:00\n"
    r = api.post(f"/api/e/{api.eid}/checador?confirmar=true", headers=H,
                 files={"archivo": ("registros.csv", csv_.encode(), "text/csv")}).json()
    assert r["nuevos"] == 2 and r["desde"] == "2026-12-07"
    malo = api.post(f"/api/e/{api.eid}/checador", headers=H, files={"archivo": ("x.csv", b"hola\nmundo\n", "text/csv")})
    assert malo.status_code == 400


# ------------------------------------------------------------------ tablero de riesgo
def test_tablero_de_riesgo(api):
    emp = alta(api, salario_diario=400)
    semana_de_63_horas(api, emp)                      # 6 h al triple y días de 11 h: rebasa el art. 68
    sube(api, ("recibo.xml", cfdi("UUID-R", dobles=9, triples=0)))
    r = api.get(f"/api/e/{api.eid}/riesgo?desde=2026-12-01&hasta=2026-12-31").json()
    claves = {i["clave"]: i for i in r["items"]}
    assert r["nivel"] in ("alto", "critico")
    assert claves["triples"]["afectados"] == 1 and claves["triples"]["por_centro"]
    assert claves["pago_de_menos"]["monto"] == 900.0
    assert claves["convenio"]["nombres"] == ["Juan Pérez López"]
    # 120 trabajadores declarados: mediana, obligada desde 2029; el registro aún no genera la multa
    assert r["obligacion"]["fecha"] == "2029-01-01" and not r["obligada"] and claves["sin_registro"]["multa"] is None
    assert r["multa_registro"]["uma"] == [250, 5000]
    # con 300 trabajadores y la fecha ya cumplida, la falta de registro es crítica y trae la multa del art. 994
    from tests.test_jornada import EMPRESA
    assert api.patch(f"/api/e/{api.eid}", headers=H, json={**EMPRESA, "trabajadores_declarados": 300}).status_code == 200
    import datetime as dt
    from app import main
    real = main.ahora
    main.ahora = lambda zona=None: real(zona) + dt.timedelta(days=200)
    try:
        r = api.get(f"/api/e/{api.eid}/riesgo?desde=2026-12-01&hasta=2026-12-31").json()
    finally:
        main.ahora = real
    claves = {i["clave"]: i for i in r["items"]}
    assert r["obligada"] and r["nivel"] == "critico" and claves["sin_registro"]["multa"] == [29328, 586550]
