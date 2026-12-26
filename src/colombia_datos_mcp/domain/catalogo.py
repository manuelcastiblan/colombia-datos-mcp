"""Herramientas de catálogo nacional sobre datos.gov.co."""

from __future__ import annotations

import asyncio

from . import agregacion
from ..adapters import socrata
from ..core import format as fmt
from ..core.budget import Detalle
from ..core.envelope import Fuente, Sobre, Total
from ..core.errors import ErrorNoEncontrado, ErrorValidacion
from ..core import privacidad
from ..registry import datasets as reg

AVISO_SIN_TOKEN = (
    "Sin SOCRATA_APP_TOKEN configurado: sujeto a throttling por IP. "
    "El servidor funciona igual, pero con token es más estable. "
    "Se registra gratis en https://www.datos.gov.co/profile/edit/developer_settings "
    "y se pasa en el `env` del cliente MCP."
)


# El RUES es el único dataset personal donde una fila puede ser de una
# sociedad: ahí la máscara se decide fila por fila.
def _ES_RUES(dataset_id) -> bool:
    return str(dataset_id) == "c82u-588k"


def _fuente_de(esq: dict | None, dataset_id: str) -> Fuente:
    if not esq:
        return Fuente(id=dataset_id)
    return Fuente(
        id=esq.get("id") or dataset_id,
        nombre=esq.get("nombre") or "",
        actualizado=fmt.fecha(esq.get("actualizado")),
        licencia=esq.get("licencia"),
        atribucion=esq.get("atribucion"),
    )


async def buscar_datasets(consulta=None, categoria=None, entidad=None, limite=20, offset=0):
    """Busca en el catálogo. Por defecto solo datasets oficiales."""
    literales = reg.literales_atribucion(entidad) if entidad else (None,)
    atribucion = literales[0]

    # Una entidad puede publicar bajo varias cadenas de atribución —el DANE usa
    # tres—. El facet solo acepta un literal por petición, así que se piden
    # todas y se unen. Son disjuntas por definición: una fila trae una sola
    # atribución, de modo que los totales se suman sin contar dos veces.
    partes = await asyncio.gather(*[
        socrata.buscar_datasets(
            consulta=consulta, categoria=categoria, atribucion=lit,
            # con varias cadenas la página se recorta después de unir
            limite=min(limite + offset, 100) if len(literales) > 1 else limite,
            offset=0 if len(literales) > 1 else offset,
        )
        for lit in literales
    ])
    r = partes[0]
    crudo = r["datos"]
    if len(literales) > 1:
        resultados, vistos, total = [], set(), 0
        for parte in partes:
            d = parte["datos"]
            if d.get("resultSetSize") is not None:
                total += d["resultSetSize"]
            for item in d.get("results") or []:
                ident = (item.get("resource") or {}).get("id")
                if ident in vistos:
                    continue
                vistos.add(ident)
                resultados.append(item)
        crudo = dict(crudo, resultSetSize=total)
        resultados = resultados[offset:offset + limite]
    else:
        resultados = crudo.get("results") or []

    filas = []
    for item in resultados:
        rec = item.get("resource", {})
        clasif = item.get("classification", {}) or {}
        filas.append({
            "id": rec.get("id"),
            "nombre": fmt.recorta(rec.get("name"), 70),
            "entidad": fmt.recorta(rec.get("attribution"), 45),
            "categoría": clasif.get("domain_category") or "-",
            "actualizado": fmt.fecha(rec.get("updatedAt")),
            "vistas": fmt.numero((rec.get("page_views") or {}).get("page_views_total")),
        })

    sobre = Sobre(
        datos=filas,
        # La Discovery API devuelve el total del catalogo: lo conto ella.
        total=Total.contado(crudo["resultSetSize"]) if crudo.get("resultSetSize") is not None else None,
        offset=offset,
        # con varias atribuciones no hay un ranking global: cada petición trae
        # el suyo y se concatenan. Decir «relevancia» a secas sería prometer un
        # orden que nadie calculó.
        orden="relevancia" if len(literales) == 1
              else "relevancia dentro de cada atribución",
        consulta=" · ".join(p["consulta"] for p in partes),
    )
    if entidad and len(literales) > 1:
        sobre.advertir(
            f"«{entidad}» publica bajo {len(literales)} cadenas de atribución "
            "distintas y se consultaron todas: "
            + ", ".join(f"«{l}»" for l in literales)
            + ". Pedir una sola deja fuera el resto."
        )
    elif entidad and atribucion != entidad:
        sobre.advertir(
            f"Se usó la cadena de atribución exacta «{atribucion}». "
            "El facet de Socrata solo funciona con el literal completo."
        )
    if not filas:
        sobre.advertir(
            "Cero resultados. Ojo: no es lo mismo que un fallo de la fuente. "
            "Prueba con menos palabras o sin filtro de entidad."
        )
    if socrata.sin_token():
        sobre.advertir(AVISO_SIN_TOKEN)
    return sobre.render(lambda f: fmt.tabla_markdown(f))


