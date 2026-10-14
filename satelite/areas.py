"""
Áreas sobre las que se calcula la línea base satelital.

Qué hace este archivo:
    1. Descarga de OpenStreetMap (Overpass) el límite administrativo del
       Partido de Escobar, el mismo que usa el Módulo 1, y lo arma como
       polígono. La respuesta cruda se guarda en datos/limite_escobar.json
       (caché local) para no volver a consultar Overpass.
    2. Divide el partido en 7 zonas con polígonos de Voronoi: cada punto del
       partido queda en la zona cuyo punto central (tabla zonas) está más
       cerca. Es el mismo criterio con que el Módulo 1 asignó cada luminaria a
       su zona, y se calcula en metros (UTM 21S), igual que en el Módulo 1.
"""

import json

from shapely import voronoi_polygons
from shapely.geometry import LineString, MultiPoint, Point, mapping
from shapely.ops import linemerge, polygonize, transform, unary_union

from ingesta.generar_luminarias import A_GRADOS, A_METROS
from ingesta.overpass import (
    CARPETA_DATOS,
    NIVEL_ADMINISTRATIVO_PARTIDO,
    NOMBRE_PARTIDO_OSM,
    SERVIDORES_OVERPASS,
    _pedir_a_servidor,
)

ARCHIVO_LIMITE = CARPETA_DATOS / "limite_escobar.json"


def _consulta_limite() -> str:
    return f"""
[out:json][timeout:120];
relation["boundary"="administrative"]
    ["admin_level"="{NIVEL_ADMINISTRATIVO_PARTIDO}"]
    ["name"="{NOMBRE_PARTIDO_OSM}"];
out geom;
"""


def _descargar_limite_crudo(actualizar: bool) -> dict:
    """Devuelve la respuesta de Overpass del límite, usando el caché si existe."""
    if ARCHIVO_LIMITE.exists() and not actualizar:
        print(f"Usando caché local del límite: {ARCHIVO_LIMITE}")
        with open(ARCHIVO_LIMITE, encoding="utf-8") as archivo:
            return json.load(archivo)

    consulta = _consulta_limite()
    ultimo_error = None
    for url in SERVIDORES_OVERPASS:
        try:
            print(f"Descargando el límite del partido desde {url}")
            datos = _pedir_a_servidor(url, consulta)
            break
        except Exception as error:
            print(f"  Falló este servidor ({error}). Probando el siguiente...")
            ultimo_error = error
    else:
        raise RuntimeError(f"No se pudo descargar el límite del partido: {ultimo_error}")

    CARPETA_DATOS.mkdir(exist_ok=True)
    with open(ARCHIVO_LIMITE, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False)
    print(f"  Límite guardado en el caché: {ARCHIVO_LIMITE}")
    return datos


def armar_poligono_limite(datos: dict):
    """
    Arma el polígono del partido (en grados, lon/lat) a partir de la relación
    de OSM. Los tramos con rol "outer" forman el borde exterior; los de rol
    "inner", los huecos (si los hubiera).
    """
    relaciones = [e for e in datos.get("elements", []) if e.get("type") == "relation"]
    if not relaciones:
        raise RuntimeError(f"Overpass no devolvió la relación '{NOMBRE_PARTIDO_OSM}'.")

    exteriores, interiores = [], []
    for miembro in relaciones[0].get("members", []):
        if miembro.get("type") != "way" or "geometry" not in miembro:
            continue
        linea = LineString([(p["lon"], p["lat"]) for p in miembro["geometry"]])
        (interiores if miembro.get("role") == "inner" else exteriores).append(linea)

    exterior = unary_union(list(polygonize(linemerge(exteriores))))
    if exterior.is_empty:
        raise RuntimeError("No se pudo armar el polígono del partido con los tramos de OSM.")
    if interiores:
        exterior = exterior.difference(unary_union(list(polygonize(linemerge(interiores)))))
    return exterior


def obtener_limite_partido(actualizar: bool = False):
    """Polígono del partido en grados (lon/lat)."""
    return armar_poligono_limite(_descargar_limite_crudo(actualizar))


def _a_metros(geometria):
    return transform(A_METROS.transform, geometria)


def _a_grados(geometria):
    return transform(A_GRADOS.transform, geometria)


def zonas_voronoi(zonas: list[dict], limite) -> list[dict]:
    """
    Divide el partido en una región por zona (Voronoi recortado al límite).
    Devuelve [{"zona_id", "nombre", "geometria" (grados), "area_km2"}, ...].
    """
    limite_m = _a_metros(limite)
    puntos_m = {
        z["id"]: Point(A_METROS.transform(z["longitud"], z["latitud"])) for z in zonas
    }
    celdas = voronoi_polygons(MultiPoint(list(puntos_m.values())), extend_to=limite_m)

    resultado = []
    for zona in zonas:
        punto = puntos_m[zona["id"]]
        celda = next(c for c in celdas.geoms if c.contains(punto))
        region_m = celda.intersection(limite_m)
        resultado.append({
            "zona_id": zona["id"],
            "nombre": zona["nombre"],
            "geometria": _a_grados(region_m),
            "area_km2": region_m.area / 1_000_000,
        })
    return resultado


def area_km2(geometria_grados) -> float:
    return _a_metros(geometria_grados).area / 1_000_000


def a_geojson(geometria) -> dict:
    """GeoJSON (con listas, no tuplas) de una geometría de shapely."""
    return json.loads(json.dumps(mapping(geometria)))
