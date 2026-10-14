"""
Supabase de mentira para las pruebas (Módulo 6).

Imita la parte de la librería supabase-py que usa dashboard/datos.py:
table(), select(..., count="exact"), eq, gt, gte, lt, is_, not_.is_, in_,
or_ (con el formato de la API de Supabase: "col.op.valor,..."), order,
limit, range y execute(). Los filtros se aplican sobre listas de filas en
memoria, con las reglas de PostgreSQL: un NULL no cumple ninguna comparación,
y al ordenar los NULL van al final en orden ascendente y al principio en
descendente.

Además simula la vista resumen_energia_acumulada con la misma consulta que
sql/resumen_energia_acumulada.sql (esa consulta SQL real se prueba aparte, en
un PostgreSQL de verdad, en test_vista_sql.py).
"""

from datetime import datetime
from types import SimpleNamespace


def _num(valor):
    try:
        return float(valor)
    except (TypeError, ValueError):
        return valor


def _comparable(a, b):
    """Convierte para comparar: números con números, fechas ISO con fechas."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a, b
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        return _num(a), _num(b)
    if isinstance(a, str) and isinstance(b, str) and "T" in a and "T" in b:
        return datetime.fromisoformat(a), datetime.fromisoformat(b)
    return a, b


def _cumple(fila, columna, op, valor) -> bool:
    v = fila.get(columna)
    if op == "is":
        if valor == "null":
            return v is None
        return v is (valor == "true") if v is not None else False
    if v is None:
        return False
    if op == "in":
        opciones = valor if isinstance(valor, (list, tuple, set)) else valor.strip("()").split(",")
        return any(_comparable(v, o)[0] == _comparable(v, o)[1] for o in opciones)
    a, b = _comparable(v, valor)
    return {"eq": a == b, "gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]


def _partir(texto: str) -> list[str]:
    """Separa "a.b.c,d.in.(1,2)" por comas, respetando los paréntesis."""
    partes, actual, nivel = [], "", 0
    for ch in texto:
        if ch == "(":
            nivel += 1
        elif ch == ")":
            nivel -= 1
        if ch == "," and nivel == 0:
            partes.append(actual)
            actual = ""
        else:
            actual += ch
    partes.append(actual)
    return partes


def _termino(texto: str):
    columna, op, valor = texto.split(".", 2)
    return columna, op, valor


def cumple_or(fila: dict, texto: str) -> bool:
    """Evalúa un filtro or_ de la API de Supabase sobre una fila."""
    return any(_cumple(fila, *_termino(t)) for t in _partir(texto))


class _Negado:
    def __init__(self, consulta):
        self.consulta = consulta

    def is_(self, columna, valor):
        self.consulta.filtros.append(lambda f: not _cumple(f, columna, "is", valor))
        return self.consulta


class Consulta:
    def __init__(self, filas):
        self.filas = filas
        self.filtros, self.orden, self.desde, self.hasta = [], [], 0, None
        self.columnas, self.contar = None, False

    def select(self, columnas="*", count=None):
        self.columnas = None if columnas.strip() == "*" else [c.strip() for c in columnas.split(",")]
        self.contar = count == "exact"
        return self

    def _filtro(self, columna, op, valor):
        self.filtros.append(lambda f: _cumple(f, columna, op, valor))
        return self

    def eq(self, c, v): return self._filtro(c, "eq", v)
    def gt(self, c, v): return self._filtro(c, "gt", v)
    def gte(self, c, v): return self._filtro(c, "gte", v)
    def lt(self, c, v): return self._filtro(c, "lt", v)
    def is_(self, c, v): return self._filtro(c, "is", v)
    def in_(self, c, v): return self._filtro(c, "in", list(v))

    def or_(self, texto):
        self.filtros.append(lambda f: cumple_or(f, texto))
        return self

    @property
    def not_(self):
        return _Negado(self)

    def order(self, columna, desc=False):
        self.orden.append((columna, desc))
        return self

    def limit(self, n):
        self.hasta = self.desde + n
        return self

    def range(self, desde, hasta):
        self.desde, self.hasta = desde, hasta + 1
        return self

    def execute(self):
        filas = [f for f in self.filas if all(fl(f) for fl in self.filtros)]
        total = len(filas)
        for columna, desc in reversed(self.orden):
            con = [f for f in filas if f.get(columna) is not None]
            sin = [f for f in filas if f.get(columna) is None]
            con.sort(key=lambda f: _comparable(f[columna], f[columna])[0], reverse=desc)
            filas = (sin + con) if desc else (con + sin)
        filas = filas[self.desde:self.hasta]
        if self.columnas:
            filas = [{c: f.get(c) for c in self.columnas} for f in filas]
        return SimpleNamespace(data=[dict(f) for f in filas], count=total if self.contar else None)


def vista_resumen_energia(decisiones: list[dict]) -> list[dict]:
    """Lo mismo que sql/resumen_energia_acumulada.sql (DISTINCT ON zona y ronda)."""
    con_luces = [d for d in decisiones if d.get("luces_encendidas")]
    ultimas = {}
    for d in sorted((d for d in con_luces if d.get("ronda") is not None),
                    key=lambda d: datetime.fromisoformat(d["calculado_en"])):
        ultimas[(d["zona_id"], datetime.fromisoformat(d["ronda"]))] = d
    fechas = [datetime.fromisoformat(d["calculado_en"]) for d in con_luces]
    return [{
        "filas": len(ultimas),
        "nominal_kw_suma": sum(d["potencia_nominal_kw"] for d in ultimas.values()),
        "estimada_kw_suma": sum(d["potencia_estimada_kw"] for d in ultimas.values()),
        "desde": min(fechas).isoformat() if fechas else None,
    }]


class ClienteFalso:
    """Cliente con las tablas en memoria. con_vista=False simula que la vista no existe."""

    def __init__(self, tablas: dict, con_vista: bool = True):
        self.tablas = tablas
        self.con_vista = con_vista
        self.pedidos = []                 # (tabla, cantidad de filas devueltas)

    def table(self, nombre):
        if nombre == "resumen_energia_acumulada":
            if not self.con_vista:
                raise RuntimeError("relation \"public.resumen_energia_acumulada\" does not exist")
            filas = vista_resumen_energia(self.tablas["decisiones_control"])
        else:
            filas = self.tablas[nombre]
        consulta = Consulta(filas)
        original = consulta.execute

        def execute():
            r = original()
            self.pedidos.append((nombre, len(r.data)))
            return r
        consulta.execute = execute
        return consulta