async def describir_dataset(dataset_id: str):
    """Esquema en vivo: campo técnico + nombre legible + tipo + descripción."""
    esq = await socrata.esquema(dataset_id)
    if not esq:
        raise ErrorNoEncontrado(
            f"No se encontró el dataset {dataset_id} en el catálogo.",
            "Los IDs de Socrata rotan. Búscalo por nombre con co_datos_buscar_datasets.",
        )

    filas = [
        {
            "campo": c["campo"],
            "nombre": fmt.recorta(c["nombre"], 45),
            "tipo": c["tipo"],
            "descripción": fmt.recorta(c["descripcion"], 70),
        }
        for c in esq["columnas"]
    ]
    sobre = Sobre(
        datos=filas,
        # Son TODAS las columnas del esquema, no una pagina de ellas.
        total=Total.completo(len(filas)),
        detalle=Detalle.COMPLETO,
        orden="posición",
        fuente=_fuente_de(esq, dataset_id),
    )
    datos, metadatos = fmt.fecha(esq.get("actualizado")), fmt.fecha(esq.get("metadatos_actualizados"))
    if datos != "-" and metadatos != "-" and metadatos > datos:
        sobre.advertir(
            f"La ficha del catálogo se tocó el {metadatos}, pero los DATOS no cambian "
            f"desde el {datos}. El portal publica como «actualizado» el máximo de las "
            "dos fechas: aquí se usa la de los datos. Comprueba hasta qué periodo "
            "llegan antes de darlos por vigentes."
        )
    if esq.get("es_vista_derivada") or esq.get("provenance") == "community":
        sobre.advertir(
            "Este asset es una VISTA DERIVADA o comunitaria, no la fuente oficial. "
            "Busca el dataset original antes de citar cifras."
        )
    conocido = reg.por_id(dataset_id)
    if conocido:
        sobre.advertir(f"Unidad de análisis: {conocido.unidad}.")
        for n in conocido.notas:
            sobre.advertir(n)
    return sobre.render(lambda f: fmt.tabla_markdown(f))


