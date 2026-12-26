# Recetas

Secuencias que funcionan, con las trampas que tiene cada una. Todas las cifras
de esta página se obtuvieron ejecutándolas contra la fuente.

Dos reglas que atraviesan todo:

1. **Cuenta antes de traer.** `detalle="conteo"` cuesta ~200 tokens; un volcado
   de filas, miles. Y el conteo te dice si el filtro está bien antes de gastar.
2. **Para cifras agregadas usa las herramientas de agregación**, no sumes filas.
   Solo puedes sumar con seguridad cuando el sobre dice `devueltos == total`.

---

## Contratos de una persona natural

El caso incómodo: solo tienes un nombre. Cada rombo de aquí es un sitio donde se
puede dar por buena una cifra equivocada.

```mermaid
flowchart TD
    inicio["Solo tienes un nombre"] --> conteo["buscar_contratos con proveedor<br/>detalle='conteo'"]
    conteo --> cuantos{"¿cuántos<br/>contratos?"}
    cuantos -->|"cero"| apellidos["Quita palabras: la fuente puede<br/>tener un solo nombre o un apellido"]
    apellidos --> conteo
    cuantos -->|"alguno"| agrupa["Agrupa por documento_proveedor"]
    agrupa --> cedulas{"¿cuántas<br/>cédulas salen?"}
    cedulas -->|"más de una"| homonimos["Son homónimos distintos.<br/>Elige la cédula ANTES de sumar nada"]
    cedulas -->|"una"| perfil["perfil_proveedor con la cédula:<br/>agregado exacto del servidor"]
    perfil --> estados["Mira los estados de los contratos"]
    estados --> borrador{"¿hay alguno<br/>en Borrador?"}
    borrador -->|sí| resta["No están firmados y su valor_pagado es 0.<br/>Réstalos si quieres contratación real"]
    borrador -->|no| citable["Cifra citable"]
    resta --> citable
```

```python
co_secop_buscar_contratos(proveedor="<nombre completo>", detalle="conteo")
→ 12 contratos
```

**Las palabras que escribes se exigen todas.** El orden y las tildes dan igual,
pero si la fuente la registró sin el segundo nombre, el nombre completo da cero.
Quita palabras antes de concluir que no tiene contratos:

```python
co_secop_buscar_contratos(proveedor="<los dos apellidos>", detalle="conteo")
→ 36 contratos    ← incluye otros homónimos de apellido
```

La respuesta enumera los nombres que casaron y cuántos contratos tiene cada uno,
así que se ve enseguida si son de una persona o de once.

**Confirma que es una sola persona.** Dos personas pueden llamarse exactamente
igual, y eso el nombre no lo enseña. Agrupa por documento, con el nombre tal como
salió en la respuesta anterior:

```python
co_datos_agregar(dataset_id="jbjy-vk9h",
                 agrupar_por="documento_proveedor",
                 metricas="count(*) as contratos, sum(valor_del_contrato) as valor",
                 donde="proveedor_adjudicado = '<nombre tal como salió>'")
→ una sola fila: una cédula · 12 contratos · $547.285.071
```

**Con la cédula, usa el perfil.** Es exacto y agrega del lado del servidor:

```python
co_secop_perfil_proveedor(documento="<cédula>")
→ 12 contratos · $547.285.071, desglosado por entidad contratante
```

**Antes de citar el total, mira los estados.** En este caso el contrato de mayor
valor ($93.192.634, ANLA) está en `Borrador`: no está firmado, no tiene
`fecha_de_firma` y su `valor_pagado` es 0 — pero sí suma en el total. La cifra
de contratación real baja a unos $454 millones.

---

## Contratos de una entidad

Nunca busques por el nombre que crees que tiene. Resuélvelo primero:

```python
co_secop_resolver_entidad(nombre="invias")
→ nombre canónico + NIT
```

Y luego filtra **por NIT**, que es exacto y mucho más rápido que un `like`:

```python
co_secop_buscar_contratos(nit_entidad="<el NIT>", detalle="conteo")
```

Por qué importa: varias entidades se registran con su sigla y nada más, otras
llevan puntuación rara —`RADIO TELEVISION NACIONAL DE COLOMBIA.` con punto
final— y otras no están en el dataset de contratos en absoluto.

---

## Totales por territorio o dimensión

No traigas filas para sumar:

```python
co_secop_agregar(agrupar_por="departamento", metrica="valor", limite=10)
```

