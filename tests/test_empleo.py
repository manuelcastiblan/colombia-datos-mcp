"""La planta y los contratistas de una entidad, y las personas en el dossier.

Los nombres y los documentos son inventados; lo que se vigila es que ninguno salga
donde no debe, y que un contrato que no está vigente no cuente como una persona.
"""

import pytest

from colombia_datos_mcp.adapters import socrata
from colombia_datos_mcp.core.cache import Cache
from colombia_datos_mcp.core.errors import ErrorNoEncontrado, ErrorPrivacidad, ErrorValidacion
from colombia_datos_mcp.domain import directorio, dossier, empleo, empresas, integridad
from colombia_datos_mcp.registry import datasets as reg

from .fuente_simulada import FuenteSimulada
from .test_directorio import FILAS_CHIP

GUADUAS, BOGOTA, SENA = "899999701", "899999061", "899999034"


def _planta(nombre, nit, hombres, mujeres, *, orden="TERRITORIAL", tipo="ALCALDÍA", mayores=0):
    return {"nombre_de_la_entidad": nombre, "nit": nit, "orden": orden,
            "naturaleza_jur_dica": tipo, "a_o": "2026", "mes": 9,
            "genero_hombre": str(hombres), "genero_mujer": str(mujeres), "genero_no_binario": "0",
            "nivel_educativo_profesional": 4, "nivel_educativo_especializaci": 3,
            "nivel_educativo_maestr_a": 1, "nivel_educativo_doctorado": 0,
            "nivel_educativo_secundaria": 9, "edad_63_y_mas": mayores}


def _contrato(entidad, nit, documento, desde, hasta, *, tipo="Prestación de servicios",
              persona="Cédula de Ciudadanía", valor=10_000_000):
    return {"nombre_entidad": entidad, "nit_entidad": nit, "documento_proveedor": documento,
            "tipodocproveedor": persona, "tipo_de_contrato": tipo, "valor_del_contrato": valor,
            "fecha_de_inicio_del_contrato": desde and f"{desde}T00:00:00.000",
            "fecha_de_fin_del_contrato": hasta and f"{hasta}T00:00:00.000"}


ALCALDIA = "ALCALDIA MUNICIPAL DE GUADUAS"
PLANTA = [
    _planta("ALCALDIA DE GUADUAS", GUADUAS, 33, 23, mayores=16),
    _planta("CONCEJO DE GUADUAS", GUADUAS, 1, 1, tipo="CONCEJO MUNICIPAL"),
    _planta("SECRETARIA DISTRITAL DE GOBIERNO", BOGOTA, 2, 1),
    _planta("MINISTERIO DE MACONDO", "800000001", 100, 300, orden="NACIONAL", tipo="MINISTERIO"),
    # Un corte anterior, que hoy la fuente no tiene: no se puede sumar al último.
    _planta("ALCALDIA DE GUADUAS", GUADUAS, 30, 20) | {"mes": 3},
    _planta("ALCALDIA DE GUADUAS", GUADUAS, 30, 20) | {"a_o": "2025", "mes": 12},
]
CONTRATOS = [
    _contrato(ALCALDIA, GUADUAS, "1001", "2026-01-15", "2026-12-15"),
    _contrato(ALCALDIA, GUADUAS, "1001", "2026-02-01", "2026-12-15"),     # la misma persona
    _contrato(ALCALDIA, GUADUAS, "1002", "2026-09-30", "2026-10-30"),     # empieza el mismo día
    _contrato(ALCALDIA, "8999997014", "1003", "2026-03-01", "2026-09-30"),  # NIT con dígito; acaba ese día
    _contrato(ALCALDIA, GUADUAS, "1004", "2026-01-15", "2026-08-31"),     # ya terminó
    _contrato(ALCALDIA, GUADUAS, "1005", "2026-10-01", "2026-12-31"),     # aún no empezaba
    _contrato(ALCALDIA, GUADUAS, "1006", None, "2026-12-31"),             # aprobado, sin empezar
    _contrato(ALCALDIA, GUADUAS, "1007", "2026-01-15", "2026-12-15", tipo="Obra"),
    _contrato(ALCALDIA, GUADUAS, "900123456", "2026-01-15", "2026-12-15", persona="NIT"),
    _contrato("CONCEJO MUNICIPIO DE GUADUAS", GUADUAS, "1008", "2026-01-15", "2026-12-15"),
    *(_contrato("SECRETARIA DISTRITAL DE GOBIERNO", BOGOTA, f"2{i:03d}", "2026-01-15", "2026-12-15")
      for i in range(70)),
]


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    import colombia_datos_mcp.core.cache as mod
    fresca = Cache(dir_disco=tmp_path / "cache")
    monkeypatch.setattr(mod, "cache", fresca)
    monkeypatch.setattr(socrata, "cache", fresca)
    monkeypatch.delenv("CO_PRIVACIDAD", raising=False)
    return _instala(monkeypatch)