async def consultar(dataset_id, seleccionar=None, donde=None, ordenar=None,
                    limite=20, offset=0, detalle="resumen", formato="tabla",
                    finalidad=None):
    """SoQL con allow-list de columnas derivada del esquema vivo.

    Esta es la vía genérica, y por eso pasa por el motor de privacidad igual
    que las herramientas especializadas: la política está anclada al dataset,
    no a la herramienta, porque si no bastaba con venir por aquí.
    """
    nivel = Detalle(detalle)
    esq = await socrata.esquema(dataset_id)
    fuente = _fuente_de(esq, dataset_id)

    await socrata.valida_campos(dataset_id, _campos_citados(seleccionar, donde, ordenar))

    # Un conteo no devuelve filas, así que el microdato solo se bloquea cuando
    # la respuesta llevaría personas dentro.
    if nivel is not Detalle.CONTEO:
        privacidad.exige_agregado(dataset_id, que="Una consulta de filas")

    if nivel is Detalle.CONTEO:
        # Contar las filas de UNA persona es preguntar por ella.
        nombrada = privacidad.exige_para_agregar(dataset_id, finalidad, filtros=(donde,))
        total = await socrata.contar(dataset_id, donde=donde)
        sobre = Sobre(datos=[], total=Total.contado(total), detalle=nivel, fuente=fuente,
                      consulta=privacidad.redacta_consulta(
                          socrata.url_reproducible(
                              f"{socrata.BASE_DATOS}/resource/{dataset_id}.json",
                              {"$select": "count(*)", "$where": donde}),
                          *(privacidad.documentos_de_personas(donde) if nombrada else ())))
        if nombrada:
            privacidad.avisa(sobre, finalidad=nombrada)
        return sobre.render(lambda _f: f"**{fmt.numero(total)}** filas coinciden con el filtro.")

    pedido = int(limite)
    limite = min(pedido, 200 if nivel is Detalle.RESUMEN else 20)
    # El conteo y la página iban encadenados sin motivo: dos viajes en serie a
    # la misma fuente, y en un dataset de millones de filas el `count(*)` no es
    # gratis. Ahora la latencia es la del más lento, no la suma de los dos.
    total, r = await asyncio.gather(
        socrata.contar(dataset_id, donde=donde),
        socrata.consultar(dataset_id, seleccionar=seleccionar, donde=donde,
                          ordenar=ordenar, limite=limite, offset=offset),
    )
    filas = r["filas"]
    # Se decide con las filas crudas: la proyección del resumen puede quitar
    # justo la columna que dice si la fila es de una sociedad o de una persona.
    personas = privacidad.hay_personas(dataset_id, filas)
    if personas:
        finalidad = privacidad.exige_finalidad(
            finalidad,
            que=f"Traer filas de {dataset_id}",
            alternativa="co_datos_agregar sobre este mismo dataset, que "
                        "responde por grupos sin identificar a nadie",
        )
    aviso_resumen = None
    if nivel is Detalle.RESUMEN:
        conocido = reg.por_id(dataset_id)
        columnas = list(conocido.campos_resumen) if conocido and conocido.campos_resumen else None
        if personas and columnas and _ES_RUES(dataset_id):
            columnas = list(dict.fromkeys(columnas + ["categoria_matricula"]))
        # Sin campos curados y sin `seleccionar`, el resumen no resumía nada.
        # Quien pasa `seleccionar` ya eligió: ahí no se toca.
        if columnas is None and not seleccionar:
            columnas, aviso_resumen = _resumen_heuristico(filas)
        filas = _proyecta(filas, columnas)

    consulta, nombrados = r["consulta"], []
    if personas:
        filas = privacidad.redacta_filas(
            filas,
            es_juridica=privacidad.juridica_en_rues if _ES_RUES(dataset_id) else None,
            columnas=privacidad.salidas_con_documento(socrata.por_comas(seleccionar)))
        nombrados = privacidad.documentos_de_personas(donde)
        consulta = privacidad.redacta_consulta(consulta, *nombrados)

    sobre = Sobre(datos=filas, total=Total.contado(total), offset=offset,
                  orden=r.get("orden") or ordenar, detalle=nivel,
                  consulta=consulta, fuente=fuente)
    if personas:
        privacidad.avisa(sobre, finalidad=finalidad)
    if nombrados:
        sobre.advertir(privacidad.AVISO_CONSULTA_REDACTADA)
    if aviso_resumen:
        sobre.advertir(aviso_resumen)
    if limite < pedido:
        # El tope se aplicaba en silencio: pedir 40 filas con detalle="completo"
        # devolvía 20 y el sobre decía `truncado: false`, que es exactamente lo
        # contrario de lo que había pasado.
        sobre.advertir(
            f"Pediste {pedido} filas y el tope con detalle='{nivel.value}' es {limite}: "
            f"se devolvieron {limite}. Pagina con offset={offset + limite} o usa "
            "detalle='resumen', cuyo tope es 200."
        )
    if socrata.sin_token():
        sobre.advertir(AVISO_SIN_TOKEN)
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=formato)


