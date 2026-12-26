# Fuentes: datasets, unidades de análisis y joins

Lo que el servidor sabe de cada dataset vive en `registry/datasets.py`. SECOP,
DIVIPOLA y criminalidad se verificaron contra la API el 18-ago-2026; las
familias de 0.16.0 —empresas, integridad, educación, territorio y macro—, el
05-nov-2026; otras seis —fiscalía, regalías, forense, operativos, conflicto y
penitenciario—, el 19-nov-2026; y las tres últimas —presupuesto, empleo y
tránsito—, el 26-dic-2026. Todo revalidado a diario por la suite de contrato. Esta
página es su lectura en prosa.

**Los IDs de Socrata rotan.** `6d52-qyqg` ya devuelve 403. Si uno deja de
responder, búscalo por nombre con `co_datos_buscar_datasets`; no lo des por
muerto.

## La unidad de análisis es lo primero

Cada dataset cuenta una cosa distinta, y sumar filas de dos de ellos produce
cifras sin significado. El servidor la repite en el sobre de cada respuesta por
esto mismo.

| Dataset | Una fila es… |
|---|---|
| `jbjy-vk9h` | un contrato |
| `p6dx-8zbt` | un proceso de compra |
| `cb9c-h8sn` | una modificación contractual |
| `qmzu-gj57` | un proveedor |
| `rpmr-utcd` | un contrato adjudicado |
| `f789-7hwg` | un proceso |
| `9sue-ezhx` | una línea del Plan Anual de Adquisiciones |
| `rgxm-mmea` | una orden de compra |
| `gdxc-w37w` | una entidad territorial |
| `xaxy-8nri` | un centro poblado |
| `vcjz-niiq` | un departamento |
| `4f7r-epif` | un renglón del gasto de una entidad en un trimestre |
| `5phs-yqfw` | un rubro del gasto de una entidad nacional en un mes |
| `h8rs-jxum` | una entidad con su planta |

Un proceso puede dar varios contratos, y un contrato puede tener muchas
adiciones: **26,1 M de adiciones para ~5,9 M de contratos**. Contar filas de
`cb9c-h8sn` no cuenta contratos modificados.

## SECOP

### `jbjy-vk9h` — SECOP II · Contratos Electrónicos

85 columnas, **~5,88 M filas**. Es el dataset central del servidor.

| Rol | Columna |
|---|---|
| Identificador | `id_contrato` (forma `CO1.PCCNTR.<n>`) |
| Entidad | `nombre_entidad`, `nit_entidad` |
| Proveedor | `proveedor_adjudicado`, `documento_proveedor` |
| Territorio | `departamento` |
| Modalidad | `modalidad_de_contratacion` |
| Fecha | `fecha_de_firma` |
| Valor | `valor_del_contrato` |
| Enlace | `proceso_de_compra`, `urlproceso` |

- `nit_entidad` es de tipo **number** aquí y **text** en `p6dx-8zbt`: no unir por
  tipo sin convertir.
- **Los contratos en estado `Borrador` están en el dataset.** No están firmados
  —no traen `fecha_de_firma` y su `valor_pagado` es 0— pero sí suman en
  `sum(valor_del_contrato)`. Si lo que quieres es contratación real, filtra por
  estado.
- `urlproceso` llega a veces como objeto JSON con clave `url`, no como cadena.
- **`fecha_de_firma` trae la hora.** Un `<= '2026-01-21'` deja fuera los 14.009
  contratos firmados ese día. Las herramientas incluyen el último día entero; en
  un `donde` propio, usa `< '2026-01-22'`.
- **Un `like` sobre esta tabla necesita un filtro selectivo delante.** El
  19-nov-2026 una cuenta con el campo plegado y sin ningún otro filtro tardó
  **70,9 s** sobre los 5,88 M de filas y expiró en el cliente; con un
  `departamento='Atlántico'` delante, que no cambia el resultado, tarda 8 s y
  devuelve las mismas 191.957. Las herramientas que buscan por nombre no pasan
  por ahí: entran por el índice de texto. Lo vigila
  `test_soql_pliega_los_acentos_con_unaccent`.

### `p6dx-8zbt` — SECOP II · Procesos de Contratación

**~9,02 M filas.** Procesos adjudicados y no adjudicados.

Ojo con los nombres: la entidad es `entidad` (no `nombre_entidad`), el
territorio es `departamento_entidad`, el valor es `precio_base` y la fecha es
`fecha_de_publicacion_del` — un slug truncado.

### `cb9c-h8sn` — SECOP II · Adiciones

**26,1 M filas.** Las modificaciones contractuales se llaman **Adiciones**:
buscar «modificaciones» en el catálogo devuelve cero. El join contra contratos
es 1:N y pesado.

Campos: `identificador`, `id_contrato`, `tipo`, `descripcion`, `fecharegistro`.

Sus campos de texto libre son los que **sí** traen el mojibake de origen
(`PRESTACIoN`, `EJECUCIoN`, `MaS`).

### `rpmr-utcd` — SECOP Integrado (I + II)

Solo adjudicados. La vista más simple para análisis que cruce las dos
plataformas. Columnas propias: `nombre_de_la_entidad`, `nit_de_la_entidad`,
`valor_contrato`, `fecha_de_firma_del_contrato`, `origen`.

Aquí viven entidades que no aparecen en `jbjy-vk9h`, como **RTVC**.

### Los demás

| ID | Qué es | Trampa |
|---|---|---|
| `qmzu-gj57` | Proveedores registrados | — |
| `f789-7hwg` | SECOP I · Procesos | Nombres de columna distintos de SECOP II |
| `9sue-ezhx` | Plan Anual de Adquisiciones | **Las columnas de fecha son `text`, no `calendar_date`: no se filtran con `between`** |
| `rgxm-mmea` | Tienda Virtual del Estado (TVEC) | El valor es `total` |

### Tres espacios de identificador, y confundirlos devuelve cero

Es el error que más silenciosamente arruina un cruce en SECOP II, porque no da
error: devuelve vacío, y el vacío parece un hallazgo.

| Prefijo | Qué identifica | Dónde vive |
|---|---|---|
| `CO1.REQ.*` | el **procedimiento** | `p6dx-8zbt.id_del_proceso` |
| `CO1.BDOS.*` | el **proceso de compra** | `p6dx-8zbt.id_del_portafolio` · `jbjy-vk9h.proceso_de_compra` |
| `CO1.PCCNTR.*` | el **contrato** | `jbjy-vk9h.id_contrato` |

Este registro declaró durante meses `p6dx-8zbt.id_del_proceso =
jbjy-vk9h.proceso_de_compra`, que es REQ contra BDOS. Cero filas, siempre. Está
corregido, y hay prueba de contrato que fija cuál es el bueno.

**SECOP I no comparte ninguno de los tres.** Allí el proceso se identifica por
`numero_de_constancia` (`17-4-7436473`) y el contrato por `id_adjudicacion`, un
entero. Lo único que une las dos plataformas es `rpmr-utcd`, el Integrado.

### La ejecución del contrato: lo que se reservó, se facturó y se pagó

El contrato dice lo pactado. Estos dicen lo que pasó después, y todos cruzan
por `id_contrato`:

| ID | Qué responde | Filas |
|---|---|---:|
| `a86w-fh92` | Solicitudes de CDP, con la fuente de recursos en **seis banderas** no excluyentes | 7.288.391 |
| `skc9-met7` | Compromisos presupuestales, uno por ítem | 5.866.580 |
| `cwhv-7fnp` | Contra qué **rubro** se cargó el contrato | 5.891.594 |
| `ibyt-yi2f` | Facturas | 23.376.166 |
| `uymx-8p3j` | Plan de pagos, con **`fecha_real_de_pago`** | 23.065.694 |
| `u8cx-r425` | Modificaciones: adición, prórroga, liquidación, terminación | 8.535.111 |
| `u99c-7mfm` | Suspensiones y reanudaciones | 941.384 |
| `gjp9-cutm` | Garantías | 48.949 |

Tres advertencias que cambian lo que se puede concluir:

- **`uymx-8p3j` es lo más cerca que llega el dato abierto a «¿pagaron?»**:
  `fecha_real_de_pago` frente a `fecha_estimada_de_pago` da la mora. Nombra al
  supervisor con su documento.
- **`gjp9-cutm` tiene 48.949 pólizas para millones de contratos.** Un contrato
  sin póliza aquí no es un contrato sin garantía: es uno cuya póliza no se
  cargó.
- **`proposito_modificacion` de `u8cx-r425` no es vocabulario controlado.**
  372.888 filas dicen «No definido» y entre los valores más repetidos hay
  considerandos jurídicos de 900 caracteres copiados por una sola entidad.
  Agrupar por ese campo no significa nada.

