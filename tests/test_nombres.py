"""Buscar un nombre por palabras completas, entrando por el índice de la fuente.

Lo que se vigila aquí es que nunca parezca entera una respuesta que no lo es.
Las piezas se validaron contra la fuente viva el 26-dic-2026: los 14.009
contratos firmados el 21 de enero, comparados nombre a nombre con el resultado
de la función, sin que faltara ni sobrara ninguno.
"""

import pytest

from colombia_datos_mcp.adapters import socrata
from colombia_datos_mcp.core import texto
from colombia_datos_mcp.core.cache import Cache
from colombia_datos_mcp.core.errors import ErrorFuenteCaida, ErrorTimeout, ErrorValidacion
from colombia_datos_mcp.domain import empresas, secop

from .test_dominio import RedFalsa

DS = "jbjy-vk9h"
CAMPO = "proveedor_adjudicado"


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    import colombia_datos_mcp.core.cache as mod
    fresca = Cache(dir_disco=tmp_path / "cache")
    monkeypatch.setattr(mod, "cache", fresca)
    monkeypatch.setattr(socrata, "cache", fresca)


def _fuente(monkeypatch, por_forma, recorrido=(), campo=CAMPO, pagina=()):
    """Una fuente cuyo índice responde `por_forma[$q]` y cuyo recorrido, sin
    `$q`, responde `recorrido`. Un valor que sea una excepción se lanza."""
    def responde(params):
        if "$group" not in params:
            return list(pagina)
        r = por_forma.get(params["$q"], ()) if "$q" in params else recorrido
        if isinstance(r, Exception):
            raise r
        return [{campo: n, "n": str(k), "mayor": str(k * 1000)} for n, k in r]

    red = RedFalsa({"/resource/": responde})
    monkeypatch.setattr(socrata, "_http", red)
    return red


# ----------------------------------------------------- partir en palabras --
def test_los_signos_pegados_no_esconden_una_palabra():
    assert texto.trocea("GOBERNACIÓN DE BOLÍVAR//") == ["GOBERNACION", "DE", "BOLIVAR"]
    assert texto.trocea("INPEC-CARCEL DE BOGOTA*") == ["INPEC", "CARCEL", "DE", "BOGOTA"]
    assert texto.trocea("REGIONAL Nº6") == ["REGIONAL", "N", "6"]


def test_la_forma_juridica_se_compara_igual_la_escriban_como_la_escriban():
    pedidas = texto.palabras("Obras del Sur SAS")
    for nombre in ("OBRAS DEL SUR S.A.S.", "Obras del Sur S A S", "OBRAS DEL SUR SAS"):
        assert texto.lleva_todas(nombre, pedidas), nombre
    assert not texto.lleva_todas("OBRAS DEL SUR LTDA", pedidas)
    # Y el filtro de la fuente no puede perder a quien pone los puntos.
    assert texto.patron_like("SAS") == "%S%A%S%"


def test_un_fragmento_no_es_una_palabra():
    """«Ana Gómez» daba nueve contratos en una semana y ninguno era de una Ana."""
    pedidas = texto.palabras("Ana Gómez")
    assert not texto.lleva_todas("ADRIANA GOMEZ", pedidas)
    assert texto.lleva_todas("Gómez Ruiz Ana", pedidas)


def test_el_comienzo_vale_solo_donde_dice_algo():
    assert not texto.lleva_todas("TRANSPORTES MACONDO", ["TRANSPORTE", "MACONDO"])
    assert texto.lleva_todas("TRANSPORTES MACONDO", ["TRANSPORTE", "MACONDO"], enteras=["MACONDO"])
    assert not texto.lleva_todas("MACONDOS LTDA", ["MACONDO"], enteras=["MACONDO"])
    # Ni lo corto ni la forma jurídica: ANA es como empieza ANAYA, y SA, SANDRA.
    assert not texto.lleva_todas("LUIS ANAYA", ["ANA"], enteras=[])
    assert not texto.lleva_todas("OBRAS SANDRA", ["OBRAS", "SA"], enteras=[])


def test_los_conectores_no_se_exigen_salvo_que_sean_lo_unico():
    assert texto.palabras("Alcaldía de la Unión") == ["ALCALDIA", "UNION"]
    assert texto.palabras("de la") == ["DE", "LA"]


