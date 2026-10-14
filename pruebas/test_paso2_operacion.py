"""
Revisión de la pantalla "Operación" (paso 2, 01/10/2026).

1. Cobertura de la noche con tolerancia de una ronda (punto 19): una noche en
   curso con una ronda "adelantada" da 100 % sin aviso; con rondas de más, aviso.
   Tiempos por zona y "(en curso)" (punto 13).
2. Potencia mínima de la red (punto 9): 53,4 % con el inventario real.
3. Noche por defecto (punto 11): avanza sola si no se tocó; se respeta si se eligió.
4. Textos de la franja en palabras (punto 24), antes y después del corte.
5. Textos cortos de la tabla (punto 15) y nombres en castellano (regla del autor).
6. La caché de la noche en curso se renueva con cada ronda nueva (punto 12).
"""

import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import pandas as pd

from control import parametros as P
from control.horario import ZONA, salida_y_puesta
from control.logica import Decision
from dashboard import config as C
from dashboard import datos as D
from dashboard import estado as E

ZONAS = [{"id": 1, "nombre": "Belén", "latitud": -34.345, "longitud": -58.795},
         {"id": 2, "nombre": "Garín", "latitud": -34.425, "longitud": -58.739}]
FECHA = date(2026, 9, 28)


def filas_noche(rondas: int, desde: datetime) -> pd.DataFrame:
    """Una fila por zona y ronda, con luces encendidas, cada 5 min desde 'desde'."""
    filas = []
    for k in range(rondas):
        ronda = pd.Timestamp(desde + timedelta(minutes=5 * k))
        for z in ZONAS:
            filas.append({"zona_id": z["id"], "ronda": ronda, "calculado_en": ronda + pd.Timedelta(seconds=z["id"]),
                          "luces_encendidas": True, "potencia_nominal_kw": 100.0, "potencia_estimada_kw": 80.0})
    return pd.DataFrame(filas)


class PruebaCobertura(unittest.TestCase):
    def setUp(self):
        # La primera puesta del sol de las dos zonas
        self.puesta = min(salida_y_puesta(z["latitud"], z["longitud"],
                                          datetime.combine(FECHA, datetime.min.time(), tzinfo=ZONA))[1]
                          for z in ZONAS)
        self.inicio = self.puesta.replace(second=0, microsecond=0) + timedelta(minutes=1)

    def test_ronda_adelantada_no_es_alarma(self):
        # 7 rondas (35 min registrados) con ~31-35 min de noche transcurrida
        ahora = self.inicio + timedelta(minutes=31)
        cob = E.cobertura_noche(filas_noche(7, self.inicio), ZONAS, FECHA, ahora)
        self.assertFalse(cob.exceso)
        self.assertEqual(cob.pct, 100.0)
        self.assertEqual(cob.registrado_h, cob.esperado_h)     # no "3 h 10 min de 3 h 07 min"
        self.assertTrue(cob.en_curso)
        self.assertNotIn("⚠", E.texto_registrado(cob))
        self.assertIn("(en curso)", E.texto_registrado(cob))

    def test_rondas_de_mas_dan_aviso(self):
        ahora = self.inicio + timedelta(minutes=31)
        cob = E.cobertura_noche(filas_noche(9, self.inicio), ZONAS, FECHA, ahora)
        self.assertTrue(cob.exceso)
        self.assertGreater(cob.pct, 100)
        self.assertIn(E.TEXTO_EXCESO, E.texto_registrado(cob))

    def test_tiempo_por_zona_y_noche_terminada(self):
        ahora = datetime.combine(FECHA + timedelta(days=2), datetime.min.time(), tzinfo=ZONA)
        cob = E.cobertura_noche(filas_noche(12, self.inicio), ZONAS, FECHA, ahora)
        self.assertAlmostEqual(cob.registrado_h, 1.0)          # 12 rondas × 5 min, por zona
        self.assertGreater(cob.esperado_h, 9)                  # una noche entera, por zona
        self.assertFalse(cob.en_curso)
        self.assertNotIn("en curso", E.texto_registrado(cob))
        self.assertEqual(E.duracion(1.0), "1 h 00 min")
        self.assertEqual(E.duracion(0.5), "30 min")


class PruebaPotenciaMinima(unittest.TestCase):
    def test_inventario_real(self):
        cantidades = {1: {"principales": 5903, "locales": 36884}}
        self.assertAlmostEqual(E.potencia_minima_red_pct(cantidades), 53.449, places=2)

    def test_lee_los_topes_de_parametros(self):
        with mock.patch.object(P, "ATENUACION_MAXIMA_POR_GRUPO_PCT", {"principales": 50.0, "locales": 50.0}):
            self.assertAlmostEqual(E.potencia_minima_red_pct({1: {"principales": 1, "locales": 1}}), 50.0)
        self.assertAlmostEqual(E.potencia_minima_red_pct({1: {"otros": 10}}), 100.0)


class PruebaNochePorDefecto(unittest.TestCase):
    def test_avanza_sola_si_no_se_toco(self):
        self.assertEqual(E.noche_a_mostrar(date(2026, 9, 30), date(2026, 9, 30), date(2026, 10, 1)),
                         date(2026, 10, 1))
        self.assertEqual(E.noche_a_mostrar(None, None, date(2026, 10, 1)), date(2026, 10, 1))

    def test_respeta_la_fecha_elegida(self):
        self.assertEqual(E.noche_a_mostrar(date(2026, 9, 27), date(2026, 9, 30), date(2026, 10, 1)),
                         date(2026, 9, 27))


