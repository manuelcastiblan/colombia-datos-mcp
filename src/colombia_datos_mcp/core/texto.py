"""Comparación de texto contra datos oficiales que SÍ conservan los acentos.

El servidor asumía que «los acentos vienen destruidos en origen». Medido
contra la API viva, eso es cierto solo en los campos de TEXTO LIBRE de SECOP
—`descripcion` trae literalmente `EJECUCIoN`— y falso en las columnas
categóricas: `departamento` es "Atlántico", `nom_mpio` es "MEDELLÍN". Comparar
el término plegado contra ellas devolvía cero en silencio: 392 de 1.122
municipios, 12 de 33 departamentos y ~2,8 M de contratos eran inalcanzables
por nombre.

`like` distingue acentos, pero SoQL tiene `unaccent()` —este módulo afirmó
durante meses que no—, así que la estrategia se elige por la cardinalidad del
campo:

* **Dominio enumerable** (departamentos, modalidades, municipios): se traen
  los valores canónicos una vez, se pliegan aquí y se filtra con `in (...)`
  sobre los literales exactos. Recall 100 % y compara por igualdad, no por
  `like`.
* **Nombres** (entidad, proveedor, razón social): se buscan por PALABRA
  COMPLETA entrando por el índice de texto de la fuente, que responde en
  segundos donde recorrer la tabla tardaba de 20 a 70. El índice distingue
  tildes y eñes, así que se le pregunta por cada forma posible de UNA palabra;
  las demás se comprueban aquí, sobre los nombres que devuelve.
* **Fragmento** (`socrata.filtro_texto_libre`): la columna se pliega EN EL
  SERVIDOR con `unaccent()`. Es exacto y recorre la tabla entera: queda para
  las fuentes pequeñas o ya acotadas.

Medido sobre `nombre_entidad` con el término "gobernacion": el `like` plegado
original devolvía 206.958 filas —se dejaba fuera 186.495, las escritas
"GOBERNACIÓN"— y plegar la columna en el servidor devuelve las 393.453.
"""

from __future__ import annotations

import re
import unicodedata

# Tope de literales en un `in (...)`: por encima, la consulta se vuelve enorme
# y el término es tan genérico que conviene que el usuario lo afine.
MAX_VALORES_EN = 200


def plegar(valor) -> str:
    """Quita acentos y pasa a mayúsculas, para comparar en Python.

    Único punto donde se pliegan acentos para comparar. Antes había un gemelo
    en `format` cuyo nombre invitaba a construir `like` con él contra una
    fuente que sí los conserva, que es de donde salió el defecto.
    """
    if valor is None:
        return ""
    s = unicodedata.normalize("NFKD", str(valor))
    return "".join(c for c in s if not unicodedata.combining(c)).upper().strip()


def coincidencias(termino: str, valores) -> list[str]:
    """Valores canónicos cuyo texto plegado contiene el término plegado.

    Devuelve los literales EXACTOS de la fuente (con sus acentos), que es lo
    que hay que meter en el `in (...)`.
    """
    t = plegar(termino)
    if not t:
        return []
    vistos, salida = set(), []
    for v in valores:
        if v is None:
            continue
        if t in plegar(v) and v not in vistos:
            vistos.add(v)
            salida.append(v)
    return salida


def sanea_like(termino: str) -> str:
    """Pliega el término y quita los comodines que escriba el usuario.

    Un `%` o un `_` sueltos pasarían por comodines de SoQL y ensancharían la
    búsqueda sin que nadie lo haya pedido.
    """
    return plegar(termino).replace("%", "").replace("_", "")


# --------------------------------------------------------- palabra completa --
# Buscar «ANA» como fragmento encuentra ADRIANA, DIANA y LILIANA. Medido sobre
# los contratos de una semana (2 al 8 de febrero de 2026): «Ana Gómez» daba
# nueve y ninguno era de una Ana. Por palabra completa da cero, que es la verdad.

# No distinguen a nadie y la fuente las pone y las quita.
_CONECTORES = frozenset(("DE", "DEL", "LA", "LAS", "LOS", "EL", "Y"))

# «S.A.S.», «S A S» y «SAS» son lo mismo, y la fuente usa las tres. Se unen a
# los dos lados —término y nombre— para poder compararlas.
FORMAS_JURIDICAS = ("SAS", "SA", "ESP", "ESE", "EU")
_FORMAS = tuple((f, re.compile(r"\b" + r"[\s.]*".join(f) + r"\b"))
                for f in FORMAS_JURIDICAS)