Los días de parálisis de una suspensión **son la resta entre dos filas**, no un
campo: 501.700 «Suspension» y 439.684 «Reanudacion». En 144 de 144 pares
examinados la reanudación va después, así que una resta negativa señala a esa
entidad escribiéndolo al revés, no al dataset.

### Convenios interadministrativos, que no están en la tabla de contratos

`s484-c9k3` (90.370 filas) y su histórico `ityv-bxct` (**121.901**, más que el
vigente) son la modalidad por la que una entidad contrata con otra, y por eso
se escapa de la competencia. **`anno_firma` trae basura**: va de 0 a 2088 en
uno y hasta 2097 en el otro; usa `fecha_firma`.

### Quién ofertó, y de dónde salió la plata

Las **ofertas** están partidas en tres por periodo —`bpan-xvj3` hasta 2022
(33.837.648), `b28v-edj8` 2023-2024 (30.878.001), `wi7w-2nvm` 2025-2026
(34.133.308)—, con el mismo esquema. Consultar uno y concluir «se presentaron N
oferentes» es el error evidente. Cruzan por `proceso_de_compra`, no por el
procedimiento.

El **origen de los recursos** solo existe para SECOP I (`3xwx-53wt`, 5.336.057
filas) y su vocabulario hay que normalizarlo antes de agrupar:

| Etiqueta | Filas |
|---|---:|
| Recursos propios | 1.824.119 |
| Sistema General de Participaciones - SGP | 1.290.195 |
| Recursos Propios (Alcaldías, Gobernaciones y Resguardos Indígenas) | 867.481 |
| Sistema General de Regalías - SGR | 68.239 |
| Regalías | 1 |

Las filas 1 y 3 son lo mismo con dos nombres, y «Regalías» con una sola fila
convive con el SGR. **Es el único BPIN de SECOP que cruza con el DNP**: el de
SECOP II (`d9na-abhe.codigo_bpin`) es texto libre y trae cosas como
«BPIN2025», «CO1BDOS3593788» y «CDIGOASIGNADODEPENDE».

### Los documentos, y lo que pesan

Ocho datasets listan los ficheros subidos a cada proceso con su URL de
descarga: `ps88-5e3v` y `8kpz-m6cc` para SECOP I, y seis por año para SECOP II.
Entre todos pasan de **280 millones de filas**, así que no se consultan sin
filtrar por contrato o entidad. Es lo más cerca que se puede estar del pliego o
del acta sin entrar a la plataforma.

### Dos datasets que son el mismo dato

`usqp-5nsn` y `3hdv-smhz` traen las **mismas** 1.500.326 líneas de la Tienda
Virtual, en las mismas 169.962 órdenes, con los nombres de columna cambiados.
Sumar los dos cuenta cada compra dos veces. La versión útil es `3hdv-smhz`,
que además trae entidad y proveedor.

Y `gra4-pcp2` («Ubicaciones de ejecución») tiene **mil filas exactas** de 423
entidades. Mil redondo no es una cifra de la realidad: es una muestra. La
pregunta que contestaría —dónde se ejecuta la obra frente a dónde está la
entidad— sigue sin fuente completa.

## DIVIPOLA

### `gdxc-w37w` — Municipios

**1.122 filas**: 1.103 municipios + 18 áreas no municipalizadas + 1 isla. No son
«1.122 municipios».

Campos: `cod_dpto`, `dpto`, `cod_mpio`, `nom_mpio`, `tipo_municipio`,
`longitud`, `latitud`.

- Está **atribuido a la Gobernación de Guainía**: es una republicación de
  DIVIPOLA, cuyo origen real es el DANE.
- `longitud`/`latitud` son **text con coma decimal**.
- Los nombres van en mayúsculas **con tildes**: `MEDELLÍN`.

### `xaxy-8nri` — Cabeceras y centros poblados

**8.161 filas**: 1.104 cabeceras municipales (`CM`) + 7.057 centros poblados
(`CP`). Atribución DANE, CC BY-SA 4.0, corte 30-dic-2024.

**Exactamente un registro —Medellín— trae separador de miles en la coordenada**
(`-75,581,775`), y `float(s.replace(",", "."))` lanza `ValueError` sobre él. Es
el caso que `core/coords.py` absorbe y que la suite de contrato vigila.

### `vcjz-niiq` — Departamentos

33 valores. Sin campos clave registrados: se usa como catálogo.

## Geometría

La única fuente que **no** está en `datos.gov.co`, y la única que no es oficial.
Merece su propio apartado porque es la pieza más frágil del servidor y porque la
razón por la que no es oficial cambió el 05-nov-2026.

### Réplica del MGN 2018 del DANE — fuente única

    https://raw.githubusercontent.com/caticoa3/colombia_mapa/master/
        co_2018_MGN_MPIO_POLITICO.geojson

Marco Geoestadístico Nacional 2018, capa municipal política, simplificada.
1.122 rasgos, 1.122 códigos `MPIO_CCNCT` únicos, 33 `DPTO_CCDGO`. Se descarga
una vez y se cachea en disco 24 h; el país entero llega en **0,9 s**.
Configurable con `CO_GEOMETRIA_URL`.

| Campo | Qué es |
|---|---|
| `MPIO_CCNCT` | Código DIVIPOLA de 5 dígitos, texto con ceros a la izquierda. La clave de join |
| `MPIO_CNMBR` | Nombre del municipio, en MAYÚSCULAS y acentuado |
| `DPTO_CCDGO` | Código de departamento, 2 dígitos |
| `DPTO_CNMBR` | Nombre del departamento, en MAYÚSCULAS |

Dos límites que hay que declarar siempre que se dibuje: es un **corte de 2018**
—falta Nuevo Belén de Bajirá, que en DIVIPOLA sí existe— y está **muy
simplificada**, mediana de 10 vértices por municipio. Sirve para colorear un
mapa nacional, no para medir áreas ni para resolver si un punto cae dentro cerca
de un límite.

### IGAC `atlas/politicoadministrativo` — responde, y no sirve

    https://mapas.igac.gov.co/server/rest/services/
        atlas/politicoadministrativo/MapServer

Volvió el 05-nov-2026 tras meses de HTTP 500: 200, ArcGIS Server 11.3, Atlas de
Colombia Edición 2024. Sondeado a fondo, no reemplaza a la réplica:

| Supuesto | Hallazgo |
|---|---|
| Hay capa municipal | **No.** Seis capas: transporte, distritos, capitales, áreas metropolitanas y `Departamento` |
| Hay `FeatureServer` | **No.** La extensión no está instalada, y lo dice con un HTTP 200 y el error en el cuerpo. Solo `MapServer`, sobre caché de teselas |
| Las consultas responden | **A veces.** 2 aciertos de 5 volcando la capa entera (33 MB en ~9 s); 1 de 5 paginando. El resto, 503 «Wait timeout for the request exceeded» a los 60 s |
| Soporta `f=geojson` y `outSR=4326` | **Sí**, cuando responde |
| Pagina con `resultOffset` | Declarado sí; en la práctica `resultOffset>0` **no funcionó ni una vez** |
| Devuelve 1.122 territorios | **No.** Su capa más fina son 33 registros departamentales |
| Usa los campos del MGN | **No.** `DeCodigo`/`DeNombre`, y nombres en Title Case |
| Sus 33 son los 33 de DIVIPOLA | **No, y los totales cuadran.** Sobra «Area en Litigio Cauca - Huila» (`00`) y falta **Bogotá D.C. (`11`)**. Intersección: 32 |

Ese último es el hallazgo que más caro habría salido, y el que habría pasado
cualquier revisión: 33 registros contra 33 departamentos **cuadra**, así que la
comprobación que cualquiera escribiría —comparar totales— da la migración por
buena. Pero el IGAC no considera Bogotá un departamento sino un distrito, así
que unir por código habría dejado **la capital del país sin contorno** y metido
a cambio un polígono de un área en litigio, sin que ningún total lo delatara.

Y una trampa de forma, para quien escriba el adaptador algún día: **el fallo
llega de dos maneras según el formato que se pida.** Con `f=json` el servicio
responde **HTTP 200** y mete `{"error": {"code": 503, …}}` en el cuerpo; con
`f=geojson` devuelve un HTTP 503 de verdad. `core/http.py` juzga por el status,
así que la primera forma se le cuela como respuesta válida: hay que mirar la
clave `error` del JSON, no solo el código.

Ni el mensaje es estable. Pedir el `FeatureServer` devuelve «Server object
extension 'featureserver' not found» en 0,6 s cuando el servicio está
desahogado, y «Wait timeout for the request exceeded» a los 60 s cuando no: a
veces ni llega a comprobar si la extensión existe. Lo único que se sostiene es
el 200 con un `error` dentro, y eso es lo que afirma la prueba de contrato.

