"""El presupuesto de un municipio en miniatura, con todas las trampas del CUIPO.

Las cifras son inventadas y están en millones; la forma de las filas es la de la
fuente. Lo que cada prueba protege es que el número sea el que es: casi todos los
errores posibles aquí no dan un fallo, sino una cifra dos o cinco veces mayor.
"""

import pytest

from colombia_datos_mcp.adapters import socrata
from colombia_datos_mcp.core.cache import Cache
from colombia_datos_mcp.core.errors import ErrorNoEncontrado, ErrorValidacion
from colombia_datos_mcp.domain import directorio, presupuesto
from colombia_datos_mcp.registry import datasets as reg

from .fuente_simulada import FuenteSimulada
from .test_directorio import FILAS_CHIP

GUADUAS, HOSPITAL = "212025320", "93900000"
SAN_FRANCISCO, LA_UNION = "215825658", "210005400"
CUNDINAMARCA, CAUCA = "112525000", "111919000"
M = 1_000_000
NO = "NO APLICA"


def _apropiado(periodo, cuenta, valor, inicial=None, *, de=GUADUAS, bolsillo="1",
               programa=NO, nombre=NO, ambito="A439"):
    return {"periodo": periodo, "codigo_entidad": de, "cuenta": cuenta, "ambito_codigo": ambito,
            "cod_vigencia_del_gasto": bolsillo, "cod_programatico_mga": programa,
            "nom_programatico_mga": nombre, "apropiacion_definitiva": valor * M,
            "apropiacion_inicial": (valor if inicial is None else inicial) * M}


def _gastado(periodo, cuenta, comprometido, obligado, pagado, *, de=GUADUAS, bolsillo="1",
             programa=NO, nombre=NO, fuente=NO, ambito="A439"):
    return {"periodo": periodo, "codigo_entidad": de, "cuenta": cuenta, "ambito_codigo": ambito,
            "cod_vigencia_del_gasto": bolsillo, "cod_programatico_mga": programa,
            "nom_programatico_mga": nombre, "cod_fuentes_financiacion": fuente,
            "nom_fuentes_financiacion": NO if fuente == NO else f"FUENTE {fuente}",
            "compromisos": comprometido * M, "obligaciones": obligado * M, "pagos": pagado * M}


def _previsto(periodo, cuenta, inicial, definitivo, nombre="INGRESOS", de=GUADUAS):
    """Con las columnas corridas, que es como las publica la fuente."""
    return {"periodo": periodo, "codigo_entidad": de, "ambito_codigo": cuenta,
            "ambito_nombre": nombre, "cuenta": "A439", "nombre_cuenta": "Municipios",
            "cod_detalle_sectorial": str(inicial * M), "nom_detalle_sectorial": str(definitivo * M),
            "presupuesto_inicial": NO, "presupuesto_definitivo": NO}


def _recaudado(periodo, cuenta, valor, nombre="INGRESOS", de=GUADUAS):
    return {"periodo": periodo, "codigo_entidad": de, "cuenta": cuenta, "nombre_cuenta": nombre,
            "total_recaudo": valor * M}


DIC, SEP = "20251201", "20260901"
VIAS = "infraestructura red vial regional"
SALUD = "aseguramiento y prestacion integral de servicios de salud"

