"""De un nombre al código de la entidad, sobre filas reales del CHIP.

Cada caso es un nombre que alguien escribiría, y lo que se comprueba es que el
servidor no conteste sobre otra entidad sin decirlo.
"""

import pytest

from colombia_datos_mcp.adapters import socrata
from colombia_datos_mcp.core.cache import Cache
from colombia_datos_mcp.core.errors import ErrorNoEncontrado, ErrorValidacion
from colombia_datos_mcp.domain import directorio

from .fuente_simulada import FuenteSimulada

# (código, NIT, razón social, departamento, último año), tal como los publica la fuente.
CHIP = [
    ("212025320", "899999701:4", "Guaduas", "DEPARTAMENTO DE CUNDINAMARCA", 2026),
    ("93900000", "860020283:3", "E.S.E. Hospital San José de Guaduas",
     "DEPARTAMENTO DE CUNDINAMARCA", 2026),
    ("923273213", "890700642:1", "Camara de Comercio de Honda, Guaduas y Norte del Tolima",
     "DEPARTAMENTO DE TOLIMA", 2026),
    ("112525000", "899999114:0", "Departamento de Cundinamarca", "DISTRITO CAPITAL", 2026),
    ("210111001", "899999061:9", "Bogotá D.C.", "DISTRITO CAPITAL", 2026),
    ("210176001", "890399011:3", "Santiago de Cali", "DEPARTAMENTO DE VALLE DEL CAUCA", 2026),
    ("210113001", "890480184:4", "Cartagena de Indias, Distrito Turístico y Cultural",
     "DEPARTAMENTO DE BOLIVAR", 2026),
    ("210105001", "890905211:1", "Medellín", "DEPARTAMENTO DE ANTIOQUIA", 2022),
    ("210105001", "890905211:1",
     "Distrito Especial de Ciencia, Tecnología e Innovación de Medellín",
     "DEPARTAMENTO DE ANTIOQUIA", 2025),
    ("215825658", "899999173:5", "San Francisco -  Cundinamarca",
     "DEPARTAMENTO DE CUNDINAMARCA", 2026),
    ("215586755", "800102903:6", "San Francisco - Putumayo", "DEPARTAMENTO DE PUTUMAYO", 2026),
    ("215205652", "800022791:4", "San Francisco - Antioquia", "DEPARTAMENTO DE ANTIOQUIA", 2026),
    ("210070400", "800050331:9", "La Unión de Sucre", "DEPARTAMENTO DE SUCRE", 2026),
    ("210005400", "890981995:0", "La Unión - Antioquia", "DEPARTAMENTO DE ANTIOQUIA", 2026),
    ("216968669", "890207022:1", "San Andrés - Santander", "DEPARTAMENTO DE SANTANDER", 2026),
    ("118888000", "892400038:2",
     "Departamento del Archipiélago de San Andrés, Providencia y Santa Catalina",
     "ARCHIPIELAGO DE SAN ANDRES", 2026),
    ("111919000", "891580016:8", "Departamento del Cauca", "DEPARTAMENTO DE CAUCA", 2026),
    ("117676000", "890399029:5", "Departamento del Valle del Cauca",
     "DEPARTAMENTO DE VALLE DEL CAUCA", 2026),
    ("116868000", "890201235:6", "Departamento de Santander", "DEPARTAMENTO DE SANTANDER", 2026),
    ("115454000", "800103927:7", "Departamento del Norte de Santander",
     "DEPARTAMENTO DE NORTE DE SANTANDER", 2026),
    ("216813468", "890480643:3", "Santa Cruz de Mompóx", "DEPARTAMENTO DE BOLIVAR", 2026),
    ("213705237", "890984043:8", "Don Matías", "DEPARTAMENTO DE ANTIOQUIA", 2026),
    ("26800000", "899999034:1", "Servicio Nacional de Aprendizaje", "DISTRITO CAPITAL", 2026),
    ("121470000", "823000281:9", "E.S.E. Hospital Santa Catalina de Sena de Sucre",
     "DEPARTAMENTO DE SUCRE", 2026),
    ("222011001", "899999081:6", "Instituto de Desarrollo Urbano", "DISTRITO CAPITAL", 2026),
    ("923272627", "900806301:7",
     "Instituto de Desarrollo Urbano, Vivienda y Gestión Territorial de Chía",
     "DEPARTAMENTO DE CUNDINAMARCA", 2026),
    ("923271475", "900220061:8", "San José de Uré", "DEPARTAMENTO DE CORDOBA", 2026),
]
FILAS_CHIP = [dict(zip(("id_entidad", "nit", "razon_social", "departamento", "a_o"), f))
              for f in CHIP]