Las capas municipales temáticas —`atlas/potmunicipal` (`COD_MPIO`, `NOM_MPIO`) y
`ordenamientoterritorial/clasificacionsegunley617del2000` (`MpCodigo`,
`MpNombre`)— tienen los campos que harían falta pero fallaron 6 de 6 consultas,
incluso pidiendo un municipio suelto sin geometría. `limites` solo publica
territorios cedidos; de los 952 servicios de `carto`, ninguno es municipal.

Tres pruebas de contrato vigilan esto: que el servicio responda, que **siga sin
publicar capa municipal** —el día que falle, hay que escribir
`adapters/arcgis.py`— y que su capa departamental no haya adoptado los nombres
del MGN.

## Joins verificados

```mermaid
flowchart TD
    hgi6["hgi6-6wh3<br/>id_procedimiento"]
    p6dx["p6dx-8zbt<br/>Procesos de Contratación<br/>una fila = un proceso"]
    jbjy["jbjy-vk9h<br/>Contratos Electrónicos<br/>una fila = un contrato"]
    cb9c["cb9c-h8sn<br/>Adiciones<br/>una fila = una modificación"]
    rgxm["rgxm-mmea<br/>TVEC · órdenes"]
    usqp["usqp-5nsn<br/>orden"]
    ceth["ceth-n4bn<br/>Grupos de Proveedores<br/>una fila = un socio"]
    mfmm["mfmm-jqmq<br/>Ejecución de contratos<br/>una fila = un entregable"]
    uwns["uwns-mbwd<br/>DNP · contratos por proyecto"]
    mzgh["mzgh-shtp<br/>DNP · proyectos SGR<br/>avance físico"]
    br9a["br9a-gygu<br/>MinHacienda · regalías"]

    ejec["u8cx · u99c · gjp9 · ibyt<br/>uymx · skc9 · cwhv · a86w<br/>la ejecución, toda por id_contrato"]
    ofe["bpan · b28v · wi7w<br/>ofertas, partidas por periodo"]

    hgi6 -->|"id_procedimiento<br/>= id_del_proceso"| p6dx
    p6dx -->|"id_del_portafolio<br/>= proceso_de_compra"| jbjy
    jbjy -->|"id_contrato"| ejec
    jbjy -->|"proceso_de_compra"| ofe
    jbjy -->|"id_contrato · 1:N pesado"| cb9c
    jbjy -->|"= identificadorcontrato"| mfmm
    hgi6 -->|"codigo_proveedor<br/>= codigo_grupo"| ceth
    rgxm -->|"identificador_de_la_orden<br/>= orden"| usqp
    uwns -->|"bpin = codigobpin"| mzgh
    uwns -->|"bpin = codigobpin"| br9a
    uwns -.->|"referenciacontrato: texto libre,<br/>NO es llave"| jbjy
```

El salto de `p6dx-8zbt` a `jbjy-vk9h` va por **`id_del_portafolio`**, no por
`id_del_proceso`: son `CO1.BDOS.*` y `CO1.REQ.*`, dos espacios distintos. Y
`ceth-n4bn` es la única llave fiable de un consorcio, porque su NIT viene
vacío.

Disponibles como recurso MCP en `co://secop/joins`. `usqp-5nsn` y `hgi6-6wh3`
aparecen solo como destino de join: no están en el registro con unidad de
análisis propia.

Fíjate en que **la unidad de análisis cambia en cada salto**: un proceso puede
dar varios contratos y un contrato varias adiciones. Son 26,1 M de adiciones
para ~5,9 M de contratos, así que contar filas después de un join no cuenta
contratos.

**DIVIPOLA es la clave de join universal** entre fuentes territoriales, y los
códigos son **texto con ceros a la izquierda** (`05`, `08`). Tratarlos como
enteros rompe todos los joins.

### Del contrato al presupuesto y a la planta

SECOP solo conoce el NIT; el presupuesto, solo el código del CHIP. El directorio de la
Contaduría tiene los dos y es el puente:

```mermaid
flowchart LR
    secop["jbjy-vk9h<br/>SECOP II · contratos<br/>nit_entidad"]
    planta["h8rs-jxum<br/>Función Pública · planta<br/>nit"]
    chip["5c7g-ptic<br/>Contaduría · CHIP<br/>nit con dígito · id_entidad"]
    gasto["d9mu-h6ar · 4f7r-epif<br/>CUIPO · gastos<br/>codigo_entidad"]
    ingreso["22ah-ddsj · 9axr-9gnb<br/>CUIPO · ingresos<br/>codigo_entidad"]
    furag["daed-z4fw<br/>FURAG<br/>c_digo_sigep"]

    secop -->|"nit_entidad = nit"| planta
    secop -->|"nit, sin lo que va<br/>tras los dos puntos"| chip
    chip -->|"id_entidad"| gasto
    chip -->|"id_entidad"| ingreso
    planta -.->|"el mismo código, escrito<br/>distinto cada año"| furag
```

El CHIP escribe el NIT con el dígito de verificación detrás de dos puntos
(`899999701:4`), así que comparado tal cual **no cruza ninguno**: cero de 25. Quitando
lo que va detrás, los 25.

## Criminalidad · MinDefensa

23 datasets con esquema idéntico: `cod_muni`, `cod_depto`, `municipio`,
`departamento`, `fecha_hecho` y `cantidad`. Verificados contra la API el
18-ago-2026. Todos vienen **ya agregados**: sin nombres, edades ni direcciones.

| Clave | ID | Desde | Casos acumulados | Una fila cuenta… |
|---|---|---|---|---|
| `abigeato` | `p88b-5ac7` | 2003 | 50.083 | una cabeza de ganado hurtada |
| `afectacion_fuerza_publica` | `8rpn-wpty` | 2010 | 25.527 | un miembro de la fuerza pública afectado |
| `delitos_ambientales` | `9zck-qfvc` | 2003 | 86.330 | un delito ambiental |
| `delitos_informaticos` | `4v6r-wu98` | 2006 | 535.034 | un delito informático |
| `delitos_sexuales` | `bz43-8ahq` | 2003 | 453.195 | una víctima de delito sexual |
| `extorsion` | `q2ib-t9am` | 2003 | 132.453 | un caso de extorsión |
| `homicidio` | `m8fd-ahd9` | 2003 | 345.917 | una víctima de homicidio |
| `homicidio_transito` | `uav5-b85g` | 2003 | 128.900 | una víctima en accidente de tránsito |
| `hurto_comercio` | `7i2x-h5vp` | 2003 | 682.898 | un hurto a comercio |
| `hurto_financieras` | `i7h7-wmjc` | 2003 | 2.533 | un hurto a entidad financiera |
| `hurto_personas` | `4rxi-8m8d` | 2003 | 3.801.411 | un hurto a persona |
| `hurto_residencias` | `7mn7-vzqp` | 2003 | 619.378 | un hurto a residencia |
| `hurto_vehiculos` | `csb4-y6v2` | 2003 | 812.279 | un hurto de vehículo |
| `invasion_tierras` | `kvjj-d2ay` | 2003 | 16.216 | un caso de invasión de tierras |
| `lesiones` | `jr6v-i33g` | 2003 | 1.919.771 | una víctima de lesiones personales |
| `lesiones_transito` | `ntej-qq7v` | 2003 | 885.829 | una víctima lesionada en accidente |
| `pirateria_terrestre` | `sutf-7dyz` | 2003 | 10.488 | un caso de piratería terrestre |
| `secuestro` | `d7zw-hpf4` | 2003 | 10.879 | una víctima de secuestro |
| `terrorismo` | `yi5j-5fe9` | 2003 | 15.840 | un hecho terrorista |
| `trata_personas` | `95c7-mm6s` | 2003 | 6.361 | una víctima de trata |
| `violencia_intrafamiliar` | `gepp-dxcs` | 2003 | 1.651.032 | un caso de violencia intrafamiliar |
| `voladura_oleoductos` | `ec2r-4byk` | 2007 | 1.378 | una voladura de oleoducto |
| `voladura_puentes` | `m98b-cdys` | 2003 | 1.351 | una voladura de puente o vía |

`cod_muni` es la clave DIVIPOLA, así que el cruce con geometría o con cualquier
otra fuente territorial es **por código**, sin pasar por el nombre.

### Los 14 datasets que estaban fuera, y dónde están ahora

MinDefensa publica **37** con este mismo esquema. Los otros 14 son operativos
del Estado —incautaciones, erradicación, aspersión, minas intervenidas, capturas
por minería ilegal, destrucción de infraestructura— y **no comparten unidad**:

- En `ERRADICACIÓN` (`p72f-qcvk`) la `cantidad` son **hectáreas**: la columna
  `unidad` vale `HECTAREA` en las 145.958 filas.
- En `INCAUTACIONES DE COCAÍNA` (`26zg-9p9r`) la columna `unidad` trae valores
  como `0.002` y `0.003`: son cantidades, no unidades.
- En `MINAS INTERVENIDAS` (`gr35-i7pm`) el `unidad_de_medida` es nulo en las
  15.827 filas.

