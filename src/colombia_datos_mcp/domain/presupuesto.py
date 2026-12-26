"""Presupuesto público: cuánto hay, cuánto se comprometió y cuánto se pagó.

Dos fuentes que no se parecen. El CUIPO de la Contraloría trae cada trimestre a
los municipios, los departamentos y sus hospitales, empresas y universidades. El
Presupuesto General de la Nación, de MinHacienda, trae cada mes a los ministerios
y sus entidades. Ninguna de las dos incluye las regalías.

Cinco cosas del CUIPO que hay que saber para no dar una cifra falsa, medidas
contra el país entero el 26-dic-2026:

* **La cuenta es jerárquica.** «2» ya es la suma de «2.1», «2.2» y «2.3»: sumar la
  columna cuenta cada peso cuatro o cinco veces. Aquí se suman cuentas del mismo
  nivel y se comprueba que den la raíz.
* **Cada corte acumula lo del año.** Septiembre son nueve meses: sumar los cuatro
  trimestres multiplica el gasto.
* **Hay bolsillos.** Una cuenta viene una vez por el año en curso y otra por las
  reservas y las cuentas por pagar de años anteriores. El presupuesto del año son
  los bolsillos 1 y 4: así cuadra al peso con el de ingresos en 829 de 1.103
  municipios, y sumándolos todos, en 91.
* **La raíz tiene varias filas**, una por sección: alcaldía, concejo, personería.
* **La programación de ingresos tiene las columnas corridas.** La cuenta está en
  `ambito_codigo` y el presupuesto en `nom_detalle_sectorial`; las que se llaman
  `presupuesto_inicial` y `presupuesto_definitivo` traen otra cosa.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field

from ..adapters import socrata
from ..core import format as fmt
from ..core import texto
from ..core.cache import TTL_DATOS, TTL_METADATOS
from ..core.envelope import Fuente, Sobre, Total
from ..core.errors import ErrorNoEncontrado, ErrorValidacion
from ..registry import datasets as reg
from . import directorio

NACION = reg.PRESUPUESTO["nacion"]
_LIC = "CC BY-SA 4.0"
_ATRIB_CUIPO = "Contraloría General de la República"
_ATRIB_NACION = "Ministerio de Hacienda y Crédito Público"

_BOLSILLO = "cod_vigencia_del_gasto"
_DEL_ANIO = ("1", "4")

NOMINAL = ("Son pesos corrientes de cada año. Para comparar años hay que quitarles la "
           "inflación: co_macro_deflactar.")
SIN_REGALIAS = ("No incluye las regalías, que van en un presupuesto aparte de dos años: "
                "co_datos_consultar sobre `mzgh-shtp`.")


@dataclass(frozen=True)
class _Tabla:
    """Una de las cuatro del CUIPO, con sus columnas donde de verdad están."""

    ds: reg.Dataset
    raiz: str
    sumas: dict[str, str] = field(hash=False)
    cuenta: str = "cuenta"

    @property
    def es_gasto(self) -> bool:
        return self.raiz == "2"


_PROGRAMADO = _Tabla(reg.PRESUPUESTO["gasto_programado"], "2", {
    "presupuesto_inicial": "apropiacion_inicial", "presupuesto": "apropiacion_definitiva"})
_EJECUTADO = _Tabla(reg.PRESUPUESTO["gasto_ejecutado"], "2", {
    "comprometido": "compromisos", "obligado": "obligaciones", "pagado": "pagos"})
_PREVISTO = _Tabla(reg.PRESUPUESTO["ingreso_programado"], "1", {
    "presupuesto_inicial": "cod_detalle_sectorial::number",
    "presupuesto": "nom_detalle_sectorial::number"}, cuenta="ambito_codigo")
_RECAUDADO = _Tabla(reg.PRESUPUESTO["ingreso_ejecutado"], "1", {"recaudado": "total_recaudo"})

# El segundo nivel del gasto y, dentro del funcionamiento, el tercero. La inversión
# es 2.3 en la ejecución y 2.99 («consolidación») en la programación. Sumadas, dan
# la raíz peso por peso en el total del país.
CONCEPTOS = {
    "2.1.1": "Gastos de personal (planta)",
    "2.1.2": "Bienes y servicios de funcionamiento",
    "2.1.3": "Transferencias corrientes",
    "2.1.4": "Transferencias de capital",
    "2.1.5": "Comercialización y producción",
    "2.1.6": "Adquisición de activos financieros",
    "2.1.7": "Disminución de pasivos",
    "2.1.8": "Tributos, multas, sanciones e intereses de mora",
    "2.2": "Servicio de la deuda",
    "2.3": "Inversión",
    "2.4": "Operación comercial",
}
_CUENTAS_CONCEPTO = "({c} like '2.1._' OR {c} in ('2.2','2.3','2.4','2.99'))"
_CUENTAS_INGRESO = "({c} = '1.0' OR {c} like '1.1.0_.__' OR {c} like '1.2.__')"

# Los dos primeros dígitos del código de programa del DNP. Es la misma numeración
# de los sectores del Presupuesto General de la Nación, contra la que se comprobó;
# el 45 solo lo usan las entidades territoriales.
SECTORES = {
    "01": "Congreso de la República", "02": "Presidencia de la República",
    "03": "Planeación", "04": "Información estadística", "05": "Empleo público",
    "11": "Relaciones exteriores", "12": "Justicia y del derecho", "13": "Hacienda",
    "15": "Defensa y policía", "17": "Agricultura y desarrollo rural",
    "19": "Salud y protección social", "21": "Minas y energía", "22": "Educación",
    "23": "Tecnologías de la información y las comunicaciones", "24": "Transporte",
    "25": "Organismos de control", "27": "Rama judicial", "28": "Registraduría",
    "29": "Fiscalía", "32": "Ambiente y desarrollo sostenible", "33": "Cultura",
    "35": "Comercio, industria y turismo", "36": "Trabajo", "37": "Interior",
    "39": "Ciencia, tecnología e innovación", "40": "Vivienda, ciudad y territorio",
    "41": "Inclusión social y reconciliación", "42": "Inteligencia",
    "43": "Deporte y recreación",
    "44": "Sistema integral de verdad, justicia, reparación y no repetición",
    "45": "Gobierno territorial", "46": "Igualdad y equidad",
}
_SIN_PROGRAMA = "Funcionamiento y deuda (sin programa)"

# Qué tablas mira cada desglose y con cuántos dígitos del código de programa.
_POR_PROGRAMA = {"sector": 2, "programa": 4, "producto": 7}
DESGLOSES = ("anio", "concepto", *_POR_PROGRAMA, "fuente", "ingresos",
             "municipios", "departamentos")
_COMPARADAS = {"municipios": ("municipio", "'A439','A440'"),
               "departamentos": ("departamento", "'A438','A441'")}
ORDENES = ("presupuesto", "mayor_ejecucion", "menor_ejecucion")


# ----------------------------------------------------------------- lectura --
async def _lee(tabla: _Tabla, donde: str, claves: tuple[str, ...], nombre: str | None = None,
               ttl: int = TTL_DATOS) -> tuple[dict[tuple, dict], str]:
    """Las sumas de la tabla por esas claves, y la consulta que las dio."""
    columnas = [f"{expr} as k{i}" for i, expr in enumerate(claves)]
    if nombre:
        columnas.append(f"max({nombre}) as nombre")
    columnas += [f"sum({expr}) as {medida}" for medida, expr in tabla.sumas.items()]
    r = await socrata.consultar(
        tabla.ds.id, seleccionar=", ".join(columnas), donde=donde,
        agrupar=", ".join(f"k{i}" for i in range(len(claves))), limite=50_000, ttl=ttl)
    salida = {}
    for f in r["filas"]:
        medidas = {m: fmt.a_numero(f.get(m)) or 0 for m in tabla.sumas}
        salida[tuple(str(f.get(f"k{i}") or "") for i in range(len(claves)))] = (
            medidas | {"nombre": _limpia_nombre(f.get("nombre"))} if nombre else medidas)
    return salida, r["consulta"]


def _limpia_nombre(valor) -> str:
    """«Via urbana mejorada2402114» → «Via urbana mejorada»."""
    nombre = re.sub(r"\s*\d{7}$", "", fmt.limpia_texto(valor))
    return nombre[:1].upper() + nombre[1:]


def _suma(partes) -> dict[str, float]:
    total: dict[str, float] = {}
    for p in partes:
        for medida, valor in p.items():
            if medida != "nombre":
                total[medida] = total.get(medida, 0) + valor
    return total


async def _raices(e: directorio.Entidad, *tablas: _Tabla) -> tuple[list[dict], list[str]]:
    """El total de la entidad en cada corte: {periodo: {medida: suma}} por tabla.

    En las de gasto, lo del año. Lo pagado con cargo a años anteriores va en su
    propia medida, `pagado_de_años_anteriores`.
    """
    leidas = await asyncio.gather(*(
        _lee(t, f"codigo_entidad = '{e.codigo}' AND {t.cuenta} = '{t.raiz}'",
             ("periodo", _BOLSILLO) if t.es_gasto else ("periodo",)) for t in tablas))
    salida = []
    for filas, _ in leidas:
        cortes: dict[str, dict] = {}
        for (periodo, *bolsillo), medidas in filas.items():
            if bolsillo and bolsillo[0] not in _DEL_ANIO:
                medidas = {"pagado_de_años_anteriores": medidas.get("pagado", 0)}
            cortes[periodo] = _suma((cortes.get(periodo, {}), medidas))
        salida.append(cortes)
    return salida, [consulta for _, consulta in leidas]


# ------------------------------------------------------------------ cortes --
def _corte(periodo: str) -> str:
    return f"{periodo[:4]}-{periodo[4:6]}"


def _elige_cortes(periodos, anio, trimestre, de_quien: str) -> list[str]:
    """Los cortes que caen en el año y el trimestre pedidos, del más antiguo al último."""
    periodos = sorted(periodos)
    if trimestre and int(trimestre) not in (1, 2, 3, 4):
        raise ErrorValidacion(f"Trimestre desconocido: {trimestre!r}.",
                              "Del 1 al 4: el CUIPO se reporta por trimestres.")
    elegidos = [p for p in periodos
                if (not anio or p[:4] == str(int(anio)))
                and (not trimestre or int(p[4:6]) == int(trimestre) * 3)]
    if not periodos:
        raise ErrorNoEncontrado(f"El CUIPO no devolvió ningún corte de {de_quien}.",
                                "Suele ser pasajero: repite en unos minutos.")
    if not elegidos:
        pedido = " ".join([f"trimestre {trimestre}"] * bool(trimestre) + [str(anio)] * bool(anio))
        raise ErrorNoEncontrado(
            f"No hay datos de {de_quien} para {pedido}.",
            f"Los cortes que hay van de {_corte(periodos[0])} a {_corte(periodos[-1])}.")
    return elegidos


def _sin_reporte(e: directorio.Entidad) -> ErrorNoEncontrado:
    return ErrorNoEncontrado(
        f"{e} está en el directorio de la Contaduría, pero no tiene nada en el CUIPO.",
        "Si es una entidad nacional, su presupuesto está en co_presupuesto_nacion. Si "
        "es territorial, no ha reportado: eso también es un hallazgo.")


# ------------------------------------------------------------- presentación --
def _pct(parte, todo) -> float | None:
    return round(parte / todo * 100, 1) if todo else None


def _presenta(filas: list[dict], formato: str) -> list[dict]:
    """En la tabla, pesos legibles; en csv y json, números con los que calcular."""
    def viste(columna, valor):
        if valor is None:
            return "" if formato == "tabla" else None
        if not isinstance(valor, (int, float)):
            return fmt.recorta(valor, 120) if formato == "tabla" else valor
        if columna.startswith("%"):
            return f"{valor:.1f}".replace(".", ",") if formato == "tabla" else valor
        return fmt.moneda(valor) if formato == "tabla" else round(valor)

    return [{c: viste(c, v) for c, v in f.items()} for f in filas]


def _fuente(*tablas: _Tabla) -> Fuente:
    otras = ", ".join(t.ds.id for t in tablas[1:])
    return Fuente(id=tablas[0].ds.id, nombre=tablas[0].ds.nombre + (
        f" (y {otras})" if otras else ""), licencia=_LIC, atribucion=_ATRIB_CUIPO)


def _pesos(valor) -> str:
    return fmt.moneda(valor)


# --------------------------------------------------------------- ejecución --
async def ejecucion(entidad: str | None = None, departamento: str | None = None,
                    anio: int | None = None, trimestre: int | None = None,
                    desglose: str = "anio", orden: str = "presupuesto",
                    limite: int = 25, offset: int = 0, formato: str = "tabla"):
    """El presupuesto de una entidad territorial y lo que ha hecho con él."""
    desglose = texto.plegar(desglose or "anio").lower().replace("ñ", "n")
    if desglose not in DESGLOSES:
        raise ErrorValidacion(f"Desglose desconocido: {desglose!r}.",
                              "Válidos: " + ", ".join(DESGLOSES) + ".")
    if orden not in ORDENES:
        raise ErrorValidacion(f"Orden desconocido: {orden!r}.",
                              "Válidos: " + ", ".join(ORDENES) + ".")
    pagina = (min(max(int(limite), 1), 200), max(int(offset), 0), formato)
    if desglose in _COMPARADAS:
        return await _compara(desglose, entidad, departamento, anio, trimestre, orden, pagina)

    e, otras = await directorio.resolver(entidad, departamento)
    if desglose == "anio":
        sobre = await _por_anio(e, anio, trimestre, formato)
    elif desglose == "ingresos":
        sobre = await _de_donde_viene(e, anio, trimestre, pagina)
    else:
        sobre = await _en_que_se_va(e, anio, trimestre, desglose, pagina)
    sobre.advertencias.insert(0, directorio.presenta(e, otras))
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=formato)


async def _por_anio(e: directorio.Entidad, anio, trimestre, formato: str) -> Sobre:
    """Una fila por año, en su último corte; con `anio`, sus trimestres."""
    tablas = (_PROGRAMADO, _EJECUTADO, _PREVISTO, _RECAUDADO)
    (programado, ejecutado, previsto, recaudado), consultas = await _raices(e, *tablas)
    todos = set(programado) | set(ejecutado)
    if not todos:
        raise _sin_reporte(e)
    cortes = _elige_cortes(todos, anio, trimestre, str(e))
    if not anio:
        cortes = sorted({p[:4]: p for p in cortes}.values())

    filas, avisos = [], []
    for p in cortes:
        hay, gastado = programado.get(p, {}), ejecutado.get(p, {})
        presupuesto, comprometido = hay.get("presupuesto"), gastado.get("comprometido")
        entra, entro = previsto.get(p, {}).get("presupuesto"), recaudado.get(p, {}).get("recaudado")
        filas.append({
            "corte": _corte(p),
            "presupuesto_inicial": hay.get("presupuesto_inicial"),
            "presupuesto": presupuesto,
            "comprometido": comprometido,
            "%_comprometido": _pct(comprometido or 0, presupuesto),
            "obligado": gastado.get("obligado"),
            "pagado": gastado.get("pagado"),
            "%_pagado": _pct(gastado.get("pagado") or 0, presupuesto),
            "recaudado": entro,
            "%_recaudado": _pct(entro or 0, entra),
            "pagado_de_años_anteriores": gastado.get("pagado_de_años_anteriores", 0),
        })
        avisos += _incoherencias(_corte(p), presupuesto, gastado, entra)

    sobre = Sobre(datos=_presenta(filas, formato), total=Total.completo(len(filas)),
                  orden="corte", consulta=" · ".join(consultas),
                  fuente=_fuente(_EJECUTADO, _PROGRAMADO, _PREVISTO, _RECAUDADO))
    sobre.advertir(
        "`presupuesto` es el vigente, con las adiciones y recortes del año. "
        "`comprometido` es lo contratado o reservado, `obligado` lo ya recibido y "
        "`pagado` lo que salió de caja. Lo pagado por reservas y cuentas de años "
        "anteriores va en su columna y no entra en los porcentajes.")
    if anio and len(cortes) > 1:
        sobre.advertir("Cada trimestre acumula lo que va del año: no los sumes.")
    if len(cortes) == 1 or len({p[4:6] for p in cortes}) > 1:
        _avisa_corte(sobre, cortes)
    for a in avisos:
        sobre.advertir(a)
    sobre.advertir(SIN_REGALIAS)
    if len({p[:4] for p in cortes}) > 1:
        sobre.advertir(NOMINAL)
    return sobre


def _avisa_corte(sobre: Sobre, cortes: list[str]) -> None:
    if cortes and not cortes[-1].endswith("1201"):
        meses = int(cortes[-1][4:6])
        sobre.advertir(
            f"El corte de {_corte(cortes[-1])} acumula {meses} meses, no el año: su porcentaje "
            "no se compara con el de un año cerrado. Para ver cada año a la misma altura, "
            f"trimestre={meses // 3} sin `anio`.")


def _incoherencias(corte: str, presupuesto, gastado: dict, ingresos) -> list[str]:
    """Lo que en un presupuesto no puede pasar, y en el reporte pasa.

    Medido en los municipios: a dic-2025, 127 de 1.103 tenían el presupuesto de
    gastos y el de ingresos a más de un 1 % de distancia, y 24 habían comprometido
    más de lo que tenían.
    """
    avisos = []
    comprometido, obligado, pagado = (gastado.get(m, 0) for m in
                                      ("comprometido", "obligado", "pagado"))
    if presupuesto and ingresos and abs(presupuesto - ingresos) > 0.01 * ingresos:
        avisos.append(
            f"{corte}: el presupuesto de gastos ({_pesos(presupuesto)}) y el de ingresos "
            f"({_pesos(ingresos)}) deberían ser iguales y no lo son. Uno de los dos está "
            "mal reportado: contrástalo con el decreto de liquidación antes de citarlo.")
    if presupuesto and comprometido > presupuesto * 1.0001:
        avisos.append(
            f"{corte}: figura comprometido más de lo presupuestado, que la ley no permite. "
            "Antes que un exceso, suele ser un error del reporte.")
    if obligado > comprometido * 1.0001 or pagado > obligado * 1.0001:
        avisos.append(
            f"{corte}: lo pagado supera a lo recibido o lo recibido a lo contratado. Es "
            "imposible en una cuenta bien llevada: hay un error en el reporte.")
    return avisos


# --------------------------------------------------------------- desgloses --
async def _en_que_se_va(e: directorio.Entidad, anio, trimestre, desglose: str,
                        pagina: tuple) -> Sobre:
    """El gasto de un corte por concepto, sector, programa, producto o fuente."""
    (programado, ejecutado), _ = await _raices(e, _PROGRAMADO, _EJECUTADO)
    todos = set(programado) | set(ejecutado)
    if not todos:
        raise _sin_reporte(e)
    p = _elige_cortes(todos, anio, trimestre, str(e))[-1]
    donde = (f"codigo_entidad = '{e.codigo}' AND periodo = '{p}' "
             f"AND {socrata.filtro_en(_BOLSILLO, _DEL_ANIO)}")

    if desglose == "concepto":
        filtro = _CUENTAS_CONCEPTO.format(c="cuenta")
        lecturas = [_lee(t, f"{donde} AND {filtro}", ("cuenta",))
                    for t in (_PROGRAMADO, _EJECUTADO)]
    elif desglose == "fuente":
        lecturas = [_lee(_EJECUTADO, f"{donde} AND cod_fuentes_financiacion != 'NO APLICA'",
                         ("cod_fuentes_financiacion",), "nom_fuentes_financiacion")]
    else:
        digitos = _POR_PROGRAMA[desglose]
        clave = (f"substring(cod_programatico_mga, 1, {digitos})",)
        lecturas = [_lee(_EJECUTADO, f"{donde} AND cod_fuentes_financiacion != 'NO APLICA'",
                         clave, "nom_programatico_mga")]
        if desglose != "producto":      # el presupuesto se aprueba por programa
            lecturas.insert(0, _lee(_PROGRAMADO, f"{donde} AND cod_programatico_mga != 'NO APLICA'",
                                    clave, "nom_programatico_mga"))
    leidas = await asyncio.gather(*lecturas)
    con_presupuesto = len(leidas) == 2

    partes: dict[str, dict] = {}
    for filas, _ in leidas:
        for (codigo,), medidas in filas.items():
            codigo = _codigo(desglose, codigo)
            previa = partes.setdefault(codigo, {"nombre": medidas.get("nombre", "")})
            partes[codigo] = {"nombre": previa["nombre"]} | _suma((previa, medidas))
    if not partes or (desglose in _POR_PROGRAMA and set(partes) == {"0"}):
        raise ErrorNoEncontrado(
            f"{e} no clasifica su gasto por {desglose}.",
            "Los sectores, programas y productos solo los reportan alcaldías y "
            "gobernaciones: usa desglose='concepto' o desglose='fuente'.")

    base = "presupuesto" if con_presupuesto else "comprometido"
    total = sum(m.get(base, 0) for m in partes.values())
    filas = []
    for codigo, m in sorted(partes.items(), key=lambda x: -x[1].get(base, 0)):
        fila = {"código": codigo, desglose: _rotulo(desglose, codigo, m["nombre"])}
        if con_presupuesto:
            fila |= {"presupuesto": m.get("presupuesto", 0),
                     "%_del_total": _pct(m.get("presupuesto", 0), total),
                     "comprometido": m.get("comprometido", 0),
                     "%_comprometido": _pct(m.get("comprometido", 0), m.get("presupuesto")),
                     "pagado": m.get("pagado", 0),
                     "%_pagado": _pct(m.get("pagado", 0), m.get("presupuesto"))}
        else:
            fila |= {"comprometido": m.get("comprometido", 0),
                     "%_del_total": _pct(m.get("comprometido", 0), total),
                     "obligado": m.get("obligado", 0), "pagado": m.get("pagado", 0),
                     "%_pagado": _pct(m.get("pagado", 0), m.get("comprometido"))}
        filas.append(fila)

    tablas = (_EJECUTADO, _PROGRAMADO) if con_presupuesto else (_EJECUTADO,)
    sobre = _pagina(filas, pagina, orden=f"{base} DESC",
                    consulta=" · ".join(c for _, c in leidas), fuente=_fuente(*tablas))
    sobre.advertir(f"Corte de {_corte(p)}, con lo del año en curso: no suma lo pagado "
                   "por reservas y cuentas de años anteriores.")
    _avisa_corte(sobre, [p])
    raices = {"presupuesto": programado.get(p, {}).get("presupuesto", 0),
              "comprometido": ejecutado.get(p, {}).get("comprometido", 0)}
    for medida in (("presupuesto", "comprometido") if con_presupuesto else ("comprometido",)):
        _avisa_descuadre(sobre, medida, sum(m.get(medida, 0) for m in partes.values()),
                         raices[medida])
    if desglose == "concepto":
        sobre.advertir(
            "«Gastos de personal» es solo la planta. Los contratistas por prestación de "
            "servicios no están ahí: se pagan por bienes y servicios y, sobre todo, por "
            "inversión. Para contarlos, co_empleo_publico.")
    if not con_presupuesto:
        sobre.advertir(f"El presupuesto no se aprueba por {desglose}: esto es solo lo "
                       "gastado, y su porcentaje pagado es sobre lo comprometido.")
    sobre.advertir(SIN_REGALIAS)
    return sobre


def _codigo(desglose: str, codigo: str) -> str:
    if desglose == "concepto":
        return "2.3" if codigo == "2.99" else codigo
    if desglose in _POR_PROGRAMA and not re.fullmatch(r"\d{2,7}", codigo):
        return "0"
    return codigo


def _rotulo(desglose: str, codigo: str, nombre: str) -> str:
    if desglose == "concepto":
        return CONCEPTOS.get(codigo, codigo)
    if desglose in _POR_PROGRAMA and codigo == "0":
        return _SIN_PROGRAMA
    if desglose == "sector":
        return SECTORES.get(codigo, f"Sector {codigo}")
    return nombre or codigo


def _avisa_descuadre(sobre: Sobre, medida: str, suma: float, raiz: float) -> None:
    if abs(suma - raiz) > max(1000, 0.001 * raiz):
        sobre.advertir(
            f"El desglose suma {_pesos(suma)} de {medida} y el total reportado es "
            f"{_pesos(raiz)}: hay {_pesos(abs(suma - raiz))} de diferencia en el reporte.")


def _pagina(filas: list[dict], pagina: tuple, **campos) -> Sobre:
    limite, offset, formato = pagina
    return Sobre(datos=_presenta(filas[offset:offset + limite], formato),
                 total=Total.contado(len(filas)), offset=offset,
                 aviso_parcial="Sube `limite` o usa `offset` para ver el resto.", **campos)


async def _de_donde_viene(e: directorio.Entidad, anio, trimestre, pagina: tuple) -> Sobre:
    """Los ingresos de un corte: lo que esperaba recibir y lo que ha recibido."""
    (previsto, recaudado), _ = await _raices(e, _PREVISTO, _RECAUDADO)
    todos = set(previsto) | set(recaudado)
    if not todos:
        raise _sin_reporte(e)
    p = _elige_cortes(todos, anio, trimestre, str(e))[-1]
    leidas = await asyncio.gather(*(
        _lee(t, f"codigo_entidad = '{e.codigo}' AND periodo = '{p}' AND "
                + _CUENTAS_INGRESO.format(c=t.cuenta), (t.cuenta,), nombre)
        for t, nombre in ((_PREVISTO, "ambito_nombre"), (_RECAUDADO, "nombre_cuenta"))))
    partes: dict[str, dict] = {}
    for filas, _ in leidas:
        for (codigo,), medidas in filas.items():
            nombre = medidas["nombre"].capitalize().replace("fonpet", "FONPET")
            previa = partes.setdefault(codigo, {"nombre": nombre})
            partes[codigo] = {"nombre": previa["nombre"]} | _suma((previa, medidas))
    total = sum(m.get("presupuesto", 0) for m in partes.values())
    filas = [{"código": codigo, "ingreso": m["nombre"],
              "presupuesto_inicial": m.get("presupuesto_inicial", 0),
              "presupuesto": m.get("presupuesto", 0),
              "%_del_total": _pct(m.get("presupuesto", 0), total),
              "recaudado": m.get("recaudado", 0),
              "%_recaudado": _pct(m.get("recaudado", 0), m.get("presupuesto"))}
             for codigo, m in sorted(partes.items(), key=lambda x: -x[1].get("presupuesto", 0))]
    sobre = _pagina(filas, pagina, orden="presupuesto DESC",
                    consulta=" · ".join(c for _, c in leidas),
                    fuente=_fuente(_RECAUDADO, _PREVISTO))
    sobre.advertir(f"Corte de {_corte(p)}. «Recursos del balance» es plata que sobró del año "
                   "anterior, no un ingreso nuevo.")
    _avisa_corte(sobre, [p])
    for medida, raiz in (("presupuesto", previsto), ("recaudado", recaudado)):
        _avisa_descuadre(sobre, medida, sum(m.get(medida, 0) for m in partes.values()),
                         raiz.get(p, {}).get(medida, 0))
    sobre.advertir(SIN_REGALIAS)
    return sobre


# ------------------------------------------------------------- comparación --
async def _ultimos_cortes() -> list[str]:
    """Los cortes que ya reportó casi todo el mundo, según las gobernaciones.

    Son 32, así que contarlas cuesta tres segundos, y el corte que ellas tienen
    completo lo tienen también los municipios: el de sep-2026 estaba con 1.103.
    """
    r = await socrata.consultar(
        _EJECUTADO.ds.id, seleccionar="periodo, count(distinct codigo_entidad) as n",
        donde="cuenta = '2' AND codigo_entidad like '11__%000'",
        agrupar="periodo", limite=1000, ttl=TTL_METADATOS)
    cuantas = {str(f.get("periodo")): fmt.a_numero(f.get("n")) or 0 for f in r["filas"]}
    tope = max(cuantas.values(), default=0)
    return sorted(p for p, n in cuantas.items() if n >= 0.9 * tope)


async def _compara(desglose: str, entidad, departamento, anio, trimestre, orden: str,
                   pagina: tuple):
    """Todos los municipios, o los departamentos, en el mismo corte."""
    tipo, ambitos = _COMPARADAS[desglose]
    quienes = await directorio.todas()
    p = _elige_cortes(await _ultimos_cortes(), anio, trimestre, f"los {desglose}")[-1]
    donde = (f"cuenta = '2' AND periodo = '{p}' AND {socrata.filtro_en(_BOLSILLO, _DEL_ANIO)} "
             f"AND ambito_codigo in ({ambitos})")
    (programado, c1), (ejecutado, c2) = await asyncio.gather(
        *(_lee(t, donde, ("codigo_entidad",)) for t in (_PROGRAMADO, _EJECUTADO)))

    comparadas = {e.codigo: e for e in quienes.values()
                  if e.tipo == tipo and directorio.es_de(e, departamento)}
    if not comparadas:
        raise ErrorNoEncontrado(f"Ningún departamento se llama «{departamento}».",
                                "co_geo_divipola da la lista con su nombre oficial.")
    filas, raros = [], []
    for codigo, e in comparadas.items():
        hay, gastado = programado.get((codigo,), {}), ejecutado.get((codigo,), {})
        if not hay or not gastado:
            continue
        presupuesto, comprometido = hay["presupuesto"], gastado["comprometido"]
        if comprometido > presupuesto * 1.0001:
            raros.append(e)
        filas.append({"entidad": e.nombre, "departamento": e.departamento, "código": codigo,
                      "presupuesto": presupuesto, "comprometido": comprometido,
                      "%_comprometido": _pct(comprometido, presupuesto),
                      "pagado": gastado["pagado"], "%_pagado": _pct(gastado["pagado"], presupuesto)})
    clave, sentido = {"presupuesto": ("presupuesto", -1),
                      "mayor_ejecucion": ("%_comprometido", -1),
                      "menor_ejecucion": ("%_comprometido", 1)}[orden]
    filas.sort(key=lambda f: sentido * (f[clave] or 0))
    if tipo == "departamento":
        for f in filas:
            del f["departamento"]

    sobre = _pagina(filas, pagina, orden=orden, consulta=f"{c1} · {c2}",
                    fuente=_fuente(_EJECUTADO, _PROGRAMADO))
    sobre.advertir(f"Corte de {_corte(p)}, con lo del año en curso y sin las reservas de años "
                   "anteriores.")
    _avisa_corte(sobre, [p])
    if entidad:
        e, _ = await directorio.resolver(entidad, departamento)
        puesto = next((i for i, f in enumerate(filas, 1) if f["código"] == e.codigo), None)
        sobre.advertir(f"{e}: puesto {puesto} de {len(filas)} por {orden}." if puesto
                       else f"{e} no está entre los {desglose} comparados.")
    faltan = sorted(str(e) for c, e in comparadas.items()
                    if (c,) not in programado or (c,) not in ejecutado)
    if faltan:
        lista = ", ".join(faltan[:8]) + (f" y {len(faltan) - 8} más" if len(faltan) > 8 else "")
        sobre.advertir(f"{len(faltan)} de {len(comparadas)} no han reportado este corte: {lista}.")
    if raros:
        sobre.advertir(
            f"Con más comprometido que presupuesto, que la ley no permite: {len(raros)} "
            f"({', '.join(str(e) for e in raros[:8])}). Antes que un exceso, suele ser un "
            "error del reporte.")
    sobre.advertir("Comparar porcentajes dice quién va más despacio, no quién gasta mejor. "
                   "Tampoco hay población municipal con la que repartir por habitante.")
    sobre.advertir(SIN_REGALIAS)
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=pagina[2])


# ------------------------------------------------------------------ nación --
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")
TIPOS = {"funcionamiento": "A", "deuda": "B", "inversion": "C"}
_SUMAS_NACION = {"presupuesto_inicial": "apropiacioninicial", "presupuesto": "apropiacionvigente",
                 "comprometido": "compromisos", "obligado": "obligaciones", "pagado": "pagos"}
# Por qué columnas se agrupa cada desglose; la última es la que lo nombra.
_COLUMNAS_NACION = {
    "anio": ("anio",), "mes": ("nombremes",), "sector": ("sector",),
    "entidad": ("codigoentidad", "nombreentidad"), "tipo": ("nombretipogasto",),
    "concepto": ("codigodetallegasto", "nombredetallegasto"), "rubro": ("nombrecuartonivel",),
}
# La fuente escribe «MINAGRICULTURA» y «MINISTERIO DE MINAS», y quien pregunta,
# las dos formas y «MinTIC». Se compara siempre la larga.
_MINISTERIO = re.compile(r"\bMIN(?=(?:AGRICULTURA|AMBIENTE|CIENCIAS?|COMERCIO|CULTURAS?|DEFENSA|"
                         r"DEPORTES?|EDUCACION|HACIENDA|IGUALDAD|INTERIOR|JUSTICIA|MINAS|"
                         r"RELACIONES|SALUD|TIC|TRABAJO|TRANSPORTE|VIVIENDA)\b)")


async def nacion(entidad: str | None = None, sector: str | None = None, tipo: str | None = None,
                 anio: int | None = None, mes: str | int | None = None, desglose: str = "anio",
                 limite: int = 25, offset: int = 0, formato: str = "tabla"):
    """El Presupuesto General de la Nación: ministerios, institutos y entes de control.

    Una fila de la fuente es un renglón del presupuesto en un mes, y los meses
    acumulan. Las reservas y las cuentas por pagar de años anteriores vienen como
    filas aparte, con apropiación cero.
    """
    desglose = texto.plegar(desglose or "anio").lower().replace("ñ", "n")
    if desglose not in _COLUMNAS_NACION:
        raise ErrorValidacion(f"Desglose desconocido: {desglose!r}.",
                              "Válidos: " + ", ".join(_COLUMNAS_NACION) + ".")
    clave_tipo = texto.plegar(tipo or "").lower()
    if clave_tipo and clave_tipo not in TIPOS:
        raise ErrorValidacion(f"Tipo de gasto desconocido: {tipo!r}.",
                              "Válidos: " + ", ".join(TIPOS) + ".")
    cortes = await _cortes_nacion(anio, _numero_de_mes(mes), desglose)
    partes = [_en_cortes(cortes)]
    if clave_tipo:
        partes.append(f"codigotipogasto = '{TIPOS[clave_tipo]}'")
    avisos = []
    for termino, campo in ((entidad, "nombreentidad"), (sector, "sector")):
        if termino:
            filtro, cuales = await _quienes_nacion(termino, campo)
            partes.append(filtro)
            avisos.append(_enumera_nacion(cuales, campo))
    donde = " AND ".join(partes)

    por_corte = desglose in ("anio", "mes")
    columnas = ("anio", "nombremes") if por_corte else _COLUMNAS_NACION[desglose]
    r = await socrata.consultar(
        NACION.id,
        seleccionar=", ".join([*columnas, "vigencia"] + [
            f"sum({expr}) as {medida}" for medida, expr in _SUMAS_NACION.items()]),
        donde=donde, agrupar=", ".join([*columnas, "vigencia"]), limite=50_000)
    grupos: dict[tuple, dict] = {}
    for f in r["filas"]:
        medidas = {m: fmt.a_numero(f.get(m)) or 0 for m in _SUMAS_NACION}
        if f.get("vigencia") != "VigenciaActual":
            medidas = {"pagado_de_años_anteriores": medidas["pagado"]}
        clave = tuple(fmt.limpia_texto(f.get(c)) for c in columnas)
        grupos[clave] = _suma((grupos.get(clave, {}), medidas))

    total = sum(m.get("presupuesto", 0) for m in grupos.values())
    filas = []
    for clave, m in grupos.items():
        presupuesto = m.get("presupuesto", 0)
        if por_corte:
            fila = {"corte": _corte_nacion(int(float(clave[0])), _numero_de_mes(clave[1])),
                    "presupuesto_inicial": m.get("presupuesto_inicial", 0),
                    "presupuesto": presupuesto}
        else:
            fila = ({"código": clave[0]} if len(clave) > 1 else {}) | {
                desglose: clave[-1], "presupuesto": presupuesto,
                "%_del_total": _pct(presupuesto, total)}
        fila |= {"comprometido": m.get("comprometido", 0),
                 "%_comprometido": _pct(m.get("comprometido", 0), presupuesto),
                 "obligado": m.get("obligado", 0), "pagado": m.get("pagado", 0),
                 "%_pagado": _pct(m.get("pagado", 0), presupuesto),
                 "pagado_de_años_anteriores": m.get("pagado_de_años_anteriores", 0)}
        filas.append(fila)
    filas.sort(key=lambda f: f["corte"] if por_corte else -f["presupuesto"])

    sobre = _pagina(filas, (min(max(int(limite), 1), 200), max(int(offset), 0), formato),
                    orden="corte" if por_corte else "presupuesto DESC", consulta=r["consulta"],
                    fuente=Fuente(id=NACION.id, nombre=NACION.nombre, licencia=_LIC,
                                  atribucion=_ATRIB_NACION))
    for a in avisos:
        sobre.advertir(a)
    ultimo_anio, ultimo_mes = cortes[-1]
    if not por_corte:
        sobre.advertir(f"Corte de {_corte_nacion(ultimo_anio, ultimo_mes)}.")
    a_la_misma_altura = len(cortes) > 1 and len({m for _, m in cortes}) == 1
    if ultimo_mes < 12 and desglose != "mes" and not a_la_misma_altura:
        sobre.advertir(
            f"{ultimo_anio} acumula {ultimo_mes} meses, no el año: su porcentaje no se compara "
            f"con el de un año cerrado. Para ver cada año a la misma altura, "
            f"desglose='anio' con mes='{_MESES[ultimo_mes - 1]}'.")
    if desglose == "mes":
        sobre.advertir("Cada mes acumula lo que va del año: no los sumes.")
    if sector or desglose == "sector":
        sobre.advertir(
            "La fuente clasifica todos los años con la estructura de hoy: el ICBF figura en "
            "Igualdad desde 2019, cuando ese ministerio no existía. No coincide con los "
            "documentos de la época.")
    if not entidad:
        sobre.advertir(
            "Incluye lo que la Nación les gira a municipios y departamentos: sumarlo con lo "
            "que ellos gastan (co_presupuesto_ejecucion) cuenta esa plata dos veces.")
    sobre.advertir("No incluye las regalías ni a las empresas del Estado, como Ecopetrol.")
    if len({a for a, _ in cortes}) > 1:
        sobre.advertir(NOMINAL)
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=formato)


def _numero_de_mes(mes) -> int | None:
    """«Noviembre», «nov», «11» y 11 son el mismo mes."""
    pedido = texto.plegar(mes).lower()
    if not pedido:
        return None
    if pedido.isdigit() and 1 <= int(pedido) <= 12:
        return int(pedido)
    casan = [i for i, m in enumerate(_MESES, 1) if len(pedido) >= 3 and m.startswith(pedido)]
    if len(casan) != 1:
        raise ErrorValidacion(f"Mes desconocido: {mes!r}.", "Escribe su nombre o su número.")
    return casan[0]


def _corte_nacion(anio: int, mes: int) -> str:
    return f"{anio}-{mes:02d}"


async def _cortes_nacion(anio, mes: int | None, desglose: str) -> list[tuple[int, int]]:
    """Los (año, mes) que hay que mirar. No están todos: a 2026 le faltan febrero y marzo."""
    r = await socrata.consultar(NACION.id, seleccionar="anio, nombremes, count(*) as n",
                                agrupar="anio, nombremes", limite=1000, ttl=TTL_METADATOS)
    hay = sorted((int(fmt.a_numero(f.get("anio")) or 0), _numero_de_mes(f.get("nombremes")))
                 for f in r["filas"])
    if desglose == "mes" and not anio and hay:
        anio = hay[-1][0]
    elegidos = [(a, m) for a, m in hay
                if (not anio or a == int(anio)) and (not mes or m == mes)]
    if not elegidos:
        del_anio = [_MESES[m - 1] for a, m in hay if a == int(anio or 0)]
        raise ErrorNoEncontrado(
            f"El presupuesto nacional no tiene {_MESES[mes - 1] + ' de ' if mes else ''}"
            f"{anio or 'ningún año'}.",
            f"De {anio} hay {', '.join(del_anio)}." if del_anio else
            f"Hay de {_corte_nacion(*hay[0])} a {_corte_nacion(*hay[-1])}." if hay else
            "La fuente no devolvió ningún corte.")
    if desglose == "mes":
        return elegidos
    por_anio = sorted({a: (a, m) for a, m in elegidos}.values())
    return por_anio if desglose == "anio" else por_anio[-1:]


def _en_cortes(cortes: list[tuple[int, int]]) -> str:
    """El filtro de esos cortes. Agrupado por mes: ocho años son dos condiciones."""
    por_mes: dict[int, list[int]] = {}
    for anio, mes in cortes:
        por_mes.setdefault(mes, []).append(anio)
    trozos = [f"(nombremes = '{_MESES[m - 1].capitalize()}' AND anio in ({', '.join(map(str, a))}))"
              for m, a in por_mes.items()]
    return trozos[0] if len(trozos) == 1 else f"({' OR '.join(trozos)})"


async def _quienes_nacion(termino: str, campo: str) -> tuple[str, list[dict]]:
    """Las entidades, o los sectores, que se llaman así en algún año.

    Se busca por nombre y se filtra por código: entre 2019 y 2026 cambiaron de
    nombre cuatro de las 245 entidades, y ninguna de código. Filtrar por el nombre
    de hoy cortaría en dos la serie del Ministerio de Igualdad.
    """
    r = await socrata.consultar(
        NACION.id, seleccionar="codigoentidad, nombreentidad, sector, max(anio) as ultimo",
        donde=_en_cortes(await _cortes_nacion(None, None, "anio")),
        agrupar="codigoentidad, nombreentidad, sector", limite=50_000, ttl=TTL_METADATOS)
    filas = r["filas"]
    if campo == "nombreentidad" and re.fullmatch(r"\d\d(-\d\d){0,2}", termino.strip()):
        casan = [f for f in filas if str(f.get("codigoentidad")).startswith(termino.strip())]
    else:
        casan = _casan_nacion(filas, campo, termino)
    if not casan:
        raise ErrorNoEncontrado(
            f"Nada en el presupuesto nacional se llama «{termino}».",
            f"desglose='{'sector' if campo == 'sector' else 'entidad'}' da la lista completa. "
            "Una alcaldía, una gobernación o un hospital está en co_presupuesto_ejecucion.")
    if campo == "sector":
        return socrata.filtro_en("sector", sorted({f["sector"] for f in casan})), casan
    return socrata.filtro_en("codigoentidad", sorted({f["codigoentidad"] for f in casan})), casan


def _casan_nacion(filas: list[dict], campo: str, termino: str) -> list[dict]:
    """Por palabra entera; si no, por su comienzo; si no, por la sigla."""
    def larga(valor) -> str:
        return _MINISTERIO.sub("MINISTERIO ", texto.plegar(valor))

    terminos = texto.palabras(larga(termino))
    nombres = [(f, larga(f.get(campo))) for f in filas]
    for enteras in (None, set()):
        casan = [f for f, n in nombres if texto.lleva_todas(n, terminos, enteras=enteras)]
        if casan:
            return casan
    casan = [f for f, n in nombres
             if texto.lleva_todas(n, texto.despliega_siglas(n, terminos), enteras=set())]
    # Las secciones de un mismo ministerio no son una duda; ANI, que son dos, sí.
    distintos = sorted({fmt.limpia_texto(f.get(campo)).partition(" - ")[0] for f in casan})
    if len(distintos) > 1:
        raise ErrorValidacion(f"«{termino}» puede ser: {'; '.join(distintos)}.",
                              "Escribe alguna palabra más de su nombre.")
    return casan


def _enumera_nacion(filas: list[dict], campo: str) -> str:
    """Qué se está sumando, para que nadie tome tres entidades por una."""
    ultimos: dict[str, tuple] = {}
    for f in filas:
        clave = str(f.get("codigoentidad" if campo == "nombreentidad" else "sector"))
        visto = (fmt.a_numero(f.get("ultimo")) or 0, fmt.limpia_texto(f.get(campo)))
        ultimos[clave] = max(ultimos.get(clave, (0, "")), visto)
    nombres = [f"{n} ({c})" if campo == "nombreentidad" else n
               for c, (_, n) in sorted(ultimos.items())]
    if len(nombres) == 1:
        return f"{'Entidad' if campo == 'nombreentidad' else 'Sector'}: {nombres[0]}."
    lista = "; ".join(nombres[:12]) + (f"; y {len(nombres) - 12} más" if len(nombres) > 12 else "")
    return (f"Suma {len(nombres)} {'entidades' if campo == 'nombreentidad' else 'sectores'}: "
            f"{lista}. Para uno solo, escribe más palabras de su nombre"
            + (" o su código." if campo == "nombreentidad" else "."))
