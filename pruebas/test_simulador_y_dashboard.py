"""
Simulador y cálculos del dashboard (Módulo 5).

1. Los seis escenarios preconfigurados dan el resultado esperado, calculado
   con la misma decidir() del control. Atardecer = puesta del sol + 30 min
   para la fecha elegida (E3), probado el 17/11/2026 y el 21/12/2026.
2. Rótulos de estado (D10), vigencia del sistema (D11), agrupación de rondas,
   energía sin filas duplicadas (E4), nivel objetivo y correlaciones.
3. Cambio de P11 (01/10/2026): la neblina atenúa y cuenta como zona que
   atenúa; la leyenda oculta "Al 100 %, sin atenuar" si no hay ninguna.
"""

import unittest
from datetime import date, datetime, time, timedelta

import pandas as pd

from control.horario import ZONA, salida_y_puesta
from control.logica import Decision
from dashboard import config as C
from dashboard import estado as E
from dashboard import simulador as S

# Puntos centrales de prueba (Belén de Escobar según el registro y 6 más)
ZONAS = [{"id": i + 1, "nombre": f"Zona {i + 1}", "latitud": -34.345 - 0.015 * i,
          "longitud": -58.795 + 0.01 * i} for i in range(7)]
CANTIDADES = {z["id"]: {"principales": 100, "locales": 900} for z in ZONAS}


def simular(nombre, fecha=date(2026, 9, 28)):
    e = C.ESCENARIOS[nombre]
    hora = time(*map(int, S.hora_escenario(e, fecha, ZONAS).split(":")))
    return S.simular(e["visibilidad"], e["nubosidad"], e["codigo"], fecha, hora, ZONAS, CANTIDADES)


class PruebaEscenarios(unittest.TestCase):
    def test_seis_escenarios(self):
        self.assertEqual(len(C.ESCENARIOS), 6)

    def test_noche_clara(self):
        for r in simular("Noche Clara"):
            self.assertEqual((r.decision.motivo, r.decision.atenuacion["principales"],
                              r.decision.atenuacion["locales"], r.rondas), ("optimo", 25, 50, 10))

    def test_noche_nublada(self):
        r = simular("Noche Nublada")[0]
        self.assertEqual((r.decision.motivo, r.decision.atenuacion["principales"],
                          r.decision.atenuacion["locales"]), ("intermedio", 12.5, 25))

    def test_niebla_densa_y_tormenta(self):
        for nombre in ("Niebla Densa", "Tormenta"):
            for r in simular(nombre):
                with self.subTest(nombre):
                    self.assertEqual((r.decision.modo, r.decision.motivo, r.rondas),
                                     ("seguridad", "condicion_critica", 1))
                    self.assertEqual(r.estimada_kw, r.nominal_kw)
        self.assertEqual(E.rotulo("condicion_critica", 741), E.ROTULO_NIEBLA)
        self.assertEqual(E.rotulo("condicion_critica", 211), E.ROTULO_TORMENTA)

    def test_dia(self):
        for r in simular("Día"):
            self.assertEqual((r.luces_encendidas, r.decision.motivo, r.nominal_kw, r.estimada_kw),
                             (False, "luces_apagadas", 0.0, 0.0))

    def test_atardecer_es_puesta_mas_30_min(self):
        latitud = sum(z["latitud"] for z in ZONAS) / len(ZONAS)
        longitud = sum(z["longitud"] for z in ZONAS) / len(ZONAS)
        for fecha in (date(2026, 11, 17), date(2026, 12, 21), date(2026, 9, 28)):
            with self.subTest(fecha=fecha):
                _, puesta = salida_y_puesta(latitud, longitud, datetime.combine(fecha, time(12), tzinfo=ZONA))
                texto = S.hora_escenario(C.ESCENARIOS["Atardecer"], fecha, ZONAS)
                hora = datetime.combine(fecha, time(*map(int, texto.split(":"))), tzinfo=ZONA)
                diferencia = (hora - puesta).total_seconds() / 60
                self.assertTrue(30 <= diferencia < 31, f"{texto} vs puesta {puesta:%H:%M:%S}")
                for r in simular("Atardecer", fecha):
                    self.assertTrue(r.luces_encendidas)
                    self.assertEqual(r.decision.franja, "atardecer_a_corte")