Sumar eso junto a homicidios sería sumar kilos con personas. Ahora **sí
están en el registro**, pero en su propia familia (`OPERATIVOS`, ver más
abajo) y con la unidad de cada uno medida y escrita en sus notas: la
separación es lo que impide la suma. Una prueba de contrato vigila que la
unidad de `ERRADICACIÓN` siga siendo hectáreas, y otra, que `test_registro.py`
no deje colarse un operativo dentro de la familia de criminalidad.

### Tres trampas del dato

**`HURTO A COMERCIO` y `HURTO A RESIDENCIAS` fueron el mismo dataset, y ya no.**
Hasta agosto de 2026 los dos servían 613.637 filas y 614.669 casos, idénticos
año por año; este documento decía «nunca los sumes» y había contrato que lo
comprobaba. MinDefensa recargó sus 23 datasets de criminalidad el **21-oct-2026**
y la duplicación se deshizo: hoy son 682.898 casos en comercio contra 619.378 en
residencias, **sin un solo año en que coincidan**. Sumarlos es legítimo.

El que estaba mal era `HURTO A COMERCIO`. No lo dice la fuente —ningún
changelog acompaña la recarga— sino cómo creció cada cifra: entre el recuento
del 18-ago-2026 y el del 5-nov-2026 los 22 datasets restantes subieron **menos
del 4 %** —el máximo es delitos informáticos, con 3,9 %—, lo que cabe en tres
meses de registros nuevos (homicidio, +0,65 %; residencias, +0,77 %), mientras
comercio subió **11 %**. Ninguna acumulación
explica ese salto; sí lo explica que esa serie sea otra. Así que, hasta octubre
de 2026, `HURTO A COMERCIO` servía los hurtos a residencias.

Esto importa hacia atrás: **una descarga anterior al 21-oct-2026 trae el dato
duplicado**, y cualquier cifra de hurto a comercio publicada antes de esa fecha
es, en realidad, de residencias. El contrato que comprobaba la identidad ahora
comprueba lo contrario, año por año, porque la afirmación que el registro hace
hoy es que son dos series.

**La serie de los dos hurtos se rompe en 2017.** Comercio pasa de 23.060 casos
en 2016 a 60.311 en 2017; residencias, de 24.191 a 46.550. Más que duplicarse en
un año, las dos. No es un artefacto de la recarga ni del registro entero: el
homicidio se queda plano en los mismos años (12.045 y 11.957) y los vehículos
suben 6 %. Una comparación que cruce 2017 —«los hurtos a comercio se
triplicaron desde 2016»— mide la ruptura, no el fenómeno. Las notas del
registro lo advierten en cada consulta y hay contrato que vigila el salto: si
algún día la fuente lo alisa, las notas sobran.

**`cantidad` no siempre vale uno.** Un hecho puede tener varias víctimas:
homicidio tiene 345.195 filas y 345.917 víctimas; violencia intrafamiliar,
675.813 filas y 1.651.032 casos. Se suma `cantidad`, nunca se cuentan filas.

Las cifras de la tabla son del **5-nov-2026** y la serie llega al 30-sep-2026.

## Registro mercantil y societario

### `c82u-588k` — RUES · Personas naturales, jurídicas y ESAL

**9.436.330 filas**, atribución Confecámaras. Es la fuente que las APIs
comerciales venden como «consultar RUES por NIT», y está aquí como dataset
abierto.

Cuatro cosas hay que saber antes de usarla, y las cuatro cambian el resultado:

**Una fila es una matrícula, no una empresa.** 5.091.481 están `CANCELADA` y
3.919.062 `ACTIVA`. «Cuántas empresas hay en Colombia» no se responde contando
filas.

**La mayoría del dataset son personas, no empresas.** `categoria_matricula`
reparte 6.962.889 en `PERSONA NATURAL` y 2.473.441 en
`SOCIEDAD ó PERSONA JURIDICA PRINCIPAL ó ESAL`. **Fíjate en la `ó` acentuada**:
escribirla como una `o` normal devuelve cero filas.

**`clase_identificacion` no discrimina personas.** 517.527 personas naturales
figuran con clase `NIT`. El discriminador fiable es `categoria_matricula`, y de
ahí depende el motor de privacidad: apoyarlo en la clase habría dejado pasar
medio millón de personas como empresas.

**El NIT vive en dos columnas y a veces en ninguna.** En 485.630 sociedades la
columna `nit` está vacía y el número solo aparece en `numero_identificacion`.
SECOLINSA S A S tiene estados financieros en Supersociedades y su `nit` aquí
está en blanco. Toda consulta por documento mira las dos.

Y dos detalles de tipo:

- **`nit` es `text`**: hay que filtrar con comillas (`nit='890903938'`). Sin
  ellas, Socrata responde `query.soql.type-mismatch`.
- **Las fechas son `text` en formato `YYYYMMDD`** (`19841122`), no
  `calendar_date`: `between` no funciona y hay que comparar cadenas.
- **`inscripcion_proponente` vale `000000000000` en 8.563.804 filas.** Parece un
  número de registro en el RUP y casi siempre es un relleno de ceros.

### `nb3d-v3n7` — RUES · Establecimientos, agencias y sucursales

**6.391.836 filas.** Son los puntos de venta, no las sociedades: una sociedad
puede tener decenas y cada una cuenta como fila. Se une por `nit_propietario`.

### `pfdp-zks5` y `prwj-nzxa` — Supersociedades · Estados financieros NIIF

**19.638.408** y **8.091.357 filas**. Formato largo XBRL: una fila por concepto,
empresa y corte, así que **el balance de una empresa son cientos de filas**.

| Trampa | Detalle |
|---|---|
| `periodo` es relativo | Vale «Periodo Actual» o «Periodo Anterior» respecto al radicado, no un año. El año está en `fecha_corte`. Sin fijarlo, cada corte sale duplicado con su comparativo. |
| `valor` es `text` | Hay que castearlo para sumar o comparar. |
| Los conceptos con tilde traen **mojibake de origen** | El byte guardado es U+FFFD, así que `concepto = 'Ganancia (pérdida)'` devuelve **0** filas habiendo 627.932. Se piden con `like 'Ganancia (p_rdida)'`. |
| No todas las empresas están | Los bancos y las aseguradoras reportan a la **Superfinanciera**: Bancolombia no tiene una sola fila aquí. Ausencia no es ausencia de actividad. |

Los conceptos sin tilde sí casan por igualdad: `Total de activos`,
`Total pasivos`, `Patrimonio total`, `Ganancia bruta`,
`Ingresos de actividades ordinarias`, `Costo de ventas`.

### `6cat-2gcs` — Supersociedades · «10.000 Empresas más Grandes»

**50.000 filas, no 10.000**: son 10.000 por año, de 2021 a 2025. Sin fijar
`a_o_de_corte` cada empresa sale cinco veces.

**Los importes son texto con signo de peso y están en billones.** Ecopetrol 2025
figura con `ingresos_operacionales` = `"$ 100.59"`, que son 100,59 billones de
pesos; `total_activos` = `"$ 198.11"`. La fuente no declara la unidad en ninguna
columna: se deduce de contrastar con los estados publicados, y hay prueba de
contrato que lo vigila.

Consecuencia práctica: **`ingresos_operacionales::number` falla** con
`invalid input syntax for type numeric: "$ 100.59"`. Y ordenar por el texto tal
cual es peor, porque es silencioso: `"$ 9.03"` quedaría por encima de
`"$ 100.59"`. Hay que quitar el signo antes de castear:

```sql
ORDER BY replace(replace(ingresos_operacionales, '$ ', ''), ',', '')::number DESC
```

Además, `nit` se sirve como `"899999068.00"` aunque esté declarado `Number`; la
igualdad con el entero (`nit = 899999068`) sí funciona.

## Sanciones y antecedentes

Cuatro fuentes, y lo primero que hay que decir de ellas es su tamaño:

| Dataset | Filas | Trae documento | Para qué sirve de verdad |
|---|---|---|---|
| `iaeu-rcn6` · SIRI, Procuraduría | 42.124 | sí | Sanciones a servidores públicos y fuerza pública |
| `4n4q-k399` · SECOP I, multas | 1.716 | **sí** | La única de contratación que se puede cruzar por documento |
| `it5q-hg94` · SECOP II, multas | 588 | no | Casi nada: el 91 % son comentarios positivos |
| `jr8e-e8tu` · Responsabilidad fiscal, CGR | **60** | sí | Nada: muestra residual parada en 2022 |

**Ninguna consulta del servidor devuelve un cero desnudo sobre estas fuentes.**
Un cero en una base de antecedentes se lee como un certificado limpio, y no lo
es: son extracciones incompletas y con rezago. Los certificados con validez los
expiden la Procuraduría, la Contraloría y la Policía en sus propios portales.