PROGRAMADO = [
    # La raíz: alcaldía y concejo, y dos bolsillos que no son del año.
    _apropiado(DIC, "2", 760, 700), _apropiado(DIC, "2", 40), _apropiado(DIC, "2", 50, bolsillo="2"),
    _apropiado(SEP, "2", 850, 480), _apropiado(SEP, "2", 50), _apropiado(SEP, "2", 100, 0, bolsillo="4"),
    _apropiado(SEP, "2", 70, bolsillo="2"), _apropiado(SEP, "2", 30, bolsillo="3"),
    # Los niveles de abajo repiten lo de arriba.
    _apropiado(SEP, "2.1", 400), _apropiado(SEP, "2.1.1", 100), _apropiado(SEP, "2.1.1.01", 100, programa="0"),
    _apropiado(SEP, "2.1.2", 180), _apropiado(SEP, "2.1.2.02", 180, programa="0"),
    _apropiado(SEP, "2.1.3", 120), _apropiado(SEP, "2.1.3.05", 120, programa="0"),
    _apropiado(SEP, "2.2", 100), _apropiado(SEP, "2.2.2", 100, programa="0"),
    _apropiado(SEP, "2.99", 300, programa="2402", nombre=VIAS),
    _apropiado(SEP, "2.99", 100, 0, programa="2402", nombre=VIAS, bolsillo="4"),
    _apropiado(SEP, "2.99", 100, programa="1906", nombre=SALUD),
    _apropiado(SEP, "2.99", 70, programa="2402", nombre=VIAS, bolsillo="2"),
    _apropiado(SEP, "2", 90, de=HOSPITAL, ambito="A450"),
    _apropiado(SEP, "2.1.1", 90, de=HOSPITAL, ambito="A450"),
    _apropiado(SEP, "2.1.1.01", 90, de=HOSPITAL, ambito="A450", programa="0"),
    _apropiado(SEP, "2", 200, de=SAN_FRANCISCO), _apropiado(SEP, "2", 400, de=LA_UNION),
    _apropiado(SEP, "2", 9000, de=CUNDINAMARCA, ambito="A438"),
    _apropiado(SEP, "2", 7000, de=CAUCA, ambito="A438"),
]
EJECUTADO = [
    _gastado(DIC, "2", 640, 560, 530), _gastado(DIC, "2", 40, 40, 30),
    _gastado(DIC, "2", 45, 45, 30, bolsillo="2"), _gastado(DIC, "2", 10, 10, 10, bolsillo="3"),
    _gastado(SEP, "2", 500, 330, 310), _gastado(SEP, "2", 20, 20, 20),
    _gastado(SEP, "2", 80, 50, 50, bolsillo="4"),
    _gastado(SEP, "2", 60, 25, 25, bolsillo="2"), _gastado(SEP, "2", 15, 15, 15, bolsillo="3"),
    _gastado(SEP, "2.1", 300, 260, 250),
    _gastado(SEP, "2.1.1", 60, 60, 60), _gastado(SEP, "2.1.1.01", 60, 60, 60, programa="0", fuente="1.2.1"),
    _gastado(SEP, "2.1.2", 150, 120, 110), _gastado(SEP, "2.1.2.02", 150, 120, 110, programa="0", fuente="1.2.1"),
    _gastado(SEP, "2.1.3", 90, 80, 80), _gastado(SEP, "2.1.3.05", 90, 80, 80, programa="0", fuente="1.2.4"),
    _gastado(SEP, "2.2", 50, 40, 40), _gastado(SEP, "2.2.2", 50, 40, 40, programa="0", fuente="1.2.1"),
    _gastado(SEP, "2.3", 170, 50, 50), _gastado(SEP, "2.3", 80, 50, 40, bolsillo="4"),
    _gastado(SEP, "2.3.2.02.005", 90, 0, 0, programa="2402114", nombre="Via urbana mejorada2402114", fuente="1.2.4"),
    _gastado(SEP, "2.3.2.02.005", 80, 50, 40, programa="2402114", nombre="Via urbana mejorada2402114",
             fuente="1.2.4", bolsillo="4"),
    _gastado(SEP, "2.3.2.02.009", 80, 50, 50, programa="1906034", nombre="Servicio de apoyo1906034", fuente="1.2.4"),
    _gastado(SEP, "2", 60, 60, 60, de=HOSPITAL, ambito="A450"),
    _gastado(SEP, "2.1.1", 60, 60, 60, de=HOSPITAL, ambito="A450"),
    _gastado(SEP, "2.1.1.01", 60, 60, 60, de=HOSPITAL, ambito="A450", programa="0", fuente="1.2.1"),
    _gastado(SEP, "2", 230, 100, 100, de=SAN_FRANCISCO),
    _gastado(DIC, "2", 100, 90, 90, de=LA_UNION),
    *(_gastado(p, "2", 5000, 4000, 4000, de=d, ambito="A438")
      for p in (DIC, SEP) for d in (CUNDINAMARCA, CAUCA)),
    # El corte que apenas empieza a llegar no sirve para comparar a nadie.
    _gastado("20261201", "2", 6000, 5000, 5000, de=CUNDINAMARCA, ambito="A438"),
]
PREVISTO = [
    _previsto(DIC, "1", 740, 800), _previsto(SEP, "1", 530, 1000),
    _previsto(SEP, "1.0", 0, 120, "DISPONIBILIDAD INICIAL"), _previsto(SEP, "1.1", 400, 730),
    _previsto(SEP, "1.1.01", 200, 380), _previsto(SEP, "1.1.01.01", 100, 200, "IMPUESTOS DIRECTOS"),
    _previsto(SEP, "1.1.01.02", 100, 180, "IMPUESTOS INDIRECTOS"), _previsto(SEP, "1.1.02", 200, 350),
    _previsto(SEP, "1.1.02.06", 200, 350, "TRANSFERENCIAS CORRIENTES"), _previsto(SEP, "1.2", 130, 150),
    _previsto(SEP, "1.2.10", 130, 150, "RECURSOS DEL BALANCE"),
    _previsto(SEP, "1", 300, 500, de=SAN_FRANCISCO),
]
RECAUDADO = [
    _recaudado(DIC, "1", 820), _recaudado(SEP, "1", 800), _recaudado(SEP, "1.0", 120, "DISPONIBILIDAD INICIAL"),
    _recaudado(SEP, "1.1", 580), _recaudado(SEP, "1.1.01", 300), _recaudado(SEP, "1.1.02", 280),
    _recaudado(SEP, "1.1.01.01", 190, "IMPUESTOS DIRECTOS"), _recaudado(SEP, "1.1.01.02", 110, "IMPUESTOS INDIRECTOS"),
    _recaudado(SEP, "1.1.02.06", 280, "TRANSFERENCIAS CORRIENTES"), _recaudado(SEP, "1.2", 100),
    _recaudado(SEP, "1.2.10", 100, "RECURSOS DEL BALANCE"),
]