async def agregar(dataset_id, agrupar_por, metricas="count(*) as total",
                  donde=None, teniendo=None, luego=None, ordenar=None,
                  limite=20, offset=0, formato="tabla", grafica=True,
                  finalidad=None):
    """Agregación del lado del servidor: 20 grupos en vez de 10.000 filas.

    `agrupar_por` admite expresiones además de columnas —`date_trunc_ym(fecha)`,
    `upper(nombre_entidad)`—; declara el nombre con `as` si quieres elegirlo.

    `ordenar` manda sobre el orden por defecto, que es la métrica descendente.
    Una serie agrupada por mes salía ordenada por el conteo, es decir
    descolocada, y no había forma de pedirla cronológica: `ordenar="mes"`.

    `offset` pagina los grupos. Sin él, una agregación con más grupos que
    `limite` no tenía continuación posible: había que irse a la API a mano.

    `luego` encadena una segunda etapa sobre el resultado de la primera
    (operador `|>` de SoQL). Es la única forma de agregar SOBRE los grupos:
    «cuántas personas tienen más de un contrato» no es un `count(*)` con
    `having` —eso cuenta contratos por persona—, sino un `count(*)` sobre la
    tabla que ese `having` deja.
    """
    if not agrupar_por:
        raise ErrorValidacion(
            "agrupar_por es obligatorio.",
            "Para contar sin agrupar usa co_datos_consultar con detalle='conteo'.",
        )
    seleccion_grupos, grupos, claves = grupos_soql(agrupar_por)
    await socrata.valida_campos(dataset_id, _campos_citados(agrupar_por, metricas))

    # «Agregar nunca pide permiso» vale porque agregar es preguntar por
    # poblaciones. Agrupar por el documento o por el nombre no lo es: devuelve una
    # fila por persona, con su conteo al lado. La regla se mantiene; lo que se
    # corrige es dar por agregada una consulta que identifica.
    seleccion = socrata.por_comas(f"{seleccion_grupos}, {metricas}")
    finalidad = privacidad.exige_para_agregar(
        dataset_id, finalidad, seleccion=seleccion, luego=luego, filtros=(donde, teniendo))
    por_persona = finalidad is not None

    esq = await socrata.esquema(dataset_id)
    seleccionar = f"{seleccion_grupos}, {metricas}"
    if luego:
        # La segunda etapa solo ve los alias de la primera, así que ordenar por
        # la métrica interna sería un 400 seguro.
        alias_final = _alias_metrica(luego)
        orden = ordenar or (f"{alias_final} DESC" if alias_final else None)
        consulta = socrata.arma_soql(seleccionar, donde=donde, agrupar=grupos,
                                     teniendo=teniendo, luego=luego, ordenar=orden,
                                     limite=limite, offset=offset)
        r = await socrata.consultar_soql(dataset_id, consulta)
    else:
        # Dos grupos empatados en la métrica pueden salir en cualquier orden, y
        # entonces paginar repite unos y se salta otros. El desempate por las
        # claves de grupo es lo que hace que la página 2 continúe la página 1.
        # Un `ordenar` explícito manda: puede citar un alias —`mes ASC`— y por
        # eso tampoco se valida contra el esquema, donde el alias no existe.
        orden = ordenar or _orden_de_metrica(metricas, grupos)
        if not ordenar and orden.lower() != grupos.lower():
            orden = f"{orden}, {grupos}"
        r = await socrata.consultar(
            dataset_id, seleccionar=seleccionar, donde=donde, agrupar=grupos,
            teniendo=teniendo, ordenar=orden, limite=limite, offset=offset,
        )
    filas = [{k: _formatea_valor(k, v, es_metrica=k.lower() not in claves)
              for k, v in f.items()} for f in r["filas"]]
    # La gráfica se calcula sobre los valores CRUDOS: los ya formateados llevan
    # separadores de miles y símbolo de moneda.
    alias = _alias_metrica(luego or metricas)
    if grafica and formato == "tabla" and alias:
        dibujos = fmt.barras([f.get(alias) for f in r["filas"]])
        for fila, dibujo in zip(filas, dibujos):
            fila["gráfica"] = dibujo

    consulta = r["consulta"]
    if por_persona:
        filas = privacidad.redacta_filas(
            filas, columnas=privacidad.salidas_con_documento(
                seleccion, socrata.por_comas(luego)))
        consulta = privacidad.redacta_consulta(
            consulta, *privacidad.documentos_de_personas(donde))

    sobre = Sobre(datos=filas, orden=orden, offset=offset, consulta=consulta,
                  fuente=_fuente_de(esq, dataset_id))
    if por_persona:
        privacidad.avisa(sobre, finalidad=finalidad)
        sobre.advertir(
            "Agrupar por documento o por nombre devuelve una fila por persona, así "
            "que los números van enmascarados. Para el NIT completo de una "
            "sociedad, co_empresas_buscar: ese sí es un dato mercantil público."
        )
        if privacidad.documentos_de_personas(donde):
            sobre.advertir(privacidad.AVISO_CONSULTA_REDACTADA)
    # `contable=not luego`: contar las filas de una 2.ª etapa exigiría una 3.ª.
    await agregacion.anota_total(sobre, r["filas"], limite, dataset_id=dataset_id,
                                 seleccionar=seleccionar, agrupar=grupos,
                                 donde=donde, teniendo=teniendo, contable=not luego,
                                 offset=offset)
    if not donde:
        sobre.advertir(
            "Agregación sin filtro: hace full scan y en datasets grandes puede agotar "
            "el tiempo. Si falla, añade un filtro de fecha o territorio."
        )
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=formato)