Hubo una quinta: los contadores y revisores fiscales sancionados (`fs36-azrv`,
1.451 filas). La Junta Central de Contadores la cerró —responde 403 y ya no sale
en el catálogo—, así que está en `RETIRADOS` y una prueba de contrato avisará si
vuelve.

### `iaeu-rcn6` — SIRI

`calidad_persona` reparte las 42.124 sanciones así:

| Calidad | Sanciones |
|---|---|
| Miembro de la fuerza pública | 26.091 |
| Servidor público | 15.736 |
| Particular que ejerce función pública | 143 |
| NA | 128 |
| **Contratista** | **18** |
| Particular | 8 |

De ahí la advertencia que lleva cada respuesta: para verificar a un proveedor
del Estado, SIRI está vacío en la práctica. Es, en cambio, una fuente excelente
para estudiar cómo sanciona el Estado a sus propios funcionarios.

Trae **nombre completo y cédula**, repartidos en cuatro columnas
(`primer_nombre`, `segundo_nombre`, `primer_apellido`, `segundo_apellido`) y
ninguna con el nombre entero: buscar por nombre obliga a mirar las cuatro y
devuelve homónimos. Pasa por el motor de privacidad. Todas las columnas son
`text`, fechas y duraciones incluidas.

### `it5q-hg94` — SECOP II · «Multas y Sanciones»

El título engaña y conviene desglosarlo. `tipo`:

| Tipo | Filas |
|---|---|
| Comentarios positivos | 533 |
| Comentarios negativos | 55 |

Y `estado`:

| Estado | Filas |
|---|---|
| A la espera de aprobación | 379 |
| Publicado por el administrador de la plataforma | **145** |
| Rechazado por el administrador | 33 |
| Borrador | 31 |

Es la tabla de **retroalimentación de proveedores**, no un registro de
sanciones. Contar las 588 filas como sanciones multiplica la cifra por diez. El
servidor filtra a negativos y publicados.

Y `as_codigo_proveedor_objeto` es un **código interno de SECOP**, no el NIT
(`4936100` para ENVIROMENTAL SYSTEMS SAS): no sirve para cruzar con el RUES ni
con los contratos. Esa fuente solo se puede mirar por nombre.

## Educación

### `kgxf-xxbe` — ICFES · Saber 11

**7.109.704 filas de microdato individual**: una por estudiante y aplicación,
con género, fecha de nacimiento, estrato de la vivienda, escolaridad de la madre
y del padre, y si el hogar tiene automóvil, lavadora o internet.

**El servidor solo la expone agregada.** No es que la fila individual esté
bloqueada: no existe el camino. Y `co_educacion_saber11` descarta por defecto
los grupos con menos de 20 estudiantes, porque un promedio sobre tres personas
no es comparable con uno sobre mil y además se acerca a identificar a quien lo
compone.

| Trampa | Detalle |
|---|---|
| Los puntajes son `text` | `punt_global` incluido: hay que castear para promediar. |
| `periodo` mezcla dos poblaciones | Es año+semestre pegados (`20224`). Los acabados en **4** son la aplicación masiva de octubre (~1,1 M de estudiantes); los acabados en **1**, la de marzo (~15 mil, sobre todo repitentes y validantes). `max(periodo)` devuelve a veces la de marzo presentada como «el último año». |
| `punt_global` no es la suma de las áreas | Cada una entra con su propia ponderación. |
| La serie termina en 2022-4 | Sin actualizar desde el 23-ago-2023. |

Y una advertencia que no es técnica: **ordenar colegios por promedio no los
ordena por calidad.** El puntaje correlaciona fuerte con el estrato y la
escolaridad de los padres, que están en la misma fuente; agrupar por `estrato` o
`educacion_madre` lo hace visible en una llamada.

`u37r-hjmu` (Saber Pro) e `iwgf-bkfk` (Saber TyT) son los equivalentes
universitario y técnico, con las mismas reglas.

### `nudc-7mev` — MinEducación · Estadísticas por municipio

**15.707 filas**: ~1.100 municipios por año. Es la **única fuente del servidor
con población municipal**, y es solo la de 5 a 16 años (`poblaci_n_5_16`).

> **No sirve de denominador para tasas de criminalidad.** Es la pregunta que se
> hace sola al verla, y la respuesta es que no: ni es población total ni el rango
> de edad coincide con el de las víctimas.

Los nombres de campo llevan **la tilde comida por el slug**: `a_o`,
`deserci_n`, `poblaci_n_5_16`, `c_digo_municipio`, `tama_o_promedio_de_grupo`.
Los indicadores son porcentajes y vienen como `text` pese a estar declarados
`Number`.

**La cobertura bruta pasa de 100 % con normalidad**: cuenta matriculados de
cualquier edad sobre la población del rango teórico. Medellín 2023 estaba en
107,16 %. La neta es la que no puede pasar de 100.

`c_digo_municipio` es la clave DIVIPOLA, así que cruza con criminalidad y
geometría por código.

## Territorio

### `nkjx-rsq7` — DNP · Medición del Desempeño Municipal

**22.020 filas** en formato largo: 1.101 municipios × 4 indicadores × 5 años
(2016-2020). Los indicadores son `MDM`, `Componente de gestión`,
`Componente de resultados` y `Grupo de dotaciones iniciales`.

**La serie se paró en 2020**, aunque la ficha del dataset diga que se actualizó
el 21-feb-2022. El MDM se sigue publicando cada año: citar esto como «el
desempeño municipal» sin la fecha es citar algo de hace un lustro.

**El MDM solo se compara dentro del mismo grupo de dotaciones iniciales.** Un
municipio con hospital y universidad no parte de donde parte uno sin acueducto,
así que un ranking nacional de mayor a menor mezcla cosas que el índice no
pretende comparar.

**No es TerriData**: el catálogo completo de indicadores territoriales del DNP no
tiene API pública.

## Presupuesto público

Lo que cada entidad tiene para gastar y lo que ha hecho con ello. SECOP enseña lo que
se contrata; aquí están además la nómina, las transferencias y la deuda. **Ninguna de
estas fuentes incluye las regalías**, que van en un presupuesto propio de dos años.

### El CUIPO de la Contraloría: cuatro tablas para lo territorial

| Dataset | Qué trae | Filas |
|---|---|---|
| `d9mu-h6ar` | Lo presupuestado para gastar | 7.892.440 |
| `4f7r-epif` | Lo comprometido, obligado y pagado | 13.175.689 |
| `22ah-ddsj` | Lo que esperaba recibir | 2.085.777 |
| `9axr-9gnb` | Lo recaudado | 2.799.002 |

Municipios, departamentos, hospitales, empresas de servicios, CAR y universidades, en
quince cortes trimestrales de marzo de 2023 a septiembre de 2026. Es la fuente más útil
del servidor y la que más fácil se lee mal. Medido sobre el país entero:

- **La cuenta es un árbol.** La fuente publica todos sus pisos y la cuenta `2` ya es el
  total del gasto. Sumar la columna cuenta cada peso tantas veces como niveles tenga
  encima.
- **Cada corte acumula desde enero.** `periodo` es texto con la forma `20260901`, y
  sumar los cuatro de un año cuenta el mismo peso cuatro veces.
- **Hay seis bolsillos** en `cod_vigencia_del_gasto`: 1 el año en curso, 2 reservas, 3
  cuentas por pagar, y 4, 5 y 6 los mismos tres para vigencias futuras. El presupuesto
  del año es 1 + 4. No lo dice la fuente: se dedujo de que los gastos y los ingresos
  tienen que dar lo mismo, y así cuadran al peso en 829 de 1.103 municipios. Con el
  bolsillo 1 solo son 781, y con todos juntos, 91.
- **La inversión cambia de cuenta entre tablas.** Es la `2.99` en lo presupuestado y la
  `2.3` en lo ejecutado: cruzarlas por `cuenta` deja toda la inversión sin presupuesto.
- **`22ah-ddsj` tiene las columnas corridas.** La cuenta está en `ambito_codigo`, el
  presupuesto inicial en `cod_detalle_sectorial` y el definitivo en
  `nom_detalle_sectorial`. Todo es texto, así que los montos piden `::number`.
- **Trae errores de reporte.** A diciembre de 2025, 24 municipios figuraban con más
  comprometido que presupuesto y 127 con sus gastos y sus ingresos a más de un 1 % de
  distancia.

Los dos primeros dígitos de `cod_programatico_mga` son el sector, con la misma
numeración que el presupuesto nacional; los cuatro primeros, el programa. Lo llevan las
alcaldías y las gobernaciones, y no los hospitales ni las universidades.

Sin filtrar por entidad, o por cuenta y periodo a la vez, no contesta a tiempo.

### `5c7g-ptic` — Contaduría · Directorio del CHIP

