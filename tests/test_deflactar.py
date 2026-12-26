"""Pesos de un año en pesos de otro, y la API del Banco Mundial de donde sale el IPC."""

import pytest

from colombia_datos_mcp.adapters import bancomundial
from colombia_datos_mcp.core.cache import Cache
from colombia_datos_mcp.core.errors import ErrorFuenteCaida, ErrorNoEncontrado, ErrorValidacion
from colombia_datos_mcp.domain import macro


def _serie() -> list[dict]:
    """De 1987 a julio de 2026: 50 hasta 2018, 100 en 2019 y 2023, 200 desde 2024.

    Lo que sigue a julio viene con `null`, que es como la API manda los meses que
    todavía no tiene; y del más reciente al más antiguo.
    """
    def nivel(anio, mes):
        if anio == 2026 and mes > 7:
            return None
        return 200.0 if anio >= 2024 else 100.0 if anio >= 2019 else 50.0
    return [{"date": f"{a}M{m:02d}", "value": nivel(a, m)}
            for a in range(2026, 1986, -1) for m in range(12, 0, -1)]


class RedBanco:
    def __init__(self, respuesta):
        self.respuesta, self.llamadas = respuesta, 0

    async def get_json(self, url, params=None, headers=None):
        self.llamadas += 1
        return self.respuesta


@pytest.fixture(autouse=True)
def banco(monkeypatch, tmp_path):
    monkeypatch.setattr(bancomundial, "cache", Cache(dir_disco=tmp_path / "cache"))
    red = RedBanco([{"page": 1, "total": 480}, _serie()])
    monkeypatch.setattr(bancomundial, "_http", red)
    return red


async def _filas(montos, **pedido):
    r = await macro.deflactar(montos, formato="json", **pedido)
    return r["estructurado"]["datos"], r["texto"]


async def test_lleva_todo_a_pesos_del_ultimo_mes_publicado():
    filas, texto = await _filas({"2026-07": 300, "2023": 100, "2018-05-10": 40})
    assert [f["periodo"] for f in filas] == ["2018-05-10", "2023", "2026-07"]     # por fecha
    assert [f["en pesos de 2026-07"] for f in filas] == [160, 200, 300]
    assert [f["factor"] for f in filas] == [4.0, 2.0, 1.0]
    # 40 → 300 es +650 % en pesos corrientes y +87,5 % en poder de compra.
    assert (filas[-1]["%_nominal"], filas[-1]["%_real"]) == (650.0, 87.5)
    assert "con el de 2018-05-10" in texto


async def test_un_anio_vale_el_promedio_de_sus_meses(banco):
    banco.respuesta[1] = [f | {"value": 300.0} if f["date"] == "2024M12" else f
                          for f in banco.respuesta[1]]
    filas, _ = await _filas({"2024": 1000}, a_pesos_de="2019")
    # Once meses a 200 y uno a 300: 208,33 frente a 100.
    assert filas[0]["en pesos de 2019"] == 480


async def test_un_anio_a_medias_se_avisa_y_un_mes_sin_ipc_no_se_inventa():
    filas, texto = await _filas({"2026": 100, "2026-11": 100})
    assert "2026 (7 meses)" in texto
    assert "Sin IPC todavía para 2026-11: el último publicado es 2026-07" in texto
    assert filas[1]["IPC"] is None and "en pesos de 2026-07" not in filas[1]


async def test_los_porcentajes_se_cuentan_desde_el_primero_que_se_pudo_convertir():
    _, texto = await _filas({"1980": 5, "2019": 100, "2024": 100})
    assert "con el de 2019" in texto and "con el de 1980" not in texto


async def test_los_montos_enteros_no_salen_con_decimales():
    filas, _ = await _filas({"2024": 1_500_000_000, "2025": 10.5})
    assert [str(f["monto"]) for f in filas] == ["1500000000", "10.5"]
    tabla = (await macro.deflactar({"2024": 1_500_000_000}))["texto"]
    assert "$1.500.000.000" in tabla and "%_real" not in tabla       # uno solo no se compara


@pytest.mark.parametrize("montos, destino", [
    ({}, ""), ({"2023-13": 1}, ""), ({"15-03-2024": 1}, ""), ({"ayer": 1}, ""),
    ({"2023": "mucho"}, ""), ({"2023": 1}, "2024-99")])
async def test_lo_que_no_es_un_periodo_o_un_monto_se_rechaza(montos, destino):
    with pytest.raises(ErrorValidacion):
        await macro.deflactar(montos, a_pesos_de=destino)


async def test_a_un_mes_sin_publicar_no_se_puede_llevar_nada():
    with pytest.raises(ErrorNoEncontrado) as e:
        await macro.deflactar({"2023": 1}, a_pesos_de="2026-12")
    assert "2026-07" in e.value.sugerencia


# ================================================================ la fuente ==
async def test_los_meses_sin_valor_no_entran_y_la_serie_queda_en_orden(banco):
    serie = await bancomundial.ipc()
    assert (next(iter(serie)), next(reversed(serie)), len(serie)) == ("1987-01", "2026-07", 475)
    await bancomundial.ipc()
    assert banco.llamadas == 1


@pytest.mark.parametrize("respuesta", [
    [{"message": [{"id": "120", "value": "Invalid value"}]}],     # sus errores llegan con HTTP 200
    [{"page": 1}, None], [{"page": 1}, _serie()[:36]], {}, None])
async def test_un_error_con_http_200_no_pasa_por_datos(banco, respuesta):
    banco.respuesta = respuesta
    with pytest.raises(ErrorFuenteCaida):
        await bancomundial.ipc()
