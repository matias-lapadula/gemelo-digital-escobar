"""
Módulo 2 — Clima.

1. consultar_zona() nunca deja escapar un error (E2 de la auditoría): cualquier
   falla de red o de formato vuelve como lectura fallida, sin la API key.
2. Respaldo local con Supabase caído: 5 rondas, con Supabase caído en la 2, la
   3 y la 4. Al volver, se suben todas con su hora original y se borra el
   archivo. Si se guarda la ronda actual pero falla la subida de pendientes,
   las pendientes quedan para la ronda siguiente.
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

import clima.guardar_supabase as G
import clima.openweather as OW
import ejecutar_clima as EC

ZONA = {"id": 1, "nombre": "Belén de Escobar", "latitud": -34.344972, "longitud": -58.794709}
CLAVE = "CLAVE_SECRETA_123"


class RespuestaFalsa:
    def __init__(self, codigo, datos=None, json_invalido=False):
        self.status_code = codigo
        self._datos = datos
        self._json_invalido = json_invalido

    def json(self):
        if self._json_invalido:
            raise ValueError("no es JSON")
        return self._datos


class PruebaConsultarZona(unittest.TestCase):
    """E2: ningún error sale de consultar_zona(); la API key nunca aparece."""

    def consultar(self, efecto):
        with mock.patch.object(OW, "_pedir", side_effect=efecto), mock.patch.object(OW.time, "sleep"), \
                mock.patch("builtins.print"):
            return OW.consultar_zona(ZONA, CLAVE)

    def verificar_falla(self, lectura):
        self.assertFalse(lectura["exito"])
        self.assertIsNone(lectura["visibilidad_m"])
        self.assertNotIn(CLAVE, lectura["error"])

    def test_respuesta_correcta(self):
        datos = {"visibility": 10000, "clouds": {"all": 20}, "weather": [{"id": 800, "main": "Clear",
                 "description": "cielo claro"}], "main": {"humidity": 60}, "dt": 1790000000, "sys": {}}
        lectura = self.consultar([RespuestaFalsa(200, datos)])
        self.assertTrue(lectura["exito"])
        self.assertEqual((lectura["visibilidad_m"], lectura["nubosidad_pct"], lectura["condicion_id"]),
                         (10000, 20, 800))

    def test_timeout_con_reintento(self):
        lectura = self.consultar([requests.Timeout(), requests.Timeout()])
        self.verificar_falla(lectura)
        self.assertIn("timeout", lectura["error"])

    def test_error_de_requests_no_previsto(self):
        # TooManyRedirects no es Timeout ni ConnectionError: antes cortaba el proceso
        error = requests.TooManyRedirects(f"https://api.x/?appid={CLAVE}")
        self.verificar_falla(self.consultar([error]))

    def test_error_inesperado(self):
        self.verificar_falla(self.consultar([RuntimeError(f"algo raro {CLAVE}")]))

    def test_json_de_error_que_no_es_diccionario(self):
        # Un 500 con un JSON que es una lista (antes: AttributeError en .get)
        lectura = self.consultar([RespuestaFalsa(500, ["error"]), RespuestaFalsa(500, ["error"])])
        self.verificar_falla(lectura)
        self.assertIn("HTTP 500", lectura["error"])

    def test_json_200_que_no_es_diccionario(self):
        self.verificar_falla(self.consultar([RespuestaFalsa(200, ["x"])]))

    def test_campos_con_tipo_inesperado(self):
        self.verificar_falla(self.consultar([RespuestaFalsa(200, {"clouds": None, "weather": [{}]})]))

    def test_respuesta_no_json(self):
        self.verificar_falla(self.consultar([RespuestaFalsa(200, json_invalido=True)]))


class ClienteFalso:
    """Imita supabase: table('lecturas_clima').insert(filas).execute()."""

    def __init__(self):
        self.filas = []
        self.caido = False
        self.fallar_insercion_numero = None   # número de inserción (1, 2, ...) que falla
        self.inserciones = 0

    def table(self, _nombre):
        return self

    def insert(self, filas):
        self._pendiente = filas
        return self

    def execute(self):
        self.inserciones += 1
        if self.caido or self.inserciones == self.fallar_insercion_numero:
            raise ConnectionError("Supabase no responde")
        self.filas.extend(self._pendiente)


class PruebaRespaldoLocal(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.archivo = Path(self.carpeta.name) / "lecturas_pendientes.jsonl"
        self.parche = mock.patch.object(G, "ARCHIVO_PENDIENTES", self.archivo)
        self.parche.start()
        self.zonas = [dict(ZONA, id=i, nombre=f"Zona {i}") for i in range(1, 8)]
        self.ronda = 0

    def tearDown(self):
        self.parche.stop()
        self.carpeta.cleanup()

    def lectura(self, zona, _clave):
        # Una falla por ronda, para verificar que también se guardan las fallidas
        consultado_en = f"ronda-{self.ronda}"
        if zona["id"] == 1:
            return OW._lectura_fallida(zona, consultado_en, "falla simulada")
        return {"zona_id": zona["id"], "consultado_en": consultado_en, "exito": True, "error": None,
                "visibilidad_m": 10000, "nubosidad_pct": 20, "humedad_pct": 60,
                "condicion_id": 800, "condicion_descripcion": "cielo claro"}

    def hacer_ronda(self, cliente):
        self.ronda += 1
        with mock.patch.object(EC, "consultar_zona", side_effect=self.lectura), \
                mock.patch("builtins.print"):
            EC.ejecutar_ronda(cliente, self.zonas, CLAVE)

    def test_cinco_rondas_con_supabase_caido_en_2_3_y_4(self):
        cliente = ClienteFalso()
        for numero in range(1, 6):
            cliente.caido = numero in (2, 3, 4)
            self.hacer_ronda(cliente)
            if numero == 4:
                self.assertEqual(G.cantidad_pendientes(), 21)   # 3 rondas × 7 (incluye 3 fallidas)
        self.assertEqual(len(cliente.filas), 35)
        self.assertEqual(sorted({f["consultado_en"] for f in cliente.filas}),
                         [f"ronda-{i}" for i in range(1, 6)])       # horas originales
        self.assertEqual(sum(1 for f in cliente.filas if not f["exito"]), 5)
        self.assertFalse(self.archivo.exists())

    def test_falla_la_subida_de_pendientes(self):
        cliente = ClienteFalso()
        cliente.caido = True
        self.hacer_ronda(cliente)                # ronda 1 → pendiente
        cliente.caido = False
        cliente.fallar_insercion_numero = cliente.inserciones + 2   # guarda la ronda, falla la subida
        self.hacer_ronda(cliente)
        self.assertEqual(len(cliente.filas), 7)
        self.assertEqual(G.cantidad_pendientes(), 7)                 # quedan para la próxima
        self.hacer_ronda(cliente)
        self.assertEqual(len(cliente.filas), 21)
        self.assertFalse(self.archivo.exists())


if __name__ == "__main__":
    unittest.main()
