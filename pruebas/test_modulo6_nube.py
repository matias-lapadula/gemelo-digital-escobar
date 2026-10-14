"""
Módulo 6 — Relevo de ejecuciones en la nube (GitHub Actions).

En la nube, ejecutar_sistema.py corre en modo continuo con --max-horas y, al
terminar, otra ejecución lo releva. Se verifica, con un reloj simulado:
1. espera_inicial_s(): cuánto esperar para que la primera ronda empiece al
   menos 5 minutos después de la última ronda guardada (también si la guardó
   otra ejecución), y que no espera sin dato, con fecha sin zona horaria o con
   una fecha "en el futuro".
2. debe_terminar(): el proceso termina al final de la primera ronda en que la
   siguiente ya pasaría el límite de horas, nunca en medio de una ronda.
3. Ciclo completo con --max-horas 1: termina solo, con rondas cada 300 s.
4. Ciclo completo con una ronda guardada hace 2 minutos: la primera ronda
   espera 3 minutos, así entre las dos ejecuciones pasan 5 minutos.
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import ejecutar_sistema as ES
from pruebas.test_ciclo_suspension import RelojSimulado

AHORA = datetime(2026, 10, 14, 15, 0, tzinfo=timezone.utc)


class PruebaEsperaInicial(unittest.TestCase):
    def test_ronda_de_hace_dos_minutos(self):
        self.assertAlmostEqual(ES.espera_inicial_s(AHORA - timedelta(minutes=2), AHORA), 180)

    def test_ya_pasaron_cinco_minutos(self):
        self.assertEqual(ES.espera_inicial_s(AHORA - timedelta(minutes=5), AHORA), 0)
        self.assertEqual(ES.espera_inicial_s(AHORA - timedelta(minutes=40), AHORA), 0)

    def test_sin_dato_o_sin_zona_horaria(self):
        self.assertEqual(ES.espera_inicial_s(None, AHORA), 0)
        self.assertEqual(ES.espera_inicial_s(datetime(2026, 10, 14, 14, 58), AHORA), 0)

    def test_ronda_en_el_futuro_no_frena_el_sistema(self):
        self.assertEqual(ES.espera_inicial_s(AHORA + timedelta(hours=1), AHORA), 0)

    def test_otra_zona_horaria(self):
        # Supabase devuelve UTC; la resta es correcta en cualquier zona horaria
        argentina = timezone(timedelta(hours=-3))
        ultima = (AHORA - timedelta(minutes=4)).astimezone(argentina)
        self.assertAlmostEqual(ES.espera_inicial_s(ultima, AHORA), 60)


class PruebaLimiteDeHoras(unittest.TestCase):
    def test_sin_limite_no_termina(self):
        self.assertFalse(ES.debe_terminar(0, 10 * 3600, None))

    def test_borde(self):
        # Límite 1 h: la ronda que empieza a los 55 min deja la próxima justo en
        # el límite (sigue); la que empieza a los 60 min la dejaría después (termina).
        self.assertFalse(ES.debe_terminar(0, 3300, 1))
        self.assertTrue(ES.debe_terminar(0, 3600, 1))


def correr(reloj, argumentos, ultima_ronda=None, tope=500):
    """Corre main() con reloj simulado; devuelve los inicios de cada ronda."""
    inicios = []

    def ronda(*_a, **_k):
        inicios.append(reloj.ahora)
        if len(inicios) >= tope:                 # resguardo: nunca debería llegar
            raise KeyboardInterrupt

    parches = [mock.patch.object(ES, "time", reloj),
               mock.patch.object(sys, "argv", ["x", *argumentos]),
               mock.patch("builtins.print"),
               mock.patch.object(ES, "obtener_api_key", return_value="k"),
               mock.patch.object(ES, "crear_cliente", return_value=object()),
               mock.patch.object(ES, "preparar", return_value=([], {})),
               mock.patch.object(ES, "ultima_ronda_guardada", return_value=ultima_ronda),
               mock.patch.object(ES, "ronda_completa", side_effect=ronda)]
    for p in parches:
        p.start()
    try:
        ES.main()
    finally:
        for p in reversed(parches):
            p.stop()
    return inicios


class PruebaCicloEnLaNube(unittest.TestCase):
    def test_termina_solo_con_max_horas(self):
        reloj = RelojSimulado()
        inicio = reloj.ahora
        inicios = correr(reloj, ["--max-horas", "1"])
        separaciones = [b - a for a, b in zip(inicios, inicios[1:])]
        self.assertTrue(all(abs(s - 300) < 1e-6 for s in separaciones))
        self.assertEqual(len(inicios), 13)                      # 0, 5, ..., 60 min
        self.assertLessEqual(inicios[-1] - inicio, 3600)
        self.assertLess(len(inicios), 500)                      # terminó solo

    def test_espera_inicial_en_el_relevo(self):
        reloj = RelojSimulado()
        inicio = reloj.ahora
        ultima = datetime.now(timezone.utc) - timedelta(minutes=2)
        inicios = correr(reloj, ["--max-horas", "0.5"], ultima_ronda=ultima)
        self.assertAlmostEqual(inicios[0] - inicio, 180, delta=2)


if __name__ == "__main__":
    unittest.main()
