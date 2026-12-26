# Referencia de herramientas

38 herramientas, todas de solo lectura salvo `co_datos_exportar`, la única que
escribe. Leen `datos.gov.co`, menos dos cosas: la geometría viene de una réplica
del MGN del DANE, y el IPC, del Banco Mundial.

Los parámetros y sus valores por defecto salen del esquema que el servidor
publica; los topes de `limite` los impone el servidor y **no son negociables
desde el cliente**.

Toda respuesta es markdown con el [sobre](arquitectura.md#el-sobre) al pie:
filas devueltas, total de coincidencias, orden aplicado y la URL reproducible.

Convenios que se repiten:

- **`detalle`** — `"conteo"` (solo el número, sin traer filas, ~200 tokens),
  `"resumen"` (campos curados del dataset) o `"completo"` (todas las columnas).
- **`offset`** — paginación. El sobre indica el `siguiente_offset` correcto; no
  lo calcules sumando el límite que pediste, porque el servidor pudo recortar.
- **Fechas** — siempre `YYYY-MM-DD`.
- **Nombres** — escríbelos con tilde o sin ella, es indiferente. Ver
  [cómo se comparan los nombres](../README.md#cómo-se-comparan-los-nombres).
- **`formato`** — `"tabla"` (por defecto) para leer, `"csv"` o `"json"` para
  extraer. El cuerpo sale en un bloque cercado y el sobre sigue debajo.
- **Contenido estructurado** — al margen del formato, TODA respuesta lleva
  `datos` y `_meta` por el canal estructurado del protocolo.
- **`finalidad`** — solo cuando la respuesta puede identificar a una persona
  natural: `investigacion`, `periodismo`, `control_fiscal` o
  `debida_diligencia`. **No la supongas ni la elijas por descarte**:
  pregúntasela a quien hizo la petición. Queda escrita en la respuesta, así que
  es auditable. Lo que decide si hace falta es la **fuente**, no la
  herramienta: las vías genéricas también la piden cuando el dataset trae
  personas, porque si no bastaría con venir por ahí. Ver
  [datos de personas](../README.md#datos-de-personas).

---

## Catálogo nacional

### `co_datos_buscar_datasets`

Busca conjuntos de datos oficiales en el catálogo.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `consulta` | string | `""` | Texto libre. |
| `categoria` | string | `""` | Categoría del portal. |
| `entidad` | string | `""` | Sigla conocida o cadena de atribución. |
| `limite` | int | `20` | Tope 100. |
| `offset` | int | `0` | |

`entidad` acepta estas siglas y las traduce a la cadena de atribución literal
que exige Socrata: **DANE, CCE, MinDefensa, Fiscalía, MinTIC**. El facet solo
funciona con el literal completo —`attribution=DANE` devuelve cero— y cuando se
aplica la traducción el sobre lo advierte. Cualquier otro valor se pasa tal cual.

Por defecto solo devuelve `provenance=official`: `q=SECOP` sin filtrar trae 944
assets, en su mayoría vistas comunitarias obsoletas.

### `co_datos_describir_dataset`

Esquema **en vivo**: campo técnico, nombre legible, tipo y descripción.

| Parámetro | Tipo | Defecto |
|---|---|---|
| `dataset_id` | string | obligatorio |

Úsala antes de escribir cualquier filtro. Los nombres técnicos vienen truncados
y sin acentos: `valor_pendiente_de` es «Valor Pendiente de Amortizacion», y sin
el nombre legible el slug es indescifrable.

Advierte si el asset es una **vista derivada o comunitaria** en vez de la fuente
oficial, y añade la unidad de análisis y las notas curadas cuando el dataset
está en el registro.

Lanza `[NO_ENCONTRADO]` si el ID no existe: los IDs de Socrata rotan.

### `co_datos_consultar`

SoQL sobre cualquier dataset. Las **columnas** se validan contra el esquema
vivo; las funciones no, a propósito: el catálogo de funciones de datos.gov.co
no coincide con el de la documentación general de Socrata —`caseless_eq` y
`date_diff_d` existen, `char_length` y `to_number` no—, así que cualquier lista
propia estaría incompleta o de más. Decide la fuente. Los alias tampoco se
validan: `nombre_entidad as entidad` es SoQL correcto y durante un tiempo se
rechazaba como «columna inexistente: entidad».

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `dataset_id` | string | obligatorio | |
| `seleccionar` | string | `""` | `$select` |
| `donde` | string | `""` | `$where` |
| `ordenar` | string | `""` | `$order`. Si se omite y la consulta es paginable, el servidor fuerza `:id`. |
| `limite` | int | `20` | Tope 200 con `resumen`, 20 con `completo`. |
| `offset` | int | `0` | |
| `detalle` | string | `"resumen"` | |
| `formato` | string | `"tabla"` | `tabla`, `csv` o `json`. |
| `finalidad` | string | `""` | Solo si la respuesta identifica a personas naturales: `investigacion`, `periodismo`, `control_fiscal`, `debida_diligencia`. La fuente manda, no la herramienta. |

Una columna inexistente se rechaza con `[VALIDACION]` listando las válidas, en
vez de dejar que Socrata devuelva un 400 opaco.

`detalle="conteo"` no descarga filas: solo ejecuta `count(*)`.

Con `detalle="resumen"` y **sin `seleccionar`**, un dataset que no esté en el
registro del servidor recibe un resumen **heurístico**: se descartan las columnas
vacías en todas las filas, los blobs JSON y las de contacto o datos personales
—dirección, teléfono, correo, nombre y cargo del representante—, y el sobre dice
cuántas columnas quedaron de cuántas. Antes `resumen` prometía un resumen y
devolvía el dataset entero: dos filas del Universo de entidades del DAFP traían
24 columnas, un blob de dirección y el nombre del representante legal, unos 1.200
tokens que nadie había pedido. Con `seleccionar` explícito no se recorta nada, y
`detalle="completo"` sigue trayendo todo.

Si `limite` supera el tope del nivel de detalle, **el sobre lo advierte** con las
dos cifras y el `offset` de la página siguiente. Antes el recorte era silencioso:
pedir 40 filas con `detalle="completo"` devolvía 20 y el sobre decía
`truncado: false`, que es lo contrario de lo que había pasado.

### `co_datos_agregar`

Agrupa del lado del servidor: devuelve grupos, no filas.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `dataset_id` | string | obligatorio | |
| `agrupar_por` | string | obligatorio | Columnas o **expresiones** separadas por coma, con `as` opcional. |
| `metricas` | string | `"count(*) as total"` | El orden se deriva del **primer alias**. |
| `donde` | string | `""` | |
| `teniendo` | string | `""` | `$having`: filtra **grupos** por su métrica. |
| `luego` | string | `""` | Segunda agregación sobre el resultado de la primera (`\|>`). |
| `ordenar` | string | `""` | Manda sobre el orden por defecto. Puede citar un alias. |
| `limite` | int | `20` | Sin tope propio. |
| `offset` | int | `0` | Pagina los grupos. Para la tabla entera, `co_datos_exportar`. |
| `formato` | string | `"tabla"` | `tabla`, `csv` o `json`. |
| `grafica` | bool | `true` | Añade la columna de barras. Se ignora si `formato` no es tabla. |
| `finalidad` | string | `""` | Solo si la respuesta identifica a personas naturales: `investigacion`, `periodismo`, `control_fiscal`, `debida_diligencia`. La fuente manda, no la herramienta. |

El orden se toma del primer `as <alias>` de `metricas`: con
`sum(valor_del_contrato) as valor` ordena por `valor DESC`. Sin alias, ordena
por la primera columna del agrupamiento. Con `luego`, el orden se toma del
primer alias de `luego`: la segunda etapa no ve los alias de la primera.

Sin `donde` hace *full scan* y el sobre lo advierte: en datasets grandes puede
agotar el tiempo.

#### Expresiones y paginación

`agrupar_por` admite expresiones, no solo columnas:

```python
co_datos_agregar(dataset_id="jbjy-vk9h",
                 agrupar_por="date_trunc_ym(fecha_de_firma) as mes",
                 metricas="count(*) as contratos")
```

La expresión va al `$group` tal cual y al `$select` con alias, porque el nombre
que Socrata le pone a una expresión sin alias no es predecible: si no lo
declaras con `as`, se llama `grupo`, `grupo_2`… Dentro de la expresión las
columnas sí se validan contra el esquema.

El orden por defecto es la métrica descendente, que para una serie es lo
contrario de lo que se quiere: agrupada por mes salía ordenada por el conteo.
`ordenar="mes"` lo arregla, y como puede citar un alias de la primera etapa
—que no existe en el esquema— ese parámetro no se valida contra él: si está
mal, la fuente lo dice.

Al paginar con `offset`, el orden lleva **las claves de grupo como desempate**
(`contratos DESC, nit_entidad`): dos grupos con la misma métrica salen en
cualquier orden, y sin desempate la página 2 repite unos y se salta otros. Para
llevarse una tabla de miles de grupos no pagines: `co_datos_exportar` acepta los
mismos `agrupar_por`, `metricas` y `teniendo` y la escribe entera en disco.

#### Cuándo pide `finalidad`

Cuando lo que agrupa o filtra es una persona y no una población. En las fuentes que
traen personas eso es poner el documento, el nombre o el correo en `agrupar_por`, en
`metricas` —`max(cedula)`— o en `donde` con un valor. Un alias no lo esconde, y el
documento sale enmascarado aunque la columna se llame de otra forma.

Contar no señala a nadie: `count(distinct numero_documento)` y
`donde="numero_documento IS NOT NULL"` pasan sin finalidad. Y en el microdato
—Saber 11, Fiscalía, Medicina Legal, SIMIT— agrupar por el identificador de la fila
se rechaza con cualquier finalidad.

Con `luego` cuenta lo que sale de la segunda etapa: cuántos vehículos tienen más de
una multa se responde agrupando por `placa`, y no enseña ninguna.

#### `luego`: agregar sobre los grupos

`count(*)` con `teniendo` cuenta **dentro** de cada grupo, nunca cuántos grupos
quedan. Son dos preguntas distintas y solo la primera tenía respuesta:

```python
# «cuántos contratos tiene cada persona que repite» — una fila por persona
agrupar_por="documento_proveedor", metricas="count(*) as n", teniendo="count(*) > 1"

# «cuántas PERSONAS repiten» — una sola fila, y hace falta `luego`
agrupar_por="documento_proveedor", metricas="count(*) as n", teniendo="count(*) > 1",
luego="count(*) as personas, sum(n) as contratos"
#   -> personas: 130.720   contratos: 293.546
```

La segunda etapa recibe como tabla el resultado de la primera: sus columnas son
los **alias** de `metricas` (`n`), no los campos del dataset. Referirse ahí a
`documento_proveedor` o a `valor_del_contrato` da un 400.

#### Cuántos grupos hay en realidad

`total_coincidencias` cuenta **grupos**, no las filas mostradas. Si la fuente
devolvió menos de `limite`, no hay más y el total es exacto sin petición extra;
si llenó el límite, se cuentan aparte anidando. Cuando la fuente no admite el
operador anidado el total sale **desconocido** y el sobre lo advierte: es
preferible a un número inventado que luego alguien cite.

Esto vale para **toda** herramienta que agrupe, no solo para esta:
`co_secop_agregar`, `co_secop_resolver_entidad`, `co_secop_perfil_proveedor`,
`co_crimen_por_municipio`, `co_crimen_serie` y `co_datos_serie` comparten la
misma función (`domain/agregacion.py`). Antes cada una afirmaba que las filas
mostradas eran todas las que había: un `co_secop_agregar` por proveedor decía
«5 de 5» habiendo 525.759.

Con `grafica` (por defecto activa):

```python
co_datos_agregar(dataset_id="gdxc-w37w", agrupar_por="dpto", limite=6)
```

<!-- salida -->
**Respuesta:**

| dpto | total | gráfica |
| --- | --- | --- |
| ANTIOQUIA | 125 | ████████████████ |
| BOYACÁ | 123 | ███████████████▊ |
| CUNDINAMARCA | 116 | ██████████████▉ |
| SANTANDER | 87 | ███████████▏ |
| NARIÑO | 64 | ████████▎ |
| TOLIMA | 47 | ██████ |


La barra se calcula sobre el valor **crudo** del primer alias, antes de darle
formato: si se midiera sobre `$1.234` ya formateado, el separador de miles
falsearía la escala. Los bloques son de un octavo, así que 87 y 64 se
distinguen sin leer los números.

### `co_datos_serie`

Serie temporal sobre cualquier dataset.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `dataset_id` | string | obligatorio | |
| `campo_fecha` | string | obligatorio | Debe ser de tipo `Calendar date`. |
| `metrica` | string | `"count(*) as casos"` | El nombre de la columna sale del alias. |
| `periodo` | string | `"anio"` | `anio`, `mes` o `dia`. |
| `desde` / `hasta` | string | `""` | `YYYY-MM-DD`, los dos días incluidos. |
| `donde` | string | `""` | `$where` adicional. |
| `formato` | string | `"tabla"` | |
| `grafica` | bool | `true` | |

**El tope es de 2.000 periodos y con `periodo="dia"` se alcanza.** SECOP II
tiene 3.646 días distintos con firmas, así que una serie diaria sin acotar se
corta. El sobre lo declara —«Viendo 867 de 3.646»— pero la serie recortada no
sirve para nada cuantitativo: acota con `desde`/`hasta` o usa `periodo="mes"`.

**Avisa cuando el último periodo está incompleto.** Consulta
`max(campo_fecha)` y compara: si la serie anual termina en un año cuyos datos
cortan en agosto, lo dice con la fecha exacta. Es lo que convierte «2026» en
una caída del 30 % que no existe. Y **no da falsa alarma**: si el último mes
cerró el día 31, se limita a informar del alcance.

**Rechaza las columnas de fecha que son texto.** En el Plan Anual de
Adquisiciones (`9sue-ezhx`) las cinco columnas de fecha son `Text`: agrupar por
periodo falla y `between` da resultados silenciosamente falsos. El error dice el
tipo real y remite al esquema.

### `co_datos_perfilar`

Retrato de una columna antes de fiarte de ella.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `dataset_id` | string | obligatorio | |
| `campo` | string | obligatorio | |
| `donde` | string | `""` | Perfila solo el subconjunto que te importa. |

Devuelve, según el tipo de la columna:

- **Numérica** — rango, suma, media, **reparto por orden de magnitud** y qué
  parte de la suma aportan los diez valores mayores.
- **Fecha** — rango, y aviso si el último periodo está sin cerrar.
- **Texto** — los diez valores más frecuentes.

Siempre: filas totales, filas con valor y **nulas**. Socrata omite los campos
nulos en vez de mandarlos vacíos, así que esas filas ni siquiera traen la clave.

La comprobación que la justifica es la **concentración**: si unos pocos valores
dominan la suma, lo advierte. Sobre `valor_del_contrato` de SECOP II devuelve
que **diez filas de 5.958.553 aportan el 95,5 %** — el hallazgo que costó una
investigación entera, en una llamada.

---

## Contratación pública (SECOP)

### `co_secop_buscar_contratos`

Contratos de SECOP II (`jbjy-vk9h`, ~5,9 M filas).

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `entidad` | string | `""` | Nombre: todas las palabras, enteras, en cualquier orden y con o sin tildes. |
| `nit_entidad` | string | `""` | Se le quitan puntos y guiones. |
| `proveedor` | string | `""` | Nombre, igual que `entidad`. |
| `documento_proveedor` | string | `""` | Cédula o NIT; solo dígitos. |
| `departamento` | string | `""` | Dominio cerrado: se resuelve al valor canónico. |
| `modalidad` | string | `""` | Dominio cerrado. |
| `desde` / `hasta` | string | `""` | Sobre `fecha_de_firma`, los dos días incluidos. |
| `valor_min` | number | `0` | Acepta `1000000`, `"1.000.000"` y `"$1.000.000"`. |
| `valor_max` | number | `0` | Tope por arriba. Sirve para dejar fuera los ~3.450 valores imposibles. |
| `detalle` | string | `"resumen"` | |
| `limite` | int | `20` | Tope 100. |
| `offset` | int | `0` | |
| `formato` | string | `"tabla"` | `tabla`, `csv` o `json`. |

Ordena por `valor_del_contrato DESC`. Sin filtros, el sobre avisa de que estás
viendo los registros de mayor valor del dataset completo, no una muestra.

Si `departamento` o `modalidad` no corresponden a ningún valor real de la
fuente, **no se consulta**: se devuelve cero explicando que el término no
existe. Un cero silencioso es indistinguible de «no hay datos».

Prefiere `nit_entidad` y `documento_proveedor` sobre los nombres: son exactos.

**Un nombre casi nunca es de uno solo, y la respuesta lo dice.** Un nombre y un
apellido corrientes fueron 39 contratos de once personas: el sobre las enumera con
los suyos cada una, para que la cifra no se le atribuya a quien no es. Si ningún nombre lleva todas
las palabras, el total es cero y se enseñan los que llevan la más distintiva.
Con un nombre muy genérico no se puede paginar hasta el final: antes que repetir
u omitir contratos, la herramienta pide que lo afines.

### `co_secop_buscar_procesos`

Procesos de contratación (`p6dx-8zbt`, ~9 M filas), adjudicados o no.

Mismos parámetros que `co_secop_buscar_contratos` salvo `proveedor`,
`documento_proveedor` y `valor_min`, que no aplican a un proceso. El filtro de
fecha va sobre `fecha_de_publicacion_del` y el de territorio sobre
`departamento_entidad`.

### `co_secop_detalle_contrato`

Ficha completa en una sola llamada: contrato, modificaciones y URL pública.

| Parámetro | Tipo | Defecto |
|---|---|---|
| `id_contrato` | string | obligatorio |

El identificador tiene la forma `CO1.PCCNTR.<n>`. Compone dos consultas en
paralelo (contrato + adiciones). **Si la consulta de adiciones falla, lo dice**:
no afirma que el contrato no tenga modificaciones.

Las modificaciones se llaman **Adiciones** en la fuente (`cb9c-h8sn`); buscar
«modificaciones» en el catálogo devuelve cero.

Lanza `[NO_ENCONTRADO]` si el contrato no existe.

### `co_secop_perfil_proveedor`

Totales agregados por contratista, no volcado de filas.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `documento` | string | obligatorio | Cédula o NIT, con o sin dígito de verificación. |
| `limite` | int | `20` | Tope 50 entidades contratantes. |

Devuelve número de contratos, valor total y desglose por entidad contratante
ordenado por valor.

Si el documento es un NIT —empieza por 8 o 9— se busca en sus **dos formas**,
con y sin dígito de verificación, y el sobre lo dice. Las cédulas no se tocan: a
una de cada once cédulas de diez dígitos le cuadra el dígito de verificación por
azar, y plegarla a nueve traería los contratos de otra persona.

Solo cubre SECOP II. Con cero resultados advierte que puede tratarse de un
proveedor presente únicamente en SECOP I, y apunta a `rpmr-utcd`.

### `co_secop_resolver_entidad`

Nombre coloquial → nombre canónico + NIT. **Úsala antes de filtrar por nombre.**

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `nombre` | string | obligatorio | Mínimo 3 caracteres. |
| `limite` | int | `10` | Tope 30. |

Si entre los resultados hay dos NIT que son el mismo número con y sin dígito de
verificación, lo advierte: son una sola entidad, y quedarse con uno deja fuera
los organismos cargados con el otro.

**Mira el total antes de elegir el NIT.** Con el límite por defecto ves 10
coincidencias, y puede haber más: «MUNICIPIO DE SANTA» casa con 11. El sobre
declara cuántas hay de verdad, porque aquí ocultar una y darlas por todas es
lo más caro que puede pasar — eliges el NIT equivocado con confianza y
contaminas cada consulta posterior.

Si ninguna entidad lleva todas las palabras, enseña las que llevan la más
distintiva, con su NIT. «Alcaldía de Medellín» da cero, y en la misma respuesta
está DISTRITO ESPECIAL DE CIENCIA TECNOLOGIA E INNOVACION DE MEDELLIN.

Tiene alias curados para **DANE, IGAC, ICBF, SENA, INVIAS, DIAN, ANLA, UNGRD**,
verificados contra la fuente y revalidados a diario por la suite de contrato.

Cuidado con la tentación de escribir la razón social «correcta»: varias
entidades se registran con su sigla y nada más —INVIAS y UNGRD figuran así—. Si
un alias curado deja de encontrar nada, el servidor **reintenta con lo que
escribiste** y avisa de que el alias está caduco.

**RTVC** no está en el dataset de contratos con ningún nombre; solo en SECOP
Integrado (`rpmr-utcd`), como `RADIO TELEVISION NACIONAL DE COLOMBIA.` —con
punto final—. La herramienta lo indica.

### `co_secop_agregar`

Totales de contratación por dimensión.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `agrupar_por` | string | `"departamento"` | Lista cerrada, ver abajo. |
| `metrica` | string | `"valor"` | `"valor"` ordena por importe; cualquier otro valor, por conteo. |
| `entidad` | string | `""` | Nombre, como en `co_secop_buscar_contratos`. |
| `nit_entidad` | string | `""` | Filtra por NIT, **con y sin dígito de verificación**. |
| `tipo` | string | `""` | Tipo de contrato, resuelto contra los valores reales. |
| `desde` / `hasta` | string | `""` | Sobre `fecha_de_firma`, los dos días incluidos. |
| `limite` | int | `20` | Tope 50. |
| `formato` | string | `"tabla"` | `tabla`, `csv` o `json`. |
| `grafica` | bool | `true` | Barras proporcionales a la métrica. |

`agrupar_por` admite exactamente: `departamento`, `entidad`, `modalidad`,
`proveedor`, `sector`, `tipo`, `estado`. Cualquier otro valor se rechaza con
`[VALIDACION]` y remite a `co_datos_agregar` sobre `jbjy-vk9h`.

`nit_entidad` y `tipo` existen porque sin ellos la pregunta más frecuente
—cuánta prestación de servicios firmó esta entidad— obligaba a bajar a la
herramienta genérica y escribir el `$where` a mano. `tipo` se resuelve contra
los valores reales de la columna, así que «prestacion de servicios» sin tilde
encuentra «Prestación de servicios»; si el término no existe en la fuente,
devuelve cero **diciendo que es el término y no la ausencia de contratos**.

Enumerar esos valores cuesta un `distinct` sobre 5,9 M filas y a veces no vuelve
—el de `tipo_de_contrato` agotó los 90 s del cliente el 28-oct-2026—, así que
lleva su propio plazo (`CO_TIMEOUT_DOMINIO`, 20 s por defecto) y al vencer
degrada a comparación de texto diciéndolo en el sobre. Con la degradación activa
el filtro puede casar tipos parecidos, y un cero ya no demuestra que el término
no exista.

Advierte siempre que los montos son **nominales**, en pesos de cada año: para
comparar años distintos hay que pasarlos por
[`co_macro_deflactar`](#co_macro_deflactar).

Y advierte, con las cifras del filtro que hayas pedido, cuántos contratos
superan el billón de pesos y qué parte de la suma representan. Sobre el dataset
completo, **9 contratos aportan el 94 %** de la suma y los 3.452 que pasan del
billón aportan el 99,99998 %.

Ojo: **filtrar por estado no arregla esto**. El 97 % de los atípicos está en
`Cancelado` o `Borrador`, pero los 83 que sobreviven siguen dominando el total.
Acota con `valor_max` en `co_secop_buscar_contratos`, o agrega sobre
`valor_pagado`, que en los atípicos es cero sin excepción.

---

## Geografía (DIVIPOLA)

### `co_geo_divipola`

Códigos, nombres y coordenadas. Es la clave de join universal del servidor.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `consulta` | string | `""` | Nombre, con tilde o sin ella. |
| `codigo` | string | `""` | Código DIVIPOLA. |
| `nivel` | string | `"municipio"` | `departamento`, `municipio` o `centro_poblado`. |
| `con_coordenadas` | bool | `true` | |
| `limite` | int | `25` | Tope 200. |
| `offset` | int | `0` | |
| `formato` | string | `"tabla"` | `tabla`, `csv` o `json`. |

Los códigos son **texto con ceros a la izquierda** (`05`, `08`). Tratarlos como
enteros rompe todos los joins, y el sobre lo repite en cada respuesta.

Las coordenadas se sanean y se validan contra la caja envolvente del país; las
inutilizables se devuelven como `null` y se cuentan en el sobre.

Con `nivel="centro_poblado"`, `CM` = cabecera municipal y `CP` = centro poblado.

### `co_geo_cotejar_coordenadas`

Control de calidad entre las dos fuentes oficiales de coordenadas.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `limite` | int | `15` | Discrepancias a mostrar. |

Compara la cabecera municipal de `xaxy-8nri` con el punto del municipio en
`gdxc-w37w` y reporta las diferencias mayores a ~1 km, ordenadas.

Una discrepancia grande **no implica que una fuente esté mal**: las áreas no
municipalizadas y los municipios con cabecera trasladada aparecen aquí de forma
legítima. Es un hallazgo sobre la calidad del dato oficial, no un error del
servidor.

---

## Criminalidad

23 datasets de **MinDefensa** con esquema común (`cod_muni`, `fecha_hecho`,
`cantidad`), verificados uno a uno contra la API. `delito` acepta cualquiera de
estas claves, con o sin acentos:

`abigeato`, `afectacion_fuerza_publica`, `delitos_ambientales`,
`delitos_informaticos`, `delitos_sexuales`, `extorsion`, `homicidio`,
`homicidio_transito`, `hurto_comercio`, `hurto_financieras`, `hurto_personas`,
`hurto_residencias`, `hurto_vehiculos`, `invasion_tierras`, `lesiones`,
`lesiones_transito`, `pirateria_terrestre`, `secuestro`, `terrorismo`,
`trata_personas`, `violencia_intrafamiliar`, `voladura_oleoductos`,
`voladura_puentes`.

Tres avisos van en **todas** las respuestas del módulo, y no son decorativos:

- **Son casos registrados, no delitos cometidos.** Una subida puede ser más
  denuncia y no más delito. El homicidio es el indicador menos sensible a eso.
- **Se suma `cantidad`, nunca se cuentan filas.** Un hecho puede tener varias
  víctimas: homicidio tiene 345.195 filas y 345.917 víctimas.
- **Cada dataset corta por su cuenta.** Se consulta `max(fecha_hecho)` y se
  avisa de que el último año está incompleto.

### `co_crimen_serie`

Serie temporal de un delito desde 2003.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `delito` | string | obligatorio | Una de las claves de arriba. |
| `desde` / `hasta` | int | `0` | Años. `0` = sin límite. |
| `agrupar_por` | string | `"anio"` | `anio` o `mes`. |
| `formato` | string | `"tabla"` | `tabla`, `csv` o `json`. |
| `grafica` | bool | `true` | Barras proporcionales. |

Devuelve además el **máximo y el mínimo de la serie**. No es adorno: es lo que
impide citar un porcentaje sin ver contra qué año se mide.

### `co_crimen_por_municipio`

Municipios con más casos de un delito en un año.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `delito` | string | obligatorio | |
| `anio` | int | obligatorio | |
| `limite` | int | `20` | Tope 100. |
| `departamento` | string | `""` | Dominio cerrado: se resuelve al valor canónico. |
| `formato` | string | `"tabla"` | |
| `grafica` | bool | `true` | |

Devuelve `cod_mpio`, la clave DIVIPOLA, para cruzar con geometría u otras
fuentes sin pasar por el nombre.

**Son conteos absolutos, no tasas.** La fuente no publica proyecciones
municipales de población —se buscaron, incluido el facet del DANE, y no están—,
así que la lista se parece mucho a una lista de municipios grandes.

### `co_crimen_comparar`

Varios delitos entre dos años, ordenados por variación.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `anio_a` | int | obligatorio | Año base. |
| `anio_b` | int | obligatorio | Año contra el que se compara. |
| `delitos` | string | `""` | Lista separada por comas; vacío compara todos. Máximo 12. |
| `formato` | string | `"tabla"` | |

**El año base decide el titular**, y el sobre lo recuerda. El secuestro subió
259 % contra 2017 y bajó 67 % contra 2003: es la misma serie —2.121 casos en
2003, 195 en 2017, 701 en 2025—. Mira `co_crimen_serie` antes de citar un
porcentaje.

---

## Exportación

### `co_datos_exportar`

Descarga un filtro **entero** y lo escribe en disco. Pagina hasta agotarlo, así
que sirve para volúmenes que no caben en una respuesta.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `dataset_id` | string | obligatorio | |
| `nombre_archivo` | string | obligatorio | Un **nombre**, no una ruta. |
| `donde` | string | `""` | `$where` |
| `seleccionar` | string | `""` | `$select` |
| `ordenar` | string | `""` | `$order` |
| `formato` | string | `"csv"` | `csv`, `json` o `parquet`. |
| `max_filas` | int | `50000` | Tope duro 200.000. |
| `agrupar_por` | string | `""` | Exporta la **tabla de grupos** en vez de las filas. |
| `metricas` | string | `""` | Con `agrupar_por`; por defecto `count(*) as total`. |
| `teniendo` | string | `""` | `$having` sobre los grupos. |
| `finalidad` | string | `""` | Solo si la respuesta identifica a personas naturales: `investigacion`, `periodismo`, `control_fiscal`, `debida_diligencia`. La fuente manda, no la herramienta. |

**Es la única herramienta que escribe**, y está anotada con
`readOnlyHint: false` para que el cliente pueda pedir confirmación al usuario.

El fichero se escribe siempre bajo `CO_EXPORT_DIR` (por defecto
`~/colombia-datos-export`). `nombre_archivo` se reduce a un fichero plano: rutas,
`..` y caracteres raros se neutralizan. La extensión se corrige al formato.

`parquet` necesita `pyarrow`; sin él la herramienta lo dice con un
`[VALIDACION]` en vez de fallar de forma opaca. `csv` y `json` no necesitan nada.

El CSV lleva **BOM** para que Excel en Windows no destroce los acentos. Si lo
lees con pandas, usa `encoding="utf-8-sig"`.

Si se alcanza `max_filas` antes que el total, **el fichero queda incompleto y la
respuesta lo dice** con las dos cifras. El contenido estructurado trae `ruta`,
`filas`, `bytes`, `formato` y `completo`, para encadenar sin parsear la prosa.

Con cero filas no se crea ningún fichero, y se explica que es el filtro y no un
fallo de la fuente.

#### Exportar una agregación

Con `agrupar_por` lo que se escribe es la tabla de grupos:

```python
co_datos_exportar(dataset_id="jbjy-vk9h", nombre_archivo="organismos",
                  donde="fecha_de_firma >= '2026-08-07'",
                  agrupar_por="nit_entidad, nombre_entidad",
                  metricas="count(*) as contratos, sum(valor_del_contrato) as valor")
```

Es la vía para una agregación con más grupos de los que caben en una respuesta:
pedirla en CSV no evita el presupuesto de tokens, así que una tabla de 2.000
organismos obligaba a repetir las consultas contra la API a mano. Se pagina por
las claves de grupo, el único orden estable, y el estructurado trae `agrupado:
true`. El total de grupos se cuenta anidando; si ese conteo falla, se pagina
hasta agotar la fuente y la respuesta dice que la garantía es esa y no un conteo
previo.

### `co_geo_limites`

Límites municipales o departamentales como GeoJSON, para dibujar mapas.

| Parámetro | Tipo | Defecto | Notas |
|---|---|---|---|
| `nivel` | string | `"municipio"` | `municipio` o `departamento`. |
| `codigo` | string | `""` | DIVIPOLA de 2 dígitos (departamento) o 5 (municipio). |
| `departamento` | string | `""` | Nombre, con tilde o sin ella. |
| `guardar` | string | `""` | Nombre de fichero: escribe un `.geojson` bajo `CO_EXPORT_DIR`. |

**La geometría va en el contenido estructurado**, no en el markdown: un polígono
no se lee en una tabla y llenaría el presupuesto de tokens. El cuerpo trae el
resumen —código, nombre y extensión de cada geometría—.

Por encima de **200 geometrías** hay que acotar o usar `guardar`. Sin filtro son
1.122 polígonos, que en una respuesta revientan al cliente.

Con `nivel="departamento"` agrupa los municipios de cada uno en un MultiPolygon.
**No es una disolución real**: fusionar los polígonos y borrar las aristas
internas necesitaría una librería de geometría. Para recortar, rellenar o
encuadrar es equivalente; si trazas el borde verás las divisiones municipales.
El sobre lo advierte.

#### De dónde sale, y por qué importa

**Sigue sin haber endpoint oficial utilizable, pero ya no porque el IGAC esté
caído.** Su servicio nacional —`atlas/politicoadministrativo`— **volvió a
responder** el 05-nov-2026 después de meses de HTTP 500: contesta 200, ArcGIS
Server 11.3, «División Político-Administrativa» del Atlas de Colombia Edición
2024. Se sondeó entero y no alcanza:

| Lo que hace falta | Lo que hay |
|---|---|
| Capa municipal (1.122 polígonos) | Ninguna. Seis capas: transporte, distritos, capitales, áreas metropolitanas y `Departamento` |
| `FeatureServer` para consultar por atributo | No existe: la extensión no está instalada, y lo avisa con un HTTP 200 y el error en el cuerpo. Solo `MapServer` sobre caché de teselas |
| Consultas que respondan | A medias: 2 de 5 volcando la capa entera (33 MB en ~9 s), 1 de 5 paginando —`resultOffset>0` no funcionó ni una vez—. El resto, 503 «Wait timeout for the request exceeded» a los 60 s |
| Campos del MGN | `DeCodigo`/`DeNombre`, que no casan con `DPTO_CCDGO`/`DPTO_CNMBR` |
| 33 departamentos de DIVIPOLA | 33 registros y los totales cuadran, pero sobra «Area en Litigio Cauca - Huila» (`00`) y falta **Bogotá D.C. (`11`)**. Intersección: 32 |

Ese último es el que habría pasado la revisión: 33 contra 33 **cuadra**, pero el
IGAC no considera Bogotá un departamento sino un distrito, así que unir por
código habría dejado la capital sin contorno y metido a cambio un área en
litigio, sin que ningún recuento lo delatara.

Las capas municipales temáticas que sí existen —`atlas/potmunicipal`,
`ordenamientoterritorial/clasificacionsegunley617del2000`— fallaron 6 de 6
consultas, incluso pidiendo **un** municipio sin geometría. La carpeta `limites`
solo tiene territorios cedidos, y de las 952 capas de `carto` ninguna es
municipal. `datos.gov.co` tampoco los publica: buscar con `only=map` y
`only=geo` devuelve cero.

Así que se sigue usando una **réplica pública del Marco Geoestadístico Nacional
2018 del DANE**, capa municipal política simplificada, configurable con
`CO_GEOMETRIA_URL`. No es un respaldo: es la **única** fuente de los 1.122
polígonos. Se descarga una vez y se cachea en disco 24 h, así que después
funciona sin red — y sirve el país entero en 0,9 s, contra los 60 s que el IGAC
tarda en rendirse.

El adaptador **valida la forma antes de fiarse**: que sea un FeatureCollection,
que traiga ~1.122 municipios y que tenga `MPIO_CCNCT`. Si la réplica cambia,
falla con un mensaje claro en vez de dibujar un mapa con agujeros.

Y distingue dos formas de quedarse corto, porque llevan a arreglos distintos.
Si la colección trae pocos rasgos **con** los campos del MGN, la réplica cambió
de contenido y eso es lo que dice. Si no trae los campos, lo que hay al otro
lado de `CO_GEOMETRIA_URL` no es el MGN —la trampa fácil es apuntarla a la capa
departamental del IGAC, que también es un FeatureCollection de polígonos—, y
entonces el mensaje nombra los campos que faltan y señala la variable en vez de
culpar a la réplica, que mandaría a revisar donde no está el problema.

Y hay pruebas de contrato: una comprueba la réplica a diario, otra que los
códigos crucen con DIVIPOLA, y otras tres vigilan al IGAC — **que responda y que
siga sin publicar capa municipal**, que es la condición real para migrar. El día
que esa prueba falle, toca escribir `adapters/arcgis.py`.

Es un corte de **2018**: los municipios creados después no están. Falta Nuevo
Belén de Bajirá, que en DIVIPOLA sí existe.

**Está muy simplificada**: mediana de **10 vértices por municipio**, y el 48 %
tiene menos de diez. San Andrés son 5 puntos. Eso basta para colorear un mapa
nacional —el contorno del país se reconoce— pero **no sirve para medir áreas ni
para resolver si un punto cae dentro** cerca de un límite. Cada respuesta lo
advierte.

---

## Registro mercantil y societario

### `co_dossier_documento`

**Empieza por aquí cuando te pregunten por una empresa.** Cruza todas las
fuentes que admiten un documento y devuelve una fila por ámbito.

| Parámetro | Defecto | Notas |
|---|---|---|
| `documento` | — | NIT sin dígito de verificación, o cédula. Solo números. |
| `finalidad` | `""` | Obligatoria si el documento es de una persona natural. |
| `formato` | `"tabla"` | |

Lo que mira, y en este orden: matrícula en el RUES, contratos en SECOP II,
estados financieros de Supersociedades, presencia en las 10.000 más grandes,
multas de SECOP I, antecedentes del SIRI y responsabilidad fiscal. Si el documento
es de una persona natural, también si figura como expuesta políticamente (PEP) y
cuántas declaraciones de conflictos de interés ha presentado.

Esas dos últimas **no son faltas**, y la respuesta lo dice en la propia línea: una
es ocupar un cargo, y la otra, cumplir la ley que obliga a declarar.

**Su valor no está en lo que encuentra** —muchas veces casi nada— sino en que
enumera lo que miró, de modo que un cero se pueda interpretar. Y dice
explícitamente lo que **no** sabe mirar: procesos judiciales, Registraduría,
RUNT, lo que alguien debe en el SIMIT y el Boletín de Deudores Morosos no tienen
API abierta.

Cada bloque falla por su cuenta: si Supersociedades no responde, esa línea dice
«no consultable» y el resto sale igual. «No consultable» y «0 registros» son
informaciones distintas y no se confunden.

**Si el RUES dice que el documento es de una persona natural, pide finalidad
aunque el número parezca un NIT de empresa.** 517.527 personas naturales figuran
con clase de identificación `NIT`, así que la forma del número no decide.

### `co_empresas_buscar`

| Parámetro | Defecto | Notas |
|---|---|---|
| `nombre` | `""` | Razón social: todas las palabras, enteras, en cualquier orden y con o sin tildes. |
| `documento` | `""` | Se busca en `nit` **y** en `numero_identificacion`. |
| `estado` | `""` | `ACTIVA`, `CANCELADA`… resuelto contra los valores reales. |
| `camara` | `""` | Va sin la palabra «Cámara»: `MEDELLIN PARA ANTIOQUIA`. |
| `solo_juridicas` | `True` | A `False` abre las personas naturales y **exige `finalidad`**. |
| `limite` | 20 | Tope 100. |
| `detalle` | `"resumen"` | |

Hace falta `nombre` o `documento`: sin ninguno, el error manda a
`co_datos_agregar` sobre `c82u-588k`, que explora sin identificar a nadie.

**Filtra `estado="ACTIVA"` si lo que quieres son empresas vivas.** Una fila es
una matrícula y 5.091.481 de 9.436.330 están canceladas.

### `co_empresas_ficha`

| Parámetro | Defecto |
|---|---|
| `documento` | — |
| `finalidad` | `""` |

Matrícula, forma jurídica, estado, cámara y fecha, más dos extras calculados:
cuántos establecimientos hay a su nombre y en qué años apareció en las 10.000
más grandes. Los extras son de cortesía: si fallan, la ficha sale sin ellos.

Si el documento no tiene matrícula, **no concluye que no exista**: puede ser una
entidad pública, que no se matricula en cámara de comercio. La respuesta manda a
comprobarlo en SECOP.

### `co_empresas_estados_financieros`

| Parámetro | Defecto | Notas |
|---|---|---|
| `documento` | — | |
| `anio` | 0 | Sin año, todos los cortes disponibles. |
| `limite` | 30 | Tope 100 **por cada uno de los dos datasets**. |

Pide solo los conceptos agregados —activos, pasivos, patrimonio, ingresos,
ganancia bruta y resultado— de los cientos que tiene la taxonomía, y fija
`periodo = 'Periodo Actual'` para que cada corte no salga duplicado con su
comparativo.

**Un resultado vacío no significa que la empresa no opere.** Los bancos y las
aseguradoras reportan a la Superfinanciera: Bancolombia no tiene una sola fila
aquí, y la respuesta lo dice con ese ejemplo.

**La fuente no declara la escala de los importes.** Parecen miles de pesos, pero
es una inferencia y la respuesta la marca como tal.

### `co_empresas_ranking`

| Parámetro | Defecto | Notas |
|---|---|---|
| `anio` | 0 | Sin año toma el más reciente **y lo dice**. |
| `metrica` | `"ingresos"` | `ingresos`, `activos`, `patrimonio`, `ganancia`. |
| `macrosector` | `""` | |
| `departamento` | `""` | Departamento del domicilio. |
| `limite` | 20 | Tope 100. |

**Los importes están en billones de pesos** y vienen como texto («$ 100.59»).
El orden se hace sobre el importe limpiado, no sobre el texto: ordenar por el
texto tal cual pondría «$ 9.03» por encima de «$ 100.59», y en silencio.

**No es la lista de las empresas más grandes del país**, sino de las que
reportan a Supersociedades.

---

## Sanciones y antecedentes

Las cuatro fuentes juntas suman menos de 45.000 filas, y tres de ellas no sirven
para lo que su título sugiere. Cada respuesta lleva las cifras que lo explican.
**Ninguna consulta de esta familia devuelve un cero desnudo.**

### `co_integridad_screening`

| Parámetro | Defecto | Notas |
|---|---|---|
| `documento` | — | |
| `finalidad` | `""` | Obligatoria si no es un NIT de persona jurídica. |
| `limite` | 10 | Tope 50 por fuente. |

Devuelve dos tablas: **las fuentes consultadas**, con cuántas coincidencias hay
en cada una, y **las coincidencias**. La primera es el punto: deja escrito el
alcance de la búsqueda.

SECOP II aparece en la lista marcado como «no cruzable por documento», porque su
tabla de sanciones publica un código interno de la plataforma y no el NIT. Para
mirarla hace falta el nombre, con
`co_integridad_sanciones_contratacion`.

### `co_integridad_disciplinarias`

| Parámetro | Defecto | Notas |
|---|---|---|
| `documento` | `""` | |
| `nombre` | `""` | Se busca en las cuatro columnas de nombre del SIRI. |
| `entidad` | `""` | Entidad donde ocurrió la sanción. |
| `finalidad` | `""` | **Siempre obligatoria.** |
| `limite` | 20 | Tope 100. |

Buscar por nombre **devuelve homónimos** y sin el documento no hay forma de
distinguirlos. Confundir a dos personas aquí es grave, así que la respuesta lo
advierte en vez de dejarlo implícito.

De 42.124 sanciones, 18 son a contratistas: para verificar a un proveedor del
Estado, esta fuente está vacía en la práctica.

### `co_integridad_panorama`

| Parámetro | Defecto | Notas |
|---|---|---|
| `agrupar_por` | `"calidad"` | `calidad`, `entidad`, `departamento`, `sancion`, `autoridad`, `inhabilidad`, `cargo`. |
| `limite` | 20 | Tope 100. |

**No pide finalidad.** Es la alternativa que el motor de privacidad ofrece
cuando bloquea una consulta nominal, y existe para que esa alternativa sea real:
la pregunta «qué sanciona la Procuraduría y a quién» se responde aquí entera,
sin devolver un solo nombre.

Una fila es una **sanción**, no una persona: una misma persona puede tener
varias.

### `co_integridad_sanciones_contratacion`

| Parámetro | Defecto | Notas |
|---|---|---|
| `documento` | `""` | Solo sirve para SECOP I. |
| `nombre` | `""` | **Sin él no se mira SECOP II**, y se avisa. |
| `finalidad` | `""` | Si el documento es de una persona natural. |
| `limite` | 20 | Tope 50 por plataforma. |

Las dos plataformas publican cosas distintas: SECOP I trae el documento del
contratista y SECOP II solo el nombre. En SECOP II se filtran los comentarios
negativos y publicados, que son 55 y 145 de 588 filas respectivamente.

SECOP I ya no es la plataforma vigente, así que sus 1.716 multas no recogen nada
reciente. Un cero no es constancia de nada.

---

## Educación

### `co_educacion_saber11`

| Parámetro | Defecto | Notas |
|---|---|---|
| `agrupar_por` | `"departamento"` | `departamento`, `municipio`, `colegio`, `naturaleza`, `jornada`, `estrato`, `educacion_madre`. |
| `periodo` | `""` | Año+semestre pegados (`20224`). Sin él, la última aplicación masiva. |
| `area` | `"global"` | `global`, `lectura`, `matematicas`, `sociales`, `naturales`, `ingles`. |
| `departamento` | `""` | Departamento del colegio. |
| `minimo_estudiantes` | 20 | Grupos más pequeños se descartan. |
| `limite` | 20 | Tope 100. |

**Solo agregado.** La fuente es microdato individual con género, fecha de
nacimiento, estrato y escolaridad de los padres; aquí no existe el camino para
pedir la fila de un estudiante.

`minimo_estudiantes` no es cosmética: un promedio sobre tres personas no es
comparable con uno sobre mil, y además se acerca a identificar a quien lo
compone.

**Los periodos acabados en 4 y en 1 son poblaciones distintas**: octubre con
~1,1 M de estudiantes y marzo con ~15 mil, sobre todo repitentes y validantes.
Promediarlos juntos mezcla las dos.

Y una advertencia que no es técnica: **agrupar por `estrato` o
`educacion_madre`** hace visible en una llamada que el puntaje mide sobre todo
origen social, así que ordenar colegios por promedio no los ordena por calidad.

### `co_educacion_indicadores`

| Parámetro | Defecto | Notas |
|---|---|---|
| `municipio` | `""` | |
| `departamento` | `""` | |
| `anio` | 0 | Sin año, el más reciente, y lo dice. |
| `indicador` | `""` | Con él, ranking de municipios; sin él, ficha completa. |
| `limite` | 25 | Tope 100. |

Indicadores válidos: `cobertura_neta`, `cobertura_bruta`, `desercion`,
`aprobacion`, `reprobacion`, `repitencia`, `poblacion_5_16`,
`tasa_matriculacion`, `tamano_grupo`.

**La cobertura bruta pasa de 100 % con normalidad** —Medellín 2023 estaba en
107,16 %— porque cuenta matriculados de cualquier edad sobre la población del
rango teórico. La neta es la que no puede pasar de 100.

`poblacion_5_16` es la única población municipal del servidor y **no sirve de
denominador** para tasas de criminalidad: no es población total y el rango de
edad no coincide.

---

## Territorio

### `co_territorio_desempeno`

| Parámetro | Defecto | Notas |
|---|---|---|
| `municipio` | `""` | |
| `departamento` | `""` | |
| `anio` | 0 | Sin año, el último con datos (2020). |
| `indicador` | `"mdm"` | `mdm`, `gestion`, `resultados`, `dotaciones`. |
| `limite` | 25 | Tope 100. |

**El MDM solo se compara dentro del mismo grupo de dotaciones iniciales.** Un
municipio con hospital y universidad no parte de donde parte uno sin acueducto,
así que un ranking nacional mezcla cosas que el índice no pretende comparar.
`indicador="dotaciones"` devuelve el grupo de cada municipio.

**La serie se paró en 2020** aunque la ficha del dataset diga que se actualizó en
2022.

---

## Presupuesto público

SECOP enseña lo que una entidad **contrata**. Esto es todo lo que tiene para gastar y
lo que ha hecho con ello, con la nómina, las transferencias y la deuda, que no pasan
por ningún contrato. Son dos fuentes que no se tocan: el CUIPO de la Contraloría para
lo territorial y el Presupuesto General de la Nación para lo nacional.

| Columna | Qué es |
|---|---|
| `presupuesto_inicial` | Lo aprobado al empezar el año. |
| `presupuesto` | El vigente, con las adiciones y los recortes del año. |
| `comprometido` | Lo contratado o reservado. Ya tiene dueño. |
| `obligado` | Lo recibido, que hay que pagar. |
| `pagado` | Lo que salió de caja. |
| `pagado_de_años_anteriores` | Reservas y cuentas por pagar. Va aparte y no entra en los porcentajes. |

**Todo acumula desde enero.** Los trimestres y los meses no se suman entre sí, y a
mitad de año cualquier ejecución parece baja. La respuesta avisa cuando el corte no
es el del año cerrado.

**Las regalías no están en ninguna de las dos.** Van en un presupuesto propio, de dos
años; los proyectos están en `mzgh-shtp`.

#### Cómo se nombra una entidad territorial

Por su nombre («Guaduas», «Gobernación de Boyacá», «Hospital San José»), por su
DIVIPOLA (`25320`; `25` para el departamento), por su NIT o por su código del CHIP
(`212025320`). El nombre se resuelve contra el directorio de la Contaduría, que son
4.516 entidades, y la respuesta dice siempre cuál eligió y qué otras se llaman igual.

Si no hay una que se imponga, **pregunta en vez de elegir**: hay cuatro municipios
La Unión y tres San Francisco, y contestar sobre otro es peor que no contestar. Se
arregla con `departamento` o con el código, que va en el propio error.

### `co_presupuesto_ejecucion`

| Parámetro | Defecto | Notas |
|---|---|---|
| `entidad` | `""` | Obligatoria, salvo para comparar municipios o departamentos. |
| `departamento` | `""` | Desempata entre homónimos; al comparar, deja solo los suyos. |
| `anio` | 0 | Desde 2023. Con él, `desglose="anio"` da sus trimestres. |
| `trimestre` | 0 | De 1 a 4. Sin él, el último publicado. |
| `desglose` | `"anio"` | Ver abajo. |
| `orden` | `"presupuesto"` | Al comparar: `presupuesto`, `mayor_ejecucion` o `menor_ejecucion`. |
| `limite` | 25 | Tope 200. |
| `offset` | 0 | |
| `formato` | `"tabla"` | |

| `desglose` | Qué responde |
|---|---|
| `anio` | Una fila por año: presupuesto, comprometido, obligado, pagado y recaudado. |
| `concepto` | En qué se va: personal, bienes y servicios, transferencias, deuda, inversión. |
| `sector`, `programa`, `producto` | Para qué: salud, transporte, educación… con la clasificación del DNP. |
| `fuente` | De dónde sale la plata que se gasta. |
| `ingresos` | De qué se esperaba recibir y cuánto ha entrado. |
| `municipios`, `departamentos` | Los compara a todos en el mismo corte. Con `entidad`, dice además en qué puesto queda. |

```python
co_presupuesto_ejecucion(entidad="Guaduas")
co_presupuesto_ejecucion(entidad="Guaduas", desglose="sector")
co_presupuesto_ejecucion(desglose="municipios", departamento="Cundinamarca",
                         orden="menor_ejecucion", entidad="Guaduas")
```

**El presupuesto del año son dos de seis bolsillos.** La fuente trae juntos lo del año
y lo que quedó de los anteriores, y no dice cuál es cuál. Se midió: el presupuesto de
gastos y el de ingresos tienen que dar lo mismo, y con los bolsillos 1 y 4 cuadran al
peso en 829 de 1.103 municipios; con todos juntos, en 91.

**Los reportes traen errores y la respuesta los señala.** A diciembre de 2025, 24
municipios figuraban con más comprometido que presupuesto, que la ley no permite. Antes
que un exceso, suele ser un número mal reportado.

**«Gastos de personal» es solo la planta.** Los contratistas por prestación de servicios
se pagan por inversión. Para contarlos está
[`co_empleo_publico`](#co_empleo_publico).

### `co_presupuesto_nacion`

| Parámetro | Defecto | Notas |
|---|---|---|
| `entidad` | `""` | Nombre o sigla: «SENA», «ICBF», «MinTIC», «Fiscalía». |
| `sector` | `""` | «Educación», «Defensa»… |
| `tipo` | `""` | `funcionamiento`, `deuda` o `inversion`. |
| `anio` | 0 | Desde 2019. |
| `mes` | `""` | «noviembre», «nov» u `11`. Sin él, el último publicado de cada año. |
| `desglose` | `"anio"` | `anio`, `mes`, `sector`, `entidad`, `tipo`, `concepto` o `rubro`. |
| `limite` | 25 | Tope 200. |
| `offset` | 0 | |
| `formato` | `"tabla"` | |

```python
co_presupuesto_nacion()                                    # el país, año por año
co_presupuesto_nacion(entidad="SENA", desglose="concepto") # en qué se va lo del SENA
co_presupuesto_nacion(mes="noviembre")                     # todos los años a la misma altura
```

**No lo sumes con lo territorial.** Incluye lo que la Nación les gira a municipios y
departamentos, que lo vuelven a gastar en su propio presupuesto.

**La historia está escrita con la estructura de hoy.** El ICBF figura en el sector
Igualdad desde 2019, cuando ese ministerio no existía, así que un total por sector no
coincide con los documentos de la época. Las entidades se siguen por su código: cuatro
de 245 han cambiado de nombre.

No están las empresas del Estado, como Ecopetrol.

---

## Empleo público

### `co_empleo_publico`

| Parámetro | Defecto | Notas |
|---|---|---|
| `entidad` | `""` | Se nombra [como en el presupuesto](#cómo-se-nombra-una-entidad-territorial). Sin ella, la planta del país por tipo de entidad. |
| `departamento` | `""` | Desempata entre homónimos. |
| `fecha` | `""` | `YYYY-MM-DD`: el día en que se cuentan los contratistas. Sin ella, el del corte de la planta. |
| `formato` | `"tabla"` | |

```python
co_empleo_publico(entidad="Guaduas")
```

Junta las dos mitades de «cuánta gente trabaja ahí», que ninguna fuente tiene
completa: la **planta** la publica Función Pública desde el SIGEP, y los
**contratistas** por prestación de servicios están en SECOP II. Se unen por NIT.

**Son conteos.** No da nombres, y tampoco sueldos: la fuente trae un salario promedio
que es cero en 116 entidades y queda por debajo del mínimo en 898.

**La planta es una foto** de septiembre de 2026, no una serie, y no incluye uniformados
ni docentes: el Ejército figura con 4.494 personas.

**Bogotá no reporta al SIGEP**, usa su propio sistema (SIDEAP). Cuando los contratistas
pasan de veinte veces la planta la respuesta no da la proporción y dice por qué: con las
12 personas que figuran en Bogotá salían 260.800 contratistas por cada 100 empleados.

---

## Macro

### `co_macro_trm`

| Parámetro | Defecto | Notas |
|---|---|---|
| `fecha` | `""` | Excluyente con el rango. |
| `desde` / `hasta` | `""` | |

Sin argumentos, la última TRM certificada. Con `fecha`, **busca el rango de
vigencia que la contiene**: una TRM rige varios días cuando hay fin de semana o
festivo, así que preguntar por un domingo devuelve la tasa del viernes y la
respuesta lo aclara.

### `co_macro_convertir`

| Parámetro | Defecto | Notas |
|---|---|---|
| `monto` | — | Número, sin separadores. |
| `fecha` | — | `YYYY-MM-DD`, con el año primero. |
| `hacia` | `"usd"` | `usd` o `cop`. |

Es la segunda unidad para los montos de SECOP, que son nominales. **No es
deflactar**: el dólar también cambia de valor, así que dos cifras en dólares de
años distintos siguen sin ser comparables en poder de compra. Para eso está
[`co_macro_deflactar`](#co_macro_deflactar), y la respuesta lo dice cada vez.

La fecha importa: mil millones de pesos son 271 mil dólares en 2015 y 229 mil en
2024, y la diferencia no dice nada del contrato.

### `co_macro_deflactar`

| Parámetro | Defecto | Notas |
|---|---|---|
| `montos` | — | De periodo a cifra, todos en una llamada. El periodo es un año, un mes o una fecha. |
| `a_pesos_de` | `""` | Año o mes de destino. Sin él, el último IPC publicado. |
| `formato` | `"tabla"` | |

```python
co_macro_deflactar(montos={"2023": 51503601707, "2026-05": 80000000}, a_pesos_de="2026")
```

Un año vale el **promedio** de sus meses y no diciembre, porque un presupuesto se gasta
a lo largo del año. Con dos montos o más, la respuesta añade cuánto cambió cada uno
respecto al primero, en nominal y en real.

El índice es el **total nacional**. El DANE no lo publica por API, así que viene del
Banco Mundial, y coincide con el del DANE a dos decimales en los diciembres de 2019 a
2024. Llega con meses de retraso: el 26-dic-2026 el último era julio, y lo que caiga
después sale sin convertir y dicho.

Mide lo que compra un hogar. Para el costo de una obra el DANE tiene índices propios, que
tampoco publica por API.

### `co_macro_tasas`

| Parámetro | Defecto | Notas |
|---|---|---|
| `descripcion` | `""` | Producto; resuelto contra los valores reales. |
| `desde` / `hasta` | `""` | |
| `limite` | 20 | Tope 100. |

**Hace falta al menos `desde` o `descripcion`**: la fuente tiene 2.102.178 filas
y sin filtro la agregación hace un recorrido completo y agota el tiempo.

La tasa es un **promedio simple** de lo que reportó cada entidad, no la tasa del
sistema: esa se pondera por el monto captado, que va en la columna de al lado.
Una entidad pequeña con tasa alta pesa aquí lo mismo que un banco grande.

---

## Recursos MCP

| URI | Contenido |
|---|---|
| `co://secop/datasets` | Los 49 datasets de SECOP del registro, con su unidad de análisis y notas. |
| `co://secop/joins` | Joins verificados entre datasets. |
| `co://atribuciones` | Cadenas de atribución exactas que exige el facet de Socrata. |
| `co://privacidad/politica` | La política vigente, las finalidades admitidas y qué fuentes traen personas. Se puede leer **sin provocar un error**. |
| `co://fuentes/familias` | Las diecisiete familias del registro con la unidad de análisis de cada dataset. |
| `co://sin-fuente-abierta` | Lo que el servidor **no** puede responder y por qué: población municipal, sueldos, IPC por ciudad, expediente judicial. |
