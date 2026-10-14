"""
Zona horaria de las fechas leídas de Supabase.

Supabase devuelve las fechas en UTC ("2026-09-29T00:03:04+00:00"), pero el
control decide con la hora de Argentina (21:03 del 28/09). La franja horaria
(P10) y el horario astronómico leen la hora del reloj, así que una fecha en
UTC sin convertir cae en la franja equivocada entre las 21:00 y las 24:00
(00:00 a 03:00 UTC). Error encontrado el 29/09/2026 con los datos reales:
la prueba de reproducibilidad daba 182 diferencias en ese horario.

Qué se prueba:
1. La prueba de reproducibilidad, con una base cuyas fechas están en UTC y
   rondas de 20:50 a 00:10 hora argentina, coincide en todas las filas.
2. Una ronda de las 21:03 (00:03 UTC) se recalcula en la franja
   atardecer_a_corte con 6,25 / 12,5 % (el ejemplo real del autor).
3. Una fecha sin zona horaria no se adivina: la fila queda "no reconstruida".
4. Dashboard: rondas, curva nocturna, columna "Nivel" (objetivo_zona) y
   "Respuesta crítica" usan la hora argentina aunque reciban UTC.
"""

import unittest
from datetime import datetime, timedelta, timezone

import pandas as pd

import verificar_simulador as V
from control.horario import ZONA, luces_encendidas
from control.logica import FRANJA_PRIMERA, decidir, potencias_kw
from dashboard import datos as D
from dashboard import estado as E
from pruebas.test_reproducibilidad import CANTIDADES, ZONAS, correr

UTC = timezone.utc
RONDA_UTC = "2026-09-29T00:03:04+00:00"          # 21:03:04 del 28/09 en Argentina


def utc(momento: datetime) -> str:
    """Texto como lo devuelve Supabase: en UTC, con +00:00."""
    return momento.astimezone(UTC).isoformat()


def armar_base_utc(inicio: datetime, rondas: int):
    """Rondas generadas con el control (hora local) y guardadas en UTC."""
    decisiones, lecturas, anterior = [], [], {}
    ahora = inicio
    for _ in range(rondas):
        for zona in ZONAS:
            lid = len(lecturas) + 1
            lec = {"id": lid, "zona_id": zona["id"], "exito": True, "consultado_en": utc(ahora),
                   "visibilidad_m": 10000, "nubosidad_pct": 20, "condicion_id": 800}
            lecturas.append(lec)
            ant = V._anterior_vigente(anterior.get(zona["id"]), ahora)
            enc = luces_encendidas(zona["latitud"], zona["longitud"], ahora)
            d = decidir(dict(lec, consultado_en=ahora), enc, ahora, ant)
            nom, est = potencias_kw(d, CANTIDADES[zona["id"]])
            fila = {"id": len(decisiones) + 1, "ronda": utc(ahora),
                    "calculado_en": utc(ahora + timedelta(seconds=zona["id"])),
                    "zona_id": zona["id"], "lectura_id": lid, "luces_encendidas": enc,
                    "franja": d.franja, "modo": d.modo, "motivo": d.motivo,
                    "atenuacion_principales_pct": d.atenuacion["principales"],
                    "atenuacion_locales_pct": d.atenuacion["locales"],
                    "potencia_nominal_kw": nom, "potencia_estimada_kw": est}
            decisiones.append(fila)
            anterior[zona["id"]] = fila
        ahora += timedelta(minutes=5)
    return decisiones, lecturas