**94.956 filas, 4.516 entidades.** Su valor es que tiene el NIT y el código del CHIP en
la misma fila. El código de un municipio lleva dentro su DIVIPOLA —`25320` es
`212025320`— salvo en siete recientes: Norosí, Guachené, Tuchín, San José de Uré,
Coveñas, Barrancominas y Nuevo Belén de Bajirá.

Un NIT puede ser de varias entidades, y `101010101:0` es un relleno.

### `5phs-yqfw` — MinHacienda · Presupuesto General de la Nación

**632.581 filas**, de 2019 a 2026, una foto por mes que también acumula desde enero. A
2026 le faltan febrero y marzo.

- **Aquí sí se puede sumar sin fijar un nivel**: solo publica los rubros del final del
  árbol.
- **`vigencia` separa lo del año** de las reservas y las cuentas por pagar, que traen
  apropiación cero y pagos de verdad.
- **La historia está reclasificada con la estructura de hoy.** El ICBF figura en
  Igualdad desde 2019, cuando ese ministerio no existía. Las entidades se siguen por
  código: cuatro de 245 cambiaron de nombre y ninguna de código.
- **No se suma con el CUIPO.** Incluye lo que la Nación les gira a los territorios, que
  lo vuelven a gastar en el suyo.

## Empleo público

### `h8rs-jxum` — Función Pública · Planta del SIGEP

**4.166 entidades en un solo corte**, septiembre de 2026: 158.544 personas en lo
nacional y 133.076 en lo territorial. Trae sexo, edad y nivel educativo, sin nombres.

- **No es toda la nómina del Estado.** No están los uniformados ni los docentes, y Bogotá
  lleva la suya en otro sistema, el SIDEAP: aquí figuran 12 personas.
- **`salario_mensual_promedio` no se puede usar**: es cero en 116 entidades y queda por
  debajo del salario mínimo en 898.
- `departamento`, `municipio` y los códigos DIVIPOLA vienen vacíos en todas las filas.
  Para situar una entidad hay que pasar por el NIT.

### `3qxn-uc22` — Función Pública · Personas expuestas políticamente

