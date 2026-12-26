"""Comparación de texto contra fuentes que conservan los acentos.

Las cifras que se afirman aquí salen de medir las tres estrategias contra los
1.122 municipios reales de DIVIPOLA antes de elegir. Se dejan como prueba para
que un cambio de estrategia tenga que volver a justificarse.
"""

import pytest

from colombia_datos_mcp.adapters import socrata
from colombia_datos_mcp.core import texto

# Valores canónicos tal como los devuelve la fuente, con sus acentos.
DEPARTAMENTOS = ["Atlántico", "Antioquia", "Distrito Capital de Bogotá",
                 "Bolívar", "Nariño", "Chocó", "Valle del Cauca"]
MUNICIPIOS = ["MEDELLÍN", "ABEJORRAL", "ITAGÜÍ", "SAN ANDRÉS DE CUERQUÍA",
              "EL PEÑÓN", "ANDES", "LOS ANDES"]


def test_plegar_quita_acentos_y_normaliza():
    assert texto.plegar("Bogotá D.C.") == "BOGOTA D.C."
    assert texto.plegar("Itagüí") == "ITAGUI"
    assert texto.plegar("El Peñón") == "EL PENON"
    assert texto.plegar(None) == ""


def test_resuelve_el_termino_sin_acentos_contra_el_valor_acentuado():
    # El defecto original: la fuente trae "Atlántico" y el filtro buscaba
    # "ATLANTICO", así que devolvía cero en silencio.
    assert texto.coincidencias("atlantico", DEPARTAMENTOS) == ["Atlántico"]
    assert texto.coincidencias("bogota", DEPARTAMENTOS) == ["Distrito Capital de Bogotá"]
    assert texto.coincidencias("choco", DEPARTAMENTOS) == ["Chocó"]


def test_resuelve_tambien_si_el_usuario_escribe_el_acento():
    assert texto.coincidencias("Atlántico", DEPARTAMENTOS) == ["Atlántico"]
    # …incluso mal puesto: "Antioquía" no existe, pero pliega igual.
    assert texto.coincidencias("Antioquía", DEPARTAMENTOS) == ["Antioquia"]


def test_encuentra_los_municipios_con_dos_tildes():
    # Estos son los que fallaban con cualquier estrategia de comodines.
    for nombre in ("itagui", "san andres de cuerquia", "el penon"):
        assert texto.coincidencias(nombre, MUNICIPIOS), nombre


def test_la_subcadena_sigue_siendo_subcadena():
    # "ANDES" ⊂ "LOS ANDES" es semántica correcta de búsqueda, no ruido.
    assert texto.coincidencias("andes", MUNICIPIOS) == ["ANDES", "LOS ANDES"]


def test_termino_inexistente_no_inventa_coincidencias():
    assert texto.coincidencias("narnia", DEPARTAMENTOS) == []
    assert texto.coincidencias("", DEPARTAMENTOS) == []


# ------------------------------------------------------- texto libre ------
def test_sanea_like_pliega_y_quita_comodines():
    assert texto.sanea_like("Gobernación") == "GOBERNACION"
    # Un `%` escrito por el usuario ensancharía la búsqueda sin que la pida.
    assert "%" not in texto.sanea_like("100% nacional")


def test_el_plegado_de_texto_libre_ocurre_en_el_servidor():
    filtro = socrata.filtro_texto_libre("nombre_entidad", "gobernacion")
    # Plegar la COLUMNA es exacto; plegar solo el término se dejaba fuera las
    # filas con tilde.
    assert filtro == "unaccent(upper(nombre_entidad)) like '%GOBERNACION%'"


def test_texto_libre_escapa_las_comillas():
    assert "O''BRIEN" in socrata.filtro_texto_libre("proveedor_adjudicado", "O'Brien")


def test_varias_palabras_se_buscan_por_separado_no_como_cadena_contigua():
    """El fallo real: "Mónica Buendía" tiene que encontrar a Luz Mónica
    Iguarán Buendía. Buscar la cadena contigua devolvía 7 filas de 39, todas de
    otras dos mujeres, y nada avisaba de que faltaba ella."""
    f = socrata.filtro_texto_libre("proveedor_adjudicado", "Mónica Buendía")
    assert "like '%MONICA%'" in f
    assert "like '%BUENDIA%'" in f
    assert " AND " in f
    # Lo que NO puede volver a aparecer: el nombre pegado en un solo patrón.
    assert "%MONICA BUENDIA%" not in f


def test_una_sola_palabra_se_comporta_igual_que_antes():
    f = socrata.filtro_texto_libre("nombre_entidad", "gobernacion")
    assert f.endswith("like '%GOBERNACION%'")
    assert " AND " not in f
    assert not f.startswith("(")


def test_varias_palabras_van_entre_parentesis():
    """Quien llama puede combinarlo con OR o con NOT sin pensar en la
    precedencia. Hoy nadie lo necesita: es una garantía de la función."""
    f = socrata.filtro_texto_libre("razon_social", "obras y vias")
    assert f.startswith("(") and f.endswith(")")


def test_cada_palabra_se_escapa_por_separado():
    f = socrata.filtro_texto_libre("proveedor_adjudicado", "O'Brien y O'Hara")
    assert "O''BRIEN" in f and "O''HARA" in f


def test_texto_libre_vacio_o_solo_espacios_no_filtra():
    assert socrata.filtro_texto_libre("nombre_entidad", "") == ""
    assert socrata.filtro_texto_libre("nombre_entidad", "   ") == ""
    # Un término que `sanea_like` deja vacío tampoco puede colar un `like '%%'`,
    # que casaría con todo.
    assert socrata.filtro_texto_libre("nombre_entidad", "%_%") == ""


def test_filtro_en_usa_los_literales_exactos_y_escapa():
    assert socrata.filtro_en("departamento", ["Atlántico"]) ==         "departamento in ('Atlántico')"
    assert "O''Brien" in socrata.filtro_en("proveedor_adjudicado", ["O'Brien"])


@pytest.mark.parametrize("nombre, sigla, casa", [
    ("Dirección de Impuestos y Aduanas Nacionales", "DIAN", True),
    ("Instituto de Desarrollo Urbano", "IDU", True),
    ("Jurisdicción Especial para la Paz", "JEP", True),
    ("Corporación Autónoma Regional de Cundinamarca", "CAR", True),   # las primeras iniciales
    ("Servicio Nacional de Aprendizaje", "SENA", True),               # no son iniciales
    ("Instituto Nacional de Vías", "INVIAS", True),
    ("Instituto de Deportes de Macondo", "IDU", False),
    ("Banco de la República", "BR", False),                           # dos letras no son sigla
])
def test_una_sigla_casa_con_el_nombre_que_abrevia(nombre, sigla, casa):
    """El nombre oficial casi nunca lleva la sigla con la que se conoce la entidad."""
    desplegada = texto.despliega_siglas(nombre, [sigla])
    assert (desplegada != [sigla]) is casa
    if casa:
        assert texto.lleva_todas(nombre, desplegada)


def test_una_palabra_del_nombre_no_se_toma_por_sigla():
    assert texto.despliega_siglas("Hospital San José de Sena", ["SENA"]) == ["SENA"]