def _pgn(anio, mes, codigo, nombre, sector, valores, *, tipo="C", vigencia="VigenciaActual"):
    presupuesto, comprometido, obligado, pagado = valores
    return {"anio": anio, "nombremes": mes, "vigencia": vigencia, "codigoentidad": codigo,
            "nombreentidad": nombre, "sector": sector, "codigotipogasto": tipo,
            "nombretipogasto": {"A": "FUNCIONAMIENTO", "C": "INVERSION"}[tipo],
            "codigodetallegasto": "3603", "nombredetallegasto": "FORMACIÓN PARA EL TRABAJO",
            "nombrecuartonivel": "RENGLÓN", "apropiacioninicial": presupuesto * M,
            "apropiacionvigente": presupuesto * M, "compromisos": comprometido * M,
            "obligaciones": obligado * M, "pagos": pagado * M}


SENA = ("36-02-00", "SERVICIO NACIONAL DE APRENDIZAJE (SENA)", "TRABAJO")
AGRO = ("17-01-01", "MINAGRICULTURA - GESTIÓN GENERAL", "AGRICULTURA Y DESARROLLO RURAL")
IGUALDAD = ("46-01-01", "MINISTERIO DE IGUALDAD Y EQUIDAD - GESTIÓN GENERAL", "IGUALDAD Y EQUIDAD")
LIQUIDADO = ("46-01-01", "MINISTERIO DE IGUALDAD Y EQUIDAD EN LIQUIDACIÓN - GESTIÓN GENERAL",
             "IGUALDAD Y EQUIDAD")
NACION = [
    _pgn(2025, "Noviembre", *SENA, (100, 80, 60, 50)),
    _pgn(2025, "Diciembre", *SENA, (100, 95, 80, 70)),
    _pgn(2025, "Diciembre", *SENA, (40, 40, 40, 40), tipo="A"),
    _pgn(2025, "Diciembre", *SENA, (0, 0, 9, 9), vigencia="Reservas Presupuestales"),
    _pgn(2025, "Diciembre", *IGUALDAD, (30, 10, 5, 5)),
    _pgn(2025, "Diciembre", *AGRO, (60, 50, 40, 30)),
    _pgn(2026, "Enero", *SENA, (200, 20, 10, 5)),
    _pgn(2026, "Abril", *SENA, (200, 90, 60, 50)),
    _pgn(2026, "Abril", *LIQUIDADO, (20, 4, 2, 2)),
    _pgn(2026, "Abril", *AGRO, (70, 40, 20, 10)),
    _pgn(2026, "Abril", "24-13-00", "AGENCIA NACIONAL DE INFRAESTRUCTURA", "TRANSPORTE", (300, 100, 50, 50)),
]


