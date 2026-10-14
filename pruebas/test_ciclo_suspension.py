"""
Ciclo continuo con reloj simulado (Módulo 2, "rondas duplicadas después de
suspender la computadora", y E2 de la auditoría).

Se reemplaza el reloj por uno simulado y se verifica, en ejecutar_sistema.py y
en ejecutar_clima.py:
1. Funcionamiento normal: rondas separadas por 300 s.
2. Suspensión de una hora durante la espera: una sola ronda al despertar, sin
   rondas de recuperación, y nunca menos de 300 s entre dos rondas.
3. Una ronda que tarda más de 5 minutos: la siguiente empieza enseguida, pero
   nunca menos de 300 s después del inicio de la anterior.
4. Un error inesperado dentro de una ronda no detiene el proceso (E2).
"""

import sys
import unittest
from unittest import mock

import ejecutar_clima as EC
import ejecutar_sistema as ES


class RelojSimulado:
    """Reemplaza al módulo time: time() y sleep() sobre un reloj ficticio."""

    def __init__(self, suspender_en_espera: int | None = None, pausa_s: float = 3600):
        self.ahora = 1_000_000.0
        self.esperas = 0
        self.suspender_en_espera = suspender_en_espera
        self.pausa_s = pausa_s

    def time(self):
        return self.ahora

    def sleep(self, segundos):
        self.esperas += 1
        self.ahora += segundos
        if self.esperas == self.suspender_en_espera:
            self.ahora += self.pausa_s      # la compu estuvo suspendida


def correr_ciclo(modulo, reloj, rondas=6, duracion_ronda=None, error_en_ronda=None):
    """Corre el main() del módulo hasta completar 'rondas'; devuelve los inicios."""
    inicios = []

    def ronda(*_args, **_kwargs):
        inicios.append(reloj.ahora)
        if len(inicios) == error_en_ronda:
            raise RuntimeError("error de red simulado")
        if duracion_ronda:
            reloj.ahora += duracion_ronda(len(inicios))
        if len(inicios) >= rondas:
            raise KeyboardInterrupt      # así termina el ciclo, como con Ctrl+C

    parches = [mock.patch.object(modulo, "time", reloj), mock.patch.object(sys, "argv", ["x"]),
               mock.patch("builtins.print"), mock.patch("traceback.print_exc"),
               mock.patch.object(modulo, "obtener_api_key", return_value="k"),
               mock.patch.object(modulo, "crear_cliente", return_value=object())]
    if modulo is ES:
        parches += [mock.patch.object(ES, "preparar", return_value=([], {})),
                    mock.patch.object(ES, "ronda_completa", side_effect=ronda)]
    else:
        parches += [mock.patch.object(EC, "obtener_zonas", return_value=[]),
                    mock.patch.object(EC, "ejecutar_ronda", side_effect=ronda)]
    for p in parches:
        p.start()
    try:
        modulo.main()
    finally:
        for p in reversed(parches):
            p.stop()
    return inicios


class PruebaCiclo(unittest.TestCase):
    def separaciones(self, inicios):
        return [b - a for a, b in zip(inicios, inicios[1:])]

    def test_normal(self):
        for modulo in (ES, EC):
            with self.subTest(modulo=modulo.__name__):
                inicios = correr_ciclo(modulo, RelojSimulado())
                self.assertTrue(all(abs(s - 300) < 1e-6 for s in self.separaciones(inicios)))

    def test_suspension_de_una_hora(self):
        for modulo in (ES, EC):
            with self.subTest(modulo=modulo.__name__):
                inicios = correr_ciclo(modulo, RelojSimulado(suspender_en_espera=15))
                sep = self.separaciones(inicios)
                self.assertGreaterEqual(min(sep), 300 - 1e-6)
                # Una sola ronda al despertar: una única separación larga
                self.assertEqual(sum(1 for s in sep if s > 300 + 60), 1)

    def test_ronda_que_tarda_mas_de_5_minutos(self):
        for modulo in (ES, EC):
            with self.subTest(modulo=modulo.__name__):
                inicios = correr_ciclo(modulo, RelojSimulado(),
                                       duracion_ronda=lambda n: 420 if n == 2 else 5)
                self.assertGreaterEqual(min(self.separaciones(inicios)), 300 - 1e-6)

    def test_error_en_una_ronda_no_detiene_el_proceso(self):
        for modulo in (ES, EC):
            with self.subTest(modulo=modulo.__name__):
                inicios = correr_ciclo(modulo, RelojSimulado(), rondas=5, error_en_ronda=2)
                self.assertEqual(len(inicios), 5)      # siguió después del error


if __name__ == "__main__":
    unittest.main()
