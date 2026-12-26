"""Quién trabaja para el Estado: la planta y los contratistas.

Son dos fuentes y ninguna tiene a los dos. La planta, los empleados con cargo, la
publica Función Pública desde el SIGEP; los contratistas por prestación de
servicios están en SECOP II, contrato a contrato. Con una sola, la respuesta a
«cuánta gente trabaja en la alcaldía» es falsa: a 30 de septiembre de 2026 la de
Guaduas tenía 56 empleados de planta y 163 personas con contrato vigente.

* **Se unen por NIT, no por nombre.** «ALCALDIA DE GUADUAS» en una es «ALCALDIA
  MUNICIPAL DE GUADUAS» en la otra. Bajo el NIT de un municipio van también su
  concejo y su personería, así que cada uno sale en su fila.
* **La planta es una foto**, y los contratos se cuentan vigentes ese mismo día
  para que se puedan comparar.
* **Los contratos «Aprobados» no cuentan.** No han empezado: son los únicos que
  no traen fecha de inicio, 15 de los 403 de Guaduas en 2026.
* **Bogotá no está.** Lleva su personal en un sistema propio, el SIDEAP, y en el
  SIGEP figuran 12 personas para toda la alcaldía. Dividir por ellas daba 260.800
  contratistas por cada 100 empleados, dicho con toda seriedad.
"""

from __future__ import annotations

import asyncio
import calendar

from ..adapters import socrata
from ..core import format as fmt
from ..core import nit as nit_mod
from ..core.cache import TTL_METADATOS
from ..core.envelope import Fuente, Sobre, Total
from ..core.errors import ErrorNoEncontrado
from ..registry import datasets as reg
from . import directorio
from .macro import _normaliza_fecha

PLANTA = reg.EMPLEO["planta"]
CONTRATOS = reg.SECOP["contratos"]
_LIC = "CC BY-SA 4.0"
_ATRIB = "Departamento Administrativo de la Función Pública - DAFP"

_CON_TITULO = ("nivel_educativo_profesional", "nivel_educativo_especializaci",
               "nivel_educativo_maestr_a", "nivel_educativo_doctorado")

NO_ES_TODA = ("La planta es la que se reporta al SIGEP, sin uniformados ni docentes: el Ejército "
              "figura con 4.494 personas y las 32 gobernaciones suman 19.681.")


async def publico(entidad: str | None = None, departamento: str | None = None,
                  fecha: str = "", formato: str = "tabla"):
    """La planta de una entidad y sus contratistas vigentes; sin entidad, el país."""
    corte, es_del_corte = await _corte()
    if not entidad:
        return await _el_pais(corte, es_del_corte, formato)

    e, otras = await directorio.resolver(entidad, departamento)
    dia = _normaliza_fecha(fecha) if fecha else corte
    formas = nit_mod.equivalentes(nit_mod.solo_digitos(e.nit))
    TOPE = 1000
    planta, contratos = await asyncio.gather(
        socrata.consultar(PLANTA.id, donde=f"{socrata.filtro_en('nit', formas)} AND {es_del_corte}",
                          limite=TOPE),
        socrata.consultar(
            CONTRATOS.id,
            seleccionar="nombre_entidad, tipodocproveedor, count(distinct documento_proveedor) "
                        "as personas, count(*) as contratos, sum(valor_del_contrato) as valor",
            donde=(f"{socrata.filtro_en('nit_entidad', formas)} "
                   "AND tipo_de_contrato = 'Prestación de servicios' "
                   f"AND fecha_de_inicio_del_contrato <= '{dia}T23:59:59' "
                   f"AND fecha_de_fin_del_contrato >= '{dia}'"),
            agrupar="nombre_entidad, tipodocproveedor", limite=TOPE))

    filas = [_de_planta(f) for f in planta["filas"]]
    contratistas, empresas = {}, 0
    for f in contratos["filas"]:
        if f.get("tipodocproveedor") == "NIT":
            empresas += round(fmt.a_numero(f.get("personas")) or 0)
            continue
        quien = contratistas.setdefault(fmt.limpia_texto(f.get("nombre_entidad")), {
            "personas": 0, "contratos": 0, "valor": 0})
        for medida in quien:
            quien[medida] += round(fmt.a_numero(f.get(medida)) or 0)
    filas += [{"entidad": nombre, "vínculo": "contratista"} | m for nombre, m in contratistas.items()]
    if not filas:
        raise ErrorNoEncontrado(
            f"{e} no tiene planta en el SIGEP ni contratistas vigentes el {dia} en SECOP II.",
            "Puede reportar con otro NIT. Compruébalo con co_secop_resolver_entidad.")
    filas.sort(key=lambda f: (f["vínculo"] != "planta", -f["personas"]))

    sobre = Sobre(
        datos=[_presenta(f, formato) for f in filas], orden="vínculo, personas DESC",
        total=(Total.desconocido() if TOPE in (len(planta["filas"]), len(contratos["filas"]))
               else Total.completo(len(filas))),
        consulta=f"{planta['consulta']} · {contratos['consulta']}",
        fuente=Fuente(id=PLANTA.id, nombre=f"{PLANTA.nombre} (y {CONTRATOS.id}, SECOP II)",
                      licencia=_LIC, atribucion=_ATRIB))
    sobre.advertir(directorio.presenta(e, otras))
    sobre.advertir(_compara(filas, dia))
    if not planta["filas"]:
        sobre.advertir("Ninguna entidad con este NIT reportó su planta al SIGEP: no es que no "
                       "tenga empleados.")
    if dia != corte:
        sobre.advertir(f"La planta es del {corte}, el único corte publicado, y los contratos, "
                       f"del {dia}.")
    if empresas:
        sobre.advertir(f"Aparte hay {empresas} empresas con contrato de prestación de servicios, "
                       "que no se cuentan como personas.")
    sobre.advertir("`valor` es el del contrato entero, no lo de un mes ni lo pagado. Quien tenga "
                   "contrato con dos entidades cuenta en las dos.")
    sobre.advertir("Los contratistas son los de SECOP II: si la entidad contrata por otra vía, "
                   "aquí salen de menos.")
    sobre.advertir(NO_ES_TODA)
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=formato)