@pytest.fixture(autouse=True)
def fuente(monkeypatch, tmp_path):
    import colombia_datos_mcp.core.cache as mod
    fresca = Cache(dir_disco=tmp_path / "cache")
    monkeypatch.setattr(mod, "cache", fresca)
    monkeypatch.setattr(socrata, "cache", fresca)
    fuente = FuenteSimulada({directorio.CHIP.id: FILAS_CHIP})
    monkeypatch.setattr(socrata, "_http", fuente)
    return fuente


@pytest.mark.parametrize("escrito, codigo", [
    ("Guaduas", "212025320"),                    # y no su hospital ni la cámara de Honda
    ("guaduas", "212025320"),
    ("Alcaldía Municipal de Guaduas", "212025320"),
    ("hospital guaduas", "93900000"),
    ("Cali", "210176001"),
    ("Cartagena", "210113001"),
    ("Medellín", "210105001"),
    ("Alcaldía Mayor de Bogotá", "210111001"),
    ("La Unión Antioquia", "210005400"),
    ("La Unión Sucre", "210070400"),             # la fuente la escribe «La Unión de Sucre»
    ("Cauca", "111919000"),                      # y no el Valle del Cauca
    ("Santander", "116868000"),                  # y no el Norte de Santander
    ("Valle del Cauca", "117676000"),
    ("DONMATÍAS", "213705237"),                  # junto en la DIVIPOLA, separado en el CHIP
    ("SENA", "26800000"),                        # y no el hospital Santa Catalina de Sena
    ("IDU", "222011001"),                        # el de Bogotá, no el de Chía
    ("25320", "212025320"),                      # DIVIPOLA del municipio
    ("25", "112525000"),                         # DIVIPOLA del departamento
    ("212025320", "212025320"),                  # código del CHIP
    ("899999701", "212025320"),                  # NIT
    ("899.999.701-4", "212025320"),              # NIT como lo escribe la gente
    ("23682", "923271475"),                      # San José de Uré: su código no lo lleva dentro
    ("88001", "118888000"),                      # la isla de San Andrés, que no tiene alcaldía
])
async def test_resuelve_sin_equivocarse_de_entidad(escrito, codigo):
    elegida, _ = await directorio.resolver(escrito)
    assert elegida.codigo == codigo


@pytest.mark.parametrize("escrito, cuantas", [("San Francisco", 3), ("La Unión", 2),
                                              ("San Andrés", 2)])
async def test_ante_varios_homonimos_pregunta_en_vez_de_elegir(escrito, cuantas):
    with pytest.raises(ErrorValidacion) as e:
        await directorio.resolver(escrito)
    assert f"{cuantas} entidades" in e.value.mensaje
    assert "departamento" in e.value.sugerencia


async def test_el_departamento_deshace_el_empate():
    elegida, _ = await directorio.resolver("San Francisco", "Cundinamarca")
    assert elegida.codigo == "215825658"


async def test_la_elegida_se_presenta_con_las_que_se_llaman_parecido():
    aviso = directorio.presenta(*await directorio.resolver("Guaduas"))
    assert "Guaduas (Cundinamarca), código CHIP 212025320, NIT 899999701" in aviso
    assert "Hospital San José de Guaduas" in aviso


async def test_una_entidad_que_cambio_de_nombre_es_una_sola_con_el_ultimo():
    medellin = (await directorio.todas())["210105001"]
    assert medellin.nombre.startswith("Distrito Especial")


async def test_un_nombre_mal_escrito_sugiere_el_bueno():
    with pytest.raises(ErrorNoEncontrado) as e:
        await directorio.resolver("Mompós")
    assert "Santa Cruz de Mompóx" in e.value.sugerencia


@pytest.mark.parametrize("vacio", ["", "Alcaldía", "Departamento de"])
async def test_sin_decir_de_quien_no_se_adivina(vacio):
    with pytest.raises(ErrorValidacion):
        await directorio.resolver(vacio)


async def test_la_gobernacion_no_se_situa_donde_tiene_la_sede():
    """La ficha de la Gobernación de Cundinamarca dice «DISTRITO CAPITAL»."""
    gobernacion = (await directorio.todas())["112525000"]
    assert str(gobernacion) == "Departamento de Cundinamarca"
    assert directorio.es_de(gobernacion, "Cundinamarca")
    assert not directorio.es_de(gobernacion, "Boyacá")


@pytest.mark.parametrize("pedido, son", [
    ("Cauca", {"111919000"}), ("Santander", {"116868000", "216968669"}),
    ("Valle", {"117676000", "210176001"}), ("Norte de Santander", {"115454000"})])
async def test_un_departamento_no_arrastra_al_que_lleva_su_nombre_dentro(pedido, son):
    todas = (await directorio.todas()).values()
    territoriales = {e.codigo for e in todas if e.tipo != "otra" and directorio.es_de(e, pedido)}
    assert territoriales == son


async def test_el_directorio_se_baja_una_vez(fuente):
    for quien in ("Guaduas", "Cali", "SENA"):
        await directorio.resolver(quien)
    assert len(fuente.llamadas) == 1
