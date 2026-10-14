"""
Generación sintética de luminarias sobre la red vial.

Qué hace este archivo:
    1. Pasa las calles de coordenadas geográficas (grados) a una proyección en
       metros (UTM zona 21 Sur, EPSG:32721, la que corresponde a Escobar), para
       poder medir distancias reales.
    2. Une los tramos contiguos del mismo tipo de vía. En OpenStreetMap una
       misma avenida suele estar cortada en muchos tramos cortos; si pusiéramos
       luminarias empezando de cero en cada tramo, quedarían más juntas que
       cada 30 m.
    3. Recorre cada calle y coloca una luminaria cada 30 metros.
    4. Elimina puntos repetidos exactos (por ejemplo, el inicio de dos calles
       que arrancan en la misma esquina).
    5. Asigna cada luminaria a la localidad (zona) cuyo punto central está más cerca.
    6. Devuelve todo nuevamente en latitud/longitud, listo para guardar.
"""

import math
from collections import defaultdict

from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString
from shapely.ops import linemerge

# Distancia entre luminarias en metros (decisión del autor).
DISTANCIA_ENTRE_LUMINARIAS_M = 30

# Conversores de coordenadas: grados (WGS84, EPSG:4326) <-> metros (UTM 21S).
# always_xy=True significa que el orden es siempre (longitud, latitud).
A_METROS = Transformer.from_crs("EPSG:4326", "EPSG:32721", always_xy=True)
A_GRADOS = Transformer.from_crs("EPSG:32721", "EPSG:4326", always_xy=True)


def _calle_en_metros(coordenadas: list[tuple[float, float]]) -> LineString:
    """Convierte una lista de (lat, lon) en una línea con coordenadas en metros."""
    puntos = [A_METROS.transform(lon, lat) for lat, lon in coordenadas]
    return LineString(puntos)


def _unir_tramos(lineas: list[LineString]) -> list[LineString]:
    """Une los tramos que se tocan en sus extremos y devuelve la lista resultante."""
    unidas = linemerge(MultiLineString(lineas))
    if isinstance(unidas, LineString):
        return [unidas]
    return list(unidas.geoms)


def _puntos_cada_n_metros(linea: LineString, distancia: float) -> list[tuple[float, float]]:
    """
    Devuelve puntos (x, y) en metros ubicados a lo largo de la línea, empezando en
    su inicio y separados por 'distancia' metros.
    """
    cantidad = int(linea.length // distancia) + 1
    return [
        (p.x, p.y)
        for p in (linea.interpolate(i * distancia) for i in range(cantidad))
    ]


def generar_luminarias(calles: list[dict]) -> list[dict]:
    """
    Recibe las calles descargadas de Overpass y devuelve una lista de luminarias:
        {"x": metros, "y": metros, "tipo_via": str}
    (todavía en metros y sin zona; ver asignar_zonas y a_lat_lon).
    """
    # Agrupamos los tramos por tipo de vía para unir solo tramos del mismo tipo
    tramos_por_tipo = defaultdict(list)
    for calle in calles:
        tramos_por_tipo[calle["tipo_via"]].append(_calle_en_metros(calle["coordenadas"]))

    luminarias = []
    ya_ubicadas = set()  # para descartar puntos repetidos exactos

    for tipo_via, tramos in tramos_por_tipo.items():
        for linea in _unir_tramos(tramos):
            for x, y in _puntos_cada_n_metros(linea, DISTANCIA_ENTRE_LUMINARIAS_M):
                # Redondeamos al centímetro para detectar puntos idénticos
                clave = (round(x, 2), round(y, 2))
                if clave in ya_ubicadas:
                    continue
                ya_ubicadas.add(clave)
                luminarias.append({"x": x, "y": y, "tipo_via": tipo_via})

    return luminarias


def asignar_zonas(luminarias: list[dict], zonas: list[dict]) -> None:
    """
    Agrega a cada luminaria la clave "zona_id": el id de la localidad cuyo punto
    central (latitud/longitud de la tabla zonas) está más cerca.
    Modifica la lista recibida.
    """
    centros = []
    for zona in zonas:
        x, y = A_METROS.transform(zona["longitud"], zona["latitud"])
        centros.append((zona["id"], x, y))

    for luminaria in luminarias:
        mas_cercana = min(
            centros,
            key=lambda c: math.hypot(luminaria["x"] - c[1], luminaria["y"] - c[2]),
        )
        luminaria["zona_id"] = mas_cercana[0]


def a_lat_lon(luminarias: list[dict]) -> None:
    """Agrega "latitud" y "longitud" a cada luminaria a partir de sus metros."""
    for luminaria in luminarias:
        lon, lat = A_GRADOS.transform(luminaria["x"], luminaria["y"])
        luminaria["latitud"] = round(lat, 7)
        luminaria["longitud"] = round(lon, 7)