def _instala(monkeypatch, caidos=(), **tablas):
    fuente = FuenteSimulada({directorio.CHIP.id: FILAS_CHIP, empleo.PLANTA.id: PLANTA,
                             empleo.CONTRATOS.id: CONTRATOS} | tablas, caidos=caidos)
    monkeypatch.setattr(socrata, "_http", fuente)
    return fuente


async def _publico(**pedido):
    r = await empleo.publico(formato="json", **pedido)
    return r["estructurado"]["datos"], r["texto"]


# =================================================================== la gente ==
async def test_junta_la_planta_y_los_contratistas_vigentes_ese_dia():
    filas, texto = await _publico(entidad="Guaduas")
    assert [(f["entidad"], f["vínculo"], f["personas"]) for f in filas] == [
        ("ALCALDIA DE GUADUAS", "planta", 56), ("CONCEJO DE GUADUAS", "planta", 2),
        (ALCALDIA, "contratista", 3), ("CONCEJO MUNICIPIO DE GUADUAS", "contratista", 1)]
    alcaldia, contratistas = filas[0], filas[2]
    assert (alcaldia["mujeres"], alcaldia["63_o_más"], alcaldia["con_título"]) == (23, 16, 8)
    assert (contratistas["contratos"], contratistas["valor"]) == (4, 40_000_000)
    assert "58 de planta y 4 con contrato" in texto and "2026-09-30" in texto
    assert "1 empresas" in texto                         # el NIT no es una persona


async def test_otra_fecha_mueve_a_los_contratistas_y_no_a_la_planta():
    filas, texto = await _publico(entidad="Guaduas", fecha="2026-11-15")
    assert [f["personas"] for f in filas if f["vínculo"] == "contratista"] == [2, 1]
    assert [f["personas"] for f in filas if f["vínculo"] == "planta"] == [56, 2]
    assert "único corte publicado" in texto


async def test_una_planta_que_no_se_reporta_no_se_divide():
    """Bogotá lleva la suya en otro sistema: salían 260.800 contratistas por cien."""
    _, texto = await _publico(entidad="Bogotá")
    assert "por cada 100" not in texto and "SIDEAP" in texto


async def test_no_salen_ni_nombres_ni_documentos(entorno):
    r = await empleo.publico(entidad="Guaduas")
    assert "1001" not in r["texto"] and "1001" not in str(r["estructurado"])
    pedido = entorno.consultas(empleo.CONTRATOS.id)[0]
    assert "proveedor_adjudicado" not in pedido["$select"]
    assert "documento_proveedor" not in pedido["$group"]


async def test_sin_entidad_sale_el_pais_por_tipo():
    filas, texto = await _publico()
    assert [(f["orden"], f["tipo"], f["personas"]) for f in filas] == [
        ("Nacional", "Ministerio", 400), ("Territorial", "Alcaldía", 59),
        ("Territorial", "Concejo municipal", 2)]
    assert filas[0]["%_mujeres"] == 75.0
    assert "nacional 400" in texto and "No cuenta a los contratistas" in texto


async def test_quien_no_esta_en_ninguna_de_las_dos_no_es_un_cero():
    with pytest.raises(ErrorNoEncontrado) as e:
        await empleo.publico(entidad="SENA")
    assert "no tiene planta en el SIGEP ni contratistas" in e.value.mensaje


