"""
Conexión con Supabase (PostgreSQL) para la ingesta.

Qué hace este archivo:
    - Crea el cliente de Supabase leyendo URL y clave desde el archivo .env
      (las credenciales nunca se escriben en el código).
    - Lee las 7 zonas (localidades) con su punto central.
    - Cuenta cuántas luminarias hay cargadas.
    - Inserta las luminarias generadas, en lotes.

Nota de seguridad (decisión del MVP): se usa la clave "publishable" porque RLS
está desactivado en las tablas. En producción habría que activar RLS.
"""

import os

from dotenv import load_dotenv
from supabase import Client, create_client

# Cantidad de filas por pedido de inserción. Mandar decenas de miles de filas en
# un solo pedido HTTP puede superar los límites del servidor; en lotes es seguro.
TAMANIO_LOTE = 500


def crear_cliente() -> Client:
    """Crea el cliente de Supabase con las credenciales del archivo .env."""
    load_dotenv()
    url = os.getenv("SUPABASE_URL")
    clave = os.getenv("SUPABASE_KEY")
    if not url or not clave:
        raise RuntimeError("Faltan SUPABASE_URL o SUPABASE_KEY en el archivo .env")
    return create_client(url, clave)


def obtener_zonas(cliente: Client) -> list[dict]:
    """Devuelve las zonas: [{"id", "nombre", "latitud", "longitud"}, ...]."""
    respuesta = cliente.table("zonas").select("id, nombre, latitud, longitud").execute()
    zonas = respuesta.data
    if not zonas:
        raise RuntimeError("La tabla 'zonas' está vacía.")
    return zonas


def contar_luminarias(cliente: Client) -> int:
    """Devuelve cuántas filas tiene la tabla luminarias."""
    respuesta = cliente.table("luminarias").select("id", count="exact").limit(1).execute()
    return respuesta.count or 0


def insertar_luminarias(cliente: Client, luminarias: list[dict]) -> None:
    """
    Inserta las luminarias en la tabla. Solo se envían zona_id, latitud, longitud
    y tipo_via; el resto de los campos (potencia 120 W, estado 'activa',
    atenuación 0, fechas) los completa la base con sus valores por defecto.
    """
    filas = [
        {
            "zona_id": l["zona_id"],
            "latitud": l["latitud"],
            "longitud": l["longitud"],
            "tipo_via": l["tipo_via"],
        }
        for l in luminarias
    ]
    total = len(filas)
    for inicio in range(0, total, TAMANIO_LOTE):
        lote = filas[inicio:inicio + TAMANIO_LOTE]
        cliente.table("luminarias").insert(lote).execute()
        print(f"  Insertadas {min(inicio + TAMANIO_LOTE, total)} de {total}")