class PruebaDashboard(unittest.TestCase):
    AHORA = datetime(2026, 9, 28, 21, 0, tzinfo=ZONA)

    def test_rotulos(self):
        casos = {("visibilidad_baja", None): E.ROTULO_NIEBLA, ("condicion_critica", 502): E.ROTULO_CLIMA_ADVERSO,
                 ("condicion_critica", 781): E.ROTULO_CLIMA_ADVERSO, ("lectura_vencida", None): E.ROTULO_FALLA_DATOS,
                 ("error_base_datos", None): E.ROTULO_FALLA_DATOS, ("neblina", 701): E.ROTULO_NEBLINA,
                 ("optimo", 800): E.ROTULO_ACTIVA, ("luces_apagadas", None): E.ROTULO_APAGADAS}
        for (motivo, codigo), esperado in casos.items():
            self.assertEqual(E.rotulo(motivo, codigo), esperado)

    def test_vigencia(self):
        ultimas = {1: {"calculado_en": self.AHORA - timedelta(minutes=3)},
                   2: {"calculado_en": self.AHORA - timedelta(minutes=16)}, 3: None}
        v = E.evaluar_vigencia(ultimas, self.AHORA)
        self.assertFalse(v.detenido)
        self.assertEqual(v.por_zona, {1: True, 2: False, 3: False})
        v = E.evaluar_vigencia({1: {"calculado_en": self.AHORA - timedelta(minutes=16)}}, self.AHORA)
        self.assertTrue(v.detenido)

    def filas(self, rondas, zonas=(1, 2, 3), duplicar=None):
        filas = []
        for k in range(rondas):
            inicio = self.AHORA + timedelta(minutes=5 * k)
            for i, z in enumerate(zonas):
                fila = {"calculado_en": inicio + timedelta(seconds=2 * i), "zona_id": z, "ronda": pd.NaT,
                        "luces_encendidas": True, "potencia_nominal_kw": 100.0, "potencia_estimada_kw": 80.0}
                filas.append(fila)
                if duplicar == (k, z):
                    filas.append(dict(fila, calculado_en=fila["calculado_en"] + timedelta(seconds=1)))
        return pd.DataFrame(filas)

    def test_rondas_reconstruidas(self):
        df = E.asignar_rondas(self.filas(4))
        self.assertEqual(df["ronda_efectiva"].nunique(), 4)

    def test_energia_sin_duplicados(self):
        normal = E.energia(self.filas(4))
        con_duplicado = E.energia(self.filas(4, duplicar=(1, 2)))
        self.assertAlmostEqual(normal.nominal_kwh, con_duplicado.nominal_kwh)
        self.assertAlmostEqual(normal.nominal_kwh, 4 * 3 * 100 * 5 / 60)
        self.assertAlmostEqual(normal.ahorro_pct, 20.0)

    def test_nivel_objetivo(self):
        objetivo = Decision("normal", "optimo", "x", {"principales": 12.5, "locales": 25.0, "otros": 0.0})
        subiendo = Decision("normal", "optimo", "x", {"principales": 10.0, "locales": 10.0, "otros": 0.0})
        self.assertEqual(E.progreso(objetivo, objetivo)[0], E.PROGRESO_OBJETIVO)
        self.assertEqual(E.progreso(subiendo, objetivo)[0], E.PROGRESO_SUBIENDO)

    def test_correlaciones(self):
        # Datos reales del registro (Módulo 1, sección 4.3, y Módulo 4, sección 3)
        lum = [14894, 6385, 6289, 5055, 4319, 3527, 2318]
        media = [14.77, 19.57, 57.09, 8.77, 19.54, 28.62, 54.77]
        pixeles = [693, 271, 90, 422, 133, 72, 22]
        area = E.area_pixel_km2(-34.37)
        self.assertAlmostEqual(693 * area, 122.7, delta=0.3)     # Belén (Voronoi: 122,7 km²)
        densidad = [n / (p * area) for n, p in zip(lum, pixeles)]
        r, p = E.correlacion(densidad, media)
        rho, p_rho = E.correlacion(densidad, media, "spearman")
        self.assertAlmostEqual(r, 0.934, places=3)
        self.assertLess(p, 0.05)
        self.assertAlmostEqual(rho, 0.929, places=3)