# ------------------------------------------------------------- auxiliares --
# Palabras que aparecen SUELTAS en SoQL. No incluye funciones: una función va
# siempre seguida de `(`, y eso se detecta en vez de enumerarse.
_PALABRAS_SOQL = {
    "and", "or", "not", "is", "null", "between", "like", "in", "as", "asc", "desc",
    "true", "false", "distinct", "case", "when", "then", "else", "end", "by",
    "select", "where", "group", "having", "order", "limit", "offset",
}


def _campos_citados(*expresiones):
    """Identificadores que tienen que existir en el esquema.

    Antes se contrastaban contra una lista cableada de ~60 nombres de función y
    todo lo que faltara se tomaba por columna, así que el validador **fallaba
    cerrado** sobre SoQL perfectamente válido: `char_length(x)` se rechazaba
    porque la función no estaba en la lista, y `x as entidad` porque el alias
    tampoco. Cada rechazo falso costaba además ~900 tokens listando el esquema.

    Las dos reglas de verdad no necesitan vocabulario:

    * un identificador seguido de `(` es una **función**;
    * un identificador precedido de `as` es un **alias** que se está declarando.

    Ninguno de los dos es una columna, y toda función y todo alias los cumplen,
    presentes y futuros. Lo que queda por enumerar son solo las palabras sueltas
    del lenguaje, que sí son un conjunto cerrado.
    """
    import re
    encontrados = set()
    for e in expresiones:
        if not e:
            continue
        sin_literales = re.sub(r"'[^']*'", " ", str(e))
        previo = ""
        for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*(\()?", sin_literales):
            token, es_funcion = m.group(1), bool(m.group(2))
            bajo = token.lower()
            if not (es_funcion or bajo in _PALABRAS_SOQL or previo == "as"):
                encontrados.add(token)
            previo = bajo
    return encontrados


# Columnas que no informan en un resumen: contacto, datos personales de quien
# figura como representante, y blobs. No se borran del dataset —`detalle`
# "completo" o un `seleccionar` explícito las traen—, solo dejan de colarse en
# la conversación cuando nadie las pidió.
_RUIDO_RESUMEN = ("direccion", "fax", "email", "correo", "telefono", "tel_", "celular",
                  "pagina_web", "sitio_web", "representante", "cargo", "contacto",
                  "observacion", "geometry", "the_geom")
_UTILES_RESUMEN = ("nombre", "codigo", "cod_", "fecha", "anio", "año", "mes", "valor",
                   "total", "cantidad", "numero", "nit", "documento", "departamento",
                   "municipio", "estado", "tipo", "orden", "sector", "clasificacion")


def _resumen_heuristico(filas, tope: int = 10):
    """Columnas presentables cuando el dataset no está en el registro.

    `detalle="resumen"` prometía un resumen y devolvía el dataset entero: sin
    campos curados `columnas` quedaba en None, y el nivel solo cambiaba el tope
    de filas. Dos filas del Universo de entidades del DAFP llegaban con 24
    columnas —un blob JSON de dirección, fax, correo, teléfono y el nombre del
    representante legal—: ~1.200 tokens, y datos personales de alguien concreto
    que nadie había pedido.

    Devuelve `(columnas, aviso)`, o `(None, None)` si no hay nada que recortar.
    """
    if not filas:
        return None, None
    todas = fmt.columnas_union(filas)

    def informa(c):
        return any(str(f.get(c, "") or "").strip() for f in filas)

    def es_blob(c):
        return any(str(f.get(c, "") or "").strip().startswith(("{", "[")) for f in filas)

    limpias = [c for c in todas
               if informa(c) and not es_blob(c)
               and not any(p in c.lower() for p in _RUIDO_RESUMEN)]
    utiles = [c for c in limpias if any(p in c.lower() for p in _UTILES_RESUMEN)]
    elegidas = utiles[:tope]
    if len(elegidas) < tope:
        elegidas += [c for c in limpias if c not in elegidas][:tope - len(elegidas)]
    elegidas = [c for c in todas if c in set(elegidas)]     # se respeta el orden de la fuente
    if not elegidas or len(elegidas) == len(todas):
        return None, None
    return elegidas, (
        f"Resumen heurístico: {len(elegidas)} de {len(todas)} columnas. Este dataset no "
        "está en el registro del servidor, así que no tiene campos curados: se "
        "descartaron las vacías, los blobs JSON y las de contacto o datos personales. "
        "Elige tú con `seleccionar`, o pide detalle='completo' para verlas todas."
    )


def grupos_soql(agrupar_por: str) -> tuple[str, str, set[str]]:
    """Reparte `agrupar_por` entre el `$select` y el `$group`.

    Agrupar por una expresión era imposible: `agrupar_por` se partía por comas y
    se contrastaba entero contra el esquema, así que `date_trunc_ym(fecha)` se
    rechazaba como «columna inexistente» y había que bajar a la API o conformarse
    con la herramienta de series, que solo agrupa fechas.

    El `$group` necesita la expresión tal cual y el `$select` necesita un alias,
    porque el nombre que Socrata le pone a una expresión sin alias no es
    predecible. Si no lo declaras con `as`, se nombra `grupo`, `grupo_2`…

    Devuelve `(para_select, para_group, claves)`. `claves` son los nombres que
    tendrán las columnas de grupo en la respuesta: lo demás es métrica.
    """
    import re
    selecciones, grupos, claves = [], [], set()
    for i, parte in enumerate(socrata.por_comas(agrupar_por)):
        declarado = re.match(r"^(.+?)\s+as\s+([A-Za-z_][A-Za-z0-9_]*)$", parte, re.I)
        if declarado:
            expresion, alias = declarado.group(1).strip(), declarado.group(2)
        elif "(" in parte:
            expresion, alias = parte, "grupo" if i == 0 else f"grupo_{i + 1}"
        else:
            expresion = alias = parte
        selecciones.append(expresion if alias == expresion else f"{expresion} AS {alias}")
        grupos.append(expresion)
        claves.add(alias.lower())
    if not grupos:
        raise ErrorValidacion(
            "agrupar_por no tiene ninguna columna ni expresión utilizable.",
            "Ejemplos: 'departamento' · 'date_trunc_ym(fecha_de_firma) as mes'.",
        )
    return ", ".join(selecciones), ", ".join(grupos), claves


def _alias_metrica(metricas: str) -> str | None:
    """Primer alias declarado en `metricas`, que es la columna de la métrica."""
    import re
    alias = re.findall("(?:^|[ ,(])as +([A-Za-z_][A-Za-z0-9_]*)", str(metricas or ""), re.I)
    return alias[0] if alias else None


def _orden_de_metrica(metricas: str, agrupar_por: str) -> str:
    """Ordena por el alias real de la métrica, no por uno cableado.

    `ordenar="total DESC"` estaba fijo mientras `metricas` era libre: pedir
    `sum(valor_del_contrato) as valor` producía un 400 de Socrata
    («No such column: total») en una herramienta cuyo único fin es agregar.
    """
    alias = _alias_metrica(metricas)
    return f"{alias} DESC" if alias else agrupar_por.split(",")[0].strip()


def _proyecta(filas, columnas):
    """Igual que en `domain.secop`: las columnas se toman de TODAS las filas.

    Socrata omite los campos nulos, así que fiarse de la primera fila pierde en
    silencio los datos de las siguientes.
    """
    if not columnas or not filas:
        return filas
    presentes = [c for c in columnas if any(c in f for f in filas)]
    proyectadas = []
    for f in filas:
        fila = {c: _formatea_valor(c, f[c]) if c in f else "" for c in presentes}
        proyectadas.append(fila or f)
    return proyectadas


def _formatea_valor(campo: str, valor, es_metrica: bool = False):
    nombre = campo.lower()
    if isinstance(valor, dict):
        valor = valor.get("url") or valor.get("description") or str(valor)
    if fmt.es_identificador(nombre):
        return fmt.recorta(valor, 70)
    if fmt.es_monetario(nombre):
        return fmt.moneda(valor)
    if fmt.es_conteo(nombre):
        return fmt.numero(valor)
    if "fecha" in nombre or fmt.parece_fecha(valor):
        return fmt.fecha(valor)
    # En una agregación, toda columna que no sea clave de grupo es una métrica.
    # El alias lo elige quien consulta —`personas`, `entidades`, `municipios`—
    # y ningún vocabulario cerrado va a adivinarlo: mejor la regla estructural.
    if es_metrica and fmt.es_entero(valor):
        return fmt.numero(valor)
    return fmt.recorta(valor, 70)
