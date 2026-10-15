"""
Tooltip de la curva de consumo nocturno: motivo de cada ronda (15/10/2026).

Solo visualización. Se verifica:
1. Un solo motivo en todas las zonas: "Motivo: cielo totalmente cubierto en
   las 7 zonas"; en parte de las zonas: "en 5 zonas".
2. Mezcla: "Motivo: clima favorable en 5 zonas, neblina en 2 zonas" (de más
   a menos zonas; si empatan, alfabético); singular "en 1 zona".
3. Más de dos motivos: uno por línea, para que el tooltip no se salga.
4. Cuentan solo las zonas con luces encendidas y una fila por zona (la última
   si hay duplicados): los conteos suman las "zonas" de la curva.
5. Los números de la curva (potencias, zonas y huecos) no cambian.
6. El tooltip de la figura incluye la línea del motivo.
"""

import re
import unittest
from datetime import datetime, timedelta

import pandas as pd

from control.horario import ZONA
from dashboard import estado as E
from dashboard import graficos as G

INICIO = datetime(2026, 10, 14, 22, 0, tzinfo=ZONA)


def filas_ronda(ronda: datetime, motivos: list[str], luces: list[bool] | None = None) -> list[dict]:
    luces = luces or [True] * len(motivos)
    return [{"zona_id": i + 1, "ronda": ronda, "calculado_en": ronda + timedelta(seconds=i + 1),
             "luces_encendidas": luz, "motivo": m, "potencia_nominal_kw": 100.0 * (i + 1),
             "potencia_estimada_kw": 80.0 * (i + 1)} for i, (m, luz) in enumerate(zip(motivos, luces))]


def tabla(filas: list[dict]) -> pd.DataFrame:
    return E.asignar_rondas(pd.DataFrame(filas))


class PruebaTextoDelMotivo(unittest.TestCase):
    def texto(self, motivos, total=7, luces=None):
        return E.motivos_de_la_ronda(tabla(filas_ronda(INICIO, motivos, luces)).query("luces_encendidas"), total)

    def test_un_motivo_en_todas_las_zonas(self):
        self.assertEqual(self.texto(["intermedio"] * 7), "Motivo: cielo totalmente cubierto en las 7 zonas")

    def test_un_motivo_en_parte_de_las_zonas(self):
        self.assertEqual(self.texto(["optimo"] * 5), "Motivo: clima favorable en 5 zonas")

    def test_mezcla_ordenada(self):
        self.assertEqual(self.texto(["neblina", "optimo", "optimo", "neblina", "optimo", "optimo", "optimo"]),
                         "Motivo: clima favorable en 5 zonas, neblina en 2 zonas")

    def test_singular_y_empate_alfabetico(self):
        self.assertEqual(self.texto(["optimo", "neblina"]), "Motivo: clima favorable en 1 zona, neblina en 1 zona")

    def test_mas_de_dos_motivos_uno_por_linea(self):
        texto = self.texto(["optimo"] * 4 + ["neblina", "visibilidad_baja", "lectura_fallida"])
        self.assertEqual(texto, "Motivo:<br>· clima favorable en 4 zonas<br>· falló la consulta del clima en 1 zona"
                                "<br>· neblina en 1 zona<br>· visibilidad menor a 1.000 m en 1 zona")

    def test_condicion_peligrosa_sin_fenomeno(self):
        self.assertEqual(self.texto(["condicion_critica"] * 2),
                         "Motivo: condición climática peligrosa en 2 zonas")

    def test_sin_codigos_internos(self):
        texto = self.texto(["optimo", "intermedio", "neblina", "condicion_critica", "sin_lectura"])
        self.assertIsNone(re.search(r"optimo|intermedio|condicion_critica|sin_lectura|_", texto))


class PruebaCurva(unittest.TestCase):
    def base(self):
        filas = []
        for k in range(4):
            filas += filas_ronda(INICIO + timedelta(minutes=5 * k),
                                 ["optimo"] * 5 + ["neblina", "luces_apagadas"], [True] * 6 + [False])
        # Fila duplicada de la zona 6 en la última ronda: cuenta la última (pasa a "optimo")
        dup = dict(filas[-2], calculado_en=filas[-2]["calculado_en"] + timedelta(seconds=30), motivo="optimo")
        filas.append(dup)
        # Hueco de 30 minutos y una ronda más
        filas += filas_ronda(INICIO + timedelta(minutes=50), ["intermedio"] * 7)
        return tabla(filas)

    def test_conteos_suman_las_zonas_de_la_curva(self):
        curva = E.curva_por_ronda(self.base(), 7)
        for fila in curva.dropna(subset=["zonas"]).to_dict("records"):
            suma = sum(int(n) for n in re.findall(r"en (?:las )?(\d+) zonas?", fila["motivo"]))
            self.assertEqual(suma, fila["zonas"], fila["motivo"])
        self.assertEqual(curva["motivo"].iloc[0], "Motivo: clima favorable en 5 zonas, neblina en 1 zona")
        self.assertEqual(curva.dropna(subset=["zonas"])["motivo"].iloc[3], "Motivo: clima favorable en 6 zonas")
        self.assertEqual(curva["motivo"].iloc[-1], "Motivo: cielo totalmente cubierto en las 7 zonas")

    def test_los_numeros_no_cambian(self):
        df = self.base()
        curva = E.curva_por_ronda(df, 7)
        sin_motivo = E.curva_por_ronda(df.drop(columns=["motivo"]), 7)
        pd.testing.assert_frame_equal(curva.drop(columns=["motivo"]), sin_motivo.drop(columns=["motivo"]))
        self.assertEqual(int(curva["estimada_kw"].isna().sum()), 1)            # el hueco sigue
        self.assertTrue(pd.isna(curva.loc[curva["estimada_kw"].isna(), "motivo"].iloc[0]))

    def test_tooltip_de_la_figura(self):
        fig = G.figura_curva(E.curva_por_ronda(self.base(), 7))
        gemelo = next(t for t in fig.data if t.name == "Gemelo digital")
        self.assertIn("%{customdata[3]}", gemelo.hovertemplate)
        lineas = [c[3] for c in gemelo.customdata]
        self.assertEqual(lineas[0], "<br>Motivo: clima favorable en 5 zonas, neblina en 1 zona")
        self.assertIn("", lineas)                                              # el hueco, sin motivo

    def test_curva_vacia(self):
        vacia = E.curva_por_ronda(tabla(filas_ronda(INICIO, ["luces_apagadas"] * 7, [False] * 7)), 7)
        self.assertTrue(vacia.empty)
        self.assertIn("motivo", vacia.columns)


if __name__ == "__main__":
    unittest.main()
