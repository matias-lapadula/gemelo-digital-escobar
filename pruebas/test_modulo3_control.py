"""
Módulo 3 — Lógica de control.

Reproduce las pruebas simuladas del registro (Módulo 3, sección 5):
1. Tabla de casos: modo, motivo y atenuación de principales y locales.
2. Franjas horarias (P10): corte a las 00:00.
3. Transición gradual (P12): rondas cada 5 min desde las 23:30, niebla a las
   00:15 y recuperación desde 0 %.
"""

import unittest
from datetime import datetime, timedelta

from control import logica as L
from control.horario import ZONA

NOCHE = datetime(2026, 9, 28, 2, 30, tzinfo=ZONA)       # después del corte de las 00:00
TEMPRANO = datetime(2026, 9, 27, 21, 30, tzinfo=ZONA)   # antes del corte


def lectura(ahora, vis=10000, nub=30, cod=800, exito=True, edad_min=0, **quitar):
    lec = {"exito": exito, "consultado_en": ahora - timedelta(minutes=edad_min),
           "visibilidad_m": vis, "nubosidad_pct": nub, "condicion_id": cod}
    for clave in quitar:
        lec[clave] = None
    return lec


def nivel(lec, ahora, encendidas=True, error_bd=False):
    """Repite decidir() con su resultado anterior hasta que no cambie (nivel de la tabla)."""
    d = L.decidir(lec, encendidas, ahora, None, error_bd)
    for _ in range(50):
        sig = L.decidir(lec, encendidas, ahora,
                        {"principales": d.atenuacion["principales"], "locales": d.atenuacion["locales"]},
                        error_bd)
        if sig.atenuacion == d.atenuacion:
            break
        d = sig
    return d


class PruebaTablaDeCasos(unittest.TestCase):
    CASOS = [
        # (descripción, ahora, lectura, modo, motivo, principales, locales)
        ("óptimo 21:30", TEMPRANO, lectura(TEMPRANO), "normal", "optimo", 12.5, 25),
        ("óptimo 02:30", NOCHE, lectura(NOCHE), "normal", "optimo", 25, 50),
        ("vis 7.000, nub 30", NOCHE, lectura(NOCHE, vis=7000), "normal", "optimo", 25, 50),
        # Regla de P11 desde el 01/10/2026: intermedio solo con 100 % de nubes y
        # neblina (1.000 a 4.999 m) a la mitad del máximo, con cualquier nubosidad.
        ("vis 7.000, nub 90", NOCHE, lectura(NOCHE, vis=7000, nub=90), "normal", "optimo", 25, 50),
        ("vis 7.000, nub 100", NOCHE, lectura(NOCHE, vis=7000, nub=100), "normal", "intermedio", 12.5, 25),
        ("vis 5.000 exactos", NOCHE, lectura(NOCHE, vis=5000), "normal", "optimo", 25, 50),
        ("vis 4.999", NOCHE, lectura(NOCHE, vis=4999), "normal", "neblina", 12.5, 25),
        ("nub 87,5 (límite anterior)", NOCHE, lectura(NOCHE, nub=87.5), "normal", "optimo", 25, 50),
        ("nub 87", NOCHE, lectura(NOCHE, nub=87), "normal", "optimo", 25, 50),
        ("nub 99, vis 10.000", NOCHE, lectura(NOCHE, nub=99), "normal", "optimo", 25, 50),
        ("nub 100, vis 10.000", NOCHE, lectura(NOCHE, nub=100), "normal", "intermedio", 12.5, 25),
        ("intermedio 21:30", TEMPRANO, lectura(TEMPRANO, nub=100), "normal", "intermedio", 6.25, 12.5),
        ("neblina 3.000 sin código", NOCHE, lectura(NOCHE, vis=3000, cod=800), "normal", "neblina", 12.5, 25),
        ("neblina 3.000 a las 21:30", TEMPRANO, lectura(TEMPRANO, vis=3000), "normal", "neblina", 6.25, 12.5),
        ("neblina 3.000 con 100 % de nubes", NOCHE, lectura(NOCHE, vis=3000, nub=100), "normal", "neblina", 12.5, 25),
        ("701 con 3.000", NOCHE, lectura(NOCHE, vis=3000, cod=701), "normal", "neblina", 12.5, 25),
        ("721 con 3.000", NOCHE, lectura(NOCHE, vis=3000, cod=721), "normal", "neblina", 12.5, 25),
        ("721 con 7.000", NOCHE, lectura(NOCHE, vis=7000, cod=721), "normal", "optimo", 25, 50),
        ("vis 1.000 exactos", NOCHE, lectura(NOCHE, vis=1000), "normal", "neblina", 12.5, 25),
        ("vis 999", NOCHE, lectura(NOCHE, vis=999), "seguridad", "visibilidad_baja", 0, 0),
        ("701 con 800", NOCHE, lectura(NOCHE, vis=800, cod=701), "seguridad", "visibilidad_baja", 0, 0),
        ("vis 800 sin código crítico", NOCHE, lectura(NOCHE, vis=800), "seguridad", "visibilidad_baja", 0, 0),
        ("niebla 741 con 300", NOCHE, lectura(NOCHE, vis=300, cod=741), "seguridad", "condicion_critica", 0, 0),
        ("niebla 741 con 3.000", NOCHE, lectura(NOCHE, vis=3000, cod=741), "seguridad", "condicion_critica", 0, 0),
        ("tormenta 211", NOCHE, lectura(NOCHE, cod=211), "seguridad", "condicion_critica", 0, 0),
        ("lluvia intensa 502", NOCHE, lectura(NOCHE, cod=502), "seguridad", "condicion_critica", 0, 0),
        ("lluvia moderada 501", NOCHE, lectura(NOCHE, cod=501), "normal", "optimo", 25, 50),
        ("lectura de 16 min", NOCHE, lectura(NOCHE, edad_min=16), "seguridad", "lectura_vencida", 0, 0),
        ("lectura de 15 min", NOCHE, lectura(NOCHE, edad_min=15), "normal", "optimo", 25, 50),
        ("lectura fallida", NOCHE, lectura(NOCHE, exito=False), "seguridad", "lectura_fallida", 0, 0),
        ("sin lectura", NOCHE, None, "seguridad", "sin_lectura", 0, 0),
        ("falta visibilidad", NOCHE, lectura(NOCHE, visibilidad_m=1), "seguridad", "visibilidad_sin_dato", 0, 0),
        ("falta nubosidad", NOCHE, lectura(NOCHE, nubosidad_pct=1), "seguridad", "nubosidad_sin_dato", 0, 0),
        ("falta código", NOCHE, lectura(NOCHE, condicion_id=1), "seguridad", "condicion_sin_dato", 0, 0),
    ]

    def test_casos(self):
        for desc, ahora, lec, modo, motivo, princ, loc in self.CASOS:
            with self.subTest(desc):
                d = nivel(lec, ahora)
                self.assertEqual((d.modo, d.motivo), (modo, motivo))
                self.assertAlmostEqual(d.atenuacion["principales"], princ)
                self.assertAlmostEqual(d.atenuacion["locales"], loc)

    def test_de_dia_luces_apagadas(self):
        d = L.decidir(lectura(NOCHE), False, NOCHE)
        self.assertEqual((d.modo, d.motivo), ("apagadas", "luces_apagadas"))
        self.assertEqual(L.potencias_kw(d, {"locales": 10}), (0.0, 0.0))

    def test_error_base_datos(self):
        d = L.decidir(None, True, NOCHE, None, error_base_datos=True)
        self.assertEqual((d.modo, d.motivo), ("seguridad", "error_base_datos"))
        # De día, con la consulta fallida, no se atenúa: luces apagadas
        self.assertEqual(L.decidir(None, False, NOCHE, None, True).motivo, "luces_apagadas")

    def test_tipo_de_via_desconocido_recibe_0(self):
        d = nivel(lectura(NOCHE), NOCHE)
        self.assertEqual(d.atenuacion["otros"], 0.0)
        self.assertEqual(L.grupo_de("pista_rara"), "otros")


