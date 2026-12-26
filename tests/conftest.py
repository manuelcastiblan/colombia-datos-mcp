"""Que un rojo de la suite de contrato signifique una sola cosa.

Una prueba de contrato puede no pasar por dos motivos que no se parecen en nada:
la fuente **cambió**, y hay que tocar el código, o la fuente **no contestó**, y
entonces no se sabe nada. Pytest pinta los dos igual. En las 60 noches que van
del 27 de octubre al 26 de diciembre de 2026 hubo 34 corridas con fallos; de las
22 cuyo registro aún se podía leer, 12 eran solo cortes de red. Las otras diez
llevaban dentro un cambio de verdad —el Ministerio de Defensa había corregido una
unidad— que nadie vio, porque el job tenía `continue-on-error` y salía en verde.

Aquí se separan. Lo que no contesta se marca «no verificable» y no cuenta como
fallo; así el job puede ponerse en rojo sin que se aprenda a ignorarlo. Si deja
de contestar una cuarta parte, el conjunto falla igual: una noche en la que no
se comprobó casi nada tampoco es un «todo en orden».
"""

from __future__ import annotations

import asyncio
import os

import httpx
import pytest

from colombia_datos_mcp.core.errors import ErrorFuenteCaida, ErrorLimiteTasa, ErrorTimeout
from colombia_datos_mcp.core.http import ClienteHTTP

NO_CONTESTO = (ErrorTimeout, ErrorFuenteCaida, ErrorLimiteTasa, httpx.TransportError,
               asyncio.TimeoutError)

# Por encima de esta proporción sin comprobar, la corrida no dice nada.
MAXIMO_SIN_COMPROBAR = 0.25

_CORTES = pytest.StashKey[list]()
_RECHAZOS = pytest.StashKey[list]()
_RECUENTO = pytest.StashKey[dict]()


def pytest_configure(config):
    config.stash[_RECUENTO] = {"bien": [], "cambio": [], "sin_comprobar": []}


@pytest.fixture(autouse=True)
def _anota_los_cortes(request, monkeypatch):
    """Recuerda qué peticiones no contestaron durante la prueba.

    Hace falta porque las herramientas no siempre dejan salir el corte: algunas
    degradan —un total «desconocido», un filtro por texto— y lo que se ve es una
    aserción que falla. Sin esto, ese fallo pasaría por un cambio de la fuente.

    Los rechazos se apuntan aparte y mandan: cuando de varias consultas a la vez
    la fuente rechaza una, las demás se cancelan, y una cancelación sola se
    confunde con un corte.
    """
    if not request.node.get_closest_marker("contrato"):
        return
    cortes = request.node.stash.setdefault(_CORTES, [])
    rechazos = request.node.stash.setdefault(_RECHAZOS, [])
    original = ClienteHTTP.get_json

    async def get_json(self, url, *args, **kwargs):
        try:
            return await original(self, url, *args, **kwargs)
        except (*NO_CONTESTO, asyncio.CancelledError) as exc:
            cortes.append(exc)
            raise
        except Exception as exc:
            rechazos.append(exc)
            raise

    monkeypatch.setattr(ClienteHTTP, "get_json", get_json)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    informe = yield
    if not item.get_closest_marker("contrato"):
        return informe
    recuento = item.config.stash[_RECUENTO]
    if call.excinfo and not call.excinfo.errisinstance(pytest.skip.Exception):
        cortes, rechazos = item.stash.get(_CORTES, []), item.stash.get(_RECHAZOS, [])
        no_contesto = isinstance(call.excinfo.value, NO_CONTESTO)
        if (no_contesto or cortes) and not rechazos:
            motivo = cortes[-1] if cortes else call.excinfo.value
            ruta, linea, _ = item.location
            informe.outcome = "skipped"
            informe.longrepr = (ruta, linea or 0, f"NO VERIFICABLE: {_en_una_linea(motivo)}")
            recuento["sin_comprobar"].append((item.name, _en_una_linea(motivo)))
        else:
            motivo = rechazos[-1] if no_contesto else call.excinfo.value
            recuento["cambio"].append((item.name, _en_una_linea(motivo)))
    elif call.when == "call" and informe.passed:
        recuento["bien"].append((item.name, ""))
    return informe


def _en_una_linea(exc: BaseException, tope: int = 220) -> str:
    texto = " ".join(f"{type(exc).__name__}: {exc}".split())
    return texto if len(texto) <= tope else texto[: tope - 1] + "…"


def _demasiado_sin_comprobar(recuento: dict) -> bool:
    total = sum(len(v) for v in recuento.values())
    return bool(total) and len(recuento["sin_comprobar"]) / total > MAXIMO_SIN_COMPROBAR


def pytest_sessionfinish(session, exitstatus):
    recuento = session.config.stash[_RECUENTO]
    if exitstatus == pytest.ExitCode.OK and _demasiado_sin_comprobar(recuento):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, config):
    recuento = config.stash[_RECUENTO]
    if not any(recuento.values()):
        return                                # no se pidió la suite de contrato
    bien, cambio, sin = (recuento[k] for k in ("bien", "cambio", "sin_comprobar"))
    titular = (f"{len(bien)} supuestos comprobados, {len(cambio)} cambiaron y "
               f"{len(sin)} no se pudieron comprobar")
    terminalreporter.section("contrato con las fuentes")
    terminalreporter.line(titular)
    if _demasiado_sin_comprobar(recuento):
        terminalreporter.line("La fuente no contestó a demasiadas: esta corrida no dice "
                              "si el contrato se cumple.", red=True)
    if os.environ.get("GITHUB_ACTIONS"):
        # Anotaciones: se ven en la página de la corrida sin abrir el registro.
        for nivel, titulo, lista in (("error", "Cambió la fuente", cambio),
                                     ("warning", "No se pudo comprobar", sin)):
            for nombre, motivo in lista:
                terminalreporter.line(f"::{nivel} title={titulo}::{nombre} — {motivo}")
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        lineas = [f"## Contrato con las fuentes: {titular}", ""]
        for titulo, lista in (("Cambió la fuente: hay que tocar el código", cambio),
                              ("No contestó: no se sabe", sin)):
            if lista:
                lineas += [f"### {titulo}", "",
                           *(f"- `{nombre}` — {motivo}" for nombre, motivo in lista), ""]
        with open(destino, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lineas) + "\n")
