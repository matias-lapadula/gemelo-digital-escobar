"""
Módulo 6 — Indicadores sin releer las tablas completas.

El acumulado de energía, la Respuesta crítica y el Cumplimiento vial ahora
piden a Supabase solo lo necesario (dashboard/indicadores.py). Se verifica,
con una base simulada en memoria (pruebas/falso_supabase.py), que la forma
nueva da EXACTAMENTE lo mismo que la vieja (que leía todas las filas):

1. Acumulado de energía, con filas viejas sin columna "ronda" (rondas
   reconstruidas), filas con "ronda", filas duplicadas y rondas de día.
2. Respuesta crítica: fallas, datos faltantes, niebla, tormenta, lluvia
   intensa, neblina (no crítica), lecturas críticas sin decisión y de día.
3. Cumplimiento vial: con una fila que supera un tope y otras justo en el tope.
4. El filtro previo de Respuesta crítica nunca deja afuera una lectura que
   control.logica._chequeo_seguridad() considere crítica (todos los códigos).
5. Si la vista no existe, se vuelve a la forma vieja y queda en el registro.
6. La forma nueva trae muchas menos filas que la vieja.
"""

import logging
import random
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import streamlit as st

# Fuera de "streamlit run", la caché avisa que no hay servidor: se silencia ese aviso
logging.getLogger("streamlit.runtime.caching.cache_data_api").addFilter(
    lambda registro: "No runtime found" not in registro.getMessage())

from control import logica as L  # noqa: E402
from control import parametros as P  # noqa: E402
from control.horario import ZONA, luces_encendidas  # noqa: E402
from dashboard import datos as D  # noqa: E402
from dashboard import estado as E  # noqa: E402
from dashboard import indicadores as IND  # noqa: E402
from pruebas.falso_supabase import ClienteFalso, Consulta, cumple_or  # noqa: E402
from pruebas.test_reproducibilidad import ZONAS  # noqa: E402

UTC = timezone.utc
CODIGOS_NORMALES = [800, 801, 802, 803, 804, 500, 501, 520, 701, 721, 300]
CODIGOS_CRITICOS_MUESTRA = [211, 202, 741, 502, 503, 531, 601]


