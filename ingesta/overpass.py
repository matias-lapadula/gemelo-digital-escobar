"""
Descarga de la red vial del Partido de Escobar desde OpenStreetMap (Overpass API).

Qué hace este archivo:
    Arma una consulta en el lenguaje de Overpass (el mismo que usa Overpass Turbo),
    la envía por HTTP y devuelve la lista de calles con su tipo de vía y la
    geometría (la secuencia de puntos lat/lon que dibuja cada calle).

Filtros aplicados (definidos por el autor de la tesis):
    - Se excluyen los tipos de vía que no tienen alumbrado público municipal:
      footway, path, cycleway, steps, pedestrian, bridleway, track, service,
      motorway y motorway_link (la Panamericana y sus rampas tienen alumbrado
      propio de la concesionaria), construction (calles en construcción),
      proposed (calles proyectadas), raceway (pista de carreras) y corridor
      (pasillos interiores).
    - Se excluyen las vías con access=private (calles internas de barrios cerrados).
"""

import json
import time
from pathlib import Path

import requests

# Caché local: la respuesta cruda de Overpass se guarda en este archivo la
# primera vez que la descarga funciona, y se reutiliza en las corridas
# siguientes para no volver a consultar los servidores. La ruta se arma desde
# la carpeta del proyecto, así funciona sin importar desde dónde se ejecute.
CARPETA_DATOS = Path(__file__).resolve().parent.parent / "datos"
ARCHIVO_CACHE = CARPETA_DATOS / "calles_escobar.json"

# Nombre del partido tal como figura en OpenStreetMap. En Argentina los partidos
# de la Provincia de Buenos Aires son límites administrativos de nivel 5.
NOMBRE_PARTIDO_OSM = "Partido de Escobar"
NIVEL_ADMINISTRATIVO_PARTIDO = "5"

# Tipos de vía (valor del tag "highway") que NO se incluyen.
TIPOS_EXCLUIDOS = [
    "footway", "path", "cycleway", "steps", "pedestrian",
    "bridleway", "track", "service", "motorway",
    "construction", "proposed", "motorway_link", "raceway", "corridor",
]

# Servidores públicos de Overpass. Si el primero falla se prueba el siguiente.
SERVIDORES_OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Identificación propia del programa. overpass-api.de rechaza (error 406) los
# pedidos que llegan con el User-Agent genérico de la librería requests.
ENCABEZADOS = {
    "User-Agent": "gemelo-digital-escobar/1.0 (tesis de grado USAL)",
}

# Reintentos ante errores temporales (servidor saturado o caído un momento).
# 429 = demasiados pedidos; 502/503/504 = el servidor no pudo responder a tiempo.
CODIGOS_TEMPORALES = {429, 502, 503, 504}
REINTENTOS_POR_SERVIDOR = 3   # intentos extra además del primero
ESPERA_INICIAL_S = 10         # se duplica en cada reintento: 10, 20, 40 segundos


def _segundos_de_espera(respuesta, intento: int) -> int:
    """
    Cuánto esperar antes del próximo intento. Si el servidor indica cuánto
    esperar (header Retry-After) se respeta; si no, se duplica la espera.
    """
    if respuesta is not None:
        indicado = respuesta.headers.get("Retry-After", "")
        if indicado.isdigit():
            return int(indicado)
    return ESPERA_INICIAL_S * (2 ** intento)


def _pedir_a_servidor(url: str, consulta: str) -> dict:
    """
    Envía la consulta a un servidor, reintentando ante errores temporales.
    Devuelve el JSON de la respuesta o lanza la última excepción si no se pudo.
    """
    total_intentos = REINTENTOS_POR_SERVIDOR + 1
    for intento in range(total_intentos):
        print(f"  Intento {intento + 1} de {total_intentos} ...")
        respuesta = None
        try:
            respuesta = requests.post(
                url, data={"data": consulta}, headers=ENCABEZADOS, timeout=360
            )
            respuesta.raise_for_status()
            print("  Respuesta recibida, leyendo datos...")
            return respuesta.json()
        except requests.HTTPError as error:
            # Error con código HTTP: solo se reintenta si es temporal
            if respuesta.status_code not in CODIGOS_TEMPORALES:
                print(f"  Error no temporal: {error}")
                raise
            print(f"  Error temporal: {error}")
            ultimo_error = error
        except (requests.ConnectionError, requests.Timeout) as error:
            # Sin respuesta del servidor (corte de red o demora): también temporal
            print(f"  Sin respuesta del servidor: {error}")
            ultimo_error = error

        if intento < total_intentos - 1:
            espera = _segundos_de_espera(respuesta, intento)
            print(f"  Esperando {espera} segundos antes de reintentar...")
            time.sleep(espera)

    print("  Se agotaron los reintentos en este servidor.")
    raise ultimo_error


