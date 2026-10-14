"""
Revisión del 12/10/2026 (puntos 34 y 35).

1. Composición de la red (punto 35): el texto del tooltip del ahorro sale del
   inventario y de los topes de control/parametros.py (nada fijo).
2. Tooltip del mapa (punto 34): el tipo de vía no se repite si coincide con el grupo.

(Las pruebas de los textos de la pestaña "Validación satelital" se sacaron el
12/10/2026, junto con la pestaña.)
"""

import unittest
from unittest import mock

from control import parametros as P
from dashboard import estado as E
from dashboard import mapa as M

CANT_REAL = {1: {"principales": 5903, "locales": 36884}}


class PruebaComposicionRed(unittest.TestCase):
    def test_inventario_real(self):
        self.assertEqual(E.composicion_red(CANT_REAL),
                         "Red modelada: 36.884 luminarias en calles locales (pueden bajar hasta 50 %) y "
                         "5.903 en vías principales (hasta 25 %). Por eso el ahorro máximo posible es 46,6 %.")

    def test_lee_los_topes(self):
        with mock.patch.object(P, "ATENUACION_MAXIMA_POR_GRUPO_PCT", {"principales": 20.0, "locales": 40.0}):
            texto = E.composicion_red({1: {"principales": 1, "locales": 1}})
        self.assertIn("hasta 40 %", texto)
        self.assertIn("hasta 20 %", texto)
        self.assertIn("ahorro máximo posible es 30,0 %", texto)

    def test_otras_vias(self):
        self.assertIn("2 en otras vías, que no se atenúan",
                      E.composicion_red({1: {"principales": 1, "locales": 1, "otros": 2}}))


class PruebaTooltipMapa(unittest.TestCase):
    def test_no_repite_el_nombre(self):
        self.assertEqual(M.texto_via("unclassified"), "Calle local")
        self.assertEqual(M.texto_via("residential"), "Calle residencial (calle local)")
        self.assertEqual(M.texto_via("tertiary"), "Calle principal (vía principal)")


if __name__ == "__main__":
    unittest.main()
