"""Lo que se le dice a quien busca por nombre.

`socrata.busca_nombres` devuelve nombres; aquí se convierten en las dos frases
que evitan los dos malentendidos caros: creer que la cifra es de uno solo, y
creer que un cero significa que no hay contratos.
"""

from __future__ import annotations

from ..adapters import socrata
from ..core import format as fmt
from ..core import texto

CLASES = {"entidad": ("Ningún nombre de entidad", "nombre de entidad", "nombres de entidad"),
          "proveedor": ("Ningún nombre de proveedor", "nombre de proveedor",
                        "nombres de proveedor"),
          "razon_social": ("Ninguna razón social", "razón social", "razones sociales")}

_TOPE_MUESTRA = 8


def _enumera(pares: list[tuple[str, str]], largo: int = 60) -> str:
    muestra = "; ".join(f"{fmt.recorta(n, largo)} ({dato})"
                        for n, dato in pares[:_TOPE_MUESTRA])
    if len(pares) > _TOPE_MUESTRA:
        muestra += f"; y {fmt.numero(len(pares) - _TOPE_MUESTRA)} más"
    return muestra


def avisa(hallados: socrata.Nombres, campo: str, termino: str, clase: str) -> str:
    """A quién corresponde la cifra, antes de que alguien la cite.

    Un nombre y un apellido corrientes fueron once personas; «Guaduas», cuatro organismos. Una suma
    que no lo dice se lee como si fuera de uno solo.
    """
    ninguno, uno, varios = CLASES[clase]
    nombres = hallados.frecuencias(campo)
    muestra = _enumera([(n, fmt.numero(k)) for n, k in nombres])
    cuantos = (f"un solo {uno}" if len(nombres) == 1
               else f"{'más de ' if hallados.lleno else ''}{fmt.numero(len(nombres))} {varios}")
    aviso = (f"«{termino}» corresponde a {cuantos}: {muestra}." if hallados.por_palabra else
             f"{ninguno} lleva «{termino}» con las palabras completas. Tomándolas como "
             f"comienzo de otra (TRANSPORTE de TRANSPORTES) casa con {cuantos}: {muestra}.")
    if clase == "proveedor":
        aviso += (" Dos personas pueden llamarse igual: comprueba el documento antes de "
                  "atribuirle estos contratos a alguien, o filtra por `documento_proveedor`.")
    elif len(nombres) > 1:
        aviso += " La cifra las junta; para una sola, escribe su nombre completo."
    return aviso


def explica_cero(hallados: socrata.Nombres, terminos: dict[str, str]) -> str:
    """Por qué no hay nada y con qué seguir. `terminos` va por clase.

    Es un cero que se puede afirmar: se preguntó por todas las formas de escribir
    la palabra. Lo que casi siempre pasa es que el nombre oficial es otro, y
    enseñar los que hay ahorra adivinarlo.
    """
    if len(terminos) > 1:
        que = " y ".join(f"«{t}» en {CLASES[c][1]}" for c, t in terminos.items())
        return (f"Ningún registro lleva a la vez {que} con los filtros pedidos. No es un "
                "fallo de la fuente: prueba con uno solo de los dos.")
    (clase, termino), = terminos.items()
    ninguno, _, varios = CLASES[clase]
    if hallados.parecidos:
        campo, juntos = hallados.campos[0], {}
        for f in hallados.parecidos:
            nit = f.get("nit_entidad")
            nombre, n = juntos.get(k := (" ".join(texto.trocea(f[campo])), nit), (f[campo], 0))
            juntos[k] = (nombre, n + f["n"])
        pares = [(nombre, (f"NIT {nit}, " if nit else "") + fmt.numero(n))
                 for (_, nit), (nombre, n) in juntos.items()]
        # Con el nombre entero: es lo que hay que copiar para repetir la búsqueda.
        return (f"{ninguno} lleva todas las palabras de «{termino}» con los filtros pedidos. "
                f"Con «{hallados.distintiva}» hay {'más de ' if hallados.hay_mas_parecidos else ''}"
                f"{fmt.numero(len(pares))} {varios}: {_enumera(pares, largo=120)}. Si es "
                "alguno de esos, repite la búsqueda con su nombre; el oficial no siempre es "
                "el coloquial.")
    if not hallados.comprobado:
        return (f"{ninguno} lleva «{termino}» como palabra completa con los filtros pedidos. "
                "No dio tiempo a comprobar si es el comienzo de otra: escríbela entera, o "
                "acota por fechas.")
    falta = hallados.distintiva or termino
    return (f"{ninguno} lleva «{falta}» con los filtros pedidos, ni como palabra completa ni "
            "como comienzo de otra. No es un fallo de la fuente; los nombres oficiales no "
            "siempre son los coloquiales.")
