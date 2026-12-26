"""Adaptador de Socrata: Discovery API + SODA sobre datos.gov.co.

Hechos verificados que este cliente absorbe:

* `search_context` es obligatorio o `categories`/`tags` devuelven 0 en silencio.
* Por defecto `only=dataset` + `provenance=official`: `q=SECOP` sin filtrar
  devuelve 944 assets, la mayoría vistas comunitarias obsoletas.
* `$order` es obligatorio al paginar o el orden entre páginas no es estable.
* Los valores numéricos llegan como string; se castean con `dataTypeName`.
* Un token inválido produce 403, no degradación silenciosa.
"""

from __future__ import annotations

import asyncio
import os
import re
import urllib.parse
from collections import Counter
from dataclasses import dataclass, replace
from typing import NamedTuple

from ..core import texto
from ..core.cache import TTL_DATOS, TTL_METADATOS, cache
from ..core.errors import CoDatosError, ErrorTimeout, ErrorValidacion
from ..core.http import ClienteHTTP

DOMINIO = "www.datos.gov.co"
BASE_DATOS = f"https://{DOMINIO}"
BASE_CATALOGO = "https://api.us.socrata.com/api/catalog/v1"

_http = ClienteHTTP(perfil="socrata")

# Plazo propio del conteo de grupos. Es un dato de cortesia: si tarda mas
# que esto se declara desconocido y la respuesta sale igual, con sus datos.
TIMEOUT_CONTEO = float(os.environ.get("CO_TIMEOUT_CONTEO", "25"))
# Plazo propio de enumerar un dominio categorico. El distinct de
# `tipo_de_contrato` agoto los 90 s del cliente el 28-oct-2026 y tumbo la
# respuesta entera; con plazo corto se degrada a comparar texto y se avisa.
TIMEOUT_DOMINIO = float(os.environ.get("CO_TIMEOUT_DOMINIO", "20"))
# Plazos de buscar un nombre. Por el índice de texto la fuente responde en
# 0,3-12 s; recorriendo la tabla, en 20-70, y a veces no vuelve.
TIMEOUT_INDICE = float(os.environ.get("CO_TIMEOUT_INDICE", "40"))
TIMEOUT_TEXTO = float(os.environ.get("CO_TIMEOUT_TEXTO", "60"))
# Lo que se espera por explicar mejor un cero que ya es firme. Con un filtro de
# fechas sobra; sin él no bastaría ni el triple, así que esperar más solo retrasa.
PLAZO_CORTESIA = 15.0


def _cabeceras() -> dict:
    """El token va por header, nunca por query param: no se filtra en logs."""
    token = os.environ.get("SOCRATA_APP_TOKEN")
    return {"X-App-Token": token} if token else {}


def sin_token() -> bool:
    return not os.environ.get("SOCRATA_APP_TOKEN")


def url_reproducible(base: str, params: dict) -> str:
    """La URL exacta que va en el sobre. Sin el token, obviamente."""
    limpios = {k: v for k, v in params.items() if v not in (None, "")}
    return f"{base}?{urllib.parse.urlencode(limpios)}"


# --------------------------------------------------------------- catálogo --
async def buscar_datasets(
    consulta: str | None = None,
    categoria: str | None = None,
    atribucion: str | None = None,
    ids: list[str] | None = None,
    limite: int = 20,
    offset: int = 0,
    solo_oficiales: bool = True,
) -> dict:
    params = {
        "domains": DOMINIO,
        "search_context": DOMINIO,   # sin esto, categories/tags devuelven 0
        "only": "dataset",
        "limit": min(limite, 100),
        "offset": offset,
    }
    if solo_oficiales:
        params["provenance"] = "official"
    if consulta:
        params["q"] = consulta
    if categoria:
        params["categories"] = categoria
    if atribucion:
        params["attribution"] = atribucion
    if ids:
        params["ids"] = ",".join(ids)

    datos = await cache.obtener_o_calcular(
        ("catalogo", sorted(params.items())),
        lambda: _http.get_json(BASE_CATALOGO, params=params, headers=_cabeceras()),
        ttl=TTL_METADATOS,
        en_disco=True,
    )
    return {"datos": datos, "consulta": url_reproducible(BASE_CATALOGO, params)}