class PruebaFranjas(unittest.TestCase):
    def test_corte_a_las_00(self):
        base = datetime(2026, 9, 27, tzinfo=ZONA)
        casos = [(18, 30, L.FRANJA_PRIMERA), (23, 59, L.FRANJA_PRIMERA),
                 (24, 0, L.FRANJA_SEGUNDA), (30, 0, L.FRANJA_SEGUNDA)]
        for horas, minutos, esperada in casos:
            momento = base + timedelta(hours=horas, minutes=minutos)
            with self.subTest(momento=momento):
                self.assertEqual(L.franja_horaria(momento), esperada)


class PruebaTransicion(unittest.TestCase):
    """Rondas cada 5 min desde las 23:30 con clima óptimo; niebla (741) a las 00:15."""

    def test_transicion_gradual(self):
        ahora = datetime(2026, 9, 27, 23, 30, tzinfo=ZONA)
        anterior = None
        historia = []
        for _ in range(14):
            niebla = ahora.strftime("%H:%M") == "00:15"
            lec = lectura(ahora, vis=300 if niebla else 10000, cod=741 if niebla else 800)
            d = L.decidir(lec, True, ahora, anterior)
            historia.append((ahora.strftime("%H:%M"), d.atenuacion["principales"], d.atenuacion["locales"]))
            anterior = {"principales": d.atenuacion["principales"], "locales": d.atenuacion["locales"]}
            ahora += timedelta(minutes=5)
        h = {hora: (p, l) for hora, p, l in historia}
        # Antes de medianoche sube de a 5 hasta el máximo de la franja (12,5 / 25)
        self.assertEqual(h["23:30"], (5.0, 5.0))
        self.assertEqual(h["23:35"], (10.0, 10.0))
        self.assertEqual(h["23:40"], (12.5, 15.0))
        self.assertEqual(h["23:55"], (12.5, 25.0))
        # Desde las 00:00 sigue subiendo de a 5
        self.assertEqual(h["00:00"], (17.5, 30.0))
        self.assertEqual(h["00:10"], (25.0, 40.0))
        # Niebla: 0 % en la misma ronda; después vuelve a subir desde 0
        self.assertEqual(h["00:15"], (0.0, 0.0))
        self.assertEqual(h["00:20"], (5.0, 5.0))
        # Nunca sube más de 5 puntos entre rondas
        for (_, p0, l0), (_, p1, l1) in zip(historia, historia[1:]):
            self.assertLessEqual(p1 - p0, 5.0 + 1e-9)
            self.assertLessEqual(l1 - l0, 5.0 + 1e-9)


if __name__ == "__main__":
    unittest.main()
