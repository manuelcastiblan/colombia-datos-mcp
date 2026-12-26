# Cómo trabajar en este proyecto

```bash
pip install -e ".[dev]"
pytest
```

## Las tres capas de prueba

| Capa | Fichero | Red | Para qué |
|---|---|---|---|
| Núcleo | `tests/test_core.py` | No | Sobre, presupuesto, coordenadas, HTTP, caché, formato. |
| Texto | `tests/test_texto.py` | No | Plegado y comparación de nombres, con las mediciones que justifican la estrategia. |
| Documentación | `tests/test_documentacion.py` | No | Tablas markdown y diagramas mermaid: lo que se rompe en silencio. |
| Dominio y servidor | `tests/test_dominio.py`, `tests/test_servidor.py` | No | Filtros, proyecciones y herramientas, con la red simulada por `RedFalsa`. |
| Invariantes | `tests/test_invariantes.py` | No | Lo que **toda** herramienta debe cumplir, recorriéndolas todas. |
| Nombres | `tests/test_nombres.py` | No | Buscar por palabra completa entrando por el índice de la fuente. |
| Privacidad | `tests/test_privacidad.py` | No | Que ninguna vía devuelva a una persona sin finalidad, ni su documento entero. |
| Presupuesto y empleo | `tests/test_directorio.py`, `tests/test_presupuesto.py`, `tests/test_empleo.py`, `tests/test_deflactar.py` | No | Las cuentas, contra una fuente que las hace de verdad. |
| Contrato | `tests/test_contrato.py` | **Sí** | Los supuestos sobre la fuente viva. Se pide con `pytest -m contrato`. |

`pytest` a secas excluye la suite de contrato (`addopts = "-m 'not contrato'"`).

Si tu herramienta **suma**, no simules la respuesta: `tests/fuente_simulada.py` carga
unas pocas filas en SQLite y ejecuta el SoQL que tu código escribe. Con una respuesta
escrita a mano, sumar los bolsillos equivocados del presupuesto pasaba las pruebas,
porque nadie hacía la cuenta.

### Si añades una herramienta, tendrás que clasificarla

`test_invariantes.py` falla mientras tu herramienta nueva no esté en `CASOS` o
en `EXENTAS`. No es burocracia: el defecto más repetido de este servidor
—declarar `total_coincidencias = len(filas)` sobre un resultado ya recortado por
`$limit`— llegó a **seis** herramientas porque cada una decidía por su cuenta y
nada preguntaba. Se arregló en una y siguió vivo en cinco.

* **`CASOS`**: tu herramienta devuelve filas traídas con `$limit`. Añade unos
  argumentos mínimos y la prueba comprobará que, con una fuente que llena el
  límite y no deja contar los grupos, tu respuesta **no se declara completa**.
  Para cumplirlo, usa `domain/agregacion.anota_total()`; no calcules el total a
  mano. De hecho ya no puedes: `Sobre` no acepta un entero, sino un `Total` que
  obliga a decir de dónde salió (`Total.contado`, `Total.cupo_entero`,
  `Total.completo`, `Total.desconocido`). El que usarías por descuido
  —`cupo_entero(filas, limite)`— decide él, y devuelve desconocido si la fuente
  llenó el límite.
* **`EXENTAS`**: no aplica. Escribe el motivo, que se lee. «Se me olvidó» y «no
  aplica» son indistinguibles desde fuera si el hueco está vacío.

### Qué significa que falle el contrato

**No es un bug del servidor.** Cada aserción de `test_contrato.py` corresponde a
una suposición sobre la que está construido el código. Si una deja de cumplirse,
el Estado cambió algo: el esquema, la convención de acentos, un ID de dataset o
el nombre con el que se registra una entidad. Hay que cambiar el código, no la
prueba.

Corre a diario en CI, nunca en un PR: un cambio en `datos.gov.co` no es culpa de
quien propone otra cosa. **Si sale en rojo, algo cambió de verdad.** Lo que no se
pudo comprobar porque la fuente no contestó se aparta en `tests/conftest.py`: sale
como «NO VERIFICABLE», con su motivo en el resumen de la corrida, y solo la pone
en rojo si pasa de la cuarta parte.