class PruebaNeblinaAtenua(unittest.TestCase):
    """Cambio de P11 (01/10/2026): la neblina atenúa a la mitad y cuenta como zona que atenúa."""

    def test_rotulo_y_grupo(self):
        self.assertEqual(E.rotulo("neblina", 701), "Atenuación reducida (neblina)")
        self.assertIn(E.ROTULO_NEBLINA, E.ROTULOS_ATENUANDO)
        self.assertIn(E.ROTULO_ACTIVA, E.ROTULOS_ATENUANDO)

    def test_color_verde_en_la_tabla_y_el_mapa(self):
        self.assertEqual(E.clase_luminaria("normal", 12.5, True), C.CLASE_ACTIVA)

    def test_nivel_objetivo_con_neblina(self):
        ronda = datetime(2026, 10, 2, 2, 30, tzinfo=ZONA)
        lectura = {"exito": True, "consultado_en": ronda, "visibilidad_m": 3000,
                   "nubosidad_pct": 40, "condicion_id": 701}
        fila = {"motivo": "neblina", "ronda": ronda, "calculado_en": ronda,
                "luces_encendidas": True, "lectura": lectura}
        objetivo = E.objetivo_zona(fila)
        self.assertEqual((objetivo.motivo, objetivo.atenuacion["principales"], objetivo.atenuacion["locales"]),
                         ("neblina", 12.5, 25.0))
        subiendo = Decision("normal", "neblina", "x", {"principales": 5.0, "locales": 5.0, "otros": 0.0})
        self.assertEqual(E.progreso(subiendo, objetivo),
                         (E.PROGRESO_SUBIENDO, "↑ 5/5 → 12,5/25 %",
                          "Subiendo hacia su nivel objetivo: vías principales 5 % → 12,5 %, "
                          "calles locales 5 % → 25 % (5 puntos cada 5 min)"))

    def test_leyenda_oculta_sin_atenuar_si_no_hay(self):
        from dashboard import ui
        conteo = {C.CLASE_ACTIVA: 100, C.CLASE_SEGURIDAD: 5}
        html = ui.sobre_mapa(conteo, [], None, "10rem")
        self.assertNotIn(C.LEYENDA_CLASE[C.CLASE_SIN_ATENUAR], html)
        self.assertIn(C.LEYENDA_CLASE[C.CLASE_ACTIVA], html)
        conteo[C.CLASE_SIN_ATENUAR] = 3          # vías del grupo "otros" (P9)
        self.assertIn(C.LEYENDA_CLASE[C.CLASE_SIN_ATENUAR], ui.sobre_mapa(conteo, [], None, "10rem"))

    def test_escenarios_no_cambian(self):
        esperado = {"Noche Clara": "optimo", "Noche Nublada": "intermedio", "Niebla Densa": "condicion_critica",
                    "Atardecer": "optimo", "Tormenta": "condicion_critica", "Día": "luces_apagadas"}
        for nombre, motivo in esperado.items():
            with self.subTest(nombre):
                self.assertEqual({r.decision.motivo for r in simular(nombre)}, {motivo})


class PruebaFactorEmision(unittest.TestCase):
    """P14: margen combinado 2023, pesos 0,5/0,5, copiado del archivo oficial."""

    def test_valor_y_fuente(self):
        from control import parametros as P
        self.assertAlmostEqual(P.FACTOR_EMISION_KG_CO2_POR_KWH, 0.2576, places=4)
        self.assertEqual(P.FACTOR_EMISION_FUENTE, "SE 2023 · margen combinado (0,5/0,5)")
        self.assertIn("18/05/2026", P.FACTOR_EMISION_CITA)
        self.assertIn("CC BY 4.0", P.FACTOR_EMISION_CITA)

    def test_co2_evitado(self):
        from dashboard import estado as E
        self.assertAlmostEqual(E.co2_kg(1000), 257.644, places=3)   # 1.000 kWh → 257,6 kg


if __name__ == "__main__":
    unittest.main()