async def esquema(dataset_id: str) -> dict:
    """Esquema en vivo con caché de 24 h. Nunca se cablea (§7).

    Devuelve columnas con fieldName, nombre legible, tipo y descripción: sin el
    nombre legible el modelo no adivina slugs truncados como
    `valor_pendiente_de` = "Valor Pendiente de Amortizacion".
    """

    async def _traer():
        params = {"domains": DOMINIO, "search_context": DOMINIO, "ids": dataset_id}
        cat = await _http.get_json(BASE_CATALOGO, params=params, headers=_cabeceras())
        resultados = cat.get("results") or []
        if not resultados:
            return None
        r = resultados[0]["resource"]
        campos = r.get("columns_field_name") or []
        nombres = r.get("columns_name") or []
        tipos = r.get("columns_datatype") or []
        descripciones = r.get("columns_description") or []
        clasif = resultados[0].get("classification", {}) or {}
        return {
            "id": r.get("id"),
            "nombre": r.get("name"),
            "descripcion": r.get("description"),
            "atribucion": r.get("attribution"),
            # `updatedAt` es el MÁXIMO entre datos y metadatos, así que publica
            # como frescura lo que a veces es un retoque de la ficha. Medido el
            # 28-oct-2026: los indicadores de mortalidad del MinSalud decían
            # «actualizado 2026-09-19» con los datos parados desde 2022-08-02, y
            # hasta DIVIPOLA figuraba al día con datos de enero de 2025. Lo que
            # vale es `data_updated_at`; el otro se conserva aparte para poder
            # decir que la ficha se tocó y los datos no.
            "actualizado": r.get("data_updated_at") or r.get("updatedAt"),
            "metadatos_actualizados": r.get("metadata_updated_at"),
            "provenance": r.get("provenance"),
            "es_vista_derivada": bool(r.get("parent_fxf")),
            "licencia": (resultados[0].get("metadata") or {}).get("license"),
            "categoria": clasif.get("domain_category"),
            "columnas": [
                {
                    "campo": campos[i] if i < len(campos) else None,
                    "nombre": nombres[i] if i < len(nombres) else None,
                    "tipo": tipos[i] if i < len(tipos) else None,
                    "descripcion": descripciones[i] if i < len(descripciones) else None,
                }
                for i in range(len(campos))
            ],
        }

    # La clave lleva versión de FORMA, no de contenido: el esquema se cachea 24 h
    # en disco, así que al añadir un campo al diccionario —`metadatos_actualizados`,
    # 0.15.0— las entradas viejas seguían sirviendo la forma anterior y el arreglo
    # no se notaba hasta el día siguiente. Súbela cuando cambie la forma.
    return await cache.obtener_o_calcular(
        ("esquema", "v2", dataset_id), _traer, ttl=TTL_METADATOS, en_disco=True
    )


async def campos_validos(dataset_id: str) -> set[str]:
    esq = await esquema(dataset_id)
    if not esq:
        return set()
    return {c["campo"] for c in esq["columnas"] if c["campo"]}


async def valida_campos(dataset_id: str, usados) -> None:
    """Allow-list de columnas derivada del esquema vivo, no solo escape de
    comillas. Un identificador desconocido se rechaza listando los válidos."""
    usados = {c for c in usados if c}
    if not usados:
        return
    validos = await campos_validos(dataset_id)
    if not validos:
        return  # sin esquema no bloqueamos; el 400 de Socrata dará el detalle
    desconocidos = sorted(usados - validos)
    if desconocidos:
        raise ErrorValidacion(
            f"Columnas inexistentes en {dataset_id}: {', '.join(desconocidos)}",
            "Campos válidos: " + ", ".join(sorted(validos)),
            dataset=dataset_id,
        )


# ------------------------------------------------------------------ datos --
def escapa(valor: str) -> str:
    return str(valor).replace("'", "''")


def hasta_el_final(fecha: str) -> str:
    """El último instante del día, para que «hasta el 21» incluya el 21.

    La fuente guarda la hora, y `<= '2026-01-21'` es «hasta las doce de la noche
    en que empieza». Medido el 26-dic-2026: ese día se firmaron 14.009 contratos
    y pedir `desde` y `hasta` el 21 devolvía cero. En un año entero se perdía el
    31 de diciembre sin decirlo. Lo que no sea una fecha a secas se respeta.
    """
    fecha = str(fecha).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
        fecha += "T23:59:59.999"
    return escapa(fecha)


