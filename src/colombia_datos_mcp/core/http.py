"""Cliente HTTP con autolímite, backoff y circuit breaker por host (§6.2).

Ninguna fuente colombiana publica sus cuotas. El límite existe, simplemente no
se conoce, así que el servidor se autolimita a ciegas y de forma conservadora.

Con cinco backends, el fallo parcial es el caso normal: si el IGAC cae, SECOP
sigue funcionando.
"""

from __future__ import annotations

import asyncio
import os
import random
import re
import time

import httpx

from .. import __version__
from .errors import (
    ErrorConfig,
    ErrorFuenteCaida,
    ErrorLimiteTasa,
    ErrorNoEncontrado,
    ErrorTimeout,
    ErrorValidacion,
)

_REPO = "https://github.com/manuelcastiblan/colombia-datos-mcp"
USER_AGENT = os.environ.get(
    "CO_USER_AGENT", f"colombia-datos-mcp/{__version__} (+{_REPO})"
)

REQ_POR_SEGUNDO = float(os.environ.get("CO_REQ_POR_SEGUNDO", "5"))
MAX_REINTENTOS = int(os.environ.get("CO_MAX_REINTENTOS", "4"))
# Un plazo agotado no es un corte de red: casi siempre es una consulta demasiado
# pesada, y repetirla igual vuelve a agotarlo. Con los 90 s de Socrata, cuatro
# intentos eran seis minutos de espera para acabar en el mismo error.
MAX_PLAZOS_AGOTADOS = 2

# Reintentables. 202 es el "Request Processing" de Socrata para queries lentas.
REINTENTABLES = {202, 408, 429, 500, 502, 503, 504}

TIMEOUTS = {"arcgis": 30.0, "socrata": 90.0, "defecto": 45.0}


class _Cubeta:
    """Token bucket por host. Perfiles de tolerancia distintos por backend.

    Sin candado a propósito. Un `asyncio.Lock` se ata al event loop en cuanto
    alguien hace cola en él, y esta cubeta vive lo que el proceso: con otro loop
    —una prueba, un `asyncio.run` por llamada— siete de cada ocho peticiones
    simultáneas morían con «is bound to a different event loop». Reservar turno
    es una cuenta sin ningún `await` en medio: no hay nada que proteger.
    """

    def __init__(self, tasa: float):
        self.tasa = tasa
        self.tokens = tasa
        self.marca = time.monotonic()

    async def esperar(self) -> None:
        ahora = time.monotonic()
        self.tokens = min(self.tasa, self.tokens + (ahora - self.marca) * self.tasa)
        self.marca = ahora
        self.tokens -= 1                  # en negativo: turnos ya reservados
        if self.tokens < 0:
            try:
                await asyncio.sleep(-self.tokens / self.tasa)
            except asyncio.CancelledError:
                self.tokens += 1          # quien se va devuelve el suyo
                raise


class _Breaker:
    """Circuit breaker por host: 5 fallos seguidos abren el circuito 60 s."""

    def __init__(self, umbral: int = 5, descanso: float = 60.0):
        self.umbral, self.descanso = umbral, descanso
        self.fallos = 0
        self.abierto_hasta = 0.0

    @property
    def abierto(self) -> bool:
        return time.monotonic() < self.abierto_hasta

    def exito(self) -> None:
        self.fallos = 0
        self.abierto_hasta = 0.0

    def fallo(self) -> None:
        self.fallos += 1
        if self.fallos >= self.umbral:
            self.abierto_hasta = time.monotonic() + self.descanso


_POSICION = re.compile(r"[;,]?\s*position:\s*Map\(.*$", re.S | re.I)


def mensaje_de_fuente(r: httpx.Response, tope: int = 400) -> str:
    """El diagnóstico de la fuente, legible.

    Socrata manda el error como JSON y antes se recortaba el cuerpo crudo a 300
    caracteres: el modelo recibía `{"message":"Query coordinator error: …` con
    las comillas escapadas, el SQL repetido dentro —que ya conoce, lo acaba de
    escribir— y el corte justo donde empieza lo que explica el fallo. Aquí se
    saca `message`, se tira el eco de la consulta y se deja el código de error,
    que es lo que dice qué arreglar.
    """
    try:
        cuerpo = r.json()
    except ValueError:
        return (r.text or "").strip()[:tope]
    if not isinstance(cuerpo, dict):
        return str(cuerpo)[:tope]
    mensaje = str(cuerpo.get("message") or cuerpo.get("error") or "").strip()
    codigo = str(cuerpo.get("errorCode") or "").strip()
    if not mensaje:
        return (r.text or "").strip()[:tope]
    mensaje = _POSICION.sub("", mensaje).strip().rstrip(";,")
    if codigo and codigo not in mensaje:
        mensaje = f"{mensaje} [{codigo}]"
    return mensaje[:tope]


def _retry_after(r: httpx.Response) -> float | None:
    """Segundos que pide la fuente en `Retry-After`, si los da y son legibles."""
    crudo = r.headers.get("Retry-After")
    if not crudo:
        return None
    try:
        return max(0.0, float(crudo.strip()))
    except ValueError:
        return None  # la forma con fecha HTTP es rara aquí; no la adivinamos