# ------------------------------------------------ las formas de escribirla --
@pytest.mark.parametrize("plegada, escrita", [
    ("GOBERNACION", "GOBERNACIÓN"), ("MUNOZ", "MUÑOZ"), ("COMPANIA", "COMPAÑÍA"),
    ("LOPEZ", "LÒPEZ"), ("ITAGUI", "ITAGÜÍ"), ("ARGUELLO", "ARGÜELLO"),
    ("USTES", "USTES"), ("NUSTES", "ÑUSTES"), ("NANEZ", "ÑAÑEZ"), ("NUNEZ", "NÚÑEZ"),
])
def test_el_generador_alcanza_las_formas_que_existen(plegada, escrita):
    assert escrita in texto.variantes(plegada)


def test_cada_forma_es_una_peticion_asi_que_no_pueden_ser_muchas():
    for palabra in ("NARINO", "HERNANDEZ", "RODRIGUEZ", "GOBERNACION"):
        assert len(texto.variantes(palabra)) <= 17, palabra


def test_se_entra_por_la_palabra_menos_frecuente():
    """Entrar por MARIA agota el tiempo; por ZULUAGA tarda 4,5 s."""
    assert texto.pivote(["MARIA", "ZULUAGA"]) == "ZULUAGA"
    assert texto.pivote(["ALCALDIA", "GUADUAS"]) == "GUADUAS"
    assert texto.pivote(["INGENIERIA", "XOCHIQUETZAL"]) == "XOCHIQUETZAL"
    # Una forma jurídica no sirve de entrada: el índice guarda «S.A.S.» aparte.
    assert texto.pivote(["SAS"]) is None
    assert texto.pivote(["DE", "LA"]) is None


