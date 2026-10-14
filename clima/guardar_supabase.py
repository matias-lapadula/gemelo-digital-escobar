"""
Guardado de las lecturas de clima en Supabase.

Qué hace este archivo:
    - Inserta en la tabla lecturas_clima las 7 lecturas de una ronda (una por
      zona), incluidas las fallidas (exito = false), para que el historial de
      clima y de fallas de la API quede auditable.
    - Respaldo local: si Supabase no responde, las lecturas de la ronda se
      guardan en datos/lecturas_pendientes.jsonl (una lectura por línea) y se
      suben en la próxima ronda en que Supabase funcione. Así no se pierde
      ninguna lectura del historial, ni siquiera las fallidas.
"""

import json
from pathlib import Path

from supabase import Client

TABLA = "lecturas_clima"

# datos/ está en .gitignore: el respaldo es local y no se sube al repositorio
ARCHIVO_PENDIENTES = Path(__file__).resolve().parent.parent / "datos" / "lecturas_pendientes.jsonl"


def guardar_lecturas(cliente: Client, lecturas: list[dict]) -> None:
    """Inserta todas las lecturas de una ronda en un solo pedido."""
    cliente.table(TABLA).insert(lecturas).execute()


def guardar_en_pendientes(lecturas: list[dict]) -> None:
    """Agrega las lecturas al archivo local de pendientes (una por línea)."""
    ARCHIVO_PENDIENTES.parent.mkdir(exist_ok=True)
    with open(ARCHIVO_PENDIENTES, "a", encoding="utf-8") as archivo:
        for lectura in lecturas:
            archivo.write(json.dumps(lectura, ensure_ascii=False) + "\n")


def cantidad_pendientes() -> int:
    """Cuántas lecturas hay esperando en el archivo local."""
    if not ARCHIVO_PENDIENTES.exists():
        return 0
    with open(ARCHIVO_PENDIENTES, encoding="utf-8") as archivo:
        return sum(1 for linea in archivo if linea.strip())


def subir_pendientes(cliente: Client) -> int:
    """
    Sube a Supabase las lecturas del archivo local de pendientes, en un solo
    pedido. Si el pedido funciona, borra el archivo y devuelve cuántas subió.
    Si falla, el archivo queda intacto (se reintenta en la ronda siguiente) y
    el error se propaga al que llamó.

    Cada lectura conserva su "consultado_en" original, así que en el historial
    queda registrada en el momento en que realmente se consultó la API.
    """
    if not ARCHIVO_PENDIENTES.exists():
        return 0
    with open(ARCHIVO_PENDIENTES, encoding="utf-8") as archivo:
        lecturas = [json.loads(linea) for linea in archivo if linea.strip()]
    if lecturas:
        guardar_lecturas(cliente, lecturas)
    ARCHIVO_PENDIENTES.unlink()
    return len(lecturas)
