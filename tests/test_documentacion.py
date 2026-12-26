"""La documentación también se rompe, y en silencio.

Una tabla markdown con una fila de más columnas que su cabecera no da error:
se renderiza torcida y nadie lo nota hasta que alguien la lee. Pasó con la fila
que documenta `luego` en `co_datos_agregar`, donde el operador `|>` iba dentro
de una celda: **una barra vertical parte la fila aunque vaya entre acentos
graves**, porque los backticks no protegen del parser de tablas. Justo la fila
que documentaba la novedad era la que salía mal.

Estas pruebas no juzgan el contenido, solo que se pueda leer.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import pytest

RAIZ = Path(__file__).resolve().parent.parent
DOCUMENTOS = sorted(
    [RAIZ / "README.md", RAIZ / "CONTRIBUTING.md", RAIZ / "CHANGELOG.md"]
    + list((RAIZ / "docs").glob("*.md"))
)

# Una línea de separación: |---|---:|:---:|
SEPARACION = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$")


def _celdas(linea: str) -> int:
    """Cuenta celdas respetando el escape `\\|`, que es la forma correcta de
    meter una barra vertical dentro de una."""
    s = re.sub(r"\\\|", "\x00", linea.strip())
    s = s.removeprefix("|").removesuffix("|")
    return len(s.split("|"))


def _tablas(lineas: list[str]):
    """Devuelve (nº de línea de la cabecera, indentación, [líneas de la tabla])."""
    i = 0
    while i < len(lineas):
        if (i + 1 < len(lineas) and "|" in lineas[i]
                and SEPARACION.match(lineas[i + 1]) and "-" in lineas[i + 1]):
            j = i + 1
            while j < len(lineas) and "|" in lineas[j]:
                j += 1
            yield i, len(lineas[i]) - len(lineas[i].lstrip()), lineas[i:j]
            i = j
        else:
            i += 1


def _ids(p: Path) -> str:
    return str(p.relative_to(RAIZ)).replace("\\", "/")


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_las_filas_tienen_las_columnas_de_su_cabecera(documento: Path):
    lineas = documento.read_text(encoding="utf-8").splitlines()
    fallos = []
    for inicio, _indent, tabla in _tablas(lineas):
        esperadas = _celdas(tabla[0])
        for k, fila in enumerate(tabla[1:], start=1):
            if _celdas(fila) != esperadas:
                fallos.append(
                    f"  línea {inicio + k + 1}: {_celdas(fila)} columnas, "
                    f"la cabecera tiene {esperadas}\n    {fila.strip()[:90]}"
                )
    assert not fallos, (
        f"Tablas rotas en {_ids(documento)}:\n" + "\n".join(fallos)
        + "\n  Si la celda necesita una barra vertical, escápala como \\|; "
        "los acentos graves NO bastan."
    )


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_ninguna_tabla_va_dentro_de_una_lista(documento: Path):
    """Una tabla indentada dentro de un ítem de lista no la pintan muchos
    renderizadores. Se saca a nivel de bloque; el ítem pasa a párrafo con
    entradilla en negrita, que se lee igual y se ve en todas partes."""
    lineas = documento.read_text(encoding="utf-8").splitlines()
    indentadas = [inicio + 1 for inicio, indent, _ in _tablas(lineas) if indent >= 2]
    assert not indentadas, (
        f"Tablas indentadas en {_ids(documento)}, líneas {indentadas}: "
        "sácalas del ítem de lista o conviértelas en texto."
    )


def test_hay_documentos_que_revisar():
    """Si un renombrado deja la lista vacía, las dos pruebas de arriba pasarían
    sin comprobar nada."""
    assert len(DOCUMENTOS) >= 8, f"solo se encontraron {len(DOCUMENTOS)} documentos"


# ------------------------------------------------------------- mermaid ---
# Un diagrama roto tampoco da error: GitHub pinta una caja gris con el texto
# del fallo y el documento sigue "funcionando". Esto no lo renderiza —para eso
# hace falta un navegador— pero sí detecta lo que lo rompe en la práctica:
# una comilla sin cerrar dentro de una etiqueta y un corchete desparejado.
TIPOS = ("flowchart", "graph", "sequenceDiagram", "classDiagram", "stateDiagram",
         "erDiagram", "journey", "gantt", "pie", "mindmap", "timeline")
MERMAID = re.compile(r"```mermaid\n(.*?)```", re.S)


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_los_diagramas_mermaid_estan_bien_formados(documento: Path):
    texto = documento.read_text(encoding="utf-8")
    fallos = []
    for bloque in MERMAID.finditer(texto):
        linea0 = texto[:bloque.start()].count("\n") + 1
        cuerpo = bloque.group(1)
        primera = next((l.strip() for l in cuerpo.splitlines() if l.strip()), "")
        if not primera.startswith(TIPOS):
            fallos.append(f"  línea {linea0}: empieza por {primera[:40]!r}, "
                          "que no es un tipo de diagrama conocido")
        for k, linea in enumerate(cuerpo.splitlines(), start=1):
            if linea.count('"') % 2:
                fallos.append(f"  línea {linea0 + k}: comilla sin cerrar\n    {linea.strip()[:80]}")
            for abre, cierra in (("[", "]"), ("{", "}"), ("(", ")")):
                if linea.count(abre) != linea.count(cierra):
                    fallos.append(f"  línea {linea0 + k}: {abre}{cierra} desparejado"
                                  f"\n    {linea.strip()[:80]}")
    assert not fallos, f"Diagramas rotos en {_ids(documento)}:\n" + "\n".join(fallos)


def test_hay_diagramas_que_revisar():
    """Si alguien los borra o cambia la valla, la prueba de arriba pasaría
    sin mirar nada. Son seis repartidos en cuatro documentos."""
    total = sum(len(MERMAID.findall(d.read_text(encoding="utf-8"))) for d in DOCUMENTOS)
    assert total >= 6, f"solo se encontraron {total} diagramas"


# ------------------------------------------------ salidas de herramienta ---
# Trece bloques mostraban la respuesta de una herramienta dentro de
# ```markdown. El lector veía tuberías y guiones en vez de la tabla: la
# documentación enseñaba el fuente del markdown en lugar de lo que el cliente
# pinta. La llamada sí es código y se queda en su valla; la respuesta no.
TABLA_EN_VALLA = re.compile(r"^\s*\|.*\|\s*$\n^\s*\|[\s:|-]+\|\s*$", re.M)
VALLA = re.compile(r"```([a-z]*)\n(.*?)```", re.S)


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_ninguna_tabla_vive_dentro_de_una_valla_de_codigo(documento: Path):
    texto = documento.read_text(encoding="utf-8")
    atrapadas = [texto[:m.start()].count("\n") + 1
                 for m in VALLA.finditer(texto) if TABLA_EN_VALLA.search(m.group(2))]
    assert not atrapadas, (
        f"Tablas dentro de una valla de código en {_ids(documento)}, "
        f"líneas {atrapadas}: no se pintan como tabla. Si es la respuesta de "
        "una herramienta, sácala de la valla y ponle «**Respuesta:**» encima."
    )


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_cada_salida_marcada_va_seguida_de_markdown_de_verdad(documento: Path):
    """El comentario `<!-- salida -->` marca la respuesta de una herramienta.
    Lo que venga detrás tiene que pintarse: una tabla o texto con formato,
    nunca otra valla."""
    lineas = documento.read_text(encoding="utf-8").splitlines()
    fallos = []
    for i, l in enumerate(lineas):
        if l.strip() != "<!-- salida -->":
            continue
        siguientes = [x for x in lineas[i + 1:i + 6] if x.strip()]
        if not siguientes or not siguientes[0].startswith("**Respuesta:**"):
            fallos.append(f"  línea {i + 1}: falta la línea «**Respuesta:**»")
        elif len(siguientes) > 1 and siguientes[1].lstrip().startswith("```"):
            fallos.append(f"  línea {i + 1}: la respuesta volvió a una valla de código")
    assert not fallos, f"Salidas mal marcadas en {_ids(documento)}:\n" + "\n".join(fallos)


# La regla de arriba solo veía tuberías, así que se le escapó «Leer el sobre»:
# el pie de las respuestas iba dentro de una valla y el lector leía
# `**12 fila(s)**` y un `>` en vez de la negrita y la cita. Una salida es
# markdown tenga tabla o no.
MARCAS_DE_MARKDOWN = (
    ("negrita", re.compile(r"\*\*[^\s*][^*\n]*\*\*")),
    ("cita", re.compile(r"^> ", re.M)),
)


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_ninguna_valla_esconde_markdown_con_formato(documento: Path):
    texto = documento.read_text(encoding="utf-8")
    fallos = []
    for m in VALLA.finditer(texto):
        if m.group(1) == "mermaid":
            continue
        halladas = [nombre for nombre, rx in MARCAS_DE_MARKDOWN if rx.search(m.group(2))]
        if halladas:
            linea = texto[:m.start()].count("\n") + 1
            fallos.append(f"  línea {linea}: {', '.join(halladas)}")
    assert not fallos, (
        f"Markdown con formato dentro de una valla en {_ids(documento)}:\n"
        + "\n".join(fallos)
        + "\nSe lee como fuente, no como lo que el cliente pinta. Si es una "
        "respuesta, sácala de la valla."
    )


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_toda_valla_declara_su_lenguaje(documento: Path):
    """Cuarenta y dos llamadas a herramientas iban sin lenguaje mientras tres
    idénticas decían `python`: el mismo bloque se pintaba de dos maneras."""
    texto = documento.read_text(encoding="utf-8")
    mudas = [texto[:m.start()].count("\n") + 1
             for m in VALLA.finditer(texto) if not m.group(1)]
    assert not mudas, (
        f"Vallas sin lenguaje en {_ids(documento)}, líneas {mudas}: una llamada "
        "es `python`, una salida de consola es `text`."
    )


# --------------------------------------------------------- enlaces internos
# Un enlace a un título que no existe no da error: deja al lector arriba de la
# página. El ancla es el título en minúsculas, sin puntuación y con guiones, pero
# CONSERVA las tildes: «Cadenas de atribución» es `#cadenas-de-atribución`.
TITULO = re.compile(r"^#{1,6} +(.+?)\s*$")
ENLACE = re.compile(r"\]\((?!https?:|mailto:)([^)#\s]*)(?:#([^)\s]+))?\)")


def _fuera_de_vallas(documento: Path):
    dentro = False
    for n, linea in enumerate(documento.read_text(encoding="utf-8").splitlines(), 1):
        if linea.lstrip().startswith("```"):
            dentro = not dentro
        elif not dentro:
            yield n, linea


def _anclas(documento: Path) -> set[str]:
    """Las que GitHub pone a cada título. Si se repite, la segunda lleva «-1»."""
    veces: Counter[str] = Counter()
    salida = set()
    for _, linea in _fuera_de_vallas(documento):
        if titulo := TITULO.match(linea):
            ancla = re.sub(r"[^\w\- ]", "", titulo[1].lower()).replace(" ", "-")
            salida.add(f"{ancla}-{veces[ancla]}" if veces[ancla] else ancla)
            veces[ancla] += 1
    return salida


@pytest.mark.parametrize("documento", DOCUMENTOS, ids=_ids)
def test_cada_enlace_interno_lleva_a_algo_que_existe(documento: Path):
    fallos = []
    for n, linea in _fuera_de_vallas(documento):
        for ruta, ancla in ENLACE.findall(linea):
            destino = (documento.parent / unquote(ruta)).resolve() if ruta else documento
            if not destino.exists():
                fallos.append(f"  línea {n}: no existe {ruta}")
            elif ancla and destino.suffix == ".md" and unquote(ancla) not in _anclas(destino):
                fallos.append(f"  línea {n}: ningún título de {destino.name} da #{ancla}")
    assert not fallos, f"Enlaces rotos en {_ids(documento)}:\n" + "\n".join(fallos)