async def valores_distintos(dataset_id: str, campo: str, limite: int = 5000) -> list[str]:
    """Valores canónicos de una columna categórica, cacheados como metadatos.

    Es la pieza que permite filtrar por nombre sin perder los acentos: el
    término del usuario se resuelve contra estos literales y el filtro sale con
    `in (...)`. Cuesta una consulta agrupada —medida en 6,8 s sobre las 5,9 M
    filas de contratos— que se cachea 24 h en disco, así que se paga una vez.
    """

    async def _traer():
        filas = await _http.get_json(
            f"{BASE_DATOS}/resource/{dataset_id}.json",
            params={"$select": f"distinct {campo}", "$limit": limite},
            headers=_cabeceras(),
        )
        return [f.get(campo) for f in (filas or []) if f.get(campo) not in (None, "")]

    return await cache.obtener_o_calcular(
        ("distintos", dataset_id, campo), _traer, ttl=TTL_METADATOS, en_disco=True
    )


def filtro_en(campo: str, valores) -> str:
    """`campo in ('Atlántico')` con los literales exactos de la fuente."""
    return f"{campo} in ({', '.join(chr(39) + escapa(v) + chr(39) for v in valores)})"


def expr_sin_acentos(campo: str) -> str:
    """Expresión SoQL que pliega los acentos de `campo` EN EL SERVIDOR.

    Es la única forma exacta de comparar contra una columna acentuada cuyo
    dominio no se puede enumerar. Hasta la 0.19 eran siete `replace()` anidados,
    porque se daba por hecho que SoQL no tenía `unaccent()`. Sí la tiene —en los
    134 datasets del registro que responden, medido el 26-dic-2026— y no es solo
    más corta: los siete `replace()` cubrían la tilde aguda, la diéresis y la
    eñe, y se dejaban fuera la tilde grave que alguien teclea por error. En una
    sola semana de enero eran 147 nombres: «ANDRÈS», «GÒMEZ», «PINZÒN».
    """
    return f"unaccent(upper({campo}))"


def filtro_texto_libre(campo: str, termino: str) -> str:
    """Filtro para campos de dominio abierto (nombre de entidad o proveedor).

    Varias palabras se buscan POR SEPARADO y se unen con AND, no como una
    cadena contigua. El `like` contiguo dejaba fuera, sin avisar, a quien
    llevara algo en medio: "Mónica Buendía" no encontraba a "LUZ MONICA
    IGUARAN BUENDIA". Devolvía 7 contratos de otras dos personas, que es peor que
    un cero porque parece una respuesta; ahora salen los 39. Es el mismo fallo
    que `integridad` ya había arreglado para las cuatro columnas del SIRI.

    Repetir el plegado de acentos por término cuesta lo mismo. Medido el
    26-dic-2026 sobre cinco tajadas de un mes, alternando el orden: 0,64 s la
    forma contigua, 0,57 s el AND de dos palabras y 0,66 s el de cuatro. Un solo
    `like` con comodín en medio ('%MONICA%BUENDIA%') encuentra lo mismo, pero
    depende del orden: invertido devuelve cero. Por eso se descartó.

    No puede perder coincidencias: una fila que contiene "A B" contiene "A" y
    contiene "B", así que el resultado es siempre un superconjunto del que
    devolvía antes. Con una sola palabra es idéntico.

    Recorre la tabla: sirve para fuentes pequeñas o ya acotadas. Para un nombre
    en una tabla de millones usa `busca_nombres`, que entra por el índice, y para
    dominios cerrados `filtro_categorico`, que compara por igualdad.
    """
    palabras = [escapa(p) for p in texto.sanea_like(termino).split() if p]
    if not palabras:
        return ""
    expr = expr_sin_acentos(campo)
    trozos = [f"{expr} like '%{p}%'" for p in palabras]
    if len(trozos) == 1:
        return trozos[0]
    # Entre paréntesis para que quien llama lo combine con lo que quiera (un OR,
    # un NOT) sin pensar en la precedencia. Hoy ningún llamador lo necesita.
    return "(" + " AND ".join(trozos) + ")"


