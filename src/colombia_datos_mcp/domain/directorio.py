"""Quién es quién en el presupuesto: de un nombre al código de la entidad.

El CUIPO se consulta por el código que la Contaduría le da a cada entidad en el
CHIP, y ese código no lo conoce nadie. Este módulo lo traduce. Medido sobre las
4.516 entidades del directorio el 26-dic-2026, un nombre falla por tres motivos:

* **No es el de la calle.** Cali es «Santiago de Cali»; Medellín, «Distrito
  Especial de Ciencia, Tecnología e Innovación de Medellín»; y ninguna alcaldía
  se llama «Alcaldía de…».
* **Se repite.** Hay cuatro municipios La Unión, tres San Francisco, y Bolívar es
  un departamento y varios municipios. Quedarse con uno sin decirlo es contestar
  sobre otro, así que se devuelve la lista y se pregunta.
* **El NIT no siempre es de una sola entidad.**

Lo que se elige sin preguntar es solo lo que no tiene discusión: el nombre exacto,
la única alcaldía o gobernación que lo lleva, o la capital frente a un pueblo
homónimo. Y aun entonces se enumeran las demás.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from functools import lru_cache

from ..adapters import socrata
from ..core import format as fmt
from ..core import nit as nit_mod
from ..core import texto
from ..core.cache import TTL_METADATOS
from ..core.errors import ErrorNoEncontrado, ErrorValidacion
from ..registry import datasets as reg

CHIP = reg.PRESUPUESTO["entidades_chip"]

_DEPARTAMENTO = re.compile(r"11(?P<d>\d\d)(?P=d)000")
# Los únicos municipios cuyo código no lleva dentro el DIVIPOLA: DIVIPOLA → CHIP.
RECIENTES = {"13490": "923271489", "19300": "923270346", "23682": "923271475",
             "23815": "923271490", "27493": "923273478", "70221": "89970221",
             "94343": "923272927"}
# La isla de San Andrés no tiene alcaldía: la gobierna el departamento.
_SIN_ALCALDIA = {"88001": "118888000"}

_CLASES = {"ALCALDIA": "municipio", "MUNICIPIO": "municipio",
           "GOBERNACION": "departamento", "DEPARTAMENTO": "departamento"}
_GENERICAS = frozenset((*_CLASES, "ARCHIPIELAGO", "EICE", *texto.FORMAS_JURIDICAS))
# «Alcaldía Mayor», «Alcaldía Municipal»: dicen qué alcaldía es, no de dónde.
_ADORNOS = frozenset(("MUNICIPAL", "MAYOR", "DISTRITAL", "DISTRITO"))


@dataclass(frozen=True)
class Entidad:
    codigo: str
    nombre: str
    nit: str
    departamento: str

    @property
    def tipo(self) -> str:
        if _DEPARTAMENTO.fullmatch(self.codigo):
            return "departamento"
        if re.fullmatch(r"21\d{7}", self.codigo) or self.codigo in RECIENTES.values():
            return "municipio"
        return "otra"

    def __str__(self) -> str:
        # La Gobernación de Cundinamarca tiene la sede, y la ficha, en Bogotá.
        ya_lo_dice = (self.tipo == "departamento"
                      or _palabras(self.departamento) <= _palabras(self.nombre))
        return self.nombre if ya_lo_dice else f"{self.nombre} ({self.departamento})"


async def todas() -> dict[str, Entidad]:
    """El directorio entero, por código. Una consulta de dos segundos al día.

    Una entidad que cambió de nombre trae una fila por cada uno: vale el último.
    """
    r = await socrata.consultar(
        CHIP.id, seleccionar="id_entidad, nit, razon_social, departamento, max(a_o) as ultimo",
        agrupar="id_entidad, nit, razon_social, departamento", limite=50_000,
        ttl=TTL_METADATOS)
    ultimas: dict[str, dict] = {}
    for f in r["filas"]:
        codigo = str(f.get("id_entidad") or "")
        previa = ultimas.get(codigo)
        if codigo and (previa is None or _anio(f) > _anio(previa)):
            ultimas[codigo] = f
    # Las gobernaciones escriben su departamento con tilde; las demás filas, no.
    bonitos = {}
    for codigo, f in ultimas.items():
        if _DEPARTAMENTO.fullmatch(codigo):
            nombre = re.sub(r"^Departamento del? ", "", fmt.limpia_texto(f.get("razon_social")))
            nombre = nombre.partition(",")[0]
            bonitos[_palabras(nombre)] = nombre[:1].upper() + nombre[1:]
    return {codigo: Entidad(
        codigo=codigo, nombre=fmt.limpia_texto(f.get("razon_social")),
        nit=str(f.get("nit") or "").partition(":")[0],
        departamento=_departamento(f.get("departamento"), bonitos))
        for codigo, f in ultimas.items()}


def _anio(fila: dict) -> float:
    return fmt.a_numero(fila.get("ultimo")) or 0


@lru_cache(maxsize=20_000)
def _palabras(nombre: str) -> frozenset[str]:
    """Las que distinguen a una entidad: ni «Departamento de» ni «E.S.E.»."""
    return frozenset(texto.palabras(nombre)) - _GENERICAS


@lru_cache(maxsize=20_000)
def _junto(nombre: str) -> str:
    """Sin espacios: «Donmatías» en la DIVIPOLA es «Don Matías» en el CHIP, y «Villa
    Caro», «Villacaro». Pasa en cinco municipios.
    """
    return "".join(texto.palabras(nombre))


def _departamento(crudo, bonitos: dict) -> str:
    if texto.plegar(crudo) == "DISTRITO CAPITAL":
        return "Bogotá D.C."
    return bonitos.get(_palabras(crudo)) or re.sub(
        r"^Departamento Del? ", "", fmt.limpia_texto(crudo).title())


def _parecido(e: Entidad, terminos: frozenset[str]) -> int:
    """2 si ese es su nombre, 1 si lo contiene, 0 si no; también por su sigla.

    Las siglas se miran siempre, no solo si nadie lleva la palabra: el SENA salía
    como un hospital que se llama Santa Catalina de Sena.
    """
    desplegados = frozenset(texto.despliega_siglas(e.nombre, terminos))
    return max(_casa(e, terminos), _casa(e, desplegados) if desplegados != terminos else 0)


def _casa(e: Entidad, terminos: frozenset[str]) -> int:
    """El directorio distingue a los homónimos escribiéndoles detrás el departamento,
    «La Unión - Antioquia» y también «La Unión de Sucre», y quien pregunta puede
    ponerlo o no: se comparan las dos formas.
    """
    entero, dpto = _palabras(e.nombre), _palabras(e.departamento)
    # «Cartagena de Indias, Distrito Turístico y Cultural» es Cartagena de Indias;
    # el «Instituto de Desarrollo Urbano, Vivienda…» de Chía no es el IDU.
    base = _palabras(re.split(r"\s+-\s+" if e.tipo == "otra" else r"\s+-\s+|,", e.nombre)[0])
    propios = (terminos - dpto) or terminos
    if terminos == entero or propios == base or propios == (base - dpto):
        return 2
    return int(terminos <= entero | dpto and bool(terminos & entero))


def _elige(candidatas: list[Entidad]) -> Entidad | None:
    """La que se impone sin adivinar, o None si hay que preguntar."""
    if len(candidatas) < 2:
        return candidatas[0] if candidatas else None
    alcaldias = [e for e in candidatas if e.tipo == "municipio"]
    gobernaciones = [e for e in candidatas if e.tipo == "departamento"]
    if len(alcaldias) + len(gobernaciones) == 1:
        return (alcaldias + gobernaciones)[0]
    capitales = [e for e in alcaldias if e.codigo.endswith("001")]
    return capitales[0] if len(capitales) == 1 and not gobernaciones else None


async def resolver(entidad: str, departamento: str | None = None) -> tuple[Entidad, list[Entidad]]:
    """La entidad pedida y las otras que también llevan ese nombre.

    Admite el nombre, el código DIVIPOLA de cinco cifras (o las dos del
    departamento), el del CHIP y el NIT.
    """
    quien = str(entidad or "").strip()
    if not quien:
        raise ErrorValidacion(
            "Falta la entidad.",
            "Escribe su nombre («Guaduas», «Gobernación de Boyacá», «Hospital San "
            "José»), su código DIVIPOLA o su NIT.")
    directorio = await todas()
    if re.fullmatch(r"[\d.\s:-]+", quien):
        return _por_numero(directorio, quien)

    pedidas = texto.palabras(quien)
    clase = _CLASES.get(pedidas[0]) if pedidas else None
    terminos = frozenset(pedidas) - _GENERICAS - (_ADORNOS if clase else frozenset())
    if not terminos:
        raise ErrorValidacion(f"«{quien}» no dice de qué entidad se trata.",
                              "Añade el nombre del municipio o del departamento.")
    posibles = [e for e in directorio.values()
                if (not clase or e.tipo == clase) and es_de(e, departamento)]
    parecido = [(e, _parecido(e, terminos)) for e in posibles]
    junto = "".join(p for p in pedidas if p in terminos)
    iguales = [e for e, n in parecido if n == 2 or _junto(e.nombre) == junto]
    parecidas = [e for e, n in parecido if n == 1]
    elegida = _elige(iguales or parecidas)
    if elegida:
        return elegida, [e for e in iguales + parecidas if e is not elegida]
    if iguales or parecidas:
        # Si hay varias alcaldías, la duda es entre ellas y no con sus empresas.
        territoriales = [e for e in iguales if e.tipo != "otra"]
        raise _ambigua(quien, territoriales or iguales or parecidas)
    raise _no_esta(quien, terminos, departamento, directorio)


def es_de(e: Entidad, departamento: str | None) -> bool:
    """¿Es de ese departamento? Sin departamento, todas lo son."""
    if not departamento:
        return True
    pedido, suyo = _palabras(departamento), _palabras(e.departamento)
    if e.tipo == "departamento":
        suyo = suyo | _palabras(e.nombre)
    # «Cauca» no es el Valle del Cauca, ni «Santander» Norte de Santander.
    if pedido in ({"CAUCA"}, {"SANTANDER"}):
        return pedido == suyo
    return pedido <= suyo


def _por_numero(directorio: dict[str, Entidad], numero: str) -> tuple[Entidad, list[Entidad]]:
    d = nit_mod.solo_digitos(numero)
    for codigo in (d, RECIENTES.get(d), _SIN_ALCALDIA.get(d),
                   f"21{d[-2:]}{d}" if len(d) == 5 else None,
                   f"11{d}{d}000" if len(d) == 2 else None):
        if codigo in directorio:
            return directorio[codigo], []
    formas = set(nit_mod.equivalentes(d))
    suyas = [e for e in directorio.values() if e.nit in formas]
    elegida = _elige(suyas)
    if elegida:
        return elegida, [e for e in suyas if e is not elegida]
    if suyas:
        raise _ambigua(numero, suyas)
    raise ErrorNoEncontrado(
        f"Ninguna entidad del CHIP tiene el código o el NIT {numero}.",
        "Prueba con el nombre. Los municipios se identifican por su DIVIPOLA de "
        "cinco cifras, con el cero delante: 05001.")


def _enumera(entidades: list[Entidad], tope: int = 12) -> str:
    orden = {"departamento": 0, "municipio": 1, "otra": 2}
    ordenadas = sorted(entidades, key=lambda e: (orden[e.tipo], e.nombre))
    lista = "; ".join(f"{e} = {e.codigo}" for e in ordenadas[:tope])
    return lista + (f"; y {len(ordenadas) - tope} más" if len(ordenadas) > tope else "")


def _ambigua(quien: str, candidatas: list[Entidad]) -> ErrorValidacion:
    return ErrorValidacion(
        f"«{quien}» puede ser cualquiera de estas {len(candidatas)} entidades: "
        f"{_enumera(candidatas)}.",
        "Repite la consulta con el código de la que quieras, o añade `departamento`.")


def _no_esta(quien: str, terminos: frozenset[str], departamento: str | None,
             directorio: dict[str, Entidad]) -> ErrorNoEncontrado:
    """Con una sugerencia que se pueda usar: la palabra mal escrita, corregida.

    Se compara palabra a palabra. Con el nombre entero, «Mompós» no se parecía a
    «Santa Cruz de Mompóx», y lo que se sugería eran nombres igual de largos.
    """
    donde = f" en «{departamento}»" if departamento else ""
    conocidas = {p for e in directorio.values() for p in _palabras(e.nombre)}
    corregidas = {next(iter(difflib.get_close_matches(t, conocidas, 1, 0.8)), t)
                  for t in terminos}
    cerca = [e for e in directorio.values() if _parecido(e, frozenset(corregidas))]
    return ErrorNoEncontrado(
        f"Ninguna entidad del CHIP lleva «{quien}» en su nombre{donde}.",
        f"¿Alguna de estas? {_enumera(cerca, 6)}." if cerca else
        "Quita palabras y deja la que mejor la distinga: los nombres oficiales no "
        "siempre son los coloquiales. Un ministerio o una entidad nacional está en "
        "co_presupuesto_nacion.")


def presenta(elegida: Entidad, otras: list[Entidad], tope: int = 3) -> str:
    """De quién son las cifras, dicho antes de que alguien las cite."""
    aviso = f"Entidad: {elegida}, código CHIP {elegida.codigo}, NIT {elegida.nit}."
    if otras:
        aviso += f" También llevan ese nombre: {_enumera(otras, tope)}."
    return aviso
