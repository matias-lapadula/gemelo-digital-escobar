"""
Consulta del clima actual de una zona en OpenWeatherMap.

Qué hace este archivo:
    Para una zona (localidad) con su punto central, consulta el endpoint
    "Current Weather Data" del plan gratuito de OpenWeatherMap y extrae las
    variables que usa la tesis: visibilidad, nubosidad, condición del clima,
    humedad, precipitación, amanecer y atardecer.

    Devuelve siempre una "lectura" (un diccionario con las mismas columnas que
    la tabla lecturas_clima). Si la consulta falla, la lectura se marca con
    exito = False y el motivo en "error". Nunca se inventan valores ni se
    reutiliza una lectura anterior: la falla queda explícita para que el
    Módulo 3 aplique el protocolo de seguridad (potencia al 100%).

Este módulo NO define umbrales ni decide potencias: solo trae el dato.
"""

import os
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

URL_CLIMA_ACTUAL = "https://api.openweathermap.org/data/2.5/weather"

# Tiempo máximo de espera de una respuesta. Si se supera, cuenta como falla.
TIMEOUT_S = 10

# Ante un error temporal se hace UN reintento, esperando estos segundos antes.
# Errores temporales: 429 (demasiadas consultas), 5xx (error del servidor),
# timeout (el servidor tardó demasiado) y corte de conexión (sin internet o
# servidor inaccesible).
ESPERA_REINTENTO_S = 5


def obtener_api_key() -> str:
    """Lee la API key de OpenWeatherMap desde el archivo .env."""
    load_dotenv()
    clave = os.getenv("OPENWEATHER_API_KEY")
    if not clave:
        raise RuntimeError("Falta OPENWEATHER_API_KEY en el archivo .env")
    return clave


def _unix_a_iso(segundos):
    """Convierte una hora Unix (UTC) al formato de fecha que entiende Supabase."""
    if segundos is None:
        return None
    return datetime.fromtimestamp(segundos, tz=timezone.utc).isoformat()


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _es_error_temporal(codigo_http: int) -> bool:
    return codigo_http == 429 or 500 <= codigo_http <= 599


def _pedir(zona: dict, api_key: str) -> requests.Response:
    """Hace el pedido HTTP a OpenWeatherMap para el punto central de la zona."""
    parametros = {
        "lat": zona["latitud"],
        "lon": zona["longitud"],
        "appid": api_key,
        "lang": "es",  # descripción del clima en español
    }
    return requests.get(URL_CLIMA_ACTUAL, params=parametros, timeout=TIMEOUT_S)


def _lectura_fallida(zona: dict, consultado_en: str, motivo: str) -> dict:
    """Arma una lectura marcada como falla (todas las variables vacías)."""
    return {
        "zona_id": zona["id"],
        "consultado_en": consultado_en,
        "exito": False,
        "error": motivo,
        "observado_en": None,
        "visibilidad_m": None,
        "nubosidad_pct": None,
        "humedad_pct": None,
        "precipitacion_mm_h": None,
        "condicion_id": None,
        "condicion_principal": None,
        "condicion_descripcion": None,
        "amanecer": None,
        "atardecer": None,
    }


def _extraer_variables(zona: dict, consultado_en: str, datos: dict) -> dict:
    """
    Pasa la respuesta JSON de la API a una lectura. Si un campo no viene en la
    respuesta, queda en None (vacío): no se rellena con un valor inventado.
    Nota: la API solo informa la lluvia (rain.1h) cuando está lloviendo.
    """
    clima = (datos.get("weather") or [{}])[0]
    sistema = datos.get("sys", {})
    return {
        "zona_id": zona["id"],
        "consultado_en": consultado_en,
        "exito": True,
        "error": None,
        "observado_en": _unix_a_iso(datos.get("dt")),
        "visibilidad_m": datos.get("visibility"),          # máximo 10.000 m
        "nubosidad_pct": datos.get("clouds", {}).get("all"),
        "humedad_pct": datos.get("main", {}).get("humidity"),
        "precipitacion_mm_h": datos.get("rain", {}).get("1h"),
        "condicion_id": clima.get("id"),
        "condicion_principal": clima.get("main"),
        "condicion_descripcion": clima.get("description"),
        "amanecer": _unix_a_iso(sistema.get("sunrise")),
        "atardecer": _unix_a_iso(sistema.get("sunset")),
    }


def _mensaje_de_error(respuesta: requests.Response) -> str:
    """
    Mensaje de error que manda la API. La respuesta puede no ser JSON, o ser un
    JSON que no es un diccionario (una lista, un texto): en esos casos no hay
    mensaje, pero no se rompe nada.
    """
    try:
        datos = respuesta.json()
    except ValueError:
        return ""
    if isinstance(datos, dict):
        return str(datos.get("message", ""))
    return ""


def consultar_zona(zona: dict, api_key: str) -> dict:
    """
    Consulta el clima de una zona, con un reintento ante errores temporales.
    Devuelve SIEMPRE una lectura (exitosa o marcada como falla): ningún error
    de red ni de formato de la respuesta sale de esta función, así el proceso
    continuo nunca se detiene por un error de una consulta.

    Importante: los mensajes de error se arman a mano (código HTTP, mensaje de
    la API o tipo de error) para que la API key, que viaja en la URL, nunca
    quede impresa en pantalla ni guardada en la base de datos. Por eso nunca se
    usa el texto de la excepción, que puede incluir la URL completa.
    """
    consultado_en = _ahora_iso()
    nombre = zona["nombre"]

    for intento in (1, 2):
        motivo = None
        temporal = False
        try:
            respuesta = _pedir(zona, api_key)
            if respuesta.status_code == 200:
                try:
                    datos = respuesta.json()
                except ValueError:
                    return _lectura_fallida(zona, consultado_en, "Respuesta no es JSON válido")
                if not isinstance(datos, dict):
                    return _lectura_fallida(zona, consultado_en, "Respuesta con formato inesperado")
                try:
                    return _extraer_variables(zona, consultado_en, datos)
                except Exception:
                    # Campos con un tipo inesperado (por ejemplo "clouds": null)
                    return _lectura_fallida(zona, consultado_en, "Respuesta con formato inesperado")

            # La API respondió con un código de error
            motivo = f"HTTP {respuesta.status_code} {_mensaje_de_error(respuesta)}".strip()
            temporal = _es_error_temporal(respuesta.status_code)

        except requests.Timeout:
            motivo = f"Sin respuesta en {TIMEOUT_S} s (timeout)"
            temporal = True
        except requests.ConnectionError:
            motivo = "Error de conexión (sin internet o servidor inaccesible)"
            temporal = True
        except requests.RequestException as error:
            # Cualquier otro error de requests (redirecciones, URL inválida, etc.)
            motivo = f"Error en la consulta ({type(error).__name__})"
        except Exception as error:
            # Red de seguridad: un error inesperado también es una lectura fallida
            motivo = f"Error inesperado ({type(error).__name__})"

        if temporal and intento == 1:
            print(f"    {nombre}: {motivo}. Reintentando en {ESPERA_REINTENTO_S} s...")
            time.sleep(ESPERA_REINTENTO_S)
            continue
        return _lectura_fallida(zona, consultado_en, motivo)