class Categorico(NamedTuple):
    """Lo que se sabe tras resolver un término contra una columna categórica."""

    filtro: str | None
    valores: list[str]
    truncado: bool
    degradado: bool = False


async def filtro_categorico(dataset_id: str, campo: str, termino: str) -> Categorico:
    """Resuelve un término contra el dominio enumerable de `campo`.

    Con cero coincidencias devuelve `filtro=None`: el llamador debe decir que el
    término no existe en la fuente en vez de lanzar un filtro que casa nada, que
    es indistinguible de "no hay datos".

    Enumerar el dominio cuesta un `distinct` —6,8 s sobre las 5,9 M filas de
    contratos, cacheado 24 h— y a veces no vuelve: medido el 28-oct-2026, el de
    `tipo_de_contrato` agotó los 90 s del cliente y tumbó la respuesta entera.
    Por eso lleva su propio plazo y degrada a comparación de texto: filtrar algo
    parecido y decirlo es mejor que no responder. `degradado` lo marca, porque
    entonces el filtro puede casar valores vecinos y ya no se puede afirmar que
    un término no existe.
    """
    try:
        dominio = await asyncio.wait_for(
            valores_distintos(dataset_id, campo), TIMEOUT_DOMINIO)
    except (CoDatosError, asyncio.TimeoutError, RuntimeError):
        # Incluye el campo que no admite `distinct` o no existe, y la fuente
        # lenta o caída. En todos los casos degradar es mejor que fallar.
        return Categorico(filtro_texto_libre(campo, termino), [], False, degradado=True)
    casan = texto.coincidencias(termino, dominio)
    if not casan:
        return Categorico(None, [], False)
    truncado = len(casan) > texto.MAX_VALORES_EN
    if truncado:
        casan = casan[: texto.MAX_VALORES_EN]
    return Categorico(filtro_en(campo, casan), casan, truncado)


# Funciones que colapsan filas. Sobre ellas no se puede ordenar por `:id`
# —Socrata responde "Column ':id' is not in group by"— y además no hay nada
# que paginar, así que forzar el orden estable ahí no tendría sentido.
_AGREGADOS = ("count(", "sum(", "avg(", "min(", "max(", "median(",
              "stddev_pop(", "stddev_samp(", "var_pop(", "var_samp(", "distinct")


def es_agregada(seleccionar: str | None) -> bool:
    if not seleccionar:
        return False
    compacto = str(seleccionar).lower().replace(" ", "")
    return any(f in compacto for f in _AGREGADOS)


async def consultar(
    dataset_id: str,
    seleccionar: str | None = None,
    donde: str | None = None,
    agrupar: str | None = None,
    teniendo: str | None = None,
    ordenar: str | None = None,
    limite: int = 20,
    offset: int = 0,
    ttl: int = TTL_DATOS,
    busca: str | None = None,
) -> dict:
    """Ejecuta SoQL. `$order` se fuerza siempre que la consulta sea paginable.

    `busca` entra por el índice de texto de la fuente (`$q`): palabra completa,
    en cualquier columna de la fila, sin distinguir mayúsculas pero SÍ tildes.
    Por eso nunca va sola: acota, y es `donde` quien dice en qué columna.

    Antes solo se forzaba cuando `offset` era distinto de cero, y eso rompía
    justo lo que pretendía arreglar: la página 1 salía con el orden natural de
    la fuente y la página 2 con `:id`, dos órdenes distintos, de modo que al
    paginar se perdían y duplicaban filas igual. Si la primera página no tiene
    orden estable, la segunda no puede tenerlo.
    """
    if agrupar is None and not ordenar and not es_agregada(seleccionar):
        ordenar = ":id"  # sin orden estable se pierden o duplican filas
    params = {
        "$select": seleccionar,
        "$q": busca,
        "$where": donde,
        "$group": agrupar,
        "$having": teniendo,
        "$order": ordenar,
        "$limit": limite,
        "$offset": offset or None,
    }
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = f"{BASE_DATOS}/resource/{dataset_id}.json"

    filas = await cache.obtener_o_calcular(
        ("soda", dataset_id, sorted(params.items())),
        lambda: _http.get_json(url, params=params, headers=_cabeceras()),
        ttl=ttl,
    )
    return {"filas": filas or [], "consulta": url_reproducible(url, params),
            "orden": ordenar}