class PruebaTextosFranja(unittest.TestCase):
    def test_antes_y_despues_del_corte(self):
        self.assertEqual(E.texto_atenuacion({"optimo": 7}, True, 0, 7, 7),
                         "Condiciones favorables · hasta la mitad del máximo antes de las 00:00 · "
                         "7 de 7 zonas subiendo hacia su nivel objetivo (5 puntos cada 5 min)")
        self.assertEqual(E.texto_atenuacion({"optimo": 7}, False, 7, 0, 7),
                         "Condiciones favorables · atenuación máxima permitida por tipo de calle · "
                         "todas las zonas en su nivel objetivo")
        self.assertTrue(E.texto_atenuacion({"intermedio": 7}, True, 7, 0, 7).startswith(
            "Cielo totalmente cubierto · un cuarto del máximo antes de las 00:00"))
        self.assertTrue(E.texto_atenuacion({"intermedio": 7}, False, 7, 0, 7).startswith(
            "Cielo totalmente cubierto · la mitad del máximo por tipo de calle"))
        self.assertTrue(E.texto_atenuacion({"neblina": 7}, True, 7, 0, 7).startswith(
            "Neblina (visibilidad 1.000–5.000 m) · un cuarto del máximo antes de las 00:00"))
        mezcla = E.texto_atenuacion({"optimo": 5, "intermedio": 1, "neblina": 1}, False, 4, 3, 7)
        self.assertIn("Atenuando 7 de 7 zonas: 5 con clima favorable", mezcla)
        self.assertIn("4 de 7 en nivel objetivo, 3 subiendo", mezcla)

    def test_sin_referencias_a_parametros(self):
        for motivos in ({"optimo": 7}, {"intermedio": 7}, {"neblina": 7}, {"optimo": 3, "neblina": 4}):
            for primera in (True, False):
                texto = E.texto_atenuacion(motivos, primera, 3, 4, 7)
                self.assertNotRegex(texto, r"\bP\d+\b")
        self.assertIn("P10", E.referencias_atenuacion())     # quedan en el tooltip

    def test_hora_de_corte_desde_parametros(self):
        from datetime import time
        with mock.patch.object(P, "HORA_CORTE_FRANJA", time(23, 0)):
            self.assertIn("antes de las 23:00", E.texto_atenuacion({"optimo": 7}, True, 7, 0, 7))


class PruebaNombres(unittest.TestCase):
    def test_rotulos_cortos(self):
        self.assertEqual(E.rotulo_corto(E.ROTULO_ACTIVA), "Atenuando")
        self.assertEqual(E.rotulo_corto(E.ROTULO_NIEBLA), "Seg. niebla")

    def test_nivel_corto_un_grupo(self):
        actual = Decision("normal", "optimo", "x", {"principales": 12.5, "locales": 10.0, "otros": 0.0})
        objetivo = Decision("normal", "optimo", "x", {"principales": 12.5, "locales": 12.5, "otros": 0.0})
        self.assertEqual(E.progreso(actual, objetivo)[1], "↑ locales 10 → 12,5 %")

    def test_motivos_condiciones_y_vias(self):
        self.assertEqual(E.nombre_motivo("intermedio"), "Cielo totalmente cubierto")
        self.assertEqual(E.nombre_motivo("lectura_vencida"), "Lectura de clima vencida")
        self.assertEqual(E.nombre_motivo("visibilidad_baja"), "Visibilidad menor a 1.000 m")
        self.assertEqual(E.nombre_motivo("condicion_critica", 211), "Condición climática peligrosa: tormenta")
        self.assertEqual(E.nombre_condicion(804), "Muy nublado (85–100 %)")
        self.assertEqual(E.nombre_condicion(804, corto=True), "Muy nublado")
        self.assertEqual(E.nombre_condicion(999, "algo raro"), "Algo raro")      # fuera de la tabla: la API
        self.assertEqual(E.nombre_via("tertiary"), "Calle principal")
        self.assertEqual(E.nombre_via("unclassified"), "Calle local")
        self.assertEqual(E.nombre_via("pista"), C.NOMBRE_TIPO_VIA_OTRO)

    def test_todos_los_motivos_y_estados_tienen_nombre(self):
        from control import logica as L
        for nombre in dir(L):
            if nombre.startswith("MOTIVO_"):
                self.assertIn(getattr(L, nombre), C.NOMBRE_MOTIVO)
        for via in set().union(*P.GRUPOS_TIPO_VIA.values()):
            self.assertIn(via, C.NOMBRE_TIPO_VIA)
        for codigo in C.CONDICIONES_SIMULADOR.values():
            self.assertIn(codigo, C.NOMBRE_CONDICION)
        self.assertFalse(any(ch.isdigit() for n in C.CONDICIONES_SIMULADOR
                             for ch in n.replace("85–100", "")))   # selector sin códigos


class PruebaBarraPotencia(unittest.TestCase):
    def test_extremos_rotulados(self):
        from dashboard import ui
        html = ui.barra_potencia(81.1, 53.4)
        self.assertIn("máx. ahorro 53,4 %", html)
        self.assertIn("sin ahorro 100 %", html)


class PruebaCacheNoche(unittest.TestCase):
    def test_ronda_nueva_renueva_la_cache(self):
        D._decisiones_noche_en_curso.clear()
        hoy = datetime.now(ZONA).date()
        desde, hasta = E.rango_noche(hoy)            # termina mañana al mediodía: en curso
        with mock.patch.object(D, "_leer_decisiones", return_value=pd.DataFrame()) as leer:
            D.decisiones_entre(desde, hasta, "21:00")
            D.decisiones_entre(desde, hasta, "21:00")
            self.assertEqual(leer.call_count, 1)     # misma ronda: usa la caché
            D.decisiones_entre(desde, hasta, "21:05")
            self.assertEqual(leer.call_count, 2)     # ronda nueva: vuelve a leer


if __name__ == "__main__":
    unittest.main()
