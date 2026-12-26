"""IPC mensual de Colombia, por la API del Banco Mundial.

El DANE publica el IPC en hojas de cálculo y tableros, no por API, y en
`datos.gov.co` no está. El Banco Mundial sí sirve la serie mensual, sin clave,
en su Global Economic Monitor.

**Es la del DANE con otra base.** Puesta en diciembre de 2018 = 100 da 103,80,
105,48, 111,41, 126,03, 137,72 y 144,88 en los diciembres de 2019 a 2024: los
números oficiales, al segundo decimal. Una prueba de contrato lo repite, porque
de esa coincidencia depende que se pueda usar.

Tres cosas que no se ven desde fuera, medidas el 26-dic-2026:

* **Llega con meses de retraso**: el último con valor era julio de 2026.
* **Los meses sin publicar vienen igual**, con `null`: contar filas da de más.
* **Un error llega con HTTP 200**, como `[{"message": [...]}]`.

Hay otras dos series que se le parecen y no sirven: `CPTOTSAXN` está
desestacionalizada, y la de los World Development Indicators es el promedio de
cada año.
"""

from __future__ import annotations

from ..core.cache import TTL_METADATOS, cache
from ..core.errors import ErrorFuenteCaida
from ..core.http import ClienteHTTP

SERIE = "CPTOTNSXN"
URL = f"https://api.worldbank.org/v2/country/COL/indicator/{SERIE}"
PARAMETROS = {"source": 15, "format": "json", "per_page": 2000, "date": "1950M01:2100M12"}
CONSULTA = f"{URL}?" + "&".join(f"{k}={v}" for k, v in PARAMETROS.items())

# Empieza en enero de 1987: por debajo de esto, lo que llegó no es la serie.
_MESES_MINIMOS = 400

_http = ClienteHTTP(perfil="defecto")


async def ipc() -> dict[str, float]:
    """`{"1987-01": …, "2026-07": …}`: el índice de cada mes publicado, en orden."""

    async def _traer():
        return _valida(await _http.get_json(URL, params=PARAMETROS))

    return await cache.obtener_o_calcular(
        ("banco_mundial", SERIE), _traer, ttl=TTL_METADATOS, en_disco=True)


def _valida(datos) -> dict[str, float]:
    """La serie, o un error que diga qué llegó en su lugar."""
    filas = datos[1] if isinstance(datos, list) and len(datos) == 2 else None
    serie = {str(f["date"]).replace("M", "-"): float(f["value"])
             for f in filas or [] if f.get("date") and f.get("value") is not None}
    if len(serie) < _MESES_MINIMOS:
        raise ErrorFuenteCaida(
            f"El Banco Mundial devolvió {len(serie)} meses de IPC y la serie tiene más "
            f"de {_MESES_MINIMOS}.",
            "Suele ser pasajero: repite en unos minutos. Contesta sus errores con un "
            "HTTP 200, así que la conexión en sí funcionó.")
    return dict(sorted(serie.items()))


async def cerrar() -> None:
    await _http.cerrar()