async def contar(dataset_id: str, donde: str | None = None,
                 busca: str | None = None) -> int:
    """Contar sin traer filas. La diferencia entre 200 tokens y 10 MB."""
    r = await consultar(dataset_id, seleccionar="count(*) as total", donde=donde,
                        busca=busca, limite=1)
    filas = r["filas"]
    return int(filas[0]["total"]) if filas and "total" in filas[0] else 0


# ----------------------------------------------------- nombres por el índice --
# Nombres distintos que se piden de una vez. «RODRIGUEZ» a secas son 38.620 en
# los contratos de SECOP II (3,2 MB, 12 s), así que hasta el caso extremo cabe y
# el total casi nunca es parcial.
TOPE_NOMBRES = 50_000

# La fuente corta con HTTP 414. Medido el 26-dic-2026: una URL de 13.326
# caracteres pasa y una de 16.647 no.
MAX_LISTA = 12_000


class Seleccion(NamedTuple):
    """Los argumentos con que se piden las filas de unos nombres."""

    donde: str
    busca: str | None
    # False si el filtro deja entrar también nombres que solo contienen el
    # término dentro de otra palabra: hay que decirlo.
    exacta: bool


@dataclass(frozen=True)
class Nombres:
    """Los nombres de la fuente que responden a un término, con sus filas.

    Buscar primero los NOMBRES y no las filas es lo que hace posible lo demás:
    el total sale de sumar, la página se pide por igualdad, y a quien pregunta
    se le puede decir a quién corresponde la cifra antes de que la cite.
    """

    campos: tuple[str, ...]              # las columnas en que se buscó
    grupos: dict[tuple, dict]            # valores de las columnas -> fila agrupada
    por_forma: dict[str | None, list[tuple]]   # sus claves, en el orden de la fuente
    descartados: tuple[frozenset, ...]   # por columna: la fuente los trajo y no son
    resto: str | None                    # los demás filtros de quien pregunta
    amplio: str                          # `resto` y las palabras, sin listar nombres
    por_palabra: bool                    # False: alguna es solo el comienzo de otra
    lleno: bool                          # la fuente llenó el cupo: hay más nombres
    consultas: tuple[str, ...]
    # Y si no hay ninguno, lo que ayuda a entender el cero:
    distintiva: str | None = None        # la palabra menos frecuente de las pedidas
    parecidos: tuple[dict, ...] = ()     # los nombres que al menos llevan esa
    hay_mas_parecidos: bool = False      # la fuente llenó el cupo de `parecidos`
    comprobado: bool = True              # False: quizá sea el comienzo de otra

    @property
    def total(self) -> int:
        """Filas que suman estos nombres. Exacto salvo que `lleno`."""
        return sum(g["n"] for g in self.grupos.values())

    def frecuencias(self, campo: str) -> list[tuple[str, int]]:
        """Cada nombre de `campo` con sus filas, de más a menos.

        Junta las escrituras que solo cambian en tildes, mayúsculas o signos y
        enseña la más usada: contarlas aparte haría de una persona tres.
        """
        i, cuenta, muestra = self.campos.index(campo), Counter(), {}
        for clave, g in sorted(self.grupos.items(), key=lambda kv: -kv[1]["n"]):
            plegado = " ".join(texto.trocea(clave[i]))
            cuenta[plegado] += g["n"]
            muestra.setdefault(plegado, clave[i])
        return [(muestra[k], n) for k, n in cuenta.most_common()]

    def seleccion(self, primeros: int | None = None) -> Seleccion:
        """El filtro que trae las filas de estos nombres.

        Con `primeros=k` basta con los k primeros nombres de cada forma: si la
        fuente los devolvió ordenados por el mayor valor de cada uno, las k filas
        de más valor solo pueden ser suyas. Así la página de un término con miles
        de nombres sale con una lista corta, y es exacta.
        """
        claves = self.grupos if primeros is None else dict.fromkeys(
            c for lista in self.por_forma.values() for c in lista[:primeros])
        lista = self._une(filtro_en(campo, dict.fromkeys(c[i] for c in claves))
                          for i, campo in enumerate(self.campos))
        if len(urllib.parse.quote_plus(lista)) <= MAX_LISTA:
            return Seleccion(lista, None, True)
        # No cabe. Si todos los nombres salieron de la misma forma, el índice y
        # las mismas palabras los vuelven a encontrar sin listarlos.
        vivas = list(self.por_forma)     # None si se recorrió la tabla
        fuera = " AND ".join(
            f"{campo} not in ({', '.join(chr(39) + escapa(v) + chr(39) for v in malos)})"
            for campo, malos in zip(self.campos, self.descartados) if malos)
        amplio = " AND ".join(p for p in (self.amplio, fuera) if p)
        if len(vivas) == 1 and len(urllib.parse.quote_plus(amplio)) <= MAX_LISTA:
            return Seleccion(amplio, vivas[0], not self.lleno)
        return Seleccion(self.amplio, None, False)

    def _une(self, partes) -> str:
        return " AND ".join(p for p in (self.resto, *partes) if p)