def utc(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat()


def armar_base(semilla: int = 7) -> dict:
    """
    Base simulada: dos noches. La primera con filas viejas (sin columna ronda)
    y la segunda con ronda; con días, duplicados, fallas y climas críticos.
    """
    azar = random.Random(semilla)
    decisiones, lecturas = [], []
    periodos = [
        (datetime(2026, 9, 26, 17, 0, tzinfo=ZONA), 18 * 12, False),   # filas viejas
        (datetime(2026, 9, 29, 17, 0, tzinfo=ZONA), 18 * 12, True),    # con columna ronda
    ]
    for inicio, rondas, con_ronda in periodos:
        for r in range(rondas):
            ronda = inicio + timedelta(minutes=5 * r, seconds=azar.randint(0, 20))
            for zona in ZONAS:
                momento = ronda + timedelta(seconds=zona["id"])
                lid = len(lecturas) + 1
                sorteo = azar.random()
                lectura = {"id": lid, "zona_id": zona["id"], "consultado_en": utc(momento), "exito": True,
                           "visibilidad_m": 10000, "nubosidad_pct": azar.choice([0, 40, 99, 100]),
                           "condicion_id": azar.choice(CODIGOS_NORMALES)}
                if sorteo < 0.02:
                    lectura.update(exito=False, visibilidad_m=None, nubosidad_pct=None, condicion_id=None)
                elif sorteo < 0.04:
                    lectura["visibilidad_m"] = azar.choice([300, 999])
                elif sorteo < 0.06:
                    lectura["condicion_id"] = azar.choice(CODIGOS_CRITICOS_MUESTRA)
                elif sorteo < 0.07:
                    lectura[azar.choice(["visibilidad_m", "nubosidad_pct", "condicion_id"])] = None
                elif sorteo < 0.10:
                    lectura["visibilidad_m"] = azar.choice([1000, 3000, 4999])   # neblina: no crítica
                lecturas.append(lectura)
                if azar.random() < 0.03:
                    continue                              # lectura sin decisión (control detenido)
                enc = luces_encendidas(zona["latitud"], zona["longitud"], momento)
                critica = L._chequeo_seguridad(dict(lectura, consultado_en=momento), momento) is not None
                # Casi siempre la crítica termina en seguridad; a veces no (para que el % no sea 100)
                modo = "seguridad" if critica and azar.random() > 0.1 else ("normal" if enc else "apagadas")
                p, l_ = ((0.0, 0.0) if modo != "normal" else
                         (azar.choice([6.25, 12.5, 25.0]), azar.choice([12.5, 25.0, 50.0])))
                nominal = 1787.28 * zona["id"] / 4 if enc else 0.0
                fila = {"id": len(decisiones) + 1, "ronda": utc(ronda) if con_ronda else None,
                        "calculado_en": utc(momento + timedelta(seconds=1)), "zona_id": zona["id"],
                        "lectura_id": lid, "luces_encendidas": enc, "modo": modo,
                        "atenuacion_principales_pct": p, "atenuacion_locales_pct": l_,
                        "potencia_nominal_kw": round(nominal, 3),
                        "potencia_estimada_kw": round(nominal * (1 - (p + l_) / 200), 3)}
                decisiones.append(fila)
                if azar.random() < 0.02:              # fila duplicada de la misma zona y ronda
                    decisiones.append(dict(fila, id=len(decisiones) + 1,
                                           calculado_en=utc(momento + timedelta(seconds=40)),
                                           potencia_estimada_kw=round(fila["potencia_estimada_kw"] * 0.9, 3)))
    # Lecturas críticas de noche que ninguna decisión usó (control detenido)
    for i, cambio in enumerate([{"exito": False}, {"visibilidad_m": 200}, {"condicion_id": 211}]):
        lecturas.append(dict({"id": len(lecturas) + 1, "zona_id": 1 + i, "exito": True,
                              "consultado_en": utc(datetime(2026, 9, 30, 2, 2, tzinfo=ZONA)),
                              "visibilidad_m": 10000, "nubosidad_pct": 50, "condicion_id": 800}, **cambio))
    # Una fila que supera el tope de locales y una decisión sin lectura
    decisiones.append(dict(decisiones[-1], id=len(decisiones) + 1, atenuacion_locales_pct=60.0,
                           calculado_en=utc(datetime(2026, 9, 30, 4, 0, tzinfo=ZONA))))
    decisiones.append(dict(decisiones[-1], id=len(decisiones) + 1, lectura_id=None, modo="seguridad",
                           calculado_en=utc(datetime(2026, 9, 30, 4, 5, tzinfo=ZONA))))
    zonas = [dict(z) for z in ZONAS]
    return {"decisiones_control": decisiones, "lecturas_clima": lecturas, "zonas": zonas}


class BaseIndicadores(unittest.TestCase):
    con_vista = True

    def setUp(self):
        st.cache_data.clear()
        self.base = armar_base()
        self.cliente = ClienteFalso(self.base, con_vista=self.con_vista)
        self.parche = mock.patch.object(D, "cliente", return_value=self.cliente)
        self.parche.start()

    def tearDown(self):
        self.parche.stop()
        st.cache_data.clear()


class PruebaViejoContraNuevo(BaseIndicadores):
    def test_la_base_tiene_los_casos(self):
        d = self.base["decisiones_control"]
        self.assertTrue(any(f["ronda"] is None and f["luces_encendidas"] for f in d))
        self.assertTrue(any(f["ronda"] is not None and f["luces_encendidas"] for f in d))
        self.assertTrue(any(not f["luces_encendidas"] for f in d))
        claves = [(f["zona_id"], f["ronda"]) for f in d if f["ronda"]]
        self.assertGreater(len(claves), len(set(claves)))           # hay duplicados con ronda

    def test_acumulado_de_energia(self):
        viejo, desde_viejo = IND.acumulado_viejo()
        st.cache_data.clear()
        nuevo, desde_nuevo = IND.acumulado_total()
        self.assertEqual(nuevo.filas, viejo.filas)
        self.assertEqual(desde_nuevo, desde_viejo)
        for campo in ("nominal_kwh", "estimada_kwh", "ahorro_kwh", "ahorro_pct"):
            self.assertAlmostEqual(getattr(nuevo, campo), getattr(viejo, campo), places=9, msg=campo)
        # Lo que se muestra en pantalla (kWh y kg sin decimales, % con uno) es idéntico
        self.assertEqual(E.num(nuevo.ahorro_kwh, 0), E.num(viejo.ahorro_kwh, 0))
        self.assertEqual(E.num(E.co2_kg(nuevo.ahorro_kwh), 0), E.num(E.co2_kg(viejo.ahorro_kwh), 0))
        self.assertEqual(E.num(nuevo.ahorro_pct), E.num(viejo.ahorro_pct))

    def test_respuesta_critica_y_cumplimiento(self):
        resp_v, vial_v, desde_v = IND.indicadores_viejos()
        st.cache_data.clear()
        resp_n, vial_n, desde_n = IND.indicadores_cap2()
        self.assertEqual(resp_n, resp_v)
        self.assertEqual(vial_n, vial_v)
        self.assertEqual(desde_n, desde_v)
        # La base tiene de todo: críticas con y sin decisión, y un exceso de tope
        self.assertGreater(resp_v.criticas, 0)
        self.assertGreater(resp_v.sin_decision, 0)
        self.assertLess(resp_v.en_seguridad, resp_v.con_decision)
        self.assertGreaterEqual(vial_v.excesos, 1)
        self.assertEqual(vial_v.max_locales, 60.0)

    def test_trae_muchas_menos_filas(self):
        IND.indicadores_viejos()
        IND.acumulado_viejo()
        viejas = sum(n for _, n in self.cliente.pedidos)
        self.cliente.pedidos.clear()
        st.cache_data.clear()
        IND.indicadores_cap2()
        IND.acumulado_total()
        nuevas = sum(n for _, n in self.cliente.pedidos)
        self.assertLess(nuevas * 5, viejas)


class PruebaSinVista(BaseIndicadores):
    con_vista = False

    def test_vuelve_al_metodo_viejo_y_lo_anota(self):
        viejo = IND.acumulado_viejo()
        st.cache_data.clear()
        with self.assertLogs("gemelo.dashboard", level="WARNING") as registro:
            nuevo = IND.acumulado_total()
        self.assertEqual(nuevo, viejo)
        self.assertIn("método viejo", registro.output[0])
        self.assertIn("resumen_energia_acumulada", registro.output[0])

    def test_indicadores_si_falla_la_consulta(self):
        viejo = IND.indicadores_viejos()
        st.cache_data.clear()
        with mock.patch.object(D, "resumen_cumplimiento", side_effect=RuntimeError("caída")), \
                self.assertLogs("gemelo.dashboard", level="WARNING") as registro:
            nuevo = IND.indicadores_cap2()
        self.assertEqual(nuevo, viejo)
        self.assertIn("método viejo", registro.output[0])


class PruebaFiltroPrevio(unittest.TestCase):
    def test_nunca_deja_afuera_una_lectura_critica(self):
        """Todas las combinaciones: si el filtro la descarta, el control no la considera crítica."""
        filtro = D.filtro_candidatas_criticas()
        momento = datetime(2026, 10, 1, 23, 0, tzinfo=ZONA)
        visibilidades = [None, 0, 500, P.VISIBILIDAD_MINIMA_SEGURIDAD_M - 1, P.VISIBILIDAD_MINIMA_SEGURIDAD_M,
                         P.VISIBILIDAD_MINIMA_SEGURIDAD_M + 1, 4999, 5000, 10000]
        codigos = [None] + list(range(100, 1000))
        revisadas = descartadas = 0
        for exito in (True, False, None):
            for vis in visibilidades:
                for nub in (None, 0, 100):
                    for cod in codigos:
                        lectura = {"exito": exito, "consultado_en": momento, "visibilidad_m": vis,
                                   "nubosidad_pct": nub, "condicion_id": cod}
                        revisadas += 1
                        if not cumple_or(lectura, filtro):
                            descartadas += 1
                            self.assertIsNone(L._chequeo_seguridad(lectura, momento), msg=str(lectura))
        self.assertGreater(descartadas, 1000)          # el filtro sí descarta las normales
        self.assertGreater(revisadas, descartadas)

    def test_formato_del_filtro(self):
        filtro = D.filtro_candidatas_criticas()
        self.assertIn(f"visibilidad_m.lt.{P.VISIBILIDAD_MINIMA_SEGURIDAD_M}", filtro)
        self.assertIn("condicion_id.in.(", filtro)
        self.assertNotIn(" ", filtro)


class PruebaFalsoSupabase(unittest.TestCase):
    """El simulador de Supabase ordena y filtra como PostgreSQL (NULL incluidos)."""

    def test_nulls_y_orden(self):
        filas = [{"id": 1, "v": None}, {"id": 2, "v": 3}, {"id": 3, "v": 1}]
        self.assertEqual([f["id"] for f in Consulta(filas).select("id").order("v").execute().data], [3, 2, 1])
        self.assertEqual([f["id"] for f in Consulta(filas).select("id").order("v", desc=True).execute().data],
                         [1, 2, 3])
        self.assertEqual(Consulta(filas).select("id").gt("v", 0).execute().data, [{"id": 2}, {"id": 3}])
        r = Consulta(filas).select("id", count="exact").limit(1).execute()
        self.assertEqual((len(r.data), r.count), (1, 3))


if __name__ == "__main__":
    unittest.main()