@pytest.fixture(autouse=True)
def fuente(monkeypatch, tmp_path):
    import colombia_datos_mcp.core.cache as mod
    fresca = Cache(dir_disco=tmp_path / "cache")
    monkeypatch.setattr(mod, "cache", fresca)
    monkeypatch.setattr(socrata, "cache", fresca)
    p = reg.PRESUPUESTO
    fuente = FuenteSimulada({
        directorio.CHIP.id: FILAS_CHIP, p["gasto_programado"].id: PROGRAMADO,
        p["gasto_ejecutado"].id: EJECUTADO, p["ingreso_programado"].id: PREVISTO,
        p["ingreso_ejecutado"].id: RECAUDADO, p["nacion"].id: NACION})
    monkeypatch.setattr(socrata, "_http", fuente)
    return fuente


async def _filas(funcion, **pedido):
    r = await funcion(formato="json", **pedido)
    return r["estructurado"]["datos"], r["texto"]


# =============================================================== el del municipio ==
async def test_el_presupuesto_del_anio_no_suma_niveles_ni_bolsillos():
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas")
    assert [f["corte"] for f in filas] == ["2025-12", "2026-09"]
    ultimo = filas[-1]
    # Alcaldía 850, concejo 50 y vigencias futuras 100. Sumar la columna da 3.120.
    assert ultimo["presupuesto"] == 1000 * M
    assert ultimo["presupuesto_inicial"] == 530 * M
    assert (ultimo["comprometido"], ultimo["obligado"], ultimo["pagado"]) == (600 * M, 400 * M, 380 * M)
    assert (ultimo["%_comprometido"], ultimo["%_pagado"]) == (60.0, 38.0)
    # Lo de otros años se ve, pero aparte.
    assert ultimo["pagado_de_años_anteriores"] == 40 * M
    assert (ultimo["recaudado"], ultimo["%_recaudado"]) == (800 * M, 80.0)
    assert "acumula 9 meses" in texto and "co_macro_deflactar" in texto and "regalías" in texto


async def test_la_tabla_lleva_pesos_y_el_json_numeros():
    r = await presupuesto.ejecucion(entidad="Guaduas")
    assert r["estructurado"]["datos"][-1]["presupuesto"] == "$1.000.000.000"
    assert r["estructurado"]["datos"][-1]["%_comprometido"] == "60,0"


async def test_con_anio_salen_sus_trimestres_y_con_trimestre_la_misma_altura():
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas", anio=2026)
    assert [f["corte"] for f in filas] == ["2026-09"] and "no los sumes" not in texto
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Gobernación de Cundinamarca", anio=2026)
    assert [f["corte"] for f in filas] == ["2026-09", "2026-12"] and "no los sumes" in texto
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas", trimestre=4)
    assert [f["corte"] for f in filas] == ["2025-12"]
    assert "acumula" not in texto                      # diciembre sí es el año entero


async def test_un_anio_que_no_esta_dice_cuales_hay():
    with pytest.raises(ErrorNoEncontrado) as e:
        await presupuesto.ejecucion(entidad="Guaduas", anio=2022)
    assert "2025-12" in e.value.sugerencia and "2026-09" in e.value.sugerencia


@pytest.mark.parametrize("mal", [{"trimestre": 5}, {"desglose": "color"}, {"orden": "alfabetico"}])
async def test_lo_que_no_existe_se_rechaza_con_la_lista_de_lo_que_si(mal):
    with pytest.raises(ErrorValidacion) as e:
        await presupuesto.ejecucion(entidad="Guaduas", **mal)
    assert e.value.sugerencia


async def test_por_concepto_junta_la_inversion_que_cada_tabla_llama_de_una_forma():
    """2.99 en la programación, 2.3 en la ejecución: por separado, la mitad de la
    inversión salía sin ejecutar y la otra mitad sin presupuesto."""
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas", desglose="concepto")
    por_codigo = {f["código"]: f for f in filas}
    assert set(por_codigo) == {"2.1.1", "2.1.2", "2.1.3", "2.2", "2.3"}
    inversion = por_codigo["2.3"]
    assert (inversion["presupuesto"], inversion["comprometido"]) == (500 * M, 250 * M)
    assert sum(f["presupuesto"] for f in filas) == 1000 * M
    assert sum(f["comprometido"] for f in filas) == 600 * M
    assert "de diferencia en el reporte" not in texto
    assert "es solo la planta" in texto


