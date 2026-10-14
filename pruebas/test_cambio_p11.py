"""
Cambio de la regla de escalones climáticos (P11) del 01/10/2026 y la prueba
de reproducibilidad del control.

Las filas guardadas antes del cambio se decidieron con la regla anterior
(intermedio desde 87,5 % de nubes; neblina sin atenuar). verificar_simulador.py
recalcula cada fila con la regla vigente en su ronda (P11_REGLA_NUEVA_DESDE),
usando la misma decidir() del control.

Qué se prueba:
1. Una base con rondas antes y después del cambio, cada una decidida con su
   regla (90 % de nubes y neblina de 3.000 m, que cambian entre reglas):
   coinciden todas.
2. Una fila posterior al cambio pero decidida con la regla anterior se
   detecta como diferencia.
3. Sin P11_REGLA_NUEVA_DESDE, la prueba avisa y termina con código 1.
4. Después de la prueba, los parámetros vigentes quedan restaurados.
"""

import unittest
from datetime import datetime, timedelta
from unittest import mock

import verificar_simulador as V
from control import parametros as P
from control.horario import ZONA, luces_encendidas
from control.logica import decidir, potencias_kw
from pruebas.test_reproducibilidad import CANTIDADES, ZONAS, correr

INICIO = datetime(2026, 10, 1, 20, 0, tzinfo=ZONA)
CAMBIO = datetime(2026, 10, 1, 21, 0, tzinfo=ZONA)       # reinicio del sistema
CLIMAS = [(10000, 90), (3000, 20)]                       # cambian entre reglas


def armar_base(rondas: int, regla_vieja_hasta: datetime):
    """Rondas cada 5 min; antes de 'regla_vieja_hasta' se decide con la regla anterior."""
    decisiones, lecturas, anterior = [], [], {}
    ahora = INICIO
    for k in range(rondas):
        vis, nub = CLIMAS[(k // 6) % len(CLIMAS)]        # el clima cambia cada media hora
        for zona in ZONAS:
            lid = len(lecturas) + 1
            lec = {"id": lid, "zona_id": zona["id"], "exito": True, "consultado_en": ahora.isoformat(),
                   "visibilidad_m": vis, "nubosidad_pct": nub, "condicion_id": 800}
            lecturas.append(lec)
            ant = V._anterior_vigente(anterior.get(zona["id"]), ahora)
            enc = luces_encendidas(zona["latitud"], zona["longitud"], ahora)
            if ahora < regla_vieja_hasta:
                with mock.patch.multiple(P, **P.REGLA_P11_ANTERIOR):
                    d = decidir(dict(lec, consultado_en=ahora), enc, ahora, ant)
            else:
                d = decidir(dict(lec, consultado_en=ahora), enc, ahora, ant)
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


class PruebaCambioP11(unittest.TestCase):
    def test_reglas_distintas_dan_resultados_distintos(self):
        # Sanidad: con 90 % de nubes y con neblina, las dos reglas difieren
        momento = datetime(2026, 10, 2, 2, 30, tzinfo=ZONA)
        for vis, nub, vieja, nueva in [(10000, 90, "intermedio", "optimo"), (3000, 20, 0.0, 25.0)]:
            lec = {"exito": True, "consultado_en": momento, "visibilidad_m": vis,
                   "nubosidad_pct": nub, "condicion_id": 800}
            ant = {"principales": 25.0, "locales": 50.0}
            with mock.patch.multiple(P, **P.REGLA_P11_ANTERIOR):
                d_vieja = decidir(lec, True, momento, ant)
            d_nueva = decidir(lec, True, momento, ant)
            if isinstance(vieja, str):
                self.assertEqual((d_vieja.motivo, d_nueva.motivo), (vieja, nueva))
            else:
                self.assertEqual((d_vieja.atenuacion["locales"], d_nueva.atenuacion["locales"]), (vieja, nueva))

    def test_filas_antes_y_despues_del_cambio(self):
        base = armar_base(24, regla_vieja_hasta=CAMBIO)   # 20:00 a 21:55
        self.assertEqual(correr(*base, regla_nueva_desde=CAMBIO.isoformat()), 0)
        self.assertEqual((P.NUBOSIDAD_LIMITE_PCT, P.FACTOR_ESCALON_NEBLINA), (100.0, 0.5))   # restaurados

    def test_fila_nueva_decidida_con_la_regla_vieja(self):
        # El sistema siguió con la regla vieja 30 min después del cambio declarado
        base = armar_base(24, regla_vieja_hasta=CAMBIO + timedelta(minutes=30))
        self.assertEqual(correr(*base, regla_nueva_desde=CAMBIO.isoformat()), 1)

    def test_sin_fecha_del_cambio(self):
        base = armar_base(3, regla_vieja_hasta=CAMBIO)
        self.assertEqual(correr(*base, regla_nueva_desde=None), 1)


if __name__ == "__main__":
    unittest.main()