# Palabras que están en el 3 % o más de las FILAS de contratos, en cualquiera de
# sus 85 columnas, de más a menos frecuente, y detrás de JESUS las que se repiten
# en los NOMBRES: el 0,5 % de los de persona o el 0,3 % de los de organización.
# Medido el 26-dic-2026 sobre 2.774 contratos de catorce fechas entre 2019 y 2026
# y sobre 172.425 nombres.
#
# Solo deciden por dónde ENTRAR al índice, no qué se encuentra. Con «María
# Zuluaga», entrar por MARIA agota el tiempo y entrar por ZULUAGA tarda 4,5 s,
# y las dos devuelven lo mismo.
_FRECUENTES = {p: i for i, p in enumerate("""
    COLOMBIA SERVICIOS APOYO GESTION PROFESIONALES PARA TERRITORIAL DISTRITO
    NACIONAL BOGOTA CAPITAL SERVICIO PUBLICO DESARROLLO SECRETARIA SOCIAL
    ESPECIAL CAUCA VALLE SALUD MUNICIPIO CALI POR MARIA PROTECCION DEPARTAMENTO
    DIRECCION MARCO AUTONOMA CORPORACION ADMINISTRATIVA EDUCACION REGIONAL
    CENTRO ADMINISTRATIVO ANDRES ALCALDIA INSTITUTO DISTRITAL GRUPO RODRIGUEZ
    ANTIOQUIA CARLOS GOBERNACION JOSE JUAN CUNDINAMARCA TRABAJO LUIS SAN
    TRANSPORTE GARCIA INFORMACION MUNICIPAL DEFENSA GONZALEZ GOMEZ INTEGRAL
    PROYECTOS SANTIAGO RAMIREZ SENA MANTENIMIENTO SANTA AREA ATENCION UNIDAD
    FORMACION SUR SOSTENIBLE SISTEMA AMBIENTE SAS SANCHEZ MARTINEZ CULTURA
    ALBERTO DIAZ LOPEZ MEDELLIN PLANEACION AMBIENTAL INSTITUCIONAL GENERAL
    DEPORTES JAVIER PATRICIA FERNANDEZ CASTRO TECNICO FERNANDO HERNANDEZ
    SEGURIDAD ATLANTICO RECREACION SUMINISTROS ANTONIO DAVID TORRES PEREZ DIANA
    INFRAESTRUCTURA MILENA CASA ENTIDAD ALEJANDRO TIERRAS JORGE AGRICULTURA
    TEMPORAL HOSPITAL ANDREA BOLIVAR VIGILANCIA NORTE EDUARDO DIEGO
    DEPARTAMENTAL INDUSTRIAL FELIPE BARRANQUILLA LEON CLAUDIA MORALES DEPORTE
    PAOLA LUZ RINCON ADMINISTRACION ROJAS ROMERO MUNOZ FRANCISCO OFICIAL FONDO
    ALEXANDER SANDRA MIXTO ANA CAJA SEDE CENTRAL ALVAREZ PALACIO EMPRESA JESUS
    FUNDACION ASOCIACION LTDA CONSORCIO ESTADO CAROLINA SOLUCIONES INGENIERIA
    ALEJANDRA MARCELA LOCAL LAURA VARGAS MORENO CAMILO GUTIERREZ UNION JIMENEZ
    ORTIZ SANTANDER FERNANDA BOYACA DANIELA INVERSIONES QUINTERO DANIEL SUAREZ
    TURISMO RUIZ MAURICIO VALENCIA SEBASTIAN ENRIQUE HERRERA ASOCIADOS LORENA
    GIRALDO LILIANA ADRIANA ABOGADOS URBANO OSCAR MANUEL EMPRESARIAL TATIANA
    COOPERATIVA PUERTO HUILA COLOMBIANO ACUEDUCTO ARIAS CALDAS LINA NATALIA
    CONSULTORES VIVIANA PUBLICOS PARRA CAMILA ISABEL RIVERA CASTILLO LEIDY MEJIA
    ALEXANDRA CARDENAS CRUZ OSORIO MARIN PENA PAULA CONSTRUCCIONES JULIAN ANGELA
    MEDINA ALFONSO CESAR RESTREPO MIGUEL SALAZAR JOHANA JOHANNA QUINDIO CORTES
    KAREN FLOREZ CARDONA LUISA INTEGRALES CARMEN LUCIA GUERRERO MARTHA ANGELICA
    GUZMAN REYES RAFAEL ZAPATA ANGIE CRISTIAN META VASQUEZ MONICA JAIRO ACOSTA
    RICARDO MENDOZA OSPINA MOLINA CORREA ESCOBAR VANESSA UNIVERSIDAD CRISTINA
    GARZON MONTOYA SIERRA COMERCIALIZADORA JHON TRANSPORTES DIOS LOZANO MOSQUERA
    LONDONO JOHN ACCION VELASQUEZ MORA PABLO LEONARDO IVAN CARTAGENA COMUNAL
    JARAMILLO FABIAN SILVA ANGEL VALENTINA CULTURAL GROUP SOCIEDAD BIENESTAR
    RISARALDA INTEGRADA NARINO VIVIENDA SUBRED VEREDA ASESORIAS HOGAR IPS
    USUARIOS RURAL PUBLICAS TULUA SEGUROS TOLIMA INFANTIL FAMILIA PADRES
    EMPRESAS MANIZALES NUESTRA ASEO MAGDALENA INTERCENTROS SENORA TRANSITO
    UNIVERSITARIO CONSULTORIA TECNOLOGIA INMOBILIARIA GLOBAL ARMENIA ZOMAC
    ASOCIADO AGUAS COMPANIA OCCIDENTE SOACHA ASESORES ORIENTE PAZ CARIBE
    CASANARE MARTA BUCARAMANGA
""".split())}