async def test_una_fecha_mal_escrita_no_llega_a_la_fuente():
    with pytest.raises(ErrorValidacion):
        await empleo.publico(entidad="Guaduas", fecha="30-09-2026")


# ================================================================= el dossier ==
PERSONA = "1023456789"
PEP = [{"numero_documento": int(PERSONA), "nombre_pep": "LUZ MONICA IGUARAN BUENDIA",
        "denominacion_cargo": "ALCALDE", "nombre_entidad": "ALCALDIA DE MACONDO",
        "fecha_vinculacion": "2024-01-01T00:00:00.000"},
       {"numero_documento": int(PERSONA), "nombre_pep": "LUZ MONICA IGUARAN BUENDIA",
        "denominacion_cargo": "CONCEJAL", "nombre_entidad": "CONCEJO DE MACONDO",
        "fecha_vinculacion": "2020-01-01T00:00:00.000"}]
CONFLICTOS = [{"numero_documento": PERSONA, "nombre_entidad": "ALCALDIA DE MACONDO",
               "tipo_declaracion": "INGRESO", "fecha_publicac_declarac": "2024-01-05 09:00:00.000"}]


def _con_personas(monkeypatch, caidos=()):
    vacia = [{"nada": None}]
    return _instala(monkeypatch, caidos=caidos, **{
        dossier.PEP.id: PEP, dossier.CONFLICTOS.id: CONFLICTOS,
        **{ds: vacia for ds in (empresas.RUES.id, empresas.EEFF_SITUACION.id,
                                empresas.MAS_GRANDES.id, integridad.SECOP1.id,
                                integridad.SIRI.id, integridad.FISCAL.id)}})


async def test_el_dossier_de_una_persona_dice_sus_cargos_y_que_no_son_una_falta(monkeypatch):
    _con_personas(monkeypatch)
    texto = (await dossier.de_documento(PERSONA, finalidad="periodismo"))["texto"]
    assert "2 cargo(s) · el último, ALCALDE en ALCALDIA DE MACONDO desde 2024-01-01" in texto
    assert "Es un cargo, no una falta" in texto
    assert "1 declaración(es) · la última, ingreso, del 2024-01-05" in texto
    assert "Declarar es cumplir la ley" in texto
    assert PERSONA not in texto                           # la cédula no vuelve entera


async def test_quien_no_esta_en_las_listas_lee_hasta_donde_llegan(monkeypatch):
    _con_personas(monkeypatch)
    texto = (await dossier.de_documento("1099999999", finalidad="periodismo"))["texto"]
    assert "no figura — la lista guarda los cargos de los últimos dos años" in texto
    assert "sin declaraciones" in texto


async def test_sin_finalidad_ni_siquiera_se_pregunta(monkeypatch):
    fuente = _con_personas(monkeypatch)
    with pytest.raises(ErrorPrivacidad):
        await dossier.de_documento(PERSONA)
    assert not fuente.consultas(dossier.PEP.id) and not fuente.consultas(dossier.CONFLICTOS.id)


async def test_a_una_empresa_no_se_le_buscan_cargos(monkeypatch):
    fuente = _con_personas(monkeypatch)
    texto = (await dossier.de_documento("900123456"))["texto"]
    assert "Exposición política" not in texto and "Conflictos de interés" not in texto
    assert not fuente.consultas(dossier.PEP.id)


async def test_si_la_lista_no_contesta_no_se_dice_que_no_figura(monkeypatch):
    _con_personas(monkeypatch, caidos=(dossier.PEP.id,))
    texto = (await dossier.de_documento(PERSONA, finalidad="periodismo"))["texto"]
    linea = next(l for l in texto.splitlines() if "Exposición política" in l)
    assert "no consultable" in linea and "no figura" not in linea


def test_las_fuentes_de_personas_estan_en_el_motor():
    from colombia_datos_mcp.core import privacidad
    for clave in ("pep", "conflictos"):
        assert privacidad.es_dataset_personal(reg.EMPLEO[clave].id)
