"""
Cálculos de radiancia nocturna en Google Earth Engine.

Qué hace este archivo:
    - Se conecta a Earth Engine con el proyecto indicado en .env (EE_PROJECT).
      La autenticación se hace una sola vez en la compu con
      py -c "import ee; ee.Authenticate()".
    - Usa la colección VIIRS Stray Light Corrected (compuestos mensuales),
      banda avg_rad, del año 2025.
    - Filtro de calidad (S5): en cada mes se descartan los píxeles con
      cf_cvg = 0 (sin observaciones libres de nubes).
    - Línea base anual (S1, S2): imagen con la MEDIANA de los 12 meses en cada
      píxel, igual que el script del Code Editor del Capítulo 4.
    - Sobre cada área calcula la radiancia media y la suma (S3), la cantidad
      de píxeles y la cobertura media (cf_cvg).

Criterio espacial: se cuentan los píxeles cuyo CENTRO cae dentro del área
(cálculo "no ponderado"). Así cada píxel pertenece a una sola zona y la suma de
las 7 zonas coincide con la del partido.

Grilla de píxeles: todos los cálculos (meses, mediana anual y valor de un
píxel) se hacen sobre la GRILLA ORIGINAL de VIIRS (la proyección nativa de la
colección). Una imagen compuesta, como la mediana anual, no conserva esa
grilla por sí sola; si no se fija, Earth Engine la evalúa sobre una grilla
levemente desplazada y cambia qué píxeles caen dentro de cada área.
"""

import os

import ee
from dotenv import load_dotenv

COLECCION = "NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG"
BANDA = "avg_rad"
BANDA_COBERTURA = "cf_cvg"
ANIO = 2025                # S1: año calendario 2025

_proyeccion_nativa = None  # se consulta una sola vez (ver proyeccion_nativa)


def inicializar() -> str:
    """Inicia la conexión con Earth Engine. Devuelve el ID del proyecto usado."""
    load_dotenv()
    proyecto = os.getenv("EE_PROJECT")
    if not proyecto:
        raise RuntimeError("Falta EE_PROJECT en el archivo .env")
    ee.Initialize(project=proyecto)
    return proyecto


def _coleccion_anio(filtrar: bool) -> ee.ImageCollection:
    """Las 12 imágenes mensuales del año, con o sin el filtro de cf_cvg = 0."""
    coleccion = ee.ImageCollection(COLECCION).filterDate(f"{ANIO}-01-01", f"{ANIO + 1}-01-01")
    if not filtrar:
        return coleccion

    def enmascarar(imagen):
        # Se oculta avg_rad donde no hubo observaciones; cf_cvg queda completo
        radiancia = imagen.select(BANDA).updateMask(imagen.select(BANDA_COBERTURA).gt(0))
        return ee.Image(
            radiancia.addBands(imagen.select(BANDA_COBERTURA)).copyProperties(
                imagen, ["system:time_start"]
            )
        )

    return coleccion.map(enmascarar)


def cantidad_de_imagenes() -> int:
    return _coleccion_anio(filtrar=False).size().getInfo()


def proyeccion_nativa() -> dict:
    """
    Grilla original de VIIRS: sistema de coordenadas (crs) y transformación
    (crsTransform: tamaño y origen de los píxeles), leídos de la colección.
    """
    global _proyeccion_nativa
    if _proyeccion_nativa is None:
        primera = ee.Image(_coleccion_anio(filtrar=False).first())
        _proyeccion_nativa = primera.select(BANDA).projection().getInfo()
    return _proyeccion_nativa


def _en_grilla_nativa() -> dict:
    """Parámetros para que Earth Engine calcule sobre la grilla original."""
    p = proyeccion_nativa()
    return {"crs": p["crs"], "crsTransform": p["transform"]}


def imagen_mediana_anual(filtrar: bool = True) -> ee.Image:
    """
    Mediana por píxel de los 12 meses (avg_rad) + cobertura media (cf_cvg),
    con la grilla original de VIIRS fijada como proyección de la imagen.
    """
    coleccion = _coleccion_anio(filtrar)
    grilla = ee.Image(coleccion.first()).select(BANDA).projection()
    return ee.Image.cat([
        coleccion.select(BANDA).median(),
        coleccion.select(BANDA_COBERTURA).mean(),
    ]).setDefaultProjection(grilla)


def imagen_mensual(mes: int) -> ee.Image:
    """Imagen de un mes, con el filtro de cf_cvg = 0 aplicado."""
    inicio = f"{ANIO}-{mes:02d}-01"
    fin = f"{ANIO + 1}-01-01" if mes == 12 else f"{ANIO}-{mes + 1:02d}-01"
    return ee.Image(_coleccion_anio(filtrar=True).filterDate(inicio, fin).first())


def valor_en_punto(imagen: ee.Image, latitud: float, longitud: float) -> float | None:
    """Valor de avg_rad del píxel que contiene el punto (como el Inspector)."""
    punto = ee.Geometry.Point([longitud, latitud])  # Earth Engine usa (lon, lat)
    resultado = imagen.select(BANDA).reduceRegion(
        reducer=ee.Reducer.first(), geometry=punto, **_en_grilla_nativa()
    ).getInfo()
    return resultado.get(BANDA)


def estadisticas_por_area(imagen: ee.Image, areas: list[dict]) -> dict:
    """
    Calcula, en una sola consulta, para cada área: radiancia media, suma,
    cantidad de píxeles con dato y cobertura media.
    areas = [{"area_nombre": str, "geojson": dict}, ...]
    Devuelve {area_nombre: {...}}.
    """
    coleccion_areas = ee.FeatureCollection([
        ee.Feature(ee.Geometry(a["geojson"], None, False), {"area_nombre": a["area_nombre"]})
        for a in areas
    ])
    reductor = (
        ee.Reducer.mean()
        .combine(ee.Reducer.sum(), sharedInputs=True)
        .combine(ee.Reducer.count(), sharedInputs=True)
        .unweighted()
    )
    resultado = imagen.select([BANDA, BANDA_COBERTURA]).reduceRegions(
        collection=coleccion_areas, reducer=reductor, **_en_grilla_nativa()
    ).getInfo()

    salida = {}
    for feature in resultado["features"]:
        p = feature["properties"]
        salida[p["area_nombre"]] = {
            "radiancia_media": p.get(f"{BANDA}_mean"),
            "radiancia_suma": p.get(f"{BANDA}_sum"),
            "pixeles": p.get(f"{BANDA}_count"),
            "cobertura_media": p.get(f"{BANDA_COBERTURA}_mean"),
        }
    return salida