def armar_consulta() -> str:
    """Devuelve el texto de la consulta Overpass QL."""
    # Expresión regular que coincide exactamente con alguno de los tipos excluidos.
    excluidos = "|".join(TIPOS_EXCLUIDOS)
    return f"""
[out:json][timeout:300];
// 1) Buscamos el polígono del partido y lo guardamos como "area"
area["boundary"="administrative"]
    ["admin_level"="{NIVEL_ADMINISTRATIVO_PARTIDO}"]
    ["name"="{NOMBRE_PARTIDO_OSM}"]->.escobar;
// 2) Pedimos las calles (ways con tag highway) dentro de esa área,
//    sacando los tipos excluidos y las vías privadas
way(area.escobar)
    ["highway"]
    ["highway"!~"^({excluidos})$"]
    ["access"!="private"];
// 3) "out geom" devuelve cada calle con sus coordenadas incluidas
out geom;
"""


def _descargar_de_overpass() -> dict:
    """Consulta los servidores de Overpass y devuelve la respuesta cruda (JSON)."""
    consulta = armar_consulta()
    ultimo_error = None

    for url in SERVIDORES_OVERPASS:
        try:
            print(f"Consultando Overpass en {url}")
            datos = _pedir_a_servidor(url, consulta)
            break
        except (requests.RequestException, ValueError) as error:
            print(f"  Falló este servidor ({error}). Probando el siguiente...")
            ultimo_error = error
    else:
        raise RuntimeError(f"No se pudo descargar la red vial: {ultimo_error}")

    return datos


def _extraer_calles(datos: dict) -> list[dict]:
    """Convierte la respuesta cruda de Overpass en la lista de calles."""
    calles = []
    for elemento in datos.get("elements", []):
        # Solo nos interesan las "ways" que traen geometría
        if elemento.get("type") != "way" or "geometry" not in elemento:
            continue
        coordenadas = [(p["lat"], p["lon"]) for p in elemento["geometry"]]
        if len(coordenadas) < 2:
            continue  # una calle necesita al menos dos puntos
        calles.append({
            "osm_id": elemento["id"],
            "tipo_via": elemento["tags"]["highway"],
            "coordenadas": coordenadas,
        })

    if not calles:
        raise RuntimeError(
            "Overpass respondió pero no devolvió calles. Revisar que el nombre "
            f"'{NOMBRE_PARTIDO_OSM}' coincida con el de OpenStreetMap."
        )
    return calles


def descargar_calles(actualizar: bool = False) -> list[dict]:
    """
    Devuelve las calles del partido como una lista de diccionarios:
        {"osm_id": int, "tipo_via": str, "coordenadas": [(lat, lon), ...]}

    - Si existe el caché local (datos/calles_escobar.json) y actualizar es False,
      lee las calles desde ese archivo sin consultar Overpass.
    - Si no existe, o si actualizar es True, descarga de Overpass y, si la
      descarga trae calles, guarda la respuesta cruda en el caché.

    Lanza una excepción si ningún servidor responde o si no vuelve ninguna calle.
    """
    if ARCHIVO_CACHE.exists() and not actualizar:
        print(f"Usando caché local: {ARCHIVO_CACHE}")
        print("  (para descargar de nuevo desde Overpass, usar --actualizar)")
        with open(ARCHIVO_CACHE, encoding="utf-8") as archivo:
            datos = json.load(archivo)
        calles = _extraer_calles(datos)
        print(f"  Se leyeron {len(calles)} tramos de calle del caché.")
        return calles

    if actualizar:
        print("Opción --actualizar: se ignora el caché y se descarga de nuevo.")

    datos = _descargar_de_overpass()
    # Primero verificamos que la respuesta traiga calles; así nunca se guarda
    # en el caché una respuesta vacía o incorrecta.
    calles = _extraer_calles(datos)
    print(f"  Se descargaron {len(calles)} tramos de calle.")

    CARPETA_DATOS.mkdir(exist_ok=True)
    with open(ARCHIVO_CACHE, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False)
    print(f"  Respuesta cruda guardada en el caché: {ARCHIVO_CACHE}")

    return calles