**42.678 cargos de 34.359 personas**, con nombre y cédula: pasa por el
[motor de privacidad](arquitectura.md#el-motor-de-privacidad). Estar aquí **no es una
irregularidad**. Es ocupar un cargo con mando o con firma sobre dinero público, y a
quien contrate con esa persona le pide mirar con más cuidado.

La lista solo guarda el cargo y los dos años siguientes: quien salió antes ya no figura,
así que una ausencia no dice que no lo haya sido.

### `83qu-fqy5` — Función Pública · Conflictos de interés

**3.607.836 declaraciones** de la Ley 2013 de 2019, y 3.223.613 son de contratistas.
También con nombre y cédula. Marcar «SI» es **cumplir** la ley, que pide declarar el
posible conflicto; no significa que lo haya. `descripc_otros_posibles` es texto libre y a
veces nombra a familiares, que no son personas públicas: agrupar por ella pide
`finalidad`, igual que agrupar por el nombre.

### `daed-z4fw` — Función Pública · FURAG

**1.011.662 filas** de 2022 a 2025: la nota de cada entidad en cada política de gestión.

- **Es autodiagnóstico.** Sale de un formulario que responde la propia entidad, y se lee
  contra `promedio_grupo_par`, que son las comparables.
- **Para una serie se filtra por `id_indice`**, porque los nombres cambian de un año a
  otro: `POL05` es contratación y `POL15`, transparencia.
- **El código SIGEP cambia de forma cada año.** Guaduas es `626`, `0626` y `00626`, y en
  2022 los de cuatro cifras llevan coma de miles (`1,832`).

## Tránsito

### `72nf-y4v3` — Federación Colombiana de Municipios · SIMIT

**31.839.717 multas** de 2019 a 2025, con la placa del vehículo. La placa lleva a su
dueño, así que esta fuente **solo se agrega**. No es el estado de cuenta: ese sigue
detrás de un formulario con captcha.

- **Hay que filtrar por `ciudad` y por `vigencia` a la vez**, y el año va entre comillas
  porque es texto. Suele contestar en menos de diez segundos, pero el 26-dic-2026
  consultas iguales tardaron desde medio segundo hasta 175. Por ciudad sola son de 20
  segundos a dos minutos.
- **`ciudad` no cubre todos los municipios**: en Cundinamarca hay 27 nombres para 116. Y
  no se escriben con una regla: «Choconta» sin tilde, «Cajicá» con ella, «La Mesa - Dept
  Cundinamarca», «SIBATÉ - DEPT CUNDINAMARCA».
- `fecha_multa` es texto con la forma `dd/mm/aaaa`: no se puede ordenar por ella.

## Macro

### `CPTOTNSXN` — Banco Mundial · IPC mensual de Colombia

La única serie del registro que no está en `datos.gov.co`. El DANE publica el IPC en
hojas de cálculo, no por API; el Banco Mundial sí sirve el índice **total nacional**, mes
a mes desde enero de 1987 y sin clave. Puesto en diciembre de 2018 = 100 da los números
oficiales al segundo decimal en los diciembres de 2019 a 2024, y una prueba de contrato
lo repite a diario, porque de esa coincidencia depende que se pueda usar.

- **Llega con meses de retraso.** El 26-dic-2026 el último era julio.
- **Los meses sin publicar vienen igual**, con `null`: contar filas da de más.
- **Sus errores llegan con HTTP 200.**
- Hay dos series parecidas que no sirven: `CPTOTSAXN` está desestacionalizada, y la de los
  World Development Indicators es el promedio de cada año.

### `32sa-8pi3` — Superfinanciera · TRM

**8.381 filas.** Una fila puede cubrir **varios días**: la TRM de un viernes
rige sábado y domingo, y `vigenciahasta` lo dice. Preguntar por
`vigenciadesde = '2024-01-21'` —un domingo— devuelve cero habiendo tasa vigente,
que es la del 20 con vigencia hasta el 22. Hay que buscar el rango que contiene
la fecha.

Es la TRM que certifica la Superfinanciera, no una tasa de mercado intradía.

### `axk9-g2nh` — Superfinanciera · Tasas de captación

**2.102.178 filas.** Una fila es lo que **una entidad** reportó en un corte, no
una tasa de mercado: promediar sin ponderar por `monto` da una cifra que no es
la del sistema, porque una entidad pequeña con tasa alta pesa lo mismo que un
banco grande.

Sin filtro, la agregación hace un recorrido completo y agota el tiempo, así que
la herramienta exige al menos `desde` o `descripcion`.

## Fiscalía · el SPOA

La otra mitad del delito. MinDefensa cuenta **denuncias**; la Fiscalía cuenta
**qué pasó con ellas**. Y cubre lo que ninguna otra fuente abierta publica por
municipio: los delitos contra la administración pública.

### `dbdv-iihs` — Procesos

**23.783.687 filas** desde 2010, solo Ley 906. Lo anterior (Ley 600) no está.

**Una fila no es un proceso.** Un proceso con varios delitos trae una fila por
delito. En Guaduas son **16.204 filas y 15.665 procesos distintos**; para
contar procesos hay que pedir `count(distinct proceso_anonimizado)`.

Tres trampas más, todas medidas:

- **Los nombres van en Title Case y sin tilde**: `Guaduas`, `Cundinamarca`,
  `Delitos Contra La Administracion De Publica` —con la errata de la fuente—.
  Y el `LIKE` de Socrata **distingue mayúsculas**: `'%ADMINISTRACI%'` devuelve
  **0** y `'%Administraci%'` devuelve **582** en ese mismo municipio. Filtrar
  por `cod_dane_hecho`.
- **Agrupar por `municipio_hecho` expira**; por `cod_dane_hecho`, no.
- `etapa` y `estado` son el valor de **hoy**, no el del momento del hecho: una
  serie por año del hecho mezcla procesos de hace quince años con los de este
  mes.

No identifica a nadie: `proceso_anonimizado` es un SHA-256 y no hay columnas de
persona. Se consulta libre.

### `piva-db2c` y `hr73-zqjf` — Procesados y víctimas

**33.013.953** y **17.988.620** filas. Aquí la fila **es una persona**: sexo,
grupo etario, etnia, pueblo indígena, nivel educativo, discapacidad,
orientación sexual e identidad de género, más el municipio y el delito. Sin
nombre ni cédula, pero en un municipio pequeño eso es alguien.

Están en `core.privacidad.MICRODATO`: se agregan, no se listan. Víctimas
incluye además caracterización de feminicidio y la marca `victima_nna` de
menores de edad.

Una persona aparece varias veces, una por delito y por proceso:
`id_procesado_anonimizado` no es una persona, es un registro de vinculación.

## Regalías

Dos sistemas que hablan del mismo dinero y no siempre coinciden.

### `mzgh-shtp` — DNP · Proyectos del SGR

**35.010 proyectos**, y la **única fuente abierta con avance físico de obra**:
SECOP II no lo tiene. Tres avisos:

- El porcentaje lo reporta la entidad ejecutora, que a menudo figura como su
  propio `interventor`. Los terminados suelen declarar 100 % exacto.
- `ejecucionfisica` viene **vacía** en proyectos en ejecución. La ausencia no
  es cero y no se promedia como si lo fuera.
- No tiene municipio: `entidadejecutora` es texto y `codejecutor` no es
  DIVIPOLA.

### `uwns-mbwd` — DNP · Contratos de los proyectos

**2.326.101 filas**. Es el puente de un BPIN a los contratos que lo ejecutaron,
**SECOP I incluido**. Un contrato puede venir **partido en varias filas** —el
valor base y sus adiciones por separado—, así que sumar `valorcontrato` por
BPIN infla; `valorcontrato` además es TEXT, de modo que ordenar por él ordena
alfabéticamente.

`estadoproyecto` aquí y `estado` en `mzgh-shtp` **se contradicen**: hay
proyectos «Terminado» en uno y «EN EJECUCIÓN» en el otro. Se citan los dos.

### `br9a-gygu`, `g4qj-2p2e`, `e624-d9uy`, `xb6a-jh3a` — MinHacienda

22.675, 5.335, 5.284 y 4.046 filas. Solo el primero baja a proyecto y lleva
`codigobpin`: es la vía para cruzar la plata del MinHacienda con el avance
físico del DNP. `vigencia` es un **bienio**, no un año. En ingresos, los
valores son **acumulados**: el flujo es la diferencia entre dos meses.

## Medicina Legal · forense

Once datasets, **todos microdato individual**: la fila es una víctima, con
etnia, orientación sexual, discapacidad, municipio, día y franja horaria del
hecho, agresor presunto y diagnóstico de la lesión. Son datos sensibles del
artículo 5 de la Ley 1581, así que la política es la de Saber 11: **se agrega,
no se lista**, por cualquier vía.

| Dataset | Qué cuenta | Filas |
|---|---|---|
| `vtub-3de2` | una víctima de homicidio | 125.284 |
| `f75u-mirk` | una víctima de suicidio | 26.558 |
| `8hqm-7fdt` | una persona reportada desaparecida | 212.803 |
| `ers2-kerr` | una víctima de violencia intrafamiliar | 236.840 |
| `9fs6-37ea` | una víctima de violencia de pareja | 438.786 |
| `hyqu-diue` | un examen por presunto delito sexual | 233.352 |
| `s65h-7665` | una muerte en evento de transporte | 73.403 |
| `irg9-q5fx` | una muerte accidental | 33.254 |
| `6cjn-eevd` | una lesión accidental | 27.621 |
| `2kpj-cktv` | una lesión fatal de causa externa (preliminar) | 49.474 |
| `79dd-d24f` | una lesión no fatal de causa externa (preliminar) | 290.281 |

Tres cosas que no se pueden hacer con ellos:

- **No son el conteo policial.** El homicidio forense de `vtub-3de2` no
  coincide con el `HOMICIDIO` de MinDefensa, y la diferencia entre los dos es
  un dato en sí mismo. No son intercambiables ni sumables.
- **Violencia intrafamiliar y violencia de pareja se solapan**: son dos cortes
  del mismo sistema. Sumarlos duplica.
- **Los dos preliminares son del año en curso y cambian.** No se mezclan con
  las cifras definitivas.

En desaparecidos, `estado_de_la_desaparicion` separa a quien sigue desaparecido
de quien apareció: contar filas sin filtrarlo cuenta las dos cosas.

## Operativos · MinDefensa y Policía

Los catorce datasets que **estaban fuera** de la familia de criminalidad entran
ahora, con otros cinco, en su **propia familia**. La separación es justo lo que
impide sumarlos con homicidios: aquí la `cantidad` son hectáreas, kilos,
galones o unidades.

| Dataset | Unidad medida | Filas |
|---|---|---|
| `p72f-qcvk` ERRADICACIÓN | `unidad` = HECTAREA en todas | 146.232 |
| `uvrw-m4tm` ASPERSIÓN | HECTAREA en todas | 9.889 |
| `g228-vp9d` MARIHUANA | KILOGRAMO en todas | 495.622 |
| `3cjd-phaj` BASUCO | KILOGRAMO en todas | 237.611 |
| `nxbk-nikm` BASE DE COCA | KILOGRAMO en todas | 177.570 |
| `26zg-9p9r` COCAÍNA | **rota**: trae 0.002, 0.003, 0.005 | 156.187 |
| `iat2-gskt` HEROÍNA | KILOGRAMO en todas | 11.018 |
| `n997-hhiv` INSUMOS SÓLIDOS | KILOGRAMO en todas | 68.744 |
| `k2wp-tdv7` INSUMOS LÍQUIDOS | GALON (61.970) y UNIDAD (78) | 62.048 |
| `s29y-2xjd` INFRAESTRUCTURA DE DROGA | UNIDAD en todas | 38.314 |
| `dxs6-mdeg` MAQUINARIA | UNIDAD en todas | 8.012 |
| `gr35-i7pm` MINAS INTERVENIDAS | **vacía** en las 16.774 | 16.774 |
| `fr5q-rz2x` GESTIÓN DEL RIESGO | una actuación | 103.359 |
| `3wcs-8xp9` CAPTURAS POR MINERÍA ILEGAL | una persona | 6.220 |
| `3pur-d5ez` DESMOVILIZACIÓN | una persona; fecha en `fecha` | 5.284 |
| `ajsa-ebuq` DESVINCULACIÓN DE MENORES | una persona; fecha en `fecha` | 6.831 |
| `xg7g-dzk4` SOMETIMIENTO | una persona; **sin `cantidad`** | 2.705 |
| `u8eq-92tb` MASACRES | `casos` y `victimas`, **sin `cantidad`** | 456 |
| `3jdh-nmwu` CAPTURAS (Policía) | capturas de un perfil; municipio en `codigo_dane` | 3.746.786 |

Cuatro trampas que hay que repetir porque cuestan dinero:

- **`26zg-9p9r` tiene la columna `unidad` rota.** En vez de KILOGRAMO trae
  cantidades. La unidad real es el kilogramo; el campo no sirve para
  comprobarlo. Hay contrato que lo vigila, para poder decirlo el día que lo
  arreglen.
- **`n997-hhiv` escribía la unidad de dos formas**, KILOGRAMO y kILOGRAMO, y la
  fuente lo corrigió en otoño de 2026. Si trabajas con una descarga anterior,
  agrupar por `unidad` te dará dos grupos que son el mismo.
- **`k2wp-tdv7` no es homogéneo**: 61.970 filas en galones y 78 en unidades.
  Sumar la columna mezcla galones con bultos.
- **`u8eq-92tb` tiene dos medidas.** `casos` cuenta masacres y `victimas`
  cuenta personas; elegir mal cambia la cifra por cuatro o más.

Y una de método: `3jdh-nmwu` es de la Policía, no de MinDefensa, así que el
municipio va en `codigo_dane` y no en `cod_muni`. Mide la respuesta del Estado,
no el delito: una captura no es un caso ni una condena.

## Conflicto · Unidad para las Víctimas

`ykxr-xynr` (8.538.627 filas) y `9qih-4vkc` (11.566.909). Son cifras ya
agregadas; no hay microdato.

**Hay cuatro conteos de persona y no son intercambiables**: `per_ocu` es dónde
ocurrió el hecho, `per_decla` dónde se declaró, `per_ubic` dónde vive hoy la
víctima y `per_sa` los sujetos de atención. Elegir el equivocado cambia el mapa
entero. `eventos` cuenta hechos, no personas.

Dos avisos de formato, los dos medidos:

- La `fecha_corte` viene **aaaa/mm/dd en `ykxr-xynr` y dd/mm/aaaa en
  `9qih-4vkc`**: dos formatos en la misma familia.
- Y como es TEXT, **`max(fecha_corte)` miente**: devuelve `31/12/2025` cuando
  el corte más reciente es `31/10/2026`, porque ordena alfabéticamente.

Los datasets apilan varios cortes: sin filtrar `fecha_corte` se suman cortes
distintos del mismo universo.

## Penitenciario · INPEC

`ux6v-gpit`, **7.333 filas**: un establecimiento de reclusión en un mes, con
capacidad, población, sobrepoblación y hacinamiento ya en porcentaje, y con
códigos DIVIPOLA. Es una **serie mensual**: sin filtrar `anno` y `mes` la
población sale multiplicada por el número de cortes. El municipio es el del
establecimiento, no el de origen de las personas presas.

## Agro · DANE y FEDEARROZ

La Encuesta Nacional de Arroz Mecanizado. Son los únicos datasets del DANE en
el portal que no son DIVIPOLA, y estuvieron fuera del registro por un motivo
tonto que se explica en [Cadenas de atribución](#cadenas-de-atribución): el
DANE publica bajo tres literales distintos y aquí solo se conocía uno.

| Dataset | Mide | Unidad |
|---|---|---|
| `9ukf-8mhd` | Producción de arroz paddy verde | toneladas |
| `ygbp-8y7a` | Área sembrada de arroz mecanizado | hectáreas |
| `q3f2-pgh3` | Rendimiento | toneladas por hectárea |

Las tres tienen **66 filas**, van de **2010 a 2026** —2026 solo trae el primer
semestre— y comparten la misma llave: `ano`, `semestre` y `sistema` (RIEGO o
SECANO).

### Las cinco zonas son columnas, no valores

`bajo_cauca`, `centro`, `costa_norte`, `llanos` y `santanderes` son columnas.
No hay zona que agrupar: `co_datos_agregar(agrupar_por="zona")` devuelve un
400, porque ese campo no existe. Para comparar zonas hay que leer las cinco
columnas de cada fila.

Y `ano` y `semestre` son **TEXT**. `ano > 2020` da un 400; se escribe
`ano > '2020'`.

### El área se siembra un semestre y se cosecha al siguiente

Esta es la trampa que importa. Parece natural calcular el rendimiento
dividiendo producción entre área del mismo semestre, y da disparates:

| Año · semestre · sistema | Producción | Área | p/a | Publicado |
|---|---:|---:|---:|---:|
| 2025 · II · SECANO | 1.552.082 t | 40.102 ha | **38,70** | 5,00 |
| 2025 · I · SECANO | 197.465 t | 316.019 ha | **0,62** | 4,30 |

Un arrozal no da 38 toneladas por hectárea. Lo que pasa es que esas 40.102
hectáreas se sembraron en el segundo semestre y se cosecharán en el primero del
año siguiente: **la producción de un semestre sale del área sembrada en el
anterior**. Con ese divisor, 1.552.082 ÷ 316.019 = 4,91, que es el 5,00
publicado.

Comprobado sobre los 64 pares el 20-nov-2026:

| Divisor | Mediana del error | Pares que cuadran |
|---|---:|---:|
| Área del mismo semestre | 16,00 t/ha en secano | 0 de 32 |
| Área del semestre anterior | 0,07 t/ha | 60 de 64 |

### El rendimiento nacional no es una suma

En producción y área, `total_nacional` es la suma de las cinco zonas, con ±1 de
redondeo en algo menos de la mitad de las filas. En rendimiento **no**: un
rendimiento no se suma. Es el promedio de las zonas ponderado por área
sembrada, y difiere de la suma de las cinco columnas en las 66 filas, hasta en
24,6. Sumar esa fila no significa nada.

## Lo que no tiene fuente abierta

Está en el registro como `SIN_FUENTE_ABIERTA` y se expone en el *resource*
`co://sin-fuente-abierta`, porque la pregunta se hace sola al ver el resto del
catálogo y la respuesta correcta es decirlo, no buscar un sustituto.

**Población municipal.** El DANE no publica las proyecciones como API. Bajo sus
[tres cadenas de atribución](#cadenas-de-atribución) en `datos.gov.co` hay **seis
datasets**, tres de DIVIPOLA y tres de la encuesta de arroz; el resto de lo que
aparece buscando «proyecciones de población» son republicaciones de alcaldías
sueltas (Chiquinquirá, Sabaneta, Manizales, Guarne).
Sin denominador no hay tasas por 100.000 habitantes. Una prueba de contrato
vigila si eso cambia, porque el día que cambie se puede construir.

**IPC por ciudad, por ingresos o por producto.** El total nacional sí está, por el
[Banco Mundial](#cptotnsxn--banco-mundial--ipc-mensual-de-colombia). Los demás solo salen
en los anexos de Excel del DANE.

**Sueldos.** La caracterización del empleo público trae un salario promedio por entidad
que no se sostiene. Se puede decir cuánta gente hay y cuánto se gasta en personal, no
cuánto gana nadie.

**Sanciones a contadores.** La Junta Central de Contadores cerró su registro
(`fs36-azrv`): exige iniciar sesión y salió del catálogo.

**Rama Judicial, Registraduría, RUNT, el estado de cuenta del SIMIT, Boletín de
Deudores Morosos.** Solo se consultan por formulario web con captcha. No entran en un
servidor que se define como «sin credenciales».

## Cadenas de atribución

El facet `attribution` de la Discovery API solo acepta el literal completo:
`attribution=DANE` devuelve cero. `co_datos_buscar_datasets` traduce estas
siglas, y el recurso `co://atribuciones` las expone.

**Una entidad puede publicar bajo varias cadenas a la vez**, y entonces una
sola no basta. El DANE usa tres. Mientras aquí hubo una, `entidad="DANE"`
devolvía dos de sus seis datasets y el sobre lo anunciaba como «2 de 2»: un
cero silencioso con forma de respuesta completa, que es justo lo que este
servidor existe para evitar. Ahora se consultan todas y el sobre dice cuántas.

| Sigla | Cadena literal exacta |
|---|---|
| `DANE` | `Departamento Administrativo Nacional de Estadísticas - DANE, Bogotá D.C.` |
| `DANE` | `Departamento Administrativo Nacional de Estadística - DANE` |
| `DANE` | `DANE- FEDEARROZ` |
| `CCE` | `Agencia Nacional de Contratación Pública - Colombia Compra Eficiente, Bogotá D.C.` |
| `MinDefensa` | `Ministerio de Defensa Nacional - MinDefensa, Bogotá D.C.` |
| `Fiscalía` | `Fiscalía General de la Nación, Bogotá D.C.` |
| `MinTIC` | `Ministerio de Tecnologías de la Información y las Comunicaciones - MinTIC, Bogotá D.C.` |
| `Confecámaras` | `Confecámaras, Bogotá D.C.` |
| `Supersociedades` | `Superintendencia de Sociedades SuperSociedades, Bogotá D.C.` |
| `Superfinanciera` | `Superintendencia Financiera de Colombia - SUPERFINANCIERA, Bogotá D.C.` |
| `Procuraduría` | `Procuraduría General de la Nación, Bogotá D.C.` |
| `Contraloría` | `Contraloría General de la República, Bogotá D.C.` |
| `ICFES` | `Instituto Colombiano para la Evaluación de la Educación - ICFES, Bogotá D.C.` |
| `MinEducación` | `Ministerio de Educación Nacional MinEducación, Bogotá, D.C` |
| `DNP` | `Departamento Nacional de Planeación DNP, Bogotá D.C` |
| `JCC` | `Unidad Administrativa Especial Junta Central de Contadores - JCC, Bogotá D.C.` |
| `MinHacienda` | `Ministerio de Hacienda y Crédito Público - MinHacienda, Bogotá D.C.` |
| `Contaduría` | `Unidad Administrativa Especial Contaduría General de la Nación, Bogotá D.C.` |
| `DAFP` | `Departamento Administrativo de la Función Pública - DAFP, Bogotá D.C.` |
| `DAFP` | `Departamento Administrativo de la Función Pública` |
| `DAFP` | `Departamento Administrativo de la Función Pública - DAFP, Bogotá D.C` |
| `FCM` | `Federación Colombiana de Municipios - FCM, Bogotá D.C.` |
| `FCM` | `Federación Colombiana de Municipios` |

Fíjate en las dos primeras del DANE: **`Estadísticas` en plural y `Estadística`
en singular**, la misma entidad escrita de dos formas, y ninguna de las dos es
su nombre legal. Son los literales que exige el facet. La tercera, la de
FEDEARROZ, ni siquiera lo parece, y es la que lleva los tres datasets de arroz. A la
Función Pública le pasa igual: su tercera cadena solo se distingue de la primera en el
**punto final**, y es la de las declaraciones de conflictos de interés.

## Alias de entidad

`co_secop_resolver_entidad` traduce estas siglas a un fragmento que sí aparece
en `nombre_entidad` de `jbjy-vk9h`:

| Sigla | Fragmento |
|---|---|
| `DANE` | `DEPARTAMENTO ADMINISTRATIVO NACIONAL DE ESTADISTICA` |
| `IGAC` | `INSTITUTO GEOGRAFICO AGUSTIN CODAZZI` |
| `ICBF` | `INSTITUTO COLOMBIANO DE BIENESTAR FAMILIAR` |
| `SENA` | `SERVICIO NACIONAL DE APRENDIZAJE` |
| `INVIAS` | `INVIAS` |
| `DIAN` | `DIRECCION DE IMPUESTOS Y ADUANAS NACIONALES` |
| `ANLA` | `AUTORIDAD NACIONAL DE LICENCIAS AMBIENTALES` |
| `UNGRD` | `UNGRD` |

**INVIAS y UNGRD figuran con su sigla y nada más.** Expandirlas a su razón
social daba cero; es el error que la suite de contrato vigila a diario.