async def test_por_sector_y_programa_las_hojas_dan_la_raiz():
    for desglose, vias, salud in (("sector", "24", "19"), ("programa", "2402", "1906")):
        filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas", desglose=desglose)
        por_codigo = {f["código"]: f for f in filas}
        assert set(por_codigo) == {"0", vias, salud}
        assert (por_codigo[vias]["presupuesto"], por_codigo[vias]["comprometido"]) == (400 * M, 170 * M)
        assert por_codigo["0"][desglose] == "Funcionamiento y deuda (sin programa)"
        assert sum(f["presupuesto"] for f in filas) == 1000 * M
        assert "de diferencia en el reporte" not in texto
    assert por_codigo["2402"]["programa"] == "Infraestructura red vial regional"


async def test_por_producto_solo_hay_gasto_y_el_nombre_viene_con_el_codigo_pegado():
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas", desglose="producto")
    vias = next(f for f in filas if f["código"] == "2402114")
    assert vias["producto"] == "Via urbana mejorada"
    assert vias["comprometido"] == 170 * M and "presupuesto" not in vias
    assert "no se aprueba por producto" in texto


async def test_por_fuente_suma_lo_comprometido():
    filas, _ = await _filas(presupuesto.ejecucion, entidad="Guaduas", desglose="fuente")
    assert {f["código"]: f["comprometido"] for f in filas} == {"1.2.1": 260 * M, "1.2.4": 340 * M}


async def test_los_ingresos_se_leen_donde_estan_y_no_donde_dice_la_columna():
    filas, texto = await _filas(presupuesto.ejecucion, entidad="Guaduas", desglose="ingresos")
    por_codigo = {f["código"]: f for f in filas}
    assert set(por_codigo) == {"1.0", "1.1.01.01", "1.1.01.02", "1.1.02.06", "1.2.10"}
    assert (por_codigo["1.1.01.01"]["presupuesto"], por_codigo["1.1.01.01"]["recaudado"]) == (200 * M, 190 * M)
    assert sum(f["presupuesto"] for f in filas) == 1000 * M
    assert "de diferencia en el reporte" not in texto


async def test_un_hospital_no_reparte_por_sectores_y_se_dice_que_usar():
    with pytest.raises(ErrorNoEncontrado) as e:
        await presupuesto.ejecucion(entidad="hospital guaduas", desglose="sector")
    assert "concepto" in e.value.sugerencia
    filas, _ = await _filas(presupuesto.ejecucion, entidad="hospital guaduas", desglose="concepto")
    assert [f["presupuesto"] for f in filas] == [90 * M]


async def test_lo_que_un_presupuesto_no_permite_se_senala_como_error_del_reporte():
    _, texto = await _filas(presupuesto.ejecucion, entidad="San Francisco", departamento="Cundinamarca")
    assert "deberían ser iguales y no lo son" in texto        # gastos 200, ingresos 500
    assert "comprometido más de lo presupuestado" in texto    # 230 de 200


async def test_una_entidad_del_directorio_sin_reporte_no_es_un_cero():
    with pytest.raises(ErrorNoEncontrado) as e:
        await presupuesto.ejecucion(entidad="SENA")
    assert "co_presupuesto_nacion" in e.value.sugerencia


# ================================================================== comparar ==
async def test_comparar_municipios_en_el_ultimo_corte_que_tienen_todos():
    filas, texto = await _filas(presupuesto.ejecucion, desglose="municipios", orden="menor_ejecucion",
                                entidad="Guaduas")
    # Diciembre de 2026 solo lo tiene una gobernación de dos: se compara septiembre.
    assert "Corte de 2026-09" in texto
    assert [(f["entidad"], f["%_comprometido"]) for f in filas] == [
        ("Guaduas", 60.0), ("San Francisco - Cundinamarca", 115.0)]
    assert "puesto 1 de 2" in texto
    assert "La Unión - Antioquia" in texto and "no han reportado" in texto
    assert "Con más comprometido que presupuesto" in texto


