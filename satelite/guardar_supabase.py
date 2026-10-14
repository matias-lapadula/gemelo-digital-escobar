"""
Guardado de la línea base satelital en Supabase (tabla linea_base_satelital).

Qué hace este archivo:
    - Cuenta si ya hay filas guardadas para el año y la colección.
    - Borra esas filas (solo si se pidió reemplazarlas) e inserta las nuevas.
"""

from postgrest.types import CountMethod
from supabase import Client

TABLA = "linea_base_satelital"


def filas_existentes(cliente: Client, anio: int, coleccion: str) -> int:
    respuesta = (
        cliente.table(TABLA)
        .select("id", count=CountMethod.exact)
        .eq("anio", anio)
        .eq("coleccion", coleccion)
        .limit(1)
        .execute()
    )
    return respuesta.count or 0


def borrar_filas(cliente: Client, anio: int, coleccion: str) -> None:
    cliente.table(TABLA).delete().eq("anio", anio).eq("coleccion", coleccion).execute()


def insertar_filas(cliente: Client, filas: list[dict]) -> None:
    cliente.table(TABLA).insert(filas).execute()
