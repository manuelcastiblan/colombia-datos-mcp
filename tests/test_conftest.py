"""El que vigila la suite de contrato también se prueba.

Se lanza pytest de verdad sobre una suite de mentira: es la única forma de
comprobar lo que importa, que es el código de salida que verá el CI.
"""

import os
import pathlib
import subprocess
import sys

import pytest

SUITE = '''
import asyncio
import httpx
import pytest
from colombia_datos_mcp.core.errors import ErrorNoEncontrado, ErrorTimeout
from colombia_datos_mcp.core.http import ClienteHTTP

pytestmark = pytest.mark.contrato

@pytest.mark.parametrize("i", range({bien}))
def test_se_cumple(i):
    pass

@pytest.mark.parametrize("i", range({cortes}))
def test_no_contesta(i):
    raise ErrorTimeout("Tiempo agotado consultando la fuente.", "")

@pytest.mark.parametrize("i", range({degradadas}))
async def test_degrada_y_la_asercion_falla(i):
    try:
        await ClienteHTTP().get_json("https://ejemplo.invalid/x")
    except Exception:
        pass
    assert "desconocido" == 3

@pytest.mark.parametrize("i", range({cambios}))
def test_la_fuente_cambio(i):
    assert "kILOGRAMO" in {{"KILOGRAMO"}}

@pytest.mark.parametrize("i", range({retirados}))
def test_el_dataset_ya_no_esta(i):
    raise ErrorNoEncontrado("403", "")

class Fuente:
    async def get(self, url, **_):
        if url.endswith("rechazada"):
            return httpx.Response(400, json={{"message": "no-such-function"}})
        await asyncio.sleep(30)

@pytest.mark.parametrize("i", range({rechazos}))
async def test_rechaza_una_de_varias_a_la_vez(i):
    cliente = ClienteHTTP()
    async def falso():
        return Fuente()
    cliente._asegura_cliente = falso
    tareas = [asyncio.ensure_future(cliente.get_json("https://ejemplo.invalid/" + u))
              for u in ("lenta", "rechazada")]
    try:
        await asyncio.gather(*tareas)
    finally:
        for t in tareas:
            t.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
'''


def _corre(tmp_path, bien=8, cortes=0, degradadas=0, cambios=0, retirados=0, rechazos=0):
    aqui = pathlib.Path(__file__).parent
    (tmp_path / "conftest.py").write_text(
        (aqui / "conftest.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "test_falsa.py").write_text(
        SUITE.format(bien=bien, cortes=cortes, degradadas=degradadas, cambios=cambios,
                     retirados=retirados, rechazos=rechazos), encoding="utf-8")
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\nasyncio_mode = auto\nmarkers = contrato: x\n", encoding="utf-8")
    resumen = tmp_path / "resumen.md"
    entorno = {**os.environ, "GITHUB_STEP_SUMMARY": str(resumen), "GITHUB_ACTIONS": "true",
               "CO_MAX_REINTENTOS": "1", "PYTHONUTF8": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                       cwd=tmp_path, env=entorno, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    return r.returncode, r.stdout, resumen.read_text(encoding="utf-8")


def test_un_corte_no_pone_el_job_en_rojo_pero_consta(tmp_path):
    codigo, salida, resumen = _corre(tmp_path, bien=8, cortes=1, degradadas=1)
    assert codigo == 0, salida
    assert "8 supuestos comprobados, 0 cambiaron y 2 no se pudieron comprobar" in resumen
    assert "test_no_contesta" in resumen and "test_degrada_y_la_asercion_falla" in resumen
    assert "::warning title=No se pudo comprobar::" in salida


# El rechazo cancela a la consulta que iba a la par, y eso no es un corte de red:
# así se coló una función que la fuente hubiera dejado de tener.
@pytest.mark.parametrize("motivo", ["cambios", "retirados", "rechazos"])
def test_un_cambio_de_la_fuente_si_lo_pone_en_rojo(tmp_path, motivo):
    codigo, salida, resumen = _corre(tmp_path, bien=8, cortes=1, **{motivo: 1})
    assert codigo == 1, salida
    assert "Cambió la fuente" in resumen
    assert "::error title=Cambió la fuente::" in salida


def test_una_noche_sin_comprobar_casi_nada_no_es_un_todo_en_orden(tmp_path):
    codigo, salida, _ = _corre(tmp_path, bien=5, cortes=3)
    assert codigo == 1, salida
    assert "no dice si el contrato se cumple" in " ".join(salida.split())