async def test_comparar_solo_los_de_un_departamento():
    _, texto = await _filas(presupuesto.ejecucion, desglose="municipios", departamento="Cundinamarca")
    assert "La Unión" not in texto                       # ni siquiera entre los que faltan
    with pytest.raises(ErrorNoEncontrado):
        await presupuesto.ejecucion(desglose="municipios", departamento="Macondo")


async def test_comparar_departamentos_no_mezcla_municipios():
    filas, _ = await _filas(presupuesto.ejecucion, desglose="departamentos")
    assert [f["código"] for f in filas] == [CUNDINAMARCA, CAUCA]


async def test_sin_cortes_en_la_fuente_hay_un_error_y_no_una_traza(monkeypatch, fuente):
    monkeypatch.setattr(presupuesto, "_ultimos_cortes", _ninguno)
    with pytest.raises(ErrorNoEncontrado):
        await presupuesto.ejecucion(desglose="municipios")


async def _ninguno():
    return []


# ================================================================= el nacional ==
async def test_de_cada_anio_se_toma_el_ultimo_mes_y_las_reservas_van_aparte():
    filas, texto = await _filas(presupuesto.nacion, entidad="SENA")
    assert [f["corte"] for f in filas] == ["2025-12", "2026-04"]
    assert filas[0]["presupuesto"] == 140 * M            # y no 240, que suma noviembre
    assert filas[0]["pagado"] == 110 * M
    assert filas[0]["pagado_de_años_anteriores"] == 9 * M
    assert "SERVICIO NACIONAL DE APRENDIZAJE (SENA) (36-02-00)" in texto
    assert "2026 acumula 4 meses" in texto


@pytest.mark.parametrize("escrito", ["Ministerio de Igualdad", "MinIgualdad", "46-01-01"])
async def test_cambiar_de_nombre_no_corta_la_serie(escrito):
    filas, _ = await _filas(presupuesto.nacion, entidad=escrito)
    assert [f["presupuesto"] for f in filas] == [30 * M, 20 * M]


@pytest.mark.parametrize("escrito", ["Minagricultura", "Ministerio de Agricultura", "agricultura"])
async def test_un_ministerio_casa_con_la_abreviatura_y_sin_ella(escrito):
    filas, _ = await _filas(presupuesto.nacion, entidad=escrito)
    assert [f["presupuesto"] for f in filas] == [60 * M, 70 * M]


async def test_un_mes_que_la_fuente_no_publico_dice_cuales_hay():
    with pytest.raises(ErrorNoEncontrado) as e:
        await presupuesto.nacion(anio=2026, mes="febrero")
    assert "enero, abril" in e.value.sugerencia


@pytest.mark.parametrize("mes", ["nov", "Noviembre", "11", 11])
async def test_el_mes_se_escribe_como_se_quiera(mes):
    filas, _ = await _filas(presupuesto.nacion, anio=2025, mes=mes)
    assert filas[0]["corte"] == "2025-11"


async def test_los_desgloses_nacionales_son_de_un_solo_corte():
    filas, texto = await _filas(presupuesto.nacion, desglose="sector")
    assert {f["sector"]: f["presupuesto"] for f in filas} == {
        "TRANSPORTE": 300 * M, "TRABAJO": 200 * M, "AGRICULTURA Y DESARROLLO RURAL": 70 * M,
        "IGUALDAD Y EQUIDAD": 20 * M}
    assert "Corte de 2026-04" in texto and "estructura de hoy" in texto
    filas, _ = await _filas(presupuesto.nacion, desglose="tipo", anio=2025, tipo="funcionamiento")
    assert [(f["tipo"], f["presupuesto"]) for f in filas] == [("FUNCIONAMIENTO", 40 * M)]


async def test_una_alcaldia_no_esta_en_el_nacional_y_se_dice_donde():
    with pytest.raises(ErrorNoEncontrado) as e:
        await presupuesto.nacion(entidad="Alcaldía de Guaduas")
    assert "co_presupuesto_ejecucion" in e.value.sugerencia


@pytest.mark.parametrize("mal", [{"tipo": "ahorro"}, {"desglose": "color"}, {"mes": "brumario"}])
async def test_el_nacional_tambien_rechaza_lo_que_no_existe(mal):
    with pytest.raises(ErrorValidacion):
        await presupuesto.nacion(**mal)