async def busca_nombres(
    dataset_id: str,
    terminos: dict[str, str],
    donde: str | None = None,
    ademas: tuple[str, ...] = (),
    medida: str | None = None,
    ordenar: str = "n DESC",
) -> Nombres:
    """Resuelve términos contra los nombres que hay de verdad en la fuente.

    `terminos` es `{columna: lo que escribió el usuario}`. Un nombre casa si
    lleva todas las palabras, completas, en cualquier orden y sin distinguir
    tildes: «Mónica Buendía» encuentra a LUZ MONICA IGUARAN BUENDIA y «Ana» no
    encuentra a ADRIANA.

    La fuente no puede hacer eso sola —su índice distingue tildes y no dice en
    qué columna encontró la palabra—, así que se le pregunta por cada forma
    posible de UNA palabra y lo demás se comprueba aquí. Contrastado con los
    14.009 contratos firmados el 21 de enero de 2026, traídos sin filtrar: en
    trece búsquedas sobre sus 13.901 proveedores y 1.221 entidades no faltó ni
    sobró ningún nombre.

    Si ninguno las lleva todas completas se acepta que alguna sea el comienzo de
    otra (`por_palabra=False`). Y si tampoco, el cero es firme: se devuelve
    vacío, con los nombres que llevan al menos la palabra más distintiva. Antes
    se recorría la tabla buscando el fragmento, y «alcaldía de Medellín» —que en
    SECOP no existe con ese nombre— tardaba más de un minuto en no decir nada.

    Lo que nunca se devuelve es una respuesta a medias que parezca entera: si
    falla una sola de las formas, se recorre la tabla o se lanza el error.
    """
    pedidas = {campo: texto.palabras(t) for campo, t in terminos.items()}
    for campo, palabras in pedidas.items():
        if not palabras:
            raise ErrorValidacion(
                f"«{terminos[campo]}» no tiene ninguna letra ni número que buscar.",
                "Escribe al menos una palabra del nombre.")
    amplio = " AND ".join(p for p in (donde, *(
        f"{expr_sin_acentos(campo)} like '{texto.patron_like(palabra)}'"
        for campo, palabras in pedidas.items() for palabra in palabras)) if p)
    columnas = (*terminos, *ademas)

    async def _agrupa(forma: str | None, filtro: str = amplio,
                      limite: int | None = None) -> dict:
        return await consultar(
            dataset_id, donde=filtro, busca=forma, agrupar=", ".join(columnas),
            seleccionar=", ".join(c for c in (*columnas, "count(*) as n", medida) if c),
            ordenar=ordenar, limite=limite or TOPE_NOMBRES)

    async def _por_indice(palabra: str, plazo: float, **que) -> dict | None:
        """Lo que responde el índice a cada forma de la palabra; None si falla UNA.

        Lo que trajeran las demás sería una respuesta a medias.
        """
        formas = texto.variantes(palabra)
        tareas = [asyncio.ensure_future(_agrupa(f, **que)) for f in formas]
        try:
            return dict(zip(formas, await asyncio.wait_for(asyncio.gather(*tareas), plazo)))
        except (CoDatosError, asyncio.TimeoutError, RuntimeError):
            return None
        finally:
            for t in tareas:
                t.cancel()

    def _reune(respuestas: dict, enteras=None) -> Nombres:
        grupos, duena = {}, {}
        malos = [set() for _ in terminos]
        for forma, r in respuestas.items():
            for fila in r["filas"]:
                clave = tuple(fila.get(c) for c in columnas)
                fallan = [i for i, (c, p) in enumerate(pedidas.items())
                          if not texto.lleva_todas(fila.get(c), p, enteras)]
                for i in fallan:
                    malos[i].add(clave[i])
                if fallan:
                    continue
                # Un nombre puede salir por dos formas —él con tilde y la
                # descripción del contrato sin ella—, así que NO se suman: la
                # forma que está en el nombre trae todas sus filas, y es la que
                # da el número mayor.
                n = int(float(fila.get("n") or 0))
                if clave not in grupos or n > grupos[clave]["n"]:
                    grupos[clave], duena[clave] = {**fila, "n": n}, forma
        por_forma = {}
        for forma, r in respuestas.items():
            claves = (tuple(fila.get(c) for c in columnas) for fila in r["filas"])
            suyas = [c for c in claves if duena.get(c, "") == forma]
            if suyas:
                por_forma[forma] = suyas
        # Sin nombres se enseña la consulta de la primera forma: un cero también
        # tiene que poder comprobarse.
        return Nombres(
            campos=tuple(terminos), grupos=grupos, por_forma=por_forma,
            descartados=tuple(frozenset(m - {None}) for m in malos), resto=donde,
            amplio=amplio, por_palabra=enteras is None,
            lleno=any(len(r["filas"]) >= TOPE_NOMBRES for r in respuestas.values()),
            consultas=tuple(respuestas[f]["consulta"]
                            for f in (por_forma or list(respuestas)[:1])))

    async def _parecidos(campo: str, palabra: str) -> dict | None:
        """Los nombres que llevan al menos `palabra`, primero los más cercanos."""
        filtro = " AND ".join(p for p in (
            donde, f"{expr_sin_acentos(campo)} like '{texto.patron_like(palabra)}'") if p)
        cupo = 1000
        respuestas = await _por_indice(palabra, PLAZO_CORTESIA, filtro=filtro, limite=cupo)
        if respuestas is None:
            return None
        filas = {}
        for r in respuestas.values():
            for fila in r["filas"]:
                clave, n = tuple(fila.get(c) for c in columnas), int(float(fila.get("n") or 0))
                if (texto.lleva_todas(fila.get(campo), [palabra])
                        and n > filas.get(clave, {"n": 0})["n"]):
                    filas[clave] = {**fila, "n": n}
        return {
            "parecidos": tuple(sorted(filas.values(), key=lambda f: (
                -len(set(pedidas[campo]) & set(texto.trocea(f.get(campo)))), -f["n"]))),
            "hay_mas_parecidos": any(len(r["filas"]) >= cupo for r in respuestas.values()),
        }

    entrada = texto.pivote([p for palabras in pedidas.values() for p in palabras])
    respuestas = await _por_indice(entrada, TIMEOUT_INDICE) if entrada else None
    if respuestas is None:
        # No hay por dónde entrar, o el índice falló: queda recorrer la tabla.
        try:
            r = await asyncio.wait_for(_agrupa(None), TIMEOUT_TEXTO)
        except (asyncio.TimeoutError, ErrorTimeout):
            que = " y ".join(f"«{t}»" for t in terminos.values())
            raise ErrorTimeout(
                f"La búsqueda de {que} no terminó a tiempo: no se puede afirmar que "
                "no exista.",
                "Añade otra palabra del nombre, un rango de fechas o el NIT.") from None
        completas = _reune({None: r})
        return completas if completas.grupos else _reune({None: r}, enteras=())

    # Entera solo la palabra por la que se entró: de esos nombres el índice ha
    # traído todas las filas, y de los demás no se sabe.
    for enteras in (None, (entrada,)):
        hallados = _reune(respuestas, enteras)
        if hallados.grupos:
            return hallados

    vacio = replace(_reune(respuestas), distintiva=entrada)
    if len(terminos) > 1:
        return vacio
    (campo, palabras), = pedidas.items()
    if len(palabras) > 1:
        cerca = await _parecidos(campo, entrada)
        if cerca is None or cerca["parecidos"]:
            return replace(vacio, comprobado=False, **(cerca or {}))
    try:
        r = await asyncio.wait_for(_agrupa(None), PLAZO_CORTESIA)
    except (CoDatosError, asyncio.TimeoutError, RuntimeError):
        return replace(vacio, comprobado=False)
    hallados = _reune({None: r}, enteras=())
    return hallados if hallados.grupos else vacio