class ClienteHTTP:
    def __init__(self, perfil: str = "defecto"):
        self._perfil = perfil
        self._cubetas: dict[str, _Cubeta] = {}
        self._breakers: dict[str, _Breaker] = {}
        self._cliente: httpx.AsyncClient | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def _asegura_cliente(self) -> httpx.AsyncClient:
        """Un `AsyncClient` queda atado al event loop donde se creó.

        El adaptador guarda un cliente por proceso, así que si el loop cambia
        —pruebas, un `asyncio.run` por llamada, un reinicio del host MCP— el
        cliente sobrevive pero sus sockets apuntan a un loop cerrado, y la
        siguiente petición muere con "Event loop is closed". `is_closed` no lo
        detecta: hay que comparar el loop.
        """
        loop = asyncio.get_running_loop()
        if self._cliente is None or self._cliente.is_closed or self._loop is not loop:
            # El cliente viejo no se puede cerrar desde aquí: su loop ya no
            # corre. Se suelta la referencia y el GC recoge los sockets.
            self._cliente = httpx.AsyncClient(
                timeout=httpx.Timeout(TIMEOUTS.get(self._perfil, TIMEOUTS["defecto"])),
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
            self._loop = loop
        return self._cliente

    async def cerrar(self) -> None:
        if self._cliente and not self._cliente.is_closed:
            await self._cliente.aclose()
        self._cliente = None
        self._loop = None

    def _host(self, url: str) -> str:
        return httpx.URL(url).host or "desconocido"

    async def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        host = self._host(url)
        breaker = self._breakers.setdefault(host, _Breaker())
        if breaker.abierto:
            raise ErrorFuenteCaida(
                f"El backend {host} está temporalmente fuera de servicio.",
                "Otras fuentes del servidor siguen disponibles; reintenta en un minuto.",
                host=host,
            )
        cubeta = self._cubetas.setdefault(host, _Cubeta(REQ_POR_SEGUNDO))
        cliente = await self._asegura_cliente()

        ultimo, agotados = None, 0
        for intento in range(MAX_REINTENTOS):
            sugerida = None
            await cubeta.esperar()
            try:
                r = await cliente.get(url, params=params, headers=headers)
            except httpx.TimeoutException:
                agotados += 1
                ultimo = ErrorTimeout(
                    f"Tiempo agotado consultando {host}.",
                    "Reduce el rango de fechas o añade filtros; las agregaciones sin "
                    "filtro hacen full scan y suelen exceder el tiempo.",
                )
            except httpx.HTTPError as exc:
                ultimo = ErrorFuenteCaida(f"Error de red contra {host}: {exc}", "Reintenta más tarde.")
            else:
                if r.status_code == 200:
                    breaker.exito()
                    try:
                        return r.json()
                    except ValueError:
                        raise ErrorFuenteCaida(
                            f"{host} devolvió una respuesta que no es JSON.",
                            "Puede ser una página de bloqueo (WAF) o un error HTML.",
                        )
                ultimo = self._error_de(r, host)
                # 4xx no reintentables: reintentar solo amplifica el problema.
                if r.status_code not in REINTENTABLES:
                    breaker.exito()
                    raise ultimo
                sugerida = _retry_after(r)
            # Tras el último intento no hay nada que esperar: dormir aquí solo
            # retrasaba el error unos segundos sin cambiarlo.
            if intento == MAX_REINTENTOS - 1 or agotados == MAX_PLAZOS_AGOTADOS:
                break
            espera = (2 ** intento) * 0.5 + random.uniform(0, 0.4)
            # Si la fuente dice cuánto esperar, se le hace caso: es la única
            # cifra real frente a un backoff inventado.
            if sugerida is not None:
                espera = max(espera, min(sugerida, 60.0))
            await asyncio.sleep(espera)

        breaker.fallo()
        raise ultimo or ErrorFuenteCaida(f"No se pudo consultar {host}.", "Reintenta más tarde.")

    def _error_de(self, r: httpx.Response, host: str):
        codigo = r.status_code
        cuerpo = mensaje_de_fuente(r)
        if codigo == 400:
            return ErrorValidacion(
                f"Consulta rechazada por {host}: {cuerpo}",
                "Revisa los nombres de columna con la herramienta de esquema antes de filtrar.",
            )
        if codigo == 403:
            # Por el mensaje y no por tener token: un dataset que la entidad cerró
            # también da 403 («You must be logged in…»), y culpar al token mandaría
            # a quitarlo sin que eso arreglara nada.
            if "app_token" in cuerpo.lower():
                return ErrorConfig(
                    f"{host} devolvió 403 con token configurado: el SOCRATA_APP_TOKEN es inválido.",
                    "Verifica el token o quítalo: el servidor funciona sin él.",
                )
            return ErrorNoEncontrado(
                f"{host} devolvió 403: recurso privado, retirado, o es una vista federada.",
                "Algunos datasets 'federated_href' parecen tablas pero no lo son; "
                "búscalos en el portal de origen.",
            )
        if codigo == 404:
            return ErrorNoEncontrado(
                f"No existe el recurso en {host}.",
                "Los IDs de dataset rotan. Búscalo por nombre en el catálogo.",
            )
        if codigo == 429:
            return ErrorLimiteTasa(
                f"{host} está limitando la tasa de peticiones.",
                "Configura SOCRATA_APP_TOKEN para tener cuota propia.",
            )
        return ErrorFuenteCaida(f"{host} devolvió HTTP {codigo}: {cuerpo}", "Reintenta más tarde.")