## Convenciones

**Todo en español**, incluidos los nombres de funciones y variables. El dominio
es colombiano y los campos de la fuente están en español; traducir a medias
produce `get_contratos_por_departamento`, que no ayuda a nadie.

**Los docstrings explican por qué, no qué.** El *qué* se lee en el código. Lo
que no se lee es que `search_context` es obligatorio, que un registro de 8.161
trae separador de miles, o que expandir «INVIAS» a su razón social da cero. Esa
es la información que hay que dejar escrita, y preferiblemente con el número
medido al lado.

**Nada de conocimiento cableado sin verificar.** Todo lo que va a
`registry/datasets.py` se comprueba primero contra la API viva y se acompaña de
una prueba de contrato que lo revalide. Los IDs de Socrata rotan y los alias
caducan.

**Fixtures reales, con sus defectos.** `tests/fixtures.py` son respuestas
capturadas de la API tal cual: coma decimal, números como string, mojibake. No
se «limpian», porque el defecto es justamente lo que hay que probar. Una fixture
idealizada esconde el bug: el defecto de acentos sobrevivió a 54 pruebas porque
las fixtures tenían los acentos bien puestos.

## Añadir un dataset al registro

1. Verifícalo contra la API: que el ID exista, qué columnas tiene y **qué cuenta
   una fila** (la `unidad`). Sumar filas de datasets con unidades distintas es el
   error más caro que puede cometer el modelo.
2. Añádelo a `registry/datasets.py` con `campos_clave`, `campos_resumen` y las
   `notas` que expliquen sus trampas.
3. Añade la prueba de contrato que compruebe que sigue existiendo y que sus
   campos clave no desaparecieron.

Si el dataset pertenece a una familia —como los 37 de MinDefensa que comparten
esquema— **verifica que la unidad sea la misma antes de meterlos juntos**. Ahí
`ERRADICACIÓN` cuenta hectáreas y `HOMICIDIO` cuenta víctimas: el esquema
idéntico no garantiza que se puedan sumar. Y comprueba que no sean duplicados:
`HURTO A COMERCIO` y `HURTO A RESIDENCIAS` resultaron ser el mismo dato con dos
nombres.

## Añadir un filtro de texto

Decide primero si el campo tiene **dominio cerrado**:

- **Cerrado** (pocos valores distintos, como `departamento` o `modalidad`):
  añade la clave a `secop.CATEGORICOS` y se resolverá contra los valores
  canónicos. Exacto y rápido.
- **Abierto** (nombres de entidad o proveedor): usa `socrata.busca_nombres`, que
  entra por el índice de texto y devuelve los nombres con su recuento. Si la
  fuente es pequeña basta con `socrata.filtro_texto_libre`, que la recorre
  entera plegando los acentos en el servidor.

Nunca compares el término plegado contra la columna cruda: es de donde salió el
defecto que documenta `core/texto.py`.

## Antes de abrir un PR

```bash
pytest
```

Si tocaste algo que hable con la fuente, corre también:

```bash
pytest -m contrato
```

Y si añadiste una suposición nueva sobre la fuente, añade la prueba de contrato
que la vigile.

## Publicar una versión

1. Sube `__version__` en `src/colombia_datos_mcp/__init__.py` y pasa lo de «Sin
   publicar» del CHANGELOG a su número y su fecha.
2. Crea la *release* en GitHub con la etiqueta `vX.Y.Z`. El flujo `publicar.yml`
   comprueba que la etiqueta y el paquete dicen lo mismo, corre las pruebas,
   construye y sube a PyPI.

La primera vez hay que decirle a PyPI que confíe en este repositorio, y eso solo
puede hacerlo quien tenga la cuenta: en *Publishing → Add a new pending
publisher*, con el proyecto `colombia-datos-mcp`, el propietario
`manuelcastiblan`, el repositorio `colombia-datos-mcp`, el flujo `publicar.yml` y
el entorno `pypi`. No hay que crear ni guardar ningún token.