# ------------------------------------------------------- resolver nombres --
async def test_pregunta_por_todas_las_formas_y_descarta_los_fragmentos(monkeypatch):
    red = _fuente(monkeypatch, {
        "BUENDIA": [("LUZ MONICA IGUARAN BUENDIA", 4), ("MONICA BUENDIAS", 9)],
        "BUENDÍA": [("Mónica Buendía", 1)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "Monica Buendia"})
    assert {p["$q"] for _, p in red.llamadas} == set(texto.variantes("BUENDIA"))
    assert {k[0] for k in h.grupos} == {"LUZ MONICA IGUARAN BUENDIA", "Mónica Buendía"}
    assert h.total == 5 and h.por_palabra and not h.lleno


async def test_un_nombre_que_sale_por_dos_formas_no_se_cuenta_dos_veces(monkeypatch):
    """La fila entra por MUÑOZ, que está en el nombre, y por MUNOZ, que está en
    la descripción de siete de sus contratos."""
    _fuente(monkeypatch, {"MUÑOZ": [("DIANA MUÑOZ", 20)], "MUNOZ": [("DIANA MUÑOZ", 7)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "diana munoz"})
    assert h.total == 20
    assert list(h.por_forma) == ["MUÑOZ"]


async def test_si_falla_una_forma_no_se_da_por_buena_la_respuesta_a_medias(monkeypatch):
    """Sin la forma «MUÑOZ» quedaría un contrato de veinte, y parecería el total."""
    red = _fuente(monkeypatch, {"MUNOZ": [("DIANA MUNOZ", 1)],
                                "MUÑOZ": ErrorFuenteCaida("HTTP 500", "")},
                  recorrido=[("DIANA MUNOZ", 1), ("DIANA MUÑOZ", 19)])
    h = await socrata.busca_nombres(DS, {CAMPO: "diana munoz"})
    assert h.total == 20
    assert "$q" not in red.llamadas[-1][1]      # se recorrió la tabla


async def test_una_palabra_puede_ser_el_comienzo_de_otra_y_consta(monkeypatch):
    """Lo que el índice trajo por MACONDO ya incluye a los TRANSPORTES."""
    red = _fuente(monkeypatch, {"MACONDO": [("TRANSPORTES MACONDO S.A.S.", 4),
                                            ("AUTOTRANSPORTE MACONDO", 2)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "transporte macondo"})
    assert [k[0] for k in h.grupos] == ["TRANSPORTES MACONDO S.A.S."]
    assert h.total == 4 and not h.por_palabra
    assert all("$q" in p for _, p in red.llamadas)          # sin recorrer la tabla


async def test_un_trozo_de_en_medio_no_es_un_nombre(monkeypatch):
    """«Ana Gómez» no es AdriANA Gómez, tampoco cuando no hay ninguna Ana."""
    _fuente(monkeypatch, {"GOMEZ": [("Adriana Gomez", 1), ("ANAYA GOMEZ LUIS", 1)],
                          "ANA": [("Adriana Gomez", 1)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "Ana Gómez"})
    assert not h.grupos


async def test_un_cero_ensena_los_nombres_parecidos_sin_recorrer_la_tabla(monkeypatch):
    """«Alcaldía de Medellín» no existe en SECOP con ese nombre. Recorrer la
    tabla para confirmarlo tardaba más de un minuto y no decía cuál es."""
    def responde(params):
        assert "$q" in params, "no debe recorrer la tabla"
        if "ALCALDIA" in params["$where"] or params["$q"] != "MEDELLÍN":
            return []
        return [{"nombre_entidad": n, "n": k} for n, k in (
            ("METRO DE MEDELLÍN", "900"), ("DISTRITO DE MEDELLÍN", "500"),
            ("SECRETARIA ALCALDIAS DE MEDELLÍN", "3"), ("DISTRITO DE MEDELLÍN.", "20"))]
    red = RedFalsa({"/resource/": responde})
    monkeypatch.setattr(socrata, "_http", red)
    r = await secop.buscar_contratos(entidad="alcaldía de medellín", detalle="conteo")
    assert r["estructurado"]["_meta"]["total_coincidencias"] == 0
    assert "lleva todas las palabras de «alcaldía de medellín»" in r["texto"]
    assert "Con «MEDELLIN» hay 3 nombres de entidad: METRO DE MEDELLÍN (900)" in r["texto"]
    assert "DISTRITO DE MEDELLÍN (520)" in r["texto"]       # con punto y sin él
    assert "$q=MEDELLIN" in r["estructurado"]["_meta"]["consulta"].replace("%24", "$")


async def test_el_cero_dice_que_palabra_es_la_que_no_esta(monkeypatch):
    _fuente(monkeypatch, {})
    r = await secop.buscar_contratos(proveedor="Ingeniería Xochiquetzal")
    assert "Ningún nombre de proveedor lleva «XOCHIQUETZAL»" in r["texto"]
    assert "comienzo de otra" in r["texto"]


async def test_si_no_se_pudo_comprobar_el_comienzo_el_cero_lo_dice(monkeypatch):
    """El cero por palabra completa es firme; lo que no se sabe es otra cosa, y
    hacer esperar un minuto para acabar en error no ayudaba a nadie."""
    _fuente(monkeypatch, {}, recorrido=ErrorTimeout("agotado", ""))
    r = await secop.buscar_contratos(proveedor="gobernac")
    assert r["estructurado"]["_meta"]["total_coincidencias"] == 0
    assert "lleva «gobernac» como palabra completa" in r["texto"]
    assert "No dio tiempo a comprobar" in r["texto"]


async def test_el_comienzo_de_una_sola_palabra_se_encuentra_recorriendo(monkeypatch):
    _fuente(monkeypatch, {}, recorrido=[("GOBERNACIÓN DE BOLÍVAR//", 30),
                                        ("EXGOBERNACIONES", 1)])
    h = await socrata.busca_nombres(DS, {CAMPO: "gobernac"})
    assert h.total == 30 and not h.por_palabra
    # Lo descartado aquí se descarta también al pedir las filas.
    assert h.seleccion() == (f"{CAMPO} in ('GOBERNACIÓN DE BOLÍVAR//')", None, True)


async def test_si_el_indice_falla_y_la_tabla_no_responde_no_hay_cero(monkeypatch):
    caida = ErrorFuenteCaida("HTTP 500", "")
    _fuente(monkeypatch, {"MUNOZ": caida, "MUÑOZ": caida}, recorrido=ErrorTimeout("agotado", ""))
    with pytest.raises(ErrorTimeout) as e:
        await socrata.busca_nombres(DS, {CAMPO: "muñoz"})
    assert "no se puede afirmar que no exista" in str(e.value)


async def test_dos_nombres_que_no_coinciden_a_la_vez(monkeypatch):
    red = _fuente(monkeypatch, {})
    r = await secop.buscar_contratos(entidad="hospital", proveedor="buendia")
    assert "a la vez «hospital» en nombre de entidad y «buendia» en nombre de proveedor" in r["texto"]
    assert all("$q" in p for _, p in red.llamadas)


async def test_un_termino_sin_letras_ni_numeros_se_rechaza(monkeypatch):
    red = _fuente(monkeypatch, {})
    with pytest.raises(ErrorValidacion):
        await socrata.busca_nombres(DS, {CAMPO: "%_%"})
    assert not red.llamadas


async def test_los_demas_filtros_entran_en_el_recuento(monkeypatch):
    red = _fuente(monkeypatch, {"BUENDIA": [("ANA BUENDIA", 2)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "buendia"}, donde="departamento = 'Chocó'")
    assert all(p["$where"].startswith("departamento = 'Chocó' AND ") for _, p in red.llamadas)
    assert h.seleccion().donde.startswith("departamento = 'Chocó' AND ")


# ------------------------------------------------ pedir después sus filas --
async def test_la_pagina_solo_necesita_los_primeros_nombres_de_cada_forma(monkeypatch):
    """Las k filas de más valor solo pueden ser de los k nombres con el mayor
    valor más alto. Es lo que permite paginar un término con miles de nombres."""
    _fuente(monkeypatch, {
        "LOPEZ": [(f"PERSONA {i} LOPEZ", 1) for i in range(3000)],
        "LÓPEZ": [(f"PERSONA {i} LÓPEZ", 1) for i in range(500)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "lopez"})
    sel = h.seleccion(primeros=2)
    assert sel.exacta and sel.busca is None
    assert sel.donde == (f"{CAMPO} in ('PERSONA 0 LOPEZ', 'PERSONA 1 LOPEZ', "
                         "'PERSONA 0 LÓPEZ', 'PERSONA 1 LÓPEZ')")
    assert h.total == 3500


async def test_si_la_lista_no_cabe_en_la_url_se_vuelve_a_entrar_por_el_indice(monkeypatch):
    """La fuente corta con 414 entre 13.326 y 16.647 caracteres de URL."""
    _fuente(monkeypatch, {"HOSPITAL": [(f"HOSPITAL NUMERO {i}", 1) for i in range(2000)]
                          + [("HOSPITALARIA", 5)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "hospital"})
    donde, busca, exacta = h.seleccion()
    assert busca == "HOSPITAL" and exacta
    assert "not in ('HOSPITALARIA')" in donde    # lo descartado aquí, también allí


async def test_con_dos_formas_y_demasiados_nombres_se_dice_que_no_es_exacto(monkeypatch):
    _fuente(monkeypatch, {
        "ALCALDIA": [(f"ALCALDIA NUMERO {i}", 1) for i in range(500)],
        "ALCALDÍA": [(f"ALCALDÍA NUMERO {i}", 1) for i in range(500)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "alcaldia"})
    donde, busca, exacta = h.seleccion()
    assert busca is None and not exacta
    assert donde == "unaccent(upper(proveedor_adjudicado)) like '%ALCALDIA%'"


async def test_las_escrituras_del_mismo_nombre_se_juntan_al_contarlas(monkeypatch):
    _fuente(monkeypatch, {"BUENDIA": [("MONICA BUENDIA", 5), ("Monica  Buendia", 2),
                                     ("ANA BUENDIA", 1)]})
    h = await socrata.busca_nombres(DS, {CAMPO: "buendia"})
    assert h.frecuencias(CAMPO) == [("MONICA BUENDIA", 7), ("ANA BUENDIA", 1)]


def test_en_una_consulta_anidada_el_indice_va_despues_de_agrupar():
    """Delante del WHERE o del GROUP BY, la fuente responde 400."""
    soql = socrata.arma_soql("a", donde="b = 1", agrupar="a", busca="MUÑOZ",
                             luego="count(*) AS grupos")
    assert soql == ("SELECT a WHERE b = 1 GROUP BY a SEARCH 'MUÑOZ' "
                    "|> SELECT count(*) AS grupos")


# -------------------------------------------------- lo que ve quien pregunta --
CONTRATO = {"id_contrato": "CO1.PCCNTR.1", "proveedor_adjudicado": "LUZ MONICA BUENDIA",
            "valor_del_contrato": "1000"}


async def test_se_dice_a_quien_corresponde_la_cifra(monkeypatch):
    red = _fuente(monkeypatch, {"BUENDIA": [("LUZ MONICA BUENDIA", 4),
                                           ("LAURA MONICA BUENDIA", 3)]}, pagina=[CONTRATO])
    r = await secop.buscar_contratos(proveedor="Monica Buendia")
    avisos = " ".join(r["estructurado"]["_meta"]["advertencias"])
    assert r["estructurado"]["_meta"]["total_coincidencias"] == 7
    assert "LUZ MONICA BUENDIA (4); LAURA MONICA BUENDIA (3)" in avisos
    assert "documento_proveedor" in avisos
    # Contar no costó una petición más: el total sale de los nombres.
    assert not any(p.get("$select", "").startswith("count(*)") for _, p in red.llamadas)


async def test_el_conteo_no_pide_filas_ni_las_anuncia(monkeypatch):
    red = _fuente(monkeypatch, {"BUENDIA": [("ANA BUENDIA", 12)]})
    r = await secop.buscar_contratos(proveedor="buendia", detalle="conteo")
    assert "**12** coincidencias" in r["texto"]
    assert "0 fila(s)" not in r["texto"] and "Siguiente página" not in r["texto"]
    assert all("$group" in p for _, p in red.llamadas)


async def test_un_nombre_que_no_existe_es_un_cero_explicado(monkeypatch):
    _fuente(monkeypatch, {})
    r = await secop.buscar_contratos(proveedor="Xochiquetzal")
    assert r["estructurado"]["_meta"]["total_coincidencias"] == 0
    assert "ni como palabra completa ni como comienzo de otra" in r["texto"]
    r = await secop.agregar(donde_entidad="Xochiquetzal")
    assert "ni como palabra completa ni como comienzo de otra" in r["texto"]


async def test_no_se_pagina_tan_lejos_que_se_repitan_contratos(monkeypatch):
    _fuente(monkeypatch, {"LOPEZ": [(f"PERSONA {i} LOPEZ", 1) for i in range(3000)],
                          "LÓPEZ": [(f"PERSONA {i} LÓPEZ", 1) for i in range(3000)]})
    with pytest.raises(ErrorValidacion) as e:
        await secop.buscar_contratos(proveedor="lopez", offset=2000)
    assert "Afina" in e.value.sugerencia


async def test_agregar_lleva_el_indice_a_todas_sus_consultas(monkeypatch):
    """Si a una le faltara, el total del filtro y los grupos hablarían de
    conjuntos distintos."""
    red = _fuente(monkeypatch, {"HOSPITAL": [(f"HOSPITAL NUMERO {i}", 1) for i in range(2000)]},
                  campo="nombre_entidad")
    await secop.agregar(agrupar_por="sector", donde_entidad="hospital")
    finales = [p for _, p in red.llamadas if "nombre_entidad," not in p.get("$select", "")]
    assert len(finales) == 4
    # La cuarta cuenta los grupos, y eso solo se puede anidando en `$query`.
    assert all(p.get("$q") == "HOSPITAL" or "SEARCH 'HOSPITAL'" in p.get("$query", "")
               for p in finales)


async def test_el_rues_suma_las_razones_sociales_en_vez_de_contar_otra_vez(monkeypatch):
    red = _fuente(monkeypatch, {"MACONDO": [("MACONDO S A S", 3), ("MACONDO Y CIA", 1)]},
                  campo="razon_social", pagina=[{"razon_social": "MACONDO S A S"}])
    r = await empresas.buscar(nombre="macondo", limite=1)
    assert r["estructurado"]["_meta"]["total_coincidencias"] == 4
    assert red.llamadas[-1][1]["$where"].endswith("razon_social in ('MACONDO S A S')")