def por_comas(expresion: str | None) -> list[str]:
    """Parte una lista de SoQL por sus comas, sin romper las de una función.

    `substring(cod_programatico_mga, 1, 2) as sector` es UNA columna. Partir por
    todas las comas la convertía en tres trozos que la fuente rechazaba.
    """
    partes, abiertos, trozo = [], 0, ""
    for c in str(expresion or ""):
        abiertos += (c == "(") - (c == ")")
        if c == "," and abiertos <= 0:
            partes.append(trozo)
            trozo = ""
        else:
            trozo += c
    return [p.strip() for p in (*partes, trozo) if p.strip()]


# ------------------------------------------------------- consulta anidada --
def arma_soql(
    seleccionar: str,
    donde: str | None = None,
    agrupar: str | None = None,
    teniendo: str | None = None,
    ordenar: str | None = None,
    limite: int | None = None,
    offset: int = 0,
    luego: str | None = None,
    busca: str | None = None,
) -> str:
    """Compone SoQL como texto, que es lo único que admite el operador `|>`.

    Los parámetros sueltos (`$select`, `$group`, `$having`) describen UNA
    consulta; encadenar etapas exige `$query`.
    """
    partes = [f"SELECT {seleccionar}"]
    if donde:
        partes.append(f"WHERE {donde}")
    if agrupar:
        partes.append(f"GROUP BY {agrupar}")
    if teniendo:
        partes.append(f"HAVING {teniendo}")
    if busca:
        # Aquí y no antes: delante del WHERE o del GROUP BY, la fuente da 400.
        partes.append(f"SEARCH '{escapa(busca)}'")
    if luego:
        # La etapa siguiente ve como tabla el resultado de la anterior: sus
        # columnas son los ALIAS de la etapa previa, no los campos del dataset.
        partes.append(f"|> SELECT {luego}")
    if ordenar:
        partes.append(f"ORDER BY {ordenar}")
    if limite is not None:
        partes.append(f"LIMIT {limite}")
    if offset:
        partes.append(f"OFFSET {offset}")
    return " ".join(partes)


