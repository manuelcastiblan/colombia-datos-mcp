"""Una fuente de mentira que sí ejecuta las consultas.

Las demás pruebas reparten filas ya hechas según el dataset, y con eso no se nota
una consulta mal escrita: sumar todos los niveles de una cuenta jerárquica recibe
las mismas filas que sumar uno. Aquí las filas se cargan en SQLite y el SoQL se
ejecuta de verdad, que para lo que usa este servidor es SQL con otro casteo.

Imita además las dos costumbres de Socrata que más confunden: devuelve los números
como texto y omite las columnas vacías en vez de mandarlas con `null`.
"""

from __future__ import annotations

import re
import sqlite3

from colombia_datos_mcp.core.errors import ErrorFuenteCaida

_CASTEO = re.compile(r"\b(\w+)::number")


class FuenteSimulada:
    """Sustituye a ClienteHTTP. `tablas` va de id de dataset a sus filas."""

    def __init__(self, tablas: dict[str, list[dict]], caidos=()):
        self.caidos = set(caidos)
        self.llamadas: list[tuple[str, dict]] = []
        self._db = sqlite3.connect(":memory:")
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA case_sensitive_like = ON")
        for ds_id, filas in tablas.items():
            columnas = list(dict.fromkeys(c for f in filas for c in f))
            self._db.execute(f'create table "{ds_id}" ({", ".join(columnas)})')
            self._db.executemany(
                f'insert into "{ds_id}" values ({", ".join("?" * len(columnas))})',
                [[f.get(c) for c in columnas] for f in filas])

    async def get_json(self, url, params=None, headers=None):
        p = dict(params or {})
        self.llamadas.append((url, p))
        ds_id = re.search(r"/(\w{4}-\w{4})\.json", url)[1]
        if ds_id in self.caidos:
            raise ErrorFuenteCaida("fuente simulada caída")
        sql = f'select {p.get("$select", "*")} from "{ds_id}"'
        for clausula, palabra in (("$where", "where"), ("$group", "group by"),
                                  ("$having", "having"), ("$order", "order by")):
            if clausula in p and p[clausula] != ":id":
                sql += f" {palabra} {p[clausula]}"
        sql += f" limit {p.get('$limit', 1000)} offset {p.get('$offset', 0)}"
        filas = self._db.execute(_CASTEO.sub(r"cast(\1 as real)", sql))
        return [{c: _como_socrata(f[c]) for c in f.keys() if f[c] is not None} for f in filas]

    def consultas(self, ds_id: str = "") -> list[dict]:
        """Los parámetros de lo que se le pidió a ese dataset."""
        return [p for url, p in self.llamadas if ds_id in url]


def _como_socrata(valor) -> str:
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor)