async def _corte() -> tuple[str, str]:
    """El último corte de la planta: el día en que acaba y el filtro que lo separa.

    Hoy hay uno solo, y se filtra igual: el día en que se publique el segundo, sumar
    sin mirar contaría dos veces a cada empleado.
    """
    r = await socrata.consultar(PLANTA.id, seleccionar="a_o, mes, count(*) as n",
                                agrupar="a_o, mes", limite=1000, ttl=TTL_METADATOS)
    anio, mes = max((int(fmt.a_numero(f.get("a_o")) or 0), int(fmt.a_numero(f.get("mes")) or 0))
                    for f in r["filas"])
    return (f"{anio}-{mes:02d}-{calendar.monthrange(anio, mes)[1]}",
            f"a_o = '{anio}' AND mes = {mes}")


def _de_planta(f: dict) -> dict:
    def n(campo: str) -> int:
        return int(fmt.a_numero(f.get(campo)) or 0)

    hombres, mujeres = n("genero_hombre"), n("genero_mujer")
    return {"entidad": fmt.limpia_texto(f.get("nombre_de_la_entidad")), "vínculo": "planta",
            "personas": hombres + mujeres + n("genero_no_binario"), "mujeres": mujeres,
            "63_o_más": n("edad_63_y_mas"), "con_título": sum(map(n, _CON_TITULO))}


def _presenta(fila: dict, formato: str) -> dict:
    columnas = ("entidad", "vínculo", "personas", "mujeres", "63_o_más", "con_título",
                "contratos", "valor")
    if formato != "tabla":
        return {c: fila.get(c) for c in columnas}
    return {c: "" if c not in fila else fmt.moneda(fila[c]) if c == "valor"
            else fmt.numero(fila[c]) if isinstance(fila[c], (int, float)) else fila[c]
            for c in columnas}


def _compara(filas: list[dict], dia: str) -> str:
    planta, contratistas = (sum(f["personas"] for f in filas if f["vínculo"] == v)
                            for v in ("planta", "contratista"))
    texto = (f"En total, {fmt.numero(planta)} de planta y {fmt.numero(contratistas)} con contrato "
             f"de prestación de servicios vigente el {dia}")
    if not planta or not contratistas:
        return texto + "."
    if contratistas > 20 * planta:
        return texto + (". Es tan poca planta al lado de los contratistas que lo más probable es "
                        "que no esté reportada: no calcules la proporción. Bogotá, por ejemplo, "
                        "la lleva en su propio sistema, el SIDEAP.")
    return texto + f": {fmt.numero(round(contratistas / planta * 100))} contratistas por cada 100 de planta."


async def _el_pais(corte: str, es_del_corte: str, formato: str):
    """La planta del país por tipo de entidad."""
    TOPE = 500
    suma = " + ".join(f"coalesce({c}::number, 0)" for c in
                      ("genero_hombre", "genero_mujer", "genero_no_binario"))
    r = await socrata.consultar(
        PLANTA.id,
        seleccionar=f"orden, naturaleza_jur_dica, count(*) as entidades, sum({suma}) as personas, "
                    "sum(genero_mujer::number) as mujeres, sum(edad_63_y_mas) as mayores",
        donde=es_del_corte, agrupar="orden, naturaleza_jur_dica", ordenar="personas DESC",
        limite=TOPE)
    filas, totales = [], {}
    for f in r["filas"]:
        personas, mujeres, mayores = (int(fmt.a_numero(f.get(c)) or 0)
                                      for c in ("personas", "mujeres", "mayores"))
        orden = fmt.limpia_texto(f.get("orden")).capitalize()
        if orden not in ("Nacional", "Territorial"):
            orden = "Sin clasificar"
        totales[orden] = totales.get(orden, 0) + personas
        fila = {"orden": orden, "tipo": fmt.limpia_texto(f.get("naturaleza_jur_dica")).capitalize(),
                "entidades": int(fmt.a_numero(f.get("entidades")) or 0), "personas": personas,
                "%_mujeres": round(mujeres / personas * 100, 1) if personas else None,
                "%_63_o_más": round(mayores / personas * 100, 1) if personas else None}
        filas.append({c: v if formato != "tabla" or not isinstance(v, (int, float))
                      else f"{v:.1f}".replace(".", ",") if c.startswith("%") else fmt.numero(v)
                      for c, v in fila.items()})
    sobre = Sobre(datos=filas, orden="personas DESC", total=Total.cupo_entero(r["filas"], TOPE),
                  consulta=r["consulta"], fuente=Fuente(id=PLANTA.id, nombre=PLANTA.nombre,
                                                        licencia=_LIC, atribucion=_ATRIB))
    sobre.advertir(f"Personas de planta a {corte}: " + ", ".join(
        f"{o.lower()} {fmt.numero(n)}" for o, n in totales.items()) + ".")
    sobre.advertir("No cuenta a los contratistas. Con `entidad` salen las dos cosas.")
    sobre.advertir(NO_ES_TODA)
    return sobre.render(lambda f: fmt.tabla_markdown(f), formato=formato)