async def consultar_soql(dataset_id: str, consulta: str, ttl: int = TTL_DATOS) -> dict:
    """Ejecuta SoQL completo por `$query`. Vía única para subconsultas anidadas."""
    params = {"$query": consulta}
    url = f"{BASE_DATOS}/resource/{dataset_id}.json"
    filas = await cache.obtener_o_calcular(
        ("soql", dataset_id, consulta),
        lambda: _http.get_json(url, params=params, headers=_cabeceras()),
        ttl=ttl,
    )
    return {"filas": filas or [], "consulta": url_reproducible(url, params)}


async def contar_grupos(
    dataset_id: str,
    seleccionar: str,
    agrupar: str,
    donde: str | None = None,
    teniendo: str | None = None,
    busca: str | None = None,
) -> int | None:
    """Cuenta GRUPOS, no filas.

    `count(*)` sobre una consulta agrupada devuelve el tamaño de cada grupo, no
    cuántos grupos hay: para saberlo hay que agregar sobre el resultado, y eso
    solo se puede anidando.

    Devuelve None ante CUALQUIER fallo. El conteo es un extra sobre una
    respuesta que ya tiene sus datos: dejar que un timeout suyo tumbe esa
    respuesta cambia «un total equivocado» por «ninguna respuesta», que es peor.
    Por eso también lleva su propio plazo: sin él, una fuente lenta convierte un
    número de cortesía en el 80 % de la latencia.
    """
    consulta = arma_soql(seleccionar, donde=donde, agrupar=agrupar,
                         teniendo=teniendo, luego="count(*) AS grupos", busca=busca)
    try:
        r = await asyncio.wait_for(consultar_soql(dataset_id, consulta), TIMEOUT_CONTEO)
        filas = r["filas"]
    except (CoDatosError, asyncio.TimeoutError, RuntimeError):
        return None
    if not filas or "grupos" not in filas[0]:
        return None
    try:
        return int(filas[0]["grupos"])
    except (TypeError, ValueError):
        return None


async def cerrar() -> None:
    await _http.cerrar()