`agrupar_por` admite `departamento`, `entidad`, `modalidad`, `proveedor`,
`sector`, `tipo`, `estado`. Para cualquier otra dimensión, baja a
`co_datos_agregar` sobre `jbjy-vk9h`.

Acota siempre que puedas: una agregación sin filtro hace *full scan* sobre 5,9 M
de filas y puede agotar el tiempo. El sobre lo advierte.

**Los montos son nominales.** Comparar $575.132 de 2018 con $93 millones de 2026
no dice nada hasta [pasarlos a pesos de una misma fecha](#comparar-montos-de-años-distintos).

### Y antes de dar una suma de dinero, acótala

```python
co_secop_agregar(agrupar_por="departamento", metrica="valor")
```

devuelve cifras dominadas por errores de digitación: **9 contratos aportan el
94 % de la suma** de todo SECOP II. El servidor te lo advierte con los números
de tu filtro, pero no decide por ti.

Lo que **no** funciona es filtrar por estado. Aunque el 97 % de los atípicos
está en `Cancelado` o `Borrador`, los 83 que sobreviven siguen arrastrando el
total. Lo que funciona es acotar por magnitud:

```python
co_secop_buscar_contratos(valor_max=1000000000000, detalle="conteo")
→ 5.955.101 contratos · $997,5 billones
```

O medir lo que de verdad se movió, que en los atípicos es cero:

```python
co_datos_agregar(dataset_id="jbjy-vk9h", agrupar_por="departamento",
                 metricas="sum(valor_pagado) as pagado",
                 donde="valor_pagado > 0")
→ 2.826.295 contratos · $251,6 billones
```

---

## Contar cuántos, no cuánto tiene cada uno

Hay una pregunta que parece la misma y no lo es. «Cuántos contratos tiene cada
proveedor que repite» y «cuántos proveedores repiten» se escriben casi igual, y
solo la primera se puede responder con `teniendo`:

```python
co_datos_agregar(dataset_id="jbjy-vk9h", agrupar_por="documento_proveedor",
                 metricas="count(*) as n", teniendo="count(*) > 1")
→ una fila por persona, con su número de contratos
```

`count(*)` con `having` cuenta **dentro** de cada grupo. Para contar los grupos
que ese filtro deja hay que agregar sobre el resultado, y eso es `luego`:

```python
co_datos_agregar(dataset_id="jbjy-vk9h", agrupar_por="documento_proveedor",
                 metricas="count(*) as n", teniendo="count(*) > 1",
                 luego="count(*) as personas, sum(n) as contratos")
→ personas: 130.720   contratos: 293.546
```

La segunda etapa recibe como tabla el resultado de la primera: sus columnas son
los **alias** de `metricas` (`n`), no los campos del dataset. Nombrar ahí
`documento_proveedor` o `valor_del_contrato` da un 400.

### Un ejemplo que cambia la respuesta

Contratistas persona natural con prestación de servicios firmada en 2026:

```python
donde = "fecha_de_firma >= '2026-01-01'
         AND tipodocproveedor = 'Cédula de Ciudadanía'
         AND tipo_de_contrato = 'Prestación de servicios'"
```

| Pregunta | `teniendo` | `luego` | Resultado |
|---|---|---|---|
| ¿Cuántas personas repiten? | `count(*) > 1` | `count(*) as personas` | **130.720** de 483.073 |
| ¿Y en más de una entidad? | `count(distinct nit_entidad) > 1` | `count(*) as personas` | **41.413** |

La diferencia entre esas dos cifras es todo el análisis: el 27 % que repite lo
hace casi siempre **dentro de la misma entidad** —renovaciones y contratos
cortos encadenados—, y solo un 8,6 % cruza entidades. Sin `luego` no hay forma
de separarlas, y quien mire solo la primera concluirá otra cosa.

Ojo con la unidad: agrupar por `nit_entidad` funde organismos que contratan por
separado —las 34 secretarías de Bogotá comparten NIT, el SENA tiene 78 centros—,
así que tiende a subcontar. Pero **no es un piso**: el mismo NIT está cargado con
y sin dígito de verificación (`899999061` y `8999990619` son Bogotá; `899999034`
y `8999990341`, el SENA), y eso infla el conteo en sentido contrario. Son 92
parejas que tocan el 28,9 % de los contratos de 2026: al fusionarlas, ese 41.413
baja a 41.070. Las herramientas de SECOP ya buscan las dos formas cuando filtras
por NIT; si agrupas por `nit_entidad` en `co_datos_agregar`, la fusión te toca a
ti. Declara siempre qué unidad elegiste.

---

## La historia completa de un contrato

```python
co_secop_detalle_contrato(id_contrato="CO1.PCCNTR.9003698")
```

Una llamada devuelve el contrato, sus modificaciones y la URL pública de
verificación en `community.secop.gov.co`.

Distingue tres respuestas que se parecen y no son lo mismo:

- *«Sin modificaciones registradas»* — se consultó y no hay.
- *«No se pudieron consultar las adiciones: la fuente falló»* — no se sabe.
- `[NO_ENCONTRADO]` — el contrato no existe.

---

## Explorar un dataset que no conoces

```python
co_datos_buscar_datasets(consulta="...", entidad="DANE")
co_datos_describir_dataset(dataset_id="<id>")     ← SIEMPRE antes de filtrar
co_datos_consultar(dataset_id="<id>", detalle="conteo", donde="...")
co_datos_consultar(dataset_id="<id>", detalle="resumen", limite=20)
```

El paso de esquema no es opcional: los nombres técnicos vienen truncados y sin
acentos, y `valor_pendiente_de` es «Valor Pendiente de Amortizacion». Sin el
nombre legible no hay forma de adivinarlo.

Si `entidad` es una de las siglas conocidas, el servidor la traduce a la cadena
de atribución literal. Con cualquier otra, pásala completa: el facet no acepta
fragmentos.

---

## Cruzar con territorio

```python
co_geo_divipola(consulta="Medellin")        → cod_mpio 05001 + coordenadas
```

Escribe el nombre con tilde o sin ella, da igual. Y **conserva el código como
texto**: `05001` con el cero delante. Convertirlo a entero rompe el join contra
cualquier otra fuente territorial.

Para auditar la calidad de las coordenadas oficiales:

```python
co_geo_cotejar_coordenadas(limite=15)
→ 1.122 municipios cotejados, 1.104 cabeceras, discrepancias > ~1 km
```

Una discrepancia grande no implica error: las áreas no municipalizadas y los
municipios con cabecera trasladada aparecen ahí legítimamente.

---

## Sacar los datos del servidor

**Para procesarlos en un cliente MCP**, no hace falta pedir nada: toda respuesta
lleva `datos` y `_meta` por el canal estructurado del protocolo, con las filas ya
tipadas. Las coordenadas llegan como `float`, no como el texto con coma decimal
del origen.

**Para copiar y pegar**, pide el formato:

```python
co_secop_buscar_contratos(departamento="Chocó", limite=100, formato="csv")
```

El cuerpo sale en un bloque cercado, así que se copia limpio; el sobre sigue
debajo con la procedencia y la URL reproducible.

**Para volúmenes**, exporta a disco. Pagina hasta agotar el filtro, así que no
está sujeto al presupuesto de tokens:

```python
co_datos_exportar(dataset_id="jbjy-vk9h", nombre_archivo="contratos_choco",
                  donde="departamento = 'Chocó'", max_filas=50000)
```

Tres cosas que conviene saber:

- Es la **única herramienta que escribe**, y el fichero va siempre bajo
  `CO_EXPORT_DIR`. `nombre_archivo` es un nombre, no una ruta.
- Si se alcanza `max_filas` antes que el total, **el fichero queda incompleto y
  la respuesta lo dice**. Compruébalo antes de analizar lo exportado.
- El CSV lleva BOM para Excel. Con pandas: `encoding="utf-8-sig"`.

## Comparar de un vistazo

Las agregaciones traen barras proporcionales a la métrica:

```python
co_secop_agregar(agrupar_por="modalidad", metrica="contratos", limite=6)
```

<!-- salida -->
**Respuesta:**

| modalidad | contratos | valor total | gráfica |
| --- | --- | --- | --- |
| Contratación directa | 4.544.193 | $3.931.378.721.213.195.485.184 | ████████████████ |
| Contratación régimen especial | 796.794 | $277.323.984.716.490.637.312 | ██▊ |
| Mínima cuantía | 330.244 | $85.835.936.664.481.520 | █▏ |
| Contratación Directa (con ofertas) | 77.176 | $873.112.811.754.116.349.952 | ▎ |
| Selección Abreviada de Menor Cuantía | 60.014 | $1.347.211.323.950.801.408 | ▎ |
| Selección abreviada subasta inversa | 52.877 | $70.054.914.734.920.672 | ▏ |


La lectura salta a la vista: la contratación directa son **4,5 de los 5,9
millones** de contratos de SECOP II, tres cuartas partes del total.

Comparten escala, así que un grupo que llene la barra mientras el resto queda en
`▏` no es un defecto de dibujo: ese grupo domina por uno o dos órdenes de
magnitud. **Cuando eso pase con `metrica="valor"`, sospecha de los datos antes
que de la realidad** — así se descubrieron los 3.452 contratos con valores
imposibles que aportan el 99,99998 % de la suma de SECOP.

Fíjate en la tabla de arriba: la columna `valor total` ya lo enseña sin barras.
«Mínima cuantía» tiene 330.244 contratos y suma menos que «Contratación Directa
(con ofertas)», que tiene 77.176. No es que sean más caros: es el ruido.

Se apagan con `grafica=false`, y no aparecen si pides `formato="csv"`.

---

## Antes de fiarte de una columna que no conoces

```python
co_datos_perfilar(dataset_id="<id>", campo="<columna>")
```

Dice cuántas filas la traen vacía, en qué rango se mueve, **cómo se reparte por
orden de magnitud** y qué parte de la suma aportan los diez valores mayores.

Ese último número es el que importa. Sobre `valor_del_contrato` de SECOP II sale
**95,5 %**: diez filas de casi seis millones. Una suma así no describe al
conjunto, y descubrirlo a mano costó una investigación entera.

Hazlo **antes** de citar cualquier agregado de una columna que no conozcas, no
después.

## Series sin escribir SoQL

```python
co_datos_serie(dataset_id="jbjy-vk9h", campo_fecha="fecha_de_firma",
               periodo="anio", desde="2023-01-01")
```

Evita el `date_extract_y(...)` a mano, y sobre todo **avisa cuando el último
periodo está incompleto**. Es el error más fácil de cometer con datos abiertos:
una serie anual cuyo último año llega hasta agosto parece una caída del 30 %.

No salta si el periodo sí está cerrado —un aviso que salta siempre deja de
leerse— y rechaza las columnas de fecha que en realidad son texto, como las
cinco del Plan Anual de Adquisiciones.

---

## Criminalidad: mira la serie antes del porcentaje

Es la receta más importante del módulo, porque el error es muy fácil de cometer.

```python
co_crimen_comparar(anio_a=2017, anio_b=2025, delitos="secuestro,extorsion,homicidio")
```

<!-- salida -->
**Respuesta:**

| delito | 2017 | 2025 | cambio |
| --- | --- | --- | --- |
| Secuestro | 195 | 701 | +259 % |
| Extorsion | 5.532 | 13.417 | +143 % |
| Homicidio | 11.957 | 14.038 | +17 % |


**+259 % en secuestro** parece una catástrofe. Ahora mira de dónde viene:

```python
co_crimen_serie(delito="secuestro", desde=2003, hasta=2006)
```

<!-- salida -->
**Respuesta:**

| periodo | casos | gráfica |
| --- | --- | --- |
| 2003 | 2.121 | ████████████████ |
| 2004 | 1.440 | ██████████▉ |
| 2005 | 800 | ██████ |
| 2006 | 687 | █████▏ |


2.121 casos en 2003, 195 en 2017, 701 en 2025. Contra 2017 subió 259 %; contra
2003 **bajó 67 %**. Las dos cifras son ciertas y describen la misma serie.

Por eso `co_crimen_serie` devuelve el máximo y el mínimo junto a los datos: para
que no se pueda citar un porcentaje sin ver contra qué se mide. **Un porcentaje
sin su serie es técnicamente cierto y sustancialmente engañoso.**

### Dónde ocurre un delito

```python
co_crimen_por_municipio(delito="extorsion", anio=2025, limite=4)
```

<!-- salida -->
**Respuesta:**

| municipio | departamento | cod_mpio | casos | gráfica |
| --- | --- | --- | --- | --- |
| BOGOTA D.C. | BOGOTA D.C. | 11001 | 2.228 | ████████████████ |
| MEDELLIN | ANTIOQUIA | 05001 | 972 | ███████ |
| BARRANQUILLA | ATLANTICO | 08001 | 729 | █████▎ |
| CALI | VALLE DEL CAUCA | 76001 | 435 | ███▏ |


Fíjate en `cod_mpio`: es la clave DIVIPOLA, y sirve para cruzar con geometría o
con cualquier otra fuente territorial **por código**, sin pasar por el nombre —
que es donde se pierden Cali, Cartagena y Cúcuta.

Y fíjate en lo que la lista **no** dice: son conteos absolutos, no tasas. La
fuente no publica proyecciones municipales de población, así que este ranking se
parece mucho a un ranking de municipios grandes. Acota con `departamento` si lo
que buscas es el reparto dentro de una región.

### Tres trampas que el módulo ya absorbe

- **Casos registrados ≠ delitos cometidos.** Una subida en extorsión o violencia
  intrafamiliar puede ser más denuncia. El homicidio es el menos sensible a eso.
- **`HURTO A COMERCIO` y `HURTO A RESIDENCIAS` son el mismo dato.** Sumarlos
  duplica la cifra. Ambos llevan la advertencia.
- **Cada dataset corta por su cuenta**, y la fecha cambia con cada recarga. El
  último año está incompleto y compararlo con años cerrados inventa caídas.

---

## Cuánto tiene un municipio, y en qué lo gasta

SECOP dice lo que contrató. El presupuesto dice cuánto tenía y cuánto ha salido de
caja:

```python
co_presupuesto_ejecucion(entidad="Guaduas")
```

<!-- salida -->
**Respuesta:** (seis de sus once columnas)

| corte | presupuesto | comprometido | %_comprometido | pagado | %_pagado |
| --- | --- | --- | --- | --- | --- |
| 2023-12 | $51.503.601.707 | $44.598.939.972 | 86,6 | $39.044.998.856 | 75,8 |
| 2024-12 | $53.164.947.128 | $44.497.384.508 | 83,7 | $41.880.053.376 | 78,8 |
| 2025-12 | $68.801.853.543 | $57.238.119.148 | 83,2 | $49.630.717.683 | 72,1 |
| 2026-09 | $102.216.829.610 | $63.198.651.521 | 61,8 | $38.336.711.785 | 37,5 |


Dos errores que esa tabla invita a cometer:

**Comparar 2026 con los demás.** Son nueve meses contra doce. Con `trimestre=3` salen
los cuatro años a la misma altura, y ahí lo comprometido va parejo: 64,9 %, 62,4 %,
63,6 % y 61,8 %. Lo que baja es lo pagado, del 51,7 % de 2025 al 37,5 %.

**Leer el salto de 2026 como dinero nuevo.** Con `desglose="ingresos"` se ve que un
tercio, $33.976 millones, son «recursos del balance»: lo que sobró del año anterior.
Otra parte es inflación, y para eso está la receta siguiente.

Después, en qué se va:

```python
co_presupuesto_ejecucion(entidad="Guaduas", desglose="sector", limite=4)
```

<!-- salida -->
**Respuesta:**

| código | sector | presupuesto | %_del_total | comprometido | %_comprometido | pagado | %_pagado |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 19 | Salud y protección social | $27.444.156.904 | 26,8 | $22.625.016.847 | 82,4 | $22.114.480.424 | 80,6 |
| 24 | Transporte | $20.986.732.079 | 20,5 | $10.700.256.282 | 51,0 | $1.140.792.619 | 5,4 |
| 0 | Funcionamiento y deuda (sin programa) | $14.204.767.239 | 13,9 | $8.083.678.092 | 56,9 | $7.197.500.095 | 50,7 |
| 40 | Vivienda, ciudad y territorio | $10.031.911.967 | 9,8 | $7.498.922.996 | 74,8 | $1.540.433.848 | 15,4 |


Y para saber si eso es raro o normal, los vecinos:

```python
co_presupuesto_ejecucion(desglose="municipios", departamento="Cundinamarca",
                         orden="menor_ejecucion", entidad="Guaduas")
```

La respuesta dice que Guaduas es el puesto 25 de 116 y señala a San Francisco, con
$21.025 millones comprometidos sobre un presupuesto de $15.306. La ley no lo permite,
así que lo primero es sospechar del reporte: **no es un hallazgo hasta contrastarlo
con la alcaldía.**

## Comparar montos de años distintos

```python
co_macro_deflactar(montos={"2023": 51503601707, "2026": 102216829610})
```

<!-- salida -->
**Respuesta:**

| periodo | monto | IPC | factor | en pesos de 2026-07 | %_nominal | %_real |
| --- | --- | --- | --- | --- | --- | --- |
| 2023 | $51.503.601.707 | 133,97 | 1,1928 | $61.431.022.575 | 0,0 | 0,0 |
| 2026 | $102.216.829.610 | 157,59 | 1,0140 | $103.642.865.297 | 98,5 | 68,7 |


El presupuesto subió un 98,5 % y, en lo que ese dinero compra, un 68,7 %. Pásale todos
los montos en una sola llamada: la comparación se hace contra el primero.

**Un año vale el promedio de sus meses**, no diciembre, porque un presupuesto se gasta a
lo largo del año. Si sabes el mes, escríbelo («2026-05») y será más exacto. De 2026
había siete meses publicados el día de esta consulta, y la respuesta lo dice.

**Es el IPC total nacional**, lo que compra un hogar. Sirve para hablar de poder de
compra, no para saber si una obra salió cara: para eso el DANE tiene índices de costos
que no publica por API.

Si lo que hace falta es una segunda unidad y no un deflactor, está el dólar de la fecha
del contrato:

```python
co_macro_convertir(monto=1000000000, fecha="2024-01-21")
```

<!-- salida -->
**Respuesta:**

| monto (COP) | TRM | fecha de la TRM | monto (USD) |
| --- | --- | --- | --- |
| $1.000.000.000 | 3.916,39 | 2024-01-20 | US$ 255.337,19 |


**La TRM del 21 es la del 20.** Era domingo, y una TRM rige varios días cuando hay fin
de semana o festivo. Y convertir **no es deflactar**: el dólar también cambia de valor.

## Cuánta gente trabaja en una entidad

```python
co_empleo_publico(entidad="Guaduas")
```

<!-- salida -->
**Respuesta:**

| entidad | vínculo | personas | mujeres | 63_o_más | con_título | contratos | valor |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ALCALDIA DE GUADUAS | planta | 56 | 23 | 16 | 10 |  |  |
| CONCEJO DE GUADUAS | planta | 2 | 1 | 0 | 0 |  |  |
| PERSONERIA DE GUADUAS | planta | 1 | 1 | 0 | 0 |  |  |
| ALCALDIA MUNICIPAL DE GUADUAS | contratista | 163 |  |  |  | 164 | $2.187.117.936 |
| CONCEJO MUNICIPIO DE GUADUAS | contratista | 2 |  |  |  | 2 | $18.400.000 |


**59 de planta y 165 contratistas**: 280 por cada 100. Ninguna de las dos fuentes tiene
a los dos grupos, así que con una sola la respuesta sería falsa.

- **La planta no se mueve.** Es un solo corte, de septiembre de 2026. Con
  `fecha="2026-12-20"` cambian los contratistas, que bajan a 143, y la planta sigue
  siendo la de septiembre. La respuesta lo dice.
- **`valor` es el contrato entero**, no lo pagado ni lo de un mes.
- **No hay sueldos.** Lo que sí hay es cuánto se va en personal:
  `co_presupuesto_ejecucion(entidad="Guaduas", desglose="concepto")`. Ahí «gastos de
  personal» es solo la planta; los contratistas se pagan por inversión.

## Qué nota tiene una entidad en contratación o en transparencia

La Función Pública puntúa cada año a las entidades en hasta diecinueve políticas. Es el
FURAG:

```python
co_datos_consultar(dataset_id="daed-z4fw",
                   seleccionar="id_indice, indice, puntaje_entidad, promedio_grupo_par",
                   donde="entidad = 'ALCALDIA DE GUADUAS' AND vigencia = '2025' "
                         "AND id_indice in ('POL04', 'POL05', 'POL15')",
                   ordenar="id_indice")
```

<!-- salida -->
**Respuesta:**

| id_indice | indice | puntaje_entidad | promedio_grupo_par |
| --- | --- | --- | --- |
| POL04 | Gestión Presupuestal y Eficiencia Del Gasto Público | 66.67 | 79.87824427 |
| POL05 | Compras y Contratación Pública | 100 | 82.88615776 |
| POL15 | Transparencia, Acceso a la Información y Lucha contra la Corrupción | 96.4 | 75.22941476 |


**Es autodiagnóstico.** La nota sale de un formulario que responde la propia entidad: un
100 en compras no dice que contrate bien, dice lo que contestó. Léela siempre contra
`promedio_grupo_par`, que son las entidades parecidas.

**Para una serie, filtra por `id_indice`.** Los nombres de los índices cambian de un año
a otro y los códigos no. El código SIGEP de la entidad sí cambia de forma cada año, así
que tampoco sirve para seguirla: usa el nombre. Las alcaldías van en mayúsculas y sin
tilde; con `entidad like '%GUADUAS%'` se ven todas las que lo llevan.

## Multas de tránsito de un municipio

```python
co_datos_agregar(dataset_id="72nf-y4v3", agrupar_por="pagado_si_no",
                 metricas="count(*) as multas, sum(valor_multa) as valor",
                 donde="ciudad = 'Guaduas' AND vigencia = '2024'")
```

<!-- salida -->
**Respuesta:**

| pagado_si_no | multas | valor | gráfica |
| --- | --- | --- | --- |
| SI | 5.586 | $4.216.682.695 | ████████████████ |
| NO | 1.400 | $1.290.753.001 | ████ |


- **Los dos filtros, y el año entre comillas**, porque es texto: sin ellas la fuente
  contesta un 400. Suele tardar menos de diez segundos, pero hay ratos en que la misma
  consulta tarda tres minutos; si agota el tiempo, repítela más tarde.
- **Un cero puede ser el nombre.** Casi todos van con mayúscula inicial y sin tilde
  («Medellin», «Choconta»), pero La Mesa es «La Mesa - Dept Cundinamarca». Para ver
  cómo están escritos, `agrupar_por="ciudad"` con `departamento` y `vigencia`.
- **No están todos los municipios.** En Cundinamarca hay 27 nombres para 116, así que
  no salir no significa que allí no se multe.
- **Solo se agrega.** La fila lleva la placa, y la placa lleva a su dueño, así que las
  filas no salen con ninguna finalidad.

## Qué publica el Estado sobre una empresa

Una sola llamada antes de cualquier otra cosa:

```python
co_dossier_documento(documento="899999068")
```

<!-- salida -->
**Respuesta:**

**Documento 899999068** — ECOPETROL S A · DV 1

| ámbito | fuente | hallazgo |
| --- | --- | --- |
| Registro mercantil | RUES · c82u-588k | ECOPETROL S A · SOCIEDAD ANONIMA · matrícula ACTIVA en BOGOTA desde 2003-07-18 |
| Contratación estatal | SECOP II · jbjy-vk9h | 7 contratos · $8.137.440.199 · de 2020-10-19 a 2025-11-04 |
| Estados financieros | Supersociedades · pfdp-zks5 | no reporta — los bancos y aseguradoras reportan a la Superfinanciera |
| 10.000 más grandes | Supersociedades · 6cat-2gcs | sí, en 2025, 2024, 2023, 2022, 2021 · macrosector MINERO |
| Multas de contratación | SECOP I · 4n4q-k399 | 0 registros |
| Antecedentes disciplinarios | Procuraduría · iaeu-rcn6 | 0 registros |
| Responsabilidad fiscal | Contraloría · jr8e-e8tu | 0 registros |


**Los ceros son el punto, no el relleno.** La tabla deja escrito qué se miró,
así que un cero se puede interpretar: sin esa lista, «no encontré sanciones» y
«no busqué sanciones» se leen igual. Y la respuesta añade lo que **no** sabe
mirar —procesos judiciales, Registraduría, RUNT, lo que se debe en el SIMIT, Boletín
de Deudores Morosos—, que es justo lo que alguien supondría incluido.

Fíjate en que Ecopetrol **no reporta a Supersociedades**: ausencia ahí no es
ausencia de actividad, y el dossier lo dice en vez de dejar la celda vacía.

Después se baja al detalle: `co_empresas_ficha` para la matrícula y los
establecimientos, `co_empresas_estados_financieros` para las cifras,
`co_secop_perfil_proveedor` para la contratación, `co_integridad_screening`
para el detalle de las sanciones.

## Antecedentes de una persona, sin arrastrar su cédula

Lo primero es la pregunta de verdad. Si es «qué sanciona la Procuraduría y a
quién», no hace falta ninguna persona:

```python
co_integridad_panorama(agrupar_por="calidad")
```

<!-- salida -->
**Respuesta:**

| calidad | sanciones |
| --- | --- |
| MIEMBRO DE LA FUERZA PÚBLICA | 26.091 |
| SERVIDOR PÚBLICO | 15.736 |
| PARTICULAR QUE EJERCE FUNCIÓN PÚBLICA | 143 |
| NA | 128 |
| CONTRATISTA | 18 |
| PARTICULAR | 8 |


Esa tabla responde entera sin pedir finalidad y sin devolver un nombre. Y
cambia cómo se lee todo lo demás: **18 contratistas de 42.124 sanciones**
significa que para verificar a un proveedor del Estado esta fuente está vacía
en la práctica.

Si la pregunta sí es por una persona concreta, hay que declarar para qué:

```python
co_integridad_disciplinarias(documento="1023456789")
→ [PRIVACIDAD] ... hay que declarar `finalidad`. No la supongas: pregúntasela
  a quien te lo pidió.
```

```python
co_integridad_disciplinarias(documento="1023456789", finalidad="periodismo")
```

La finalidad queda escrita en la respuesta, los documentos salen enmascarados
(`10••••••89`) y el sobre repite que **esto no es un certificado de
antecedentes**: son extracciones incompletas y con rezago, así que un cero no
limpia a nadie.

Buscar por nombre devuelve homónimos y sin el documento no hay forma de
distinguirlos. Confundir a dos personas aquí es grave, y la respuesta lo dice.

## Saber 11 sin caer en el ranking de colegios

La tentación es ordenar colegios por promedio. Antes de eso, una llamada que
cambia la lectura:

```python
co_educacion_saber11(agrupar_por="estrato", periodo="20224")
co_educacion_saber11(agrupar_por="educacion_madre", periodo="20224")
```

Las dos están en la **misma fuente** que el puntaje, así que la correlación se
ve sin salir de ella. Después, si aún hace falta el ranking:

```python
co_educacion_saber11(agrupar_por="colegio", periodo="20224", limite=20)
```

Tres cosas que el módulo ya absorbe:

- **Solo sale agregado.** La fuente es microdato individual con género, fecha de
  nacimiento y escolaridad de los padres; no existe el camino para pedir un
  estudiante.
- **Los grupos de menos de 20 estudiantes se descartan.** Un promedio sobre
  tres personas no es comparable con uno sobre mil, y se acerca a identificar a
  quien lo compone.
- **El periodo elegido es una población.** Los acabados en 4 son octubre (~1,1 M
  de estudiantes); los acabados en 1, marzo (~15 mil, sobre todo repitentes y
  validantes). Sin indicar periodo, el servidor toma la última aplicación
  masiva y lo dice.

## Lo que no se puede pedir, y qué contestar

```python
co_crimen_por_municipio(delito="homicidio", anio=2024)
```

devuelve conteos absolutos, y la siguiente pregunta es siempre la tasa por
100.000 habitantes. **No hay forma de calcularla aquí.** El DANE no publica las
proyecciones de población por API: lo que tiene en `datos.gov.co` son seis
datasets, tres de DIVIPOLA y tres de la encuesta de arroz.

La población de 5 a 16 años del MinEducación (`co_educacion_indicadores`) **no
sirve de denominador**: ni es población total ni el rango de edad coincide con
el de las víctimas. Usarla produciría una cifra con aspecto de tasa y sin
significado.

Tampoco hay **sueldos**: la caracterización del empleo público trae un salario
promedio por entidad que es cero en 116 y queda por debajo del mínimo en 898. Lo que
se puede dar es cuánta gente hay y cuánto se gasta en personal.

El *resource* `co://sin-fuente-abierta` lo dice por escrito, con el IPC por ciudad y las
fuentes con captcha, para que la respuesta correcta sea decirlo y no buscar un
sustituto que no lo es.

## Leer el sobre

Todas las respuestas terminan igual:

**12 fila(s)** de **12** coincidencias · orden: `valor_del_contrato DESC`<br>
Fuente: `jbjy-vk9h` SECOP II - Contratos Electrónicos · CC BY-SA 4.0<br>
Consulta reproducible: `https://www.datos.gov.co/resource/jbjy-vk9h.json?...`

> Unidad de análisis: un contrato. No sumes filas de datasets distintos.

Qué mirar, en orden:

| Señal | Qué significa |
|---|---|
| `devueltos == total` | Tienes el conjunto completo. Puedes sumar. |
| `devueltos < total` | Estás viendo una parte. **Usa agregación para cualquier cifra.** |
| `origen_del_total` | Cómo se supo ese total: `contado` por la fuente, `cabia_entero` porque devolvió menos de lo pedido, o `completo` porque no sale de una consulta con `$limit`. Si vas a citar la cifra, mira esto. |
| Sin `total_coincidencias` | **No consta cuántos hay.** No es cero ni es lo que ves: la fuente no dejó contarlos y el sobre prefiere decirlo a inventárselo. |
| `truncado: true` | No cupo en el presupuesto. Refina el filtro; no pagines a ciegas. |
| `Siguiente página: offset=N` | Usa ese `N`, no la suma de tus límites. |
| `orden: …` | Sin esto, «los 20 primeros» no quiere decir nada. |
| `Consulta reproducible` | Pégala en el navegador y verifica. Es la prueba. |

Y distingue siempre **cero filas** de **fuente caída**: son mensajes distintos a
propósito. Un error `[FUENTE_CAIDA]` nunca significa «no hay datos», y una tabla
vacía nunca es un fallo.

Cuando un término no existe en la fuente, el servidor te lo dice con esas
palabras en vez de devolver una tabla vacía.