class PruebaReproducibilidadUTC(unittest.TestCase):
    def test_rondas_de_21_a_24_en_utc(self):
        # 20:50 del 28/09 a 00:10 del 29/09, hora argentina (41 rondas)
        base = armar_base_utc(datetime(2026, 9, 28, 20, 50, tzinfo=ZONA), 41)
        franjas = {f["franja"] for f in base[0]}
        self.assertEqual(franjas, {"atardecer_a_corte", "corte_a_amanecer"})   # cruza el corte
        self.assertEqual(correr(*base), 0)

    def test_ejemplo_real_2103(self):
        ahora = V.a_hora_argentina(RONDA_UTC)
        self.assertEqual((ahora.day, ahora.hour, ahora.minute), (28, 21, 3))
        # Escalón intermedio (nubosidad 100 %) partiendo de 6,25 / 12,5 %:
        # en la franja correcta se mantiene; con la hora UTC sin convertir
        # (segunda franja) subía a 11,25 / 17,5 %, que es la diferencia real.
        lectura = {"exito": True, "consultado_en": ahora, "visibilidad_m": 10000,
                   "nubosidad_pct": 100, "condicion_id": 804}
        anterior = {"principales": 6.25, "locales": 12.5}
        d = decidir(lectura, True, ahora, anterior)
        self.assertEqual(d.franja, FRANJA_PRIMERA)
        self.assertEqual((d.atenuacion["principales"], d.atenuacion["locales"]), (6.25, 12.5))
        sin_convertir = datetime.fromisoformat(RONDA_UTC)
        mal = decidir(dict(lectura, consultado_en=sin_convertir), True, sin_convertir, anterior)
        self.assertEqual((mal.franja, mal.atenuacion["principales"], mal.atenuacion["locales"]),
                         ("corte_a_amanecer", 11.25, 17.5))

    def test_fecha_sin_zona_horaria_no_se_adivina(self):
        decisiones, lecturas = armar_base_utc(datetime(2026, 9, 28, 21, 0, tzinfo=ZONA), 3)
        decisiones[2]["ronda"] = "2026-09-29T00:10:00"                # sin +00:00
        self.assertEqual(correr(decisiones, lecturas), 1)


class PruebaDashboardUTC(unittest.TestCase):
    def setUp(self):
        self.decisiones, self.lecturas = armar_base_utc(datetime(2026, 9, 28, 21, 0, tzinfo=ZONA), 4)

    def test_rondas_y_curva_en_hora_local(self):
        df = D._preparar_decisiones(self.decisiones)
        self.assertEqual(df["ronda"].iloc[0].hour, 21)
        df = E.asignar_rondas(df)
        curva = E.curva_por_ronda(df)
        horas = [r.strftime("%H:%M") for r in curva["ronda"]]
        self.assertEqual(horas, ["21:00", "21:05", "21:10", "21:15"])
        desde, hasta = E.rango_noche(datetime(2026, 9, 28).date())
        self.assertTrue(((curva["ronda"] >= desde) & (curva["ronda"] < hasta)).all())

    def test_nivel_objetivo_con_ronda_en_utc(self):
        # La fila llega SIN convertir (Timestamp en UTC): objetivo_zona la convierte
        fila = dict(self.decisiones[0])
        fila["ronda"] = pd.Timestamp(RONDA_UTC)
        fila["calculado_en"] = pd.Timestamp(RONDA_UTC)
        fila["motivo"] = "optimo"
        fila["lectura"] = {"exito": True, "consultado_en": RONDA_UTC, "visibilidad_m": 10000,
                           "nubosidad_pct": 20, "condicion_id": 800}
        objetivo = E.objetivo_zona(fila)
        self.assertIsNotNone(objetivo)
        self.assertEqual(objetivo.franja, FRANJA_PRIMERA)
        self.assertEqual((objetivo.atenuacion["principales"], objetivo.atenuacion["locales"]), (12.5, 25.0))

    def test_respuesta_critica_con_lecturas_en_utc(self):
        lecturas = pd.DataFrame(self.lecturas)            # consultado_en en texto UTC
        lecturas.loc[0, "visibilidad_m"] = 500            # crítica: visibilidad baja (P4)
        decisiones = D._preparar_decisiones(self.decisiones)
        decisiones.loc[0, "modo"] = "seguridad"
        r = E.respuesta_critica(lecturas, decisiones, ZONAS)
        self.assertEqual((r.criticas, r.en_seguridad), (1, 1))


if __name__ == "__main__":
    unittest.main()