def trocea(valor) -> list[str]:
    """Las palabras de un nombre, plegadas y sin los signos que lleven pegados.

    La fuente escribe «GOBERNACIÓN DE BOLÍVAR//» y «DIRECCION DE IMPUESTOS Y
    ADUANAS NACIONALES*». Partir por todo lo que no sea letra ni dígito es lo
    mismo que hace su índice de texto con «INPEC-CARCEL» o «LOZANO&ASOCIADOS».
    """
    # «Nº6» es N y 6: plegado, el ordinal se convertiría en la palabra NO6.
    s = plegar(str(valor or "").replace("º", " ").replace("ª", " "))
    for forma, patron in _FORMAS:
        s = patron.sub(f" {forma} ", s)
    return re.findall(r"[^\W_]+", s)


def palabras(termino: str) -> list[str]:
    """Las palabras que se le exigen a un nombre: sin repetir y sin conectores.

    Si solo hubiera conectores se devuelven ellos: quitarlos todos convertiría
    la búsqueda en «cualquier fila».
    """
    todas = list(dict.fromkeys(trocea(termino)))
    return [p for p in todas if p not in _CONECTORES] or todas


def patron_like(palabra: str) -> str:
    """El `like` que no se deja a nadie que lleve la palabra; puede dejar de más.

    La forma jurídica va letra a letra: `'%SAS%'` perdería a quien escribe
    «S.A.S.». Lo que sobre lo descarta después `lleva_todas`.
    """
    return "%" + ("%".join(palabra) if palabra in FORMAS_JURIDICAS else palabra) + "%"


def lleva_todas(nombre, terminos: list[str], enteras=None) -> bool:
    """¿El nombre contiene cada término como palabra completa?

    Con `enteras` solo se les exige a esas, y las demás pueden ser el COMIENZO de
    otra: «transporte macondo» encuentra TRANSPORTES MACONDO. El comienzo y no
    cualquier trozo, que es por donde «Ana Gómez» encontraba a AdriANA
    Gómez. Tampoco vale para lo corto ni para la forma jurídica: SA es como
    empieza SANDRA.
    """
    suyas = trocea(nombre)
    faltan = [t for t in terminos if t not in suyas]
    if not faltan:
        return True
    return enteras is not None and all(
        len(t) > 3 and t not in enteras and t not in FORMAS_JURIDICAS
        and any(p.startswith(t) for p in suyas) for t in faltan)


# Las que una sigla se salta: la DIAN es la Dirección de Impuestos y Aduanas
# Nacionales, y la JEP, la Jurisdicción Especial para la Paz.
_MUDAS = _CONECTORES | {"A", "CON", "E", "EN", "PARA", "POR"}
# Las que no son iniciales y de todos modos usa todo el mundo.
_SIGLAS = {"SENA": ["SERVICIO", "NACIONAL", "APRENDIZAJE"],
           "INVIAS": ["INSTITUTO", "NACIONAL", "VIAS"],
           "INPEC": ["INSTITUTO", "NACIONAL", "PENITENCIARIO", "CARCELARIO"]}


