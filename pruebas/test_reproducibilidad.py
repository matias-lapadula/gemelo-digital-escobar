"""
Prueba de reproducibilidad del control (verificar_simulador.py, E7).
(Las pruebas del cambio de regla de P11 del 01/10/2026 están en
test_cambio_p11.py.)

Con una base falsa generada por el propio control:
1. Si todo coincide, termina bien (código 0).
2. Si una fila fue alterada, lo informa y termina con código 1.
3. Una fila con valores NULL no corta la prueba: se informa y termina con 1.
"""

import unittest
from datetime import datetime, timedelta
from unittest import mock

import verificar_simulador as V
from control.horario import ZONA, luces_encendidas
from control.logica import decidir, potencias_kw

ZONAS = [{"id": 1, "nombre": "Belén de Escobar", "latitud": -34.344972, "longitud": -58.794709},
         {"id": 2, "nombre": "Garín", "latitud": -34.4253, "longitud": -58.7394}]
CANTIDADES = {1: {"principales": 1000, "locales": 9000}, 2: {"principales": 500, "locales": 4000}}


class ConsultaFalsa:
    def __init__(self, filas):
        self.filas = filas

    def select(self, *_a):
        return self

    def order(self, *_a, **_k):
        return self

    def in_(self, columna, valores):
        return ConsultaFalsa([f for f in self.filas if f[columna] in set(valores)])

    def range(self, a, b):
        return ConsultaFalsa(self.filas[a:b + 1])

    def execute(self):
        return type("Respuesta", (), {"data": self.filas})


def armar_base():
    """Genera 6 rondas reales con decidir(), como las guardaría el control."""
    decisiones, lecturas, anterior = [], [], {}
    ahora = datetime(2026, 9, 28, 23, 40, tzinfo=ZONA)
    for k in range(6):
        for zona in ZONAS:
            lid = len(lecturas) + 1
            lec = {"id": lid, "zona_id": zona["id"], "exito": True, "consultado_en": ahora.isoformat(),
                   "visibilidad_m": 10000, "nubosidad_pct": 20, "condicion_id": 800}
            lecturas.append(lec)
            fila_ant = anterior.get(zona["id"])
            ant = V._anterior_vigente(fila_ant, ahora)
            enc = luces_encendidas(zona["latitud"], zona["longitud"], ahora)
            d = decidir(dict(lec), enc, ahora, ant)
            nom, est = potencias_kw(d, CANTIDADES[zona["id"]])
            fila = {"id": len(decisiones) + 1, "ronda": ahora.isoformat(),
                    "calculado_en": (ahora + timedelta(seconds=zona["id"])).isoformat(),
                    "zona_id": zona["id"], "lectura_id": lid, "luces_encendidas": enc,
                    "franja": d.franja, "modo": d.modo, "motivo": d.motivo,
                    "atenuacion_principales_pct": d.atenuacion["principales"],
                    "atenuacion_locales_pct": d.atenuacion["locales"],
                    "potencia_nominal_kw": nom, "potencia_estimada_kw": est}
            decisiones.append(fila)
            anterior[zona["id"]] = fila
        ahora += timedelta(minutes=5)
    return decisiones, lecturas


# Para las bases de estas pruebas (generadas con la regla de P11 vigente), el
# cambio de regla se ubica antes de todas las filas.
DESDE_ANTES_DE_TODO = "2026-01-01T00:00:00-03:00"


def correr(decisiones, lecturas, regla_nueva_desde=DESDE_ANTES_DE_TODO):
    tablas = {"decisiones_control": decisiones, "lecturas_clima": lecturas}
    cliente = type("Cliente", (), {"table": lambda self, nombre: ConsultaFalsa(tablas[nombre])})()
    with mock.patch.object(V.P, "P11_REGLA_NUEVA_DESDE", regla_nueva_desde), \
            mock.patch.object(V, "crear_cliente", return_value=cliente), \
            mock.patch.object(V, "obtener_zonas", return_value=ZONAS), \
            mock.patch.object(V, "contar_luminarias", return_value=CANTIDADES), \
            mock.patch("builtins.print"):
        try:
            V.main()
            return 0
        except SystemExit as salida:
            return salida.code


class PruebaReproducibilidad(unittest.TestCase):
    def test_todo_coincide(self):
        self.assertEqual(correr(*armar_base()), 0)

    def test_fila_alterada(self):
        decisiones, lecturas = armar_base()
        decisiones[-1]["atenuacion_locales_pct"] = 33.0
        self.assertEqual(correr(decisiones, lecturas), 1)

    def test_fila_con_null(self):
        decisiones, lecturas = armar_base()
        decisiones[3]["atenuacion_locales_pct"] = None       # NULL en la base
        decisiones[5]["motivo"] = None
        self.assertEqual(correr(decisiones, lecturas), 1)


if __name__ == "__main__":
    unittest.main()