def despliega_siglas(nombre, terminos) -> list[str]:
    """Los términos, con cada sigla cambiada por las palabras que la forman.

    Se pregunta por la DIAN, EPM o la CAR, y el nombre oficial casi nunca lleva la
    sigla. Es sigla el término que no está en el nombre y sí en sus iniciales
    seguidas.
    """
    suyas = [p for p in trocea(nombre) if p not in _MUDAS]
    iniciales = "".join(p[0] for p in suyas)
    salida = []
    for t in terminos:
        i = iniciales.find(t) if 3 <= len(t) <= 6 and t not in suyas else -1
        if i >= 0:
            salida += suyas[i:i + len(t)]
        else:
            conocida = _SIGLAS.get(t, [t])
            salida += conocida if set(conocida) <= set(suyas) else [t]
    return salida


_AGUDA = dict(zip("AEIOU", "ÁÉÍÓÚ"))
_GRAVE = dict(zip("AEIOU", "ÀÈÌÒÙ"))


def variantes(palabra: str) -> list[str]:
    """Las formas en que una palabra ya plegada puede estar escrita.

    El índice de la fuente distingue «MUNOZ» de «MUÑOZ»: el 26-dic-2026, pedirle
    solo la primera devolvía 1 de los 115 contratos de enero de las Dianas
    Muñoz. Pero cada forma es una petición, así que solo están las que existen.
    Contadas sobre 1.298.323 palabras de nombres de entidad y proveedor:

        sin signos          93,73 %      Ñ y tilde (COMPAÑÍA)     0,017 %
        una tilde            4,88 %      Ü y tilde (ITAGÜÍ)       0,013 %
        una Ñ                1,26 %      Ñ inicial (ÑUSTES, ÑAÑEZ) 0,005 %
        tilde grave (LÒPEZ)  0,09 %      Ü (ARGÜELLO)             0,002 %

    Fuera quedan 25 palabras, un 0,002 %, casi todas erratas: «MUÑÑOZ», «VÍZCAÍNO».
    """
    p = palabra

    def pon(texto: str, i: int, signo: str) -> str:
        return texto[:i] + signo + texto[i + 1:]

    vocales = [(i, c) for i, c in enumerate(p) if c in _AGUDA]
    salida = [p]
    salida += [pon(p, i, _AGUDA[c]) for i, c in vocales]
    salida += [pon(p, i, _GRAVE[c]) for i, c in vocales]
    enes = [i for i, c in enumerate(p) if c == "N" and p[i + 1:i + 2] in _AGUDA]
    for n in enes:
        con_ene = pon(p, n, "Ñ")
        salida.append(con_ene)
        if n:
            salida += [pon(con_ene, i, _AGUDA[c]) for i, c in vocales]
    if len(enes) > 1 and enes[0] == 0:
        salida.append(pon(pon(p, 0, "Ñ"), enes[1], "Ñ"))
    for u, c in vocales:
        if c == "U" and p[u - 1:u] == "G" and p[u + 1:u + 2] in ("E", "I"):
            con_dieresis = pon(p, u, "Ü")
            salida.append(con_dieresis)
            salida += [pon(con_dieresis, i, _AGUDA[v]) for i, v in vocales if i > u]
    return list(dict.fromkeys(salida))


# Más formas que estas serían demasiadas peticiones para una sola búsqueda.
MAX_FORMAS = 40


def pivote(terminos: list[str]) -> str | None:
    """La palabra por la que conviene entrar al índice, o None si no hay.

    La menos frecuente; a igualdad, la que tenga menos formas que preguntar. Las
    de una o dos letras no sirven de entrada, y un número es peor que una
    palabra porque aparece en fechas, valores y códigos. La forma jurídica
    tampoco: el índice guarda «S.A.S.» y «SAS» como palabras distintas.
    """
    utiles = [p for p in terminos if len(p) > 2 and p not in FORMAS_JURIDICAS
              and len(variantes(p)) <= MAX_FORMAS]
    if not utiles:
        return None
    return min(utiles, key=lambda p: (not p.isalpha(), -_FRECUENTES.get(p, 999),
                                      len(variantes(p)), -len(p)))
